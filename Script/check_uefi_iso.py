#!/usr/bin/env python3
"""检查 EDK II 的 El Torito 光盘默认启动结构，并单独列出 ISO 的 GPT ESP。"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID

# UEFI 2.11 §3.5.1.1 表 3.2。列为默认文件名、COFF Machine、PE 可选头 Magic。
TARGETS = {
    "loongarch64": ("BOOTLOONGARCH64.EFI", 0x6264, 0x20B),
    "aarch64":     ("BOOTAA64.EFI",        0xAA64, 0x20B),
    "x64":         ("BOOTX64.EFI",         0x8664, 0x20B),
    "ia32":        ("BOOTIA32.EFI",        0x014C, 0x10B),
    "arm":         ("BOOTARM.EFI",         0x01C2, 0x10B),
    "loongarch32": ("BOOTLOONGARCH32.EFI", 0x6232, 0x10B),
    "riscv32":     ("BOOTRISCV32.EFI",     0x5032, 0x10B),
    "riscv64":     ("BOOTRISCV64.EFI",     0x5064, 0x20B),
    "riscv128":    ("BOOTRISCV128.EFI",    0x5128, 0x20B),
    "ia64":        ("BOOTIA64.EFI",        0x0200, 0x20B),
}
ALIASES = {"arm64": "aarch64", "amd64": "x64", "x86_64": "x64", "loong64": "loongarch64"}


class Invalid(ValueError):
    """介质或文件没有满足被检查的启动条件。"""


def run(args, skip_check=False):
    env = dict(os.environ, LC_ALL="C", MTOOLS_SKIP_CHECK="1" if skip_check else "0")
    return subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf-8", errors="replace")


def diagnostic(result):
    return (result.stderr.strip() or result.stdout.strip() or
            "命令退出码 {}".format(result.returncode))


ESP_TYPE = UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b")


def read_layout(path):
    report = run(["xorriso", "-abort_on", "FAILURE", "-return_with", "FAILURE", "32",
                  "-indev", str(path), "-report_el_torito", "plain", "-report_system_area", "plain"])
    if report.returncode:
        raise OSError(diagnostic(report))
    entries = []
    catalog = None
    gpt_found = False
    esp_numbers = []
    gpt_extents = {}
    flags = {}
    warnings = []
    for line in report.stdout.splitlines():
        label, _, value = line.partition(":")
        label = label.strip()
        fields = value.split()
        if label == "El Torito catalog" and fields:
            catalog = int(fields[0])
        elif label == "El Torito boot img":
            if len(fields) != 8:
                raise OSError("无法解析 xorriso 的启动项输出：" + line)
            number, platform, bootable, emulation, _, _, count, lba = fields
            if (platform.upper(), bootable.lower(), emulation.lower()) == ("UEFI", "y", "none"):
                entries.append((int(number), int(lba), int(count)))
        elif label == "System area summary":
            gpt_found = "GPT" in fields
        elif label == "GPT type GUID" and len(fields) == 2:
            # xorriso uses the on-disk (mixed-endian) byte sequence here.
            if UUID(bytes_le=bytes.fromhex(fields[1])) == ESP_TYPE:
                esp_numbers.append(int(fields[0]))
        elif label == "GPT start and size" and len(fields) == 3:
            number, first, length = map(int, fields)
            gpt_extents[number] = (first, length)
        elif label == "GPT partition flags" and len(fields) == 2:
            flags[int(fields[0])] = int(fields[1], 16)
        elif label.startswith("GPT") and ("CRC" in label or "bad" in label.lower()):
            warnings.append(line.strip())
    return catalog, entries, gpt_found, esp_numbers, gpt_extents, flags, warnings


def read_at(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise Invalid("镜像在字节偏移 {} 处截断".format(offset))
    return data


def verify_catalog(stream, lba):
    if lba is None:
        raise Invalid("缺少 El Torito Boot Catalog")
    record = read_at(stream, lba * 2048, 32)
    checksum = sum(struct.unpack("<16H", record)) & 0xffff
    if record[0] != 1 or record[30:] != b"\x55\xaa" or checksum:
        raise Invalid("El Torito Validation Entry 的标识或校验和无效")


def fat_slice(stream, media_size, start, available, output):
    if start <= 0 or available < 512 or start + available > media_size:
        raise Invalid("卷的声明范围越过介质末尾或为空")
    sector = read_at(stream, start, 512)
    bps = struct.unpack_from("<H", sector, 11)[0]
    sectors = struct.unpack_from("<H", sector, 19)[0] or struct.unpack_from("<I", sector, 32)[0]
    size = bps * sectors
    if bps not in (512, 1024, 2048, 4096) or size < bps or size > available:
        raise Invalid("FAT BPB 的扇区大小或卷大小与声明的卷范围不符")
    # 只复制 BPB 声明的卷，避免 FAT 工具越过启动项去读 ISO 中的其他文件。
    stream.seek(start)
    with output.open("wb") as dst:
        remaining = size
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise Invalid("读取 FAT 启动镜像时遇到截断")
            dst.write(chunk)
            remaining -= len(chunk)
    probe = run(["blkid", "-p", "-s", "TYPE", "-o", "value", str(output)])
    if probe.returncode not in (0, 2):
        raise OSError(diagnostic(probe))
    if probe.stdout.strip() != "vfat":
        raise Invalid("blkid 未识别出 FAT12/16/32")
    print("  FAT 卷可识别，大小 {:,} 字节".format(size))


def boot_directory(image):
    command = ["mdir", "-b", "-i", str(image), "::/EFI/BOOT/"]
    result = run(command)
    skip = bool(result.returncode and "not a multiple of sectors per track" in result.stderr.lower())
    if skip:
        print("  提示：mtools 的磁道几何检查不通过；仅本次读取设置 MTOOLS_SKIP_CHECK=1")
        result = run(command, skip_check=True)
    if result.returncode:
        message = diagnostic(result)
        if "not found" in message.lower():
            raise Invalid("FAT 卷内缺少可读取的 /EFI/BOOT/ 目录或文件")
        raise OSError(message)
    return {item.rsplit("/", 1)[-1].upper() for item in result.stdout.splitlines()}, skip


def check_pe(path, machine, magic):
    size = path.stat().st_size
    with path.open("rb") as stream:
        head = read_at(stream, 0, 64)
        if head[:2] == b"MZ":
            offset = struct.unpack_from("<I", head, 60)[0]
        elif head[:4] == b"PE\0\0":
            offset = 0
        else:
            raise Invalid("文件头没有 PE/COFF 签名")
        header = read_at(stream, offset, 24)
        if header[:4] != b"PE\0\0":
            raise Invalid("PE 签名无效")
        actual, nsec, _, _, _, optlen, flags = struct.unpack_from("<HHIIIHH", header, 4)
        if actual != machine:
            raise Invalid("文件名与架构不匹配：Machine=0x{:04X}，应为 0x{:04X}".format(actual, machine))
        if not nsec or not flags & 2 or optlen < (112 if magic == 0x20B else 96):
            raise Invalid("COFF 可执行标志、节数或可选头长度无效")
        opt = read_at(stream, offset + 24, optlen)
        if struct.unpack_from("<H", opt)[0] != magic:
            raise Invalid("PE32/PE32+ 格式与架构不匹配")
        subsystem = struct.unpack_from("<H", opt, 68)[0]
        if subsystem != 10:
            raise Invalid("Subsystem={}，默认引导文件应为 EFI Application (10)".format(subsystem))
        entry = struct.unpack_from("<I", opt, 16)[0]
        sections = read_at(stream, offset + 24 + optlen, nsec * 40)
        entry_in_file = False
        for pos in range(0, len(sections), 40):
            address, raw_size, raw_offset = struct.unpack_from("<III", sections, pos + 12)
            if raw_size and raw_offset + raw_size > size:
                raise Invalid("PE 节数据超出文件末尾")
            if address <= entry < address + raw_size:
                entry_in_file = True
        if not entry or not entry_in_file:
            raise Invalid("入口地址没有指向文件中的有效节数据")


def inspect_entry(stream, media_size, start, size, directory):
    image = directory / "boot.img"
    fat_slice(stream, media_size, start, size, image)
    names, skip = boot_directory(image)
    valid = set()
    incomplete = False
    found = False
    if "BOOTLOONGARCH64.EFI" not in names:
        print("  [未找到] /EFI/BOOT/BOOTLOONGARCH64.EFI")
    for arch, (name, machine, magic) in TARGETS.items():
        if name not in names:
            continue
        found = True
        loader = directory / name
        copied = run(["mcopy", "-o", "-i", str(image), "::/EFI/BOOT/" + name, str(loader)], skip)
        if copied.returncode:
            incomplete = True
            print("  [未能读取] {}：{}".format(name, diagnostic(copied)))
            continue
        try:
            check_pe(loader, machine, magic)
        except Invalid as exc:
            print("  [无效] {}：{}".format(name, exc))
        else:
            valid.add(arch)
            print("  [有效] /EFI/BOOT/{}  Machine=0x{:04X}  EFI Application".format(name, machine))
    if not found:
        print("  缺少已知架构的默认 EFI 引导文件")
    return valid, incomplete


def inspect_volume(stream, media_size, start, size):
    try:
        with tempfile.TemporaryDirectory(prefix="edk2-iso-") as tmp:
            return inspect_entry(stream, media_size, start, size, Path(tmp))
    except Invalid as exc:
        print("  [未通过]", exc)
        return set(), False
    except OSError as exc:
        print("  [未能检查]", exc)
        return set(), True


def main():
    parser = argparse.ArgumentParser(description=__doc__,
        epilog="依赖：xorriso、mtools、util-linux。退出码仅反映光盘路径：0 结构通过；1 未通过；2 无法完成检查。")
    parser.add_argument("iso", type=Path, help="ISO 文件或 Linux 光驱（如 /dev/sr0）")
    parser.add_argument("--arch", default="auto", type=str.lower,
                        choices=["auto"] + sorted(set(TARGETS) | set(ALIASES)),
                        help="目标架构，默认 auto（任一匹配的原生架构即可）")
    args = parser.parse_args()
    target = ALIASES.get(args.arch, args.arch)
    path = args.iso.resolve()
    for tool in ("xorriso", "blkid", "mdir", "mcopy"):
        if not shutil.which(tool):
            raise OSError("缺少命令 {}。Ubuntu/Debian：sudo apt install xorriso mtools util-linux".format(tool))
    with path.open("rb") as stream:
        media_size = stream.seek(0, os.SEEK_END)
        catalog, entries, gpt_found, esps, extents, flags, warnings = read_layout(path)
        valid = set()
        incomplete = False
        print("介质：{}\n[光驱] El Torito → FAT ESP → EFI/BOOT 默认文件".format(path))
        if entries:
            try:
                verify_catalog(stream, catalog)
            except Invalid as exc:
                print("  [未通过]", exc)
            else:
                print("  Boot Catalog LBA={}，校验通过".format(catalog))
                for number, lba, count in entries:
                    print("  光盘 ESP #{}：UEFI y none，LBA={}（2048 B/块），Ldsiz={}".format(number, lba, count))
                    start = lba * 2048
                    # UEFI §13.3.2.1，0 或 1 表示延伸至光盘末尾。
                    size = media_size - start if count in (0, 1) else count * 512
                    arches, partial = inspect_volume(stream, media_size, start, size)
                    valid.update(arches)
                    incomplete |= partial
        else:
            print("  缺少可启动的 El Torito EFI no-emulation 启动项")

        print("[磁盘布局] ISO 按 512 B 逻辑扇区呈现时的 GPT ESP")
        if not gpt_found and not esps:
            print("  xorriso 未识别到 GPT")
        elif not esps:
            print("  有 GPT，未发现类型为 EFI System Partition 的分区")
        for warning in warnings:
            print("  [GPT 警告]", warning)
        for number in esps:
            if number not in extents:
                print("  GPT ESP #{}：未取得分区范围".format(number))
                continue
            first, length = extents[number]
            print("  GPT ESP #{}：起始 LBA={}，扇区数={}，Type={}".format(number, first, length, ESP_TYPE))
            if flags.get(number, 0) & 2:
                print("  GPT 属性 bit 1 已置位，UEFI 固件可跳过该分区")
            for optical_number, lba, _ in entries:
                if first * 512 == lba * 2048:
                    print("  与光盘启动项 #{} 的起点相同".format(optical_number))
            inspect_volume(stream, media_size, first * 512, length * 512)
    if valid and (target == "auto" or target in valid):
        print("PASS  光盘默认启动结构通过；已验证架构：" + ", ".join(sorted(valid)))
        return 0
    if incomplete:
        raise OSError("部分光盘启动项无法读取，无法完成目标判定")
    raise Invalid("光盘路径未验证到 {} 的有效默认启动文件".format("任何受检架构" if target == "auto" else target))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Invalid as err:
        sys.stdout.flush()
        print("FAIL ", err, file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError) as err:
        sys.stdout.flush()
        print("ERROR", err, file=sys.stderr)
        sys.exit(2)
