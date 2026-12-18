# 从源码构建

直接使用请下载[离线安装包](../packages/XunerDesk-Setup-1.2.0-x64.exe)并跳到第 5 节。仅重打包桌面端时，完成第 1 节后直接看第 4 节。改动角色素材或固件时再执行第 2、3 节。

在 Windows x64 上运行以下 PowerShell 命令。默认工作目录是仓库根目录。建议使用短的纯英文路径，避免 ESP-IDF 工具链的路径兼容问题。

## 1. 准备环境

- 桌面端使用 CPython 3.11 x64 完整安装，需包含 Tcl/Tk、pip 和 Windows Media Foundation。
- 固件使用 ESP-IDF 5.5.4，目标为 ESP32-S3。显示驱动与电源管理库在 `firmware/vendor/`。
- 仅制作 Windows 安装包时需要 Inno Setup 6。esptool 5.6.0 源码归档已放在 `installer/vendor/`。

```powershell
py -3.11 -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r installer/requirements.txt
```

## 2. 本地素材

[动画目录](../动画/放入动画说明.txt)只附带命名说明。安装版从「使用引导 → 连接小屏 → 安装小屏固件 → 打开动画目录」进入。把自己的文件放进目录后，点击「备份并检查」。向导在本地生成资源，刷写前会提示确认。仅更换动画时不用重新编译固件。

从源码生成自己的资源包时运行下面的命令。生成的文件位于 firmware/generated/screen_assets.bin，只用于自己的小屏。固件和资源包须同时使用 v1.2.0 的格式。

```powershell
& $py pack_screen.py
& $py pack_music.py
& $py -m unittest discover -v
```

pack_music.py 只生成音乐页界面，firmware/main/music.bin 不包含角色。待机、工作和音乐动作均在独立的 XUNER06 资源分区。发布前使用 pack_screen.py --empty 生成空白资源包。打包脚本会拒绝含个人动画的资源包。

## 3. 构建固件

在已加载 ESP-IDF 环境的终端中进入仓库根目录。以下命令只构建固件，不访问串口。

```powershell
$build = Join-Path (Get-Location) 'build'
idf.py -C firmware -B $build build
```

目标板为 Waveshare ESP32-S3-Touch-LCD-3.5，16 MB。应用区上限 2 MiB，动画区上限 0xDF0000 字节。打包前务必核对 [分区表](../firmware/partitions.csv) 和编译结果。ESP-IDF 默认的应用构建输出不包含独立动画分区。

| 文件 | 写入地址 |
| --- | --- |
| build/bootloader/bootloader.bin | 0x0 |
| build/partition_table/partition-table.bin | 0x8000 |
| build/xuner_status_screen.bin | 0x10000 |
| firmware/generated/screen_assets.bin | 0x210000 |

## 4. 构建本地安装包

回到普通 PowerShell，在项目根目录执行。默认使用仓库随附的四份镜像。若刚刚重新构建了固件和空白资源包，将下面的 `$build` 改为 `(Resolve-Path .\build).Path`，`$assets` 改为 `(Resolve-Path .\firmware\generated\screen_assets.bin).Path`。打包脚本会校验随附的 esptool 源码归档。下面的命令假设 `ISCC.exe` 已加入当前终端的 PATH。

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$build = (Resolve-Path .\firmware\prebuilt).Path
$assets = Join-Path $build 'screen_assets.bin'
$out = Join-Path (Get-Location) 'build'
$payload = Join-Path $out ('package-' + [guid]::NewGuid().ToString('N'))
$source = (Resolve-Path .\installer\vendor\esptool-5.6.0-source.tar.gz).Path
& $py installer/stage.py --out $payload --build $build --assets $assets `
    --esp-source $source --assets-hash (Get-FileHash $assets).Hash `
    --app-hash (Get-FileHash "$build\xuner_status_screen.bin").Hash `
    --boot-hash (Get-FileHash "$build\bootloader\bootloader.bin").Hash
if ($LASTEXITCODE) { throw '安装目录生成失败' }
& "$payload\runtime\python.exe" -B installer/test_setup.py
if ($LASTEXITCODE) { throw '模拟设备测试未通过' }
& "$payload\runtime\python.exe" -B -m unittest -q test_agent_sync
if ($LASTEXITCODE) { throw 'Agent 自检未通过' }
ISCC.exe "/DPayload=$payload" "/O$out\dist" installer/XunerDesk.iss
```

打包脚本使用本次构建的哈希值和分区布局进行一致性检查。新安装包输出到 `build/dist`。发布时更新 `packages` 中的安装包和校验清单。请勿提交个人配置或设备备份。

## 5. 连接设备

1. 如果已经显示醺儿，插上 USB 数据线并打开程序即可。首次使用同型号新屏时，只连接目标设备，先确认背面标注的完整型号和容量。
2. 在安装版中打开「使用引导 → 连接小屏 → 安装小屏固件」。串口信息不能单独证明屏幕型号。向导会检测芯片、容量和设备身份，并读取和校验 16 MB 完整备份。
3. 核对提示后再确认写入。初始化会替换原有固件和分区数据，过程中请保持供电和 USB 连接。程序已匹配时跳过写入，布局和动画包匹配的旧版醺儿固件可只更新应用。
4. 完成后点击「关闭并连接」，检查时钟、动画、工作计时和音乐页。备份位于 `%LOCALAPPDATA%\XunerDesk\screen-backups`，只为原设备保存，切勿公开。
