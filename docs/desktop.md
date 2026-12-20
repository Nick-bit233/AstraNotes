[文档目录](README.md) / 开发与维护

# Windows 桌面版

[首次启动](../README.md#windows-桌面版) · [检查安装](#启动问题与升级备份) · [从源码构建](#从源码构建) · [打包](#生成-github-release-附件) · [校验](#核对发布文件)

使用免安装版时，完整解压 [Windows x64 ZIP](https://github.com/Nick-bit233/AstraNotes/releases)，双击 `AstraNotes.exe`。首次运行会显示安装引导。Python、Qt 和 MuriDump 已包含在内，桌面版在本机启动工作台服务，使用 WebView2 显示页面。

## 启动问题与升级备份

| 遇到的情况 | 建议操作 |
| --- | --- |
| 启动引导没有出现 | 已保存的设置有效时会直接打开工作台。右键标题栏选择「检查安装与依赖」，也可在程序目录运行 `.\AstraNotes.exe --setup` |
| 引导提示程序文件缺失或无法写入 | 退出程序，将完整 ZIP 解压到当前用户可写的新目录。保留 `runtime`、`web` 和 `.local` 等子目录 |
| 找不到 MiaCode 或皮肤 | 下载 [MiaCode Windows x64](https://github.com/Team-MiaCode/MiaCode/releases/latest)，继续解压 ZIP 中的 7z，保留 `assets`。可选择根目录或 `app` 下的 `MiaCode.exe` |
| 找不到 WebView2 | 安装 [WebView2 Evergreen x64 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)，回到引导点「重新检测」 |
| 能播放已有工程，无法导入歌曲 | 检查是否能找到 `ffmpeg.exe`。工作台会尝试使用 MiaCode 随附的命令行程序 |
| 可以播放全曲，取帧或片段预览失败 | 解压 [FFmpeg](https://ffmpeg.org/download.html#build-windows)，选择含 `ffmpeg.exe` 和 `ffprobe.exe` 的 `bin` 目录，或把两个程序放到工作台的 `ffmpeg/bin/`。确认所选 MiaCode 支持 `--export-video` |
| 能听原曲，听不到判定音 | 检查判定音开关、系统输出设备和 MiaCode 随附的 `assets/SFX` 目录 |
| 启动本机服务失败 | 查看程序目录下的 `desktop-server.log`，确认程序已完整解压且磁盘空间充足 |

**更换 MiaCode。** 将新版本完整解压到另一个文件夹，在「检查安装与依赖」中点「更换程序」，保存后重启。路径保存在 `.local/desktop-setup.json`。程序按文件和资源识别安装，判定音与视频导出还取决于对应版本提供的资源和接口。

**升级 AstraNotes。** 先暂停创作并等待保存，再关闭窗口。后台仍可能等待已启动的任务完成。备份 `data/` 和 `exports/`，将新版解压到新目录，再按需迁移工程、片段库和本地模型。请保留新版随包的 `.local/` 组件。不要同时在两个窗口修改同一工程。

## 从源码构建

使用 Windows x64、Python 3.11 x64、Visual Studio 2022 的 C++ 桌面开发工具与 Windows SDK、CMake、Ninja 和 7-Zip。完整源码附件建议解压到较短的路径，并保留 `.local/`。首次运行准备脚本会联网获取缺少的开发包和运行库。

在仓库根目录打开 PowerShell。重新构建前请关闭正在运行的开发版窗口。

~~~powershell
py -3.11 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -B -m tools.prepare_desktop --runtime --sources
& $py -B -m tools.prepare_components --source --build
$env:ASTRA_LOCAL_BASS = "OFF"
.\tools\build_desktop.cmd
.\.local\desktop\AstraNotes.exe
~~~

| 步骤 | 结果 |
| --- | --- |
| [准备桌面 SDK](../tools/prepare_desktop.py) | 下载 Qt、MiaCode 构建源码与 WebView2 SDK。`--runtime` 准备嵌入式 Python，`--sources` 准备发行所需的第三方源码 |
| [构建谱面检查器](../tools/prepare_components.py) | 生成 `.local/muri/miacode_muri_dump.exe` 与配套轨迹数据 |
| [编译桌面宿主](../tools/build_desktop.cmd) | 在 `.local/desktop-build/` 编译，部署到 `.local/desktop/`，开发版通过仓库环境启动工作台 |

### 构建来源和许可

源码附件中的 `.local/desktop-sdk/MiaCode-2.0.1/` 只保留构建预览和 MuriDump 使用的上游文件。运行时选择 MiaCode 编辑器无需匹配构建版本。脚本使用 WebView2 SDK 1.0.4402.50、Qt 6.10.2 MSVC x64 和嵌入式 CPython 3.11.9。

Qt、FFmpeg 和 zlib 的源码压缩包位于源码附件的 `.local/` 下。Qt 构建参数见 `build-info/`，随包 FFmpeg 配置见 `notices/Qt/FFmpeg-build.txt`。可在免安装包副本中替换接口兼容的 DLL。修改 Qt Quick 私有接口时，请用相同 SDK 重新构建宿主。

发行版使用 Qt Multimedia 播放原曲、背景视频与判定音。打包脚本会拒绝启用本地 BASS 后端的构建。桌面发行版按 [GPLv3](../desktop/LICENSE) 提供，组件许可见[第三方声明](../THIRD_PARTY_NOTICES.md)。用户可右键标题栏查看「关于 AstraNotes 与许可」。

## 生成 GitHub Release 附件

1. 在 [desktop/VERSION](../desktop/VERSION) 写入小写 `v` 加三位数字，可附预发布后缀，例如 `v010-beta`。标签、文件名和应用显示共用该值，Windows 数字资源对应 `0.1.0.0`。
2. 如果更新了 [Logo](../web/logo.svg)，用 ImageMagick 7 重新生成桌面图标。仅修改版本号时可以跳过这一步。
3. 重新运行 `.\tools\build_desktop.cmd`，确保 `ASTRA_LOCAL_BASS` 为 `OFF`。确认开发环境已配置 FFmpeg 和 FFprobe。

<details>
<summary>更新多尺寸 Windows 图标</summary>

~~~powershell
magick.exe -background none -density 1536 web/logo.svg -depth 8 -define icon:auto-resize=256,128,96,64,48,40,32,24,20,16 desktop/AstraNotes.ico
~~~

</details>

将 MiaCode 的示例路径换为本机安装位置。打包脚本从文件清单建立新的发行目录，测试使用独立的临时工程和合成音视频。

~~~powershell
$env:NDUA_MIACODE = "D:\MusicTools\MiaCode\app\MiaCode.exe"
& $py -B -m tools.package_desktop
$tag = (Get-Content desktop/VERSION -Raw).Trim()
& $py -B -m tests.desktop_smoke "dist\$tag\AstraNotes-$tag-Windows-x64.zip"
~~~

## 核对发布文件

打包结果位于 `dist/<版本号>/`。以 `v010-beta` 为例，发布时用三个附件和一份正文。

| 文件 | 用途 |
| --- | --- |
| `AstraNotes-v010-beta-Windows-x64.zip` | Windows 免安装包 |
| `AstraNotes-v010-beta-source.zip` | 对应程序源码、构建说明和第三方源码。请与程序一起提供下载 |
| `SHA256SUMS.txt` | 两个 ZIP 的校验值 |
| `RELEASE.md` | 将[发布模板](release.md)中的版本占位符替换后生成的 GitHub Release 正文 |

```powershell
$tag = (Get-Content desktop/VERSION -Raw).Trim()
Get-ChildItem "dist\$tag\*.zip" | Get-FileHash -Algorithm SHA256
Get-Content "dist\$tag\SHA256SUMS.txt"
```

按文件名分别比对两条 SHA-256。发布前再确认 Git 标签、预发布状态、签名状态、素材使用权和许可文件。不要从用过的工作目录直接压缩发布，以免带入私人数据。

[完整测试指南](development/testing.md) · [返回文档目录](README.md)
