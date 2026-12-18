# 醺儿桌面屏 · XunerDesk

酒鬼女神的酒诡，虽然玩法有些单一，但是它只要十五块钱啊，十五块，这个质量，
再加上醺儿太可爱了，配上这种疯感，感觉很符合我现在的精神状态。
一把抓住顷刻拉出次元壁，这样我就能天天看到她了（笑）
hhhhhhhhh。


把 Agent 的工作状态放到桌面小屏上。工作时看进度和计时，醺儿和你一起对抗工作。
还能随时和醺儿一起喝一杯！

<img src="docs/toast.png" alt="和醺儿喝一杯" width="480">

听音乐按屏幕切到律动页，音乐可视化和醺儿一起律动，我用了之前那个手势控制屏的操作逻辑，可以用手势控制播放器。
动画在 ESP32 上本地播放。v1.1.1 支持 **USB 有线同步和 2.4 GHz Wi-Fi 无线同步**。装上电池、配好网，拔掉数据线也能同步 Agent 状态、时钟和音乐信息。

**适配硬件**　Waveshare ESP32-S3-Touch-LCD-3.5，16 MB Flash，480 × 320，24 FPS。电脑端使用 Windows 10/11 x64。

**[下载 Windows x64 离线安装包 · v1.1.1](packages/XunerDesk-Setup-1.1.1-x64.exe)**　[校验值](packages/SHA256SUMS.txt) · [Agent 接入](AGENT-SYNC.md) · [构建说明](docs/BUILD.md) · [第三方组件与素材](THIRD_PARTY.md)

## 快速开始

**想无线使用？** 请使用 v1.1.1 的桌面端和配套小屏固件。

在 GitHub 上打开安装包链接后点击 **Download raw file**，也可以下载整个项目 ZIP，解压后运行 `packages` 下的 EXE。安装包内置桌面程序、运行环境、刷写工具、固件和动画。无需另装游戏、Python 或 ESP-IDF。工作状态和音乐律动都不需要 API Key。

