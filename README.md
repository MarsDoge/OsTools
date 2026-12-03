<div align="center">

# OsTools

**面向固件开发、硬件调试与系统验证的工具集**

Loongson / LoongArch · UEFI · Linux · Hardware Diagnostics

[![CI](https://github.com/MarsDoge/OsTools/actions/workflows/ci.yml/badge.svg)](https://github.com/MarsDoge/OsTools/actions/workflows/ci.yml)
[![License: GPL-2.0](https://img.shields.io/badge/License-GPL--2.0-blue.svg)](LICENSE)

[快速开始](#快速开始) · [命令行工具](#命令行工具) · [独立脚本](#独立脚本) · [贡献指南](CONTRIBUTING.md)

</div>

OsTools 提供两类工具：面向龙芯平台的 C 语言硬件调试 CLI，以及用于固件、操作系统镜像、日志分析和自动化验证的独立脚本。部分脚本（如 UEFI ISO 检查器）不依赖龙芯硬件，可用于其他架构的 Linux 环境。

## 架构总览

```mermaid
flowchart TB
    USER["Firmware / System Engineer"]
    USER --> CLI["OsTools CLI"]
    USER --> SCRIPT["Standalone Scripts"]
    subgraph CORE["LoongArch/ · Native C Tools"]
        direction TB
        CLI --> DISPATCH["main.c · commands[]"]
        DISPATCH --> FW["Firmware & Registers"]
        DISPATCH --> BUS["Bus & Interconnect"]
        DISPATCH --> RAS["Memory & Platform"]
        FW --> COMMON["Common helpers · util / i2c / def"]
        BUS --> COMMON
        RAS --> COMMON
    end
    subgraph AUTO["Script/ · Automation & Analysis"]
        direction TB
        SCRIPT --> ISO["UEFI ISO inspection"]
        SCRIPT --> TEST["Platform tests & diagnostics"]
        SCRIPT --> DATA["Logs / CSV / Git reports"]
    end
    COMMON --> HW["Loongson Hardware"]
    COMMON --> OS["Linux Interfaces"]
    TEST -. "where applicable" .-> CLI
    ISO --> IMG["ISO / GPT / MBR / El Torito"]
    DATA --> OUT["Reports & Results"]
    TEST --> OUT
    classDef entry fill:#334155,stroke:#64748b,color:#fff
    classDef native fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef scripts fill:#ccfbf1,stroke:#0d9488,color:#134e4a
    classDef resource fill:#f1f5f9,stroke:#94a3b8,color:#1e293b
    class USER,CLI,SCRIPT entry
    class DISPATCH,FW,BUS,RAS,COMMON native
    class ISO,TEST,DATA scripts
    class HW,OS,IMG,OUT resource
```

原生工具通过统一命令入口访问平台硬件和 Linux 接口；独立脚本可直接处理镜像、日志和测试任务，不要求先编译 OsTools。

## 快速开始

### 编译原生工具

推荐在 LoongArch Linux 下使用 GCC、GNU Make 和 Git。Makefile 也包含 MIPS64 平台宏，但具体命令的兼容性取决于硬件。

```bash
git clone https://github.com/MarsDoge/OsTools.git
cd OsTools
./build.sh
./OsTools --version
./OsTools --help
```

也可以使用 `make -C LoongArch`，生成 `LoongArch/OsTools`。Makefile 在工具链支持时使用静态链接。

可选安装到 PATH：

```bash
sudo install -m 0755 OsTools /usr/local/bin/OsTools
```

> [!WARNING]
> SPI 写入、寄存器写入、GPIO、调压等操作可能影响硬件状态或导致系统无法启动。请先确认平台、寄存器地址及固件镜像，并做好备份。部分操作需要 root 权限；如果内核限制 `/dev/mem` 访问，特定平台可能需要 `iomem=relaxed`，仅在受控调试环境使用。

## 命令行工具

使用 `./OsTools <command> -h` 查看参数。以下以源码中的命令注册表为准。

| 类别 | 命令 | 用途 |
| --- | --- | --- |
| 固件与配置 | `spi`, `conf`, `fastboot` | SPI Flash、配置寄存器、快速启动模式 |
| 总线与互联 | `pci`, `ht`, `lcl` | PCI、HT、LCL 状态检查 |
| 内存与可靠性 | `spd`, `ecc` | SPD 信息与 ECC 错误检查 |
| 平台控制 | `gpio`, `rtc`, `acpi` | GPIO、RTC、ACPI 与重启 |
| 芯片与电源 | `chip`, `mps`, `avs`, `temp` | 芯片识别、电源与温度相关操作 |

### 固件备份与更新

```bash
# 查看选项
./OsTools spi -h
# 备份当前固件
sudo ./OsTools spi -d -f backup_firmware.fd
# 确认镜像与平台匹配后才执行更新
sudo ./OsTools spi -u -f LS3A50007A.fd
```

## 独立脚本

| 类别 | 工具 | 用途 |
| --- | --- | --- |
| UEFI / ISO | [check_uefi_iso.py](Script/check_uefi_iso.py) | ISO 引导结构、ESP 与 EFI 架构分析 |
| PCIe | [dump_loong_pcie_ltssm.sh](Script/dump_loong_pcie_ltssm.sh), [pcie_enter_compliance.sh](Script/pcie_enter_compliance.sh) | LTSSM 状态采集与 Compliance 操作 |
| 固件维护 | [bmc_flash_bios.sh](Script/bmc_flash_bios.sh), [smbios/](Script/smbios/) | BMC 固件更新与 SMBIOS 工具 |
| 可靠性 | [check_ecc.sh](Script/check_ecc.sh), [check_ecc_out.sh](Script/check_ecc_out.sh), [run_and_check_ecc.sh](Script/run_and_check_ecc.sh) | ECC 检测与结果处理 |
| 平台验证 | [s3_and_reboot_test.sh](Script/s3_and_reboot_test.sh), [cpu_load.sh](Script/cpu_load.sh) | S3、重启与 CPU 负载测试 |
| 性能分析 | [c2c_csv.py](Script/c2c_csv.py), [parse_lcl_xxd.sh](Script/parse_lcl_xxd.sh) | 核间延迟可视化、LCL 数据处理 |
| 开发自动化 | [git_master_to_md.py](Script/git_master_to_md.py), [FwReplyBot.py](Script/FwReplyBot.py) | Git 提交报告与固件邮件自动化 |
| 网络辅助 | [scan_ip.sh](Script/scan_ip.sh), [ping_ip.sh](Script/ping_ip.sh) | IP 扫描及连通性检查 |

更多工具见 [Script/](Script/)。各脚本的依赖和运行权限不同，请按需安装，执行硬件写操作前先检查脚本配置。

### UEFI ISO 引导分析

`check_uefi_iso.py` 支持自动识别 EFI 架构，检查 GPT、MBR、El Torito、FAT 及 PE/COFF，并分析不同逻辑块大小下的引导候选。

```bash
# Debian / Ubuntu
sudo apt install python3 xorriso mtools util-linux

python3 Script/check_uefi_iso.py image.iso
python3 Script/check_uefi_iso.py image.iso --detail
python3 Script/check_uefi_iso.py image.iso --arch x64
```

```mermaid
flowchart TB
    A["ISO image"] --> B["512 / 2048 / 4096 B media models"]
    B --> G["GPT"]
    B --> E["El Torito"]
    B --> M["MBR"]
    G --> F["FAT boot volume"]
    E --> F
    M --> F
    F --> P["EFI loader · PE/COFF"]
    P --> R["Architecture & boot compatibility"]
    classDef input fill:#334155,stroke:#64748b,color:#fff
    classDef parse fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef result fill:#ccfbf1,stroke:#0d9488,color:#134e4a
    class A,B input
    class G,E,M,F,P parse
    class R result
```

结果为静态结构检查，不代表真机启动成功；EDK II 路径为预期推导，不完整模拟 UDF、GPT 恢复或平台策略。退出码仍以光盘启动路径为准（0：通过，1：未通过，2：无法完成检查）。

参考：[UEFI 2.11 — Media Access](https://uefi.org/specs/UEFI/2.11/13_Protocols_Media_Access.html) · [EDK II PartitionDxe](https://github.com/tianocore/edk2/tree/master/MdeModulePkg/Universal/Disk/PartitionDxe)

## 仓库结构

```text
OsTools/
├── LoongArch/          # 原生 C 工具与 Makefile
├── Script/             # Python / Shell / UEFI 辅助脚本
├── Binary/             # 预置二进制工具
├── busybox/            # Git 子模块
├── script/             # 构建辅助脚本
├── .github/workflows/  # CI 构建
├── build.sh            # 构建入口
├── CONTRIBUTING.md     # 贡献及提交规范
└── LICENSE             # GPL-2.0
```

## 持续集成与贡献

[CI 工作流](.github/workflows/ci.yml) 在 master 推送及 Pull Request 时运行构建检查。通用 Linux 环境编译通过不等于龙芯硬件验证通过。

欢迎通过 [Issues](https://github.com/MarsDoge/OsTools/issues) 反馈问题，或提交 Pull Request。提交格式、测试记录与硬件验证要求见 [CONTRIBUTING.md](CONTRIBUTING.md)。

项目采用 [GPL-2.0](LICENSE) 许可证。
