# AstraNotes 桌面版 · Windows x64 试用包

## 首次启动

1. 解压到当前用户可写的目录。不要在压缩包里运行，也不要覆盖已有的工程目录。
2. 准备 [MiaCode 2.0.1 Windows x64](https://github.com/Team-MiaCode/MiaCode/releases/tag/2.0.1) 的完整解压目录。首次运行时选中其中的 MiaCode.exe，也可把完整目录放到 AstraNotes.exe 所在目录下，形成 MiaCode/app/MiaCode.exe 和 MiaCode/assets 两个路径。程序读取该安装的皮肤、背景与判定音，并在工作台目录缓存 BASS 音频库。
3. Windows 需有 [WebView2 Evergreen 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。导入可使用 MiaCode 自带的 FFmpeg。模型取帧、片段和自动创作需另备 FFprobe，建议将 [FFmpeg 与 FFprobe](https://ffmpeg.org/download.html) 放到工作台的 ffmpeg/bin 下，或加入系统 PATH。
4. 双击 AstraNotes.exe。程序会自动启动本机回环服务。无需安装 Python、Visual Studio、Qt SDK 或自行编译。点击「新建谱面」导入音频后即可播放，空谱也能播放原曲。
5. 点击「模型接入」选择本机已登录的 Codex，或配置自己的模型 API。试用包不含任何账号、密钥、曲库、用户工程、分轨及歌词权重或 MaiPlay 工具链。高级工具需按[仓库说明](https://github.com/Nick-bit233/AstraNotes)单独安装。

## 使用与数据

谱面预览由 MiaCode 的 Qt Quick 原生窗口绘制。音乐和判定音使用 MiaCode 的 BASS 后端。BGA 使用 Qt Multimedia 解码。实际播放受本机音频设备、图形驱动及媒体格式影响。支持全曲预览、候选谱切换、播放暂停、定位、倍速、判定音和全屏。取帧与渲染片段仍由模型工具单独执行。

工程在 data，导出在 exports。升级前备份这两个目录。工作台窗口关闭后，本机服务会等待已启动的创作任务结束。避免在两个窗口同时修改同一工程。首次启动失败时检查 desktop-server.log。更换 MiaCode 安装位置后可在工作台关闭时移走 miacode.path，再次启动并选择路径。

## 分发范围

本包用于本地验证。MiaCode 项目代码采用 [GPLv3](https://opensource.org/license/gpl-3-0)。对外提供二进制文件前，要确认整个组合程序的许可兼容性、完整对应源码的提供方式、改动及第三方声明，并核对 [Qt](https://www.qt.io/development/open-source-lgpl-obligations)、WebView2、FFmpeg、字体、判定特效和 [BASS](https://www.un4seen.com/bass.html) 等组件的使用及分发条件。本包未捆绑 MiaCode 皮肤、SFX 与 BASS 动态库。请勿把已初始化过的个人安装目录重新打包。

## 从源码构建

在 Windows x64 安装 VS 2022 的 C++ 桌面开发工具、CMake、Ninja 和 7-Zip，按仓库 README 建立 .venv。运行以下命令。

~~~powershell
.\.venv\Scripts\python.exe -B -m tools.prepare_desktop --runtime
.\.venv\Scripts\python.exe -B -m tools.prepare_components --source --build
.\tools\build_desktop.cmd
.\.local\desktop\AstraNotes.exe
~~~

原生编译和打包使用 .local/desktop-sdk 里的 MiaCode 2.0.1、WebView2 SDK 和 .local/qt 里的 Qt 6.10.2。自检前设置 NDUA_MIACODE 指向 MiaCode 安装中的 app/MiaCode.exe，确保开发环境有 FFmpeg。

~~~powershell
.\.venv\Scripts\python.exe -B -m tools.package_desktop
.\.venv\Scripts\python.exe -B -m tests.desktop_smoke dist\AstraNotes-Windows-x64-test.zip
~~~

dist 中的 AstraNotes-desktop-source.zip 保存本次 AstraNotes 工作台代码和构建脚本。第三方源码由准备脚本单独获取。这份快照不能单独满足所有组件的源码提供要求。
