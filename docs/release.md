# AstraNotes @VERSION@ · Windows x64 免安装版

下载 **AstraNotes-@VERSION@-Windows-x64.zip**，完整解压到可写目录，双击 `AstraNotes.exe`。包内包含 Qt、Python 和 MuriDump，无需自行编译。此版本为未签名的预发布版。

首次启动会列出缺少的依赖和安装方法。完整解压 [MiaCode Windows x64](https://github.com/Team-MiaCode/MiaCode/releases/latest)，保留 `assets` 目录，按提示选择 `MiaCode.exe`。系统需有 [WebView2 Evergreen](https://developer.microsoft.com/microsoft-edge/webview2/)。音频导入需要 FFmpeg，取帧和片段预览还需要 FFprobe 和支持视频导出的 MiaCode。可右键标题栏选择「检查安装与依赖」。

## 本版内容

- 首次启动时会列出必需组件与可选工具，提供下载和安装说明。可从标题栏重新检查或更换路径。
- 生成全曲草稿时，默认勾选向所选模型发送音频和预览画面。启动任务前可以取消音频选项。画面用于谱面复核。不支持音频输入的 Codex 模型会自动禁用音频选项。
- 支持选择 MiaCode 根目录或 `app` 目录中的主程序，按配套资源识别安装。已测试 2.0.1 和 2.1.0。
- Windows 文件图标、任务栏和窗口使用 AstraNotes 音符猫咪图标。右键单击标题栏可查看版本和许可。
- 支持草图辅助改谱、候选稿切换、逐帧定位与变速预览。公开版通过 Qt Multimedia 播放原曲和判定音。
- 首次使用请阅读包内的「使用说明.txt」。升级前请备份 `data` 和 `exports`，在新目录中解压。

## 校验与源码

使用 PowerShell 运行以下命令，将结果与本页的 `SHA256SUMS.txt` 对照。

```powershell
Get-FileHash .\AstraNotes-@VERSION@-Windows-x64.zip -Algorithm SHA256
```

桌面版含 MiaCode 2.0.1 代码，按 GPLv3 发布，不提供担保。使用 Qt 6.10.2 和 [FFmpeg](https://ffmpeg.org/) 7.1.2（LGPL 2.1 或更高版本）。请从同一页免费下载 **AstraNotes-@VERSION@-source.zip** 获取对应源码、第三方库源码与构建说明。各组件条款见压缩包中的 `THIRD_PARTY_NOTICES.md`。
