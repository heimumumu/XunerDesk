# 第三方组件与素材

## 随源码提供的板级代码

| 目录 | 来源和声明 | 随附许可 |
| --- | --- | --- |
| [esp_lcd_st7796](firmware/vendor/esp_lcd_st7796) | 驱动文件标有 Espressif Systems (Shanghai) CO LTD，2022–2023，SPDX Apache-2.0 | [Apache License 2.0](firmware/vendor/WAVESHARE_LICENSE) |
| [XPowersLib](firmware/vendor/XPowersLib) | lewis he，驱动子集。版本头文件标为 0.2.7 | [MIT](firmware/vendor/XPowersLib/LICENSE) |
| Waveshare 板级示例 | 供应商附带的许可和署名与驱动源码一并保留 | [WAVESHARE_LICENSE](firmware/vendor/WAVESHARE_LICENSE) |

[触控解析](firmware/main/gesture.hpp) 的文件头保留了改编来源。板级组件使用本项目的 ESP-IDF 组件注册方式。

## 桌面端与安装器

[离线安装包](packages/XunerDesk-Setup-1.2.0-x64.exe) 内置 CPython、Tcl/Tk、桌面运行依赖和 esptool。桌面端依赖清单见 [requirements.txt](requirements.txt)，打包依赖见 [installer/requirements.txt](installer/requirements.txt)。构建工具为 ESP-IDF 和 Inno Setup。esptool 5.6.0 的[源码归档](installer/vendor/esptool-5.6.0-source.tar.gz)和[许可](installer/vendor/esptool-LICENSE.txt)随项目提供。

## 本地素材

公开版本不附带角色视频和立绘。可将自备素材放入[动画目录](动画/放入动画说明.txt)，刷写向导会在本机生成小屏资源包。
