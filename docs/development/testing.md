[文档目录](../README.md) / 开发与维护

# 测试指南

以下命令适用于完整仓库。在仓库根目录打开 PowerShell，完成[源码安装](../../README.md#从源码安装)后，先指定要测试的 Python 环境和本机的 MiaCode 路径。

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:NDUA_MIACODE = "D:\MusicTools\MiaCode\app\MiaCode.exe"
Get-Command ffmpeg, ffprobe
Test-Path $env:NDUA_MIACODE
```

## 按改动选择测试

下表列出可独立运行的测试组。每行的模块名均可接在 `& $py -B -m unittest -v` 后面。部分用例会根据本机组件决定是否跳过，运行后请查看 `skipped` 数量和原因。

| 修改范围 | 单元测试模块 | 需要留意的条件 |
| --- | --- | --- |
| 首次引导、路径识别 | `tests.test_desktop_setup` | 使用临时文件模拟不同目录结构。窗口操作另做桌面自检 |
| 工程、对话和草图 | `tests.test_workstation tests.test_studio tests.test_interactions tests.test_sketches` | 导入和预览需要 FFmpeg，部分用例读取时间轴工具 |
| 自动制谱、采音与审核 | `tests.test_conductor tests.test_listening tests.test_sampling tests.test_onsets` | 以合成谱面和预设回复检查任务行为 |
| 起音限制、整段仿写和手顺 | `tests.test_v9 tests.test_v10` | 文件名沿用仓库中的测试模块，覆盖仍在使用的规则 |
| 无理检测、分轨与双手模拟 | `tests.test_performance_tools tests.test_maiplay` | [MuriDump](architecture.md#谱面检查器)、[MaiPlay](../guides/hand-review.md#准备-maiplay) |
| 目录、片段和来源核验 | `tests.test_knowledge tests.test_segments tests.test_segment_sources` | 部分用例需[本地索引](../guides/segment-library.md#建立本地索引) |

例如，只需检查路径识别和工作台时，运行以下命令。

```powershell
& $py -B -m unittest -v tests.test_desktop_setup tests.test_workstation
```

涉及多个模块时，可先确认检查器能解析三押样例，再运行完整单元测试。准备脚本只传 `--check` 时不会重新下载依赖。

```powershell
& $py -B -m tools.prepare_components --check
& $py -B -m unittest discover -s tests -v
```

## 浏览器交互测试

使用 [Playwright](https://github.com/microsoft/playwright-python) 和 Chromium。首次安装时需要联网。测试脚本启动本机服务和临时工程，脚本中的模型回复用于验证交互，不需要付费模型密钥。

```powershell
& $py -m pip install playwright
& $py -m playwright install chromium
& $py -B -m tests.projects_smoke
& $py -B -m tests.interaction_smoke
& $py -B -m tests.sketch_smoke
& $py -B -m tests.studio_smoke
```

按需运行专项测试。资料库相关脚本会读取本机目录、转录缓存和索引。`unittest discover` 不会自动运行这些以 `_smoke.py` 结尾的脚本。

| 命令 | 检查内容 |
| --- | --- |
| `& $py -B -m tests.onsets_smoke` | 波形编辑、选区和保存 |
| `& $py -B -m tests.practice_smoke` | 分轨试听与双手模拟 |
| `& $py -B -m tests.knowledge_smoke` | 配置资料库的查询、筛选和详情 |
| `& $py -B -m tests.segment_smoke` | 片段检索、滑轨形状和固定参考 |

## 桌面自检

先[构建桌面程序并生成发布附件](../desktop.md#生成-github-release-附件)。在已设置 `NDUA_MIACODE` 的交互式 Windows 桌面会话中运行。

```powershell
$tag = (Get-Content desktop/VERSION -Raw).Trim()
& $py -B -m tests.desktop_smoke "dist\$tag\AstraNotes-$tag-Windows-x64.zip"
```

脚本将 ZIP 解压到临时目录，使用合成音视频验证导入、谱面检查器、WebView2、窗口图标、判定音、逐帧定位、变速与候选谱切换。它会跳过交互式安装窗口，首次引导需要另测。

### 发布前手动检查

1. 在一个全新目录解压 Windows 包，确认首次运行显示依赖列表。取消后再启动，应再次显示引导。
2. 选择完整的 MiaCode，点「进入工作台」后退出，再启动应直接进入。右键标题栏，确认「检查安装与依赖」和「关于 AstraNotes 与许可」均可打开。
3. 在测试副本中模拟已保存路径失效，确认会重新出现引导。另测含中文和空格的目录、缺少 FFprobe 时的功能提示。
4. 导入测试音频，先播放空谱，再导入已知 Simai，检查首拍、逐帧定位和导出包。使用已授权的测试素材。
5. 比对发布文件名、程序属性、标题栏与 `desktop/VERSION`。对照 [SHA-256 校验步骤](../desktop.md#核对发布文件)检查两个 ZIP。

出现异常时请记录操作步骤、预期结果和实际结果。提交日志前请移除工程内容、账号信息、绝对路径和密钥。