1. 运行安装包，打开「醺儿桌面屏」。用 USB 数据线连接小屏。
2. **已经刷好醺儿固件**时，等到程序显示「已连接」即可。**同款新屏**请打开「使用引导 → 连接小屏 → 安装小屏固件」。确认型号和容量，等待完整备份校验通过，再确认写入。初始化会覆盖原有内容，期间请勿拔线。完成后点击「关闭并连接」。**如果已提示「固件已写入并校验」但仍然黑屏，保持 USB 连接，短按一次 [RESET（图中 9 号）](https://docs.waveshare.net/ESP32-S3-Touch-LCD-3.5/#资源简介)。**
3. 在「设置 → Agent 接入」中选择并授权要同步的客户端。长按小屏可以切换到音乐律动页。

![音乐律动页预览，曲目信息为示例](docs/music.png)

## 2.4 GHz Wi-Fi 无线连接

小屏支持 **2.4 GHz Wi-Fi（WPA2 个人网络）**。电脑可以连同一路由器的 5 GHz Wi-Fi，也可以接网线，只要电脑和小屏在局域网内能互相访问。

1. 首次配网或更换网络时，用 USB 数据线把小屏接到电脑。
2. 在桌面端打开「设置 → 无线连接」，输入 Wi-Fi 名称和密码，点击「配对并连接」。
3. 等桌面端显示已通过 Wi-Fi 连接，确认小屏已接好电池，就可以拔掉 USB 线了。

配对后会优先通过 Wi-Fi 连接。无线暂时不可用时，接回 USB 数据线即可继续同步。**无线同步时请保持桌面程序运行**，关闭后小屏仍可播放板载动画。

## 电池选购与连接（可选）

用 USB 供电时不用另买电池。想拔线使用，可以选 **3.7 V 单节聚合物锂电池，MX1.25 2Pin 插头**，建议选带保护板的成品电池。

- **容量**　醺儿实机用的是 **1100 mAh（4.1 Wh）**。选购时可参考 1100～2000 mAh。这个范围是项目建议，微雪未标注这款板的推荐容量或上限。
- **接口**　对照[微雪官方接口图](https://docs.waveshare.net/ESP32-S3-Touch-LCD-3.5/#资源简介)，主电池接 **18 号**。7 号是喇叭接口，17 号是 RTC 备用电池接口。
- **接线**　先关机并拔掉 USB，再核对电池插头的正负极与板上标记。相同插头也可能线序相反。接入前请确认电池允许的充电电流与开发板匹配。
- **尺寸**　购买前量好安装空间。微雪[官方 FAQ](https://docs.waveshare.net/ESP32-S3-Touch-LCD-3.5/FAQ/) 说明，带壳版 `ESP32-S3-Touch-LCD-3.5-C` 的原装外壳内没有预留电池空间。

## 从源码运行桌面端

安装 Python 3.11 x64，包含 Tcl/Tk 和 Windows Python Launcher。双击 `Start-Xuner.cmd` 可创建项目专用环境并安装依赖。首次需要联网。也可以在项目根目录手动运行以下命令。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe xuner.py
```

- 预览时运行 `.\.venv\Scripts\python.exe xuner.py --preview`。
- 配对后优先使用 Wi-Fi，否则自动查找 USB 串口。多设备环境可通过 `--port` 指定系统实际分配的串口。
- 已连接但没有任务状态时，打开「设置 → Agent 接入」，选择对应客户端，按提示核对并授权。支持 Codex、Claude Code、Gemini CLI、Cursor、Copilot 和 DeepSeek Harness 等接入方式。
- 源码启动时的「使用引导」提供连接、状态验证和音乐操作说明。安装固件按钮仅在包含本地构建资源的安装版中显示。

## 两个页面

**工作状态**　左上角显示本地时间。每个新任务重新计时，思考、工具调用和等待确认期间持续累计。完成或失败后保留本次时长，重启程序后仍可查看。醉酒值对应 CPU 使用率。点击「和醺儿喝一杯」可以触发互动。

**音乐律动**　长按小屏约半秒后选择页面，或在桌面端「使用引导 → 音乐律动」切换。播放时三套动作随机排序，每套循环 30～180 秒，跨轮不连续重复。暂停或切走时保留剩余时长。角色随节拍轻微缩放，最大放大 4%。

| 手势 | 操作 |
| --- | --- |
| 单击音乐页 | 播放或暂停 |
| 双指上滑或下滑 | 上一首或下一首 |
| 双指左右滑动 | 调整音量 |
| 双指双击 | 切换静音 |

## 数据与隐私

- 默认关闭会话日志解析。推荐使用客户端事件和本地状态文件，详见[接入说明](AGENT-SYNC.md)。配置钩子前程序会提示确认。移动目录或卸载前，请先移除已配置的钩子。
- 音乐页通过 WASAPI 分析默认扬声器的输出，不使用麦克风，不保存音频。系统其他声音也会影响频谱。曲名和进度取决于播放器支持情况。
- API 余额查询按需开启。密钥由当前 Windows 用户的 DPAPI 保护，查询会发往所选服务。请核对自定义接口地址。
- 用户数据默认在 `%LOCALAPPDATA%\XunerDesk`。请勿上传个人配置、Agent 事件文件和设备备份。

## 项目结构

| 入口 | 用途 |
| --- | --- |
| [xuner.py](xuner.py) · [desktop_ui.py](desktop_ui.py) | 桌面控制器与设置界面 |
| [agent_sync.py](agent_sync.py) · [work_time.py](work_time.py) | 状态合并、优先级和计时 |
| [device.py](device.py) · [wireless.py](wireless.py) · [music_link.py](music_link.py) | USB 和 Wi-Fi 通信、媒体会话和频谱 |
| [firmware/main](firmware/main) | 屏幕绘制、手势、动画与设备协议 |
| [pack_screen.py](pack_screen.py) · [pack_music.py](pack_music.py) | 本地生成板载资源和音乐页素材 |
| [assets/status-clips](assets/status-clips) · [立绘](assets/portrait.png) · [图标](assets/xuner.ico) | 18 段角色视频与桌面素材 |
| [firmware/vendor](firmware/vendor) · [音乐资源](firmware/main/music.bin) · [预编译镜像](firmware/prebuilt) | 屏幕和电源适配、音乐动画、启动引导、分区表、应用与板载动画 |
| [dsh-xuner](dsh-xuner) · [agent_panel.py](agent_panel.py) | DeepSeek Harness 插件和各客户端接入设置 |
| [installer](installer) · [packages](packages) | 打包脚本、小屏固件向导与可直接运行的安装程序 |

## 自检

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
node --test test_dsh.mjs
```

第二条命令仅用于 DeepSeek Harness 插件测试，需安装 Node.js。Python 测试会检查仓库自带的 `music.bin`。触控及动画轮换测试见 [test_music.cpp](test_music.cpp)，Wi-Fi 和电量图标测试见 [test_indicators.cpp](test_indicators.cpp)，可使用支持 C++17 的编译器独立编译运行。
