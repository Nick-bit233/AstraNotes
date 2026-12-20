<a name="astranotes"></a>

<p align="center">
  <img src="web/logo.svg" width="88" height="88" alt="">
</p>

<h1 align="center">AstraNotes</h1>

<p align="center">
  <strong>AstraNotes 是一款基于多模态大模型的 maimai AI 谱面编辑器。</strong>
</p>

<p align="center">
  <a href="https://github.com/Nick-bit233/AstraNotes/releases"><strong>下载 Windows 版</strong></a>　·
  <a href="#安装">安装</a>　·
  <a href="#自动制谱工作流程">自动制谱</a>　·
  <a href="#界面和常用操作">界面与操作</a>　·
  <a href="#开发与测试">开发与测试</a>　·
  <a href="docs/README.md">文档目录</a>　·
  <a href="#credits">Credits</a>
</p>

**AstraNotes 的开发思想是：Notes Designer Use Agent** ，通过引导旗舰模型的文本、音频和视觉理解能力，辅助人类进行谱面创作

AstraNotes内置一套经过多轮Harness监督和约束的谱面写作工作流，无需训练，让大模型自动参照人类谱面的设计进行仿写和改编，以生成完整的谱面；你也可以通过对话式交互，来自己告诉大模型如何编辑你想要的谱面。

![AstraNotes 工程首页](docs/images/welcome.png)

> **注意与声明**：
>
> - AstraNotes基于MiaCode等多个开源项目开发，并遵循其开源许可证和第三方协议，您可能需要安装对应的软件依赖才可以正常使用。
> - AstraNotes**不提供生成式AI服务**，使用AstraNotes需要自行接入模型API或Coding Agent订阅，生成谱面的效果、速度和成本可能视使用的模型不同而变化，您需要自行承担模型使用的费用。
> - 使用AstraNotes制作的谱面将在谱师署名栏带有AI生产式标记，您不应该擅自删除此标记，或未经声明发布AI生成谱面。**Tips：Majnet等社区均明确禁止上传AI生成式谱面**。

## 安装

### Windows 桌面版

在 [Releases](https://github.com/Nick-bit233/AstraNotes/releases) 中选择文件名以 `-Windows-x64.zip` 结尾的安装包，可直接在Windows上使用。

1. **解压工作台。** 将整个 ZIP 解压到有写入权限的新文件夹，双击 `AstraNotes.exe`。
2. **准备 MiaCode。** 请从项目 [MiaCode](https://github.com/Team-MiaCode/MiaCode/releases/latest) 获取Windows x64开源安装包并完整解压。如果 ZIP 里还有一个 7z 文件，请继续解压，保留 `assets` 目录。在首次启动窗口点「选择程序」，选中根目录或 `app` 中的 `MiaCode.exe`。
3. **检查缺少的组件。** 缺少 WebView2 时，安装 [Evergreen x64 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。导入音频需要 FFmpeg，取帧和片段预览还需要 FFprobe。若引导中提示缺少它们，请下载 [Windows 版 FFmpeg](https://ffmpeg.org/download.html#build-windows)，解压后点「选择目录」，选中含有两个程序的 `bin` 文件夹。
4. **进入工作台。** 点「重新检测」。启动所需项目就绪后，点「进入工作台」。要更换程序路径，右键标题栏选择「检查安装与依赖」，保存后重启。

其他功能依赖可以稍后配置。在启动引导中的「安装说明」可查看对应步骤。MaiPlay 和片段索引需要在源码目录中运行命令构建。

<details>
<summary>查看首次启动界面</summary>

<img src="docs/images/setup.png" width="620" alt="首次启动窗口列出缺少的组件，提供下载页、选择程序和重新检测按钮">

[启动问题与升级备份](docs/desktop.md#启动问题与升级备份)

</details>

### 从源码安装

以 **Windows x64 和 Python 3.11** 为例。在 PowerShell 中操作，先将 [FFmpeg 和 FFprobe](https://ffmpeg.org/download.html) 加入 `PATH`。FFmpeg 需要支持 `libmp3lame` 和 `libx264`。

```powershell
git clone https://github.com/Nick-bit233/AstraNotes.git
cd AstraNotes
py -3.11 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py app.py --open
```

之后可以双击 `Start-AstraNotes.cmd`。启动脚本优先打开本地已构建的桌面版。浏览器版默认地址为 [127.0.0.1:8765](http://127.0.0.1:8765/)，端口占用时加 `--port 8766`。下文沿用上面的 `$py`，重新打开终端时请在仓库根目录重新赋值。

### 第一次打开

- **新建谱面** 选择 3 秒到 10 分钟的音频。可选配与曲首对齐的 BGA，总计最多 1 GiB。
- **导入 Simai** 同时提供音乐和 UTF-8 的 `maidata.txt`，或粘贴正文。一次导入一个难度，默认优先 Master。纯正文需自行校准首拍偏移。
- **打开工程** 继续本机保存的谱面、对话和任务。

### 按功能准备依赖

本仓库仅仅包含启动软件需要的必要代码，为实现最佳效果，您可能需要准备下列编辑器、模型、运行库等资源。如果使用Windows 桌面版，您可以在启动菜单中完成下列依赖的构建。

> [!TIP]
> 如果您使用Coding Agent 从源码构建，请将下列内容发送给Agent

| 需要的功能 | 还要准备 |
| --- | --- |
| 导入、试听、编辑与保存草稿 | 基础环境 |
| 桌面版原生全曲预览 | Windows x64 桌面程序、WebView2 运行时、MiaCode桌面程序 |
| 无理检查与 ZIP 导出 | MiaCode MuriDump |
| 谱面片段渲染与自动创作 | FFmpeg 和 FFprobe，您还需要接入支持图像和视频模态的大模型 |
| 参考编排与手顺检查 | MaiPlay手部工具 |
| 音乐分轨、歌词识别 | 按需安装下方的音频模型 |

<details>
<summary><strong>MiaCode 与 MuriDump</strong>　预览、检查和导出</summary>

**MiaCode 与 MuriDump**　从 [MiaCode](https://github.com/Team-MiaCode/MiaCode/releases/latest) 下载 Windows x64 包，完整解压并配置应用目录到环境变量。

```powershell
$env:NDUA_MIACODE = "D:\MusicTools\MiaCode\app\MiaCode.exe"
Test-Path $env:NDUA_MIACODE
```

检查器构建。安装 Visual Studio 2022 C++ Build Tools（含 MSVC x64 和 Windows SDK）及 7-Zip。下面的命令下载所需 MiaCode 源文件和 Qt 开发包，编译到 `.local/muri/`

```powershell
& $py -m tools.prepare_components --source --qt --build --check
```

已有 Qt 6.10 MSVC x64 开发包可设置 `NDUA_QT` 并省略 `--qt`。已有同版本检查器可直接设置 `NDUA_MIACODE_MURI` 指向 `miacode_muri_dump.exe`，`NDUA_SLIDES` 指向 `assets/reference/slide_data.json`。详见[构建与工具说明](docs/development/architecture.md#谱面检查器)。

</details>

<details>
<summary><strong>MaiPlay</strong>　双手模拟与手顺复核</summary>

**MaiPlay**　安装 [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0)，运行以下命令。脚本按需下载 [MaiPlay v0.2.2](https://github.com/Rvosy/MaiPlay/tree/v0.2.2) 源码并在本机构建适配程序。

```powershell
& $py -m tools.prepare_maiplay
& $py -B -m unittest tests.test_maiplay -v
```

[查看双手模拟界面](docs/images/hand-review.png)

</details>

<a name="自动写谱"></a>

## 自动制谱工作流程

[创作设置与分段审核](docs/guides/authoring.md) · [参考谱与片段检索](docs/guides/segment-library.md) · [双手模拟](docs/guides/hand-review.md)

### 1. 建立参考索引

执行以下命令以构建谱面资料库索引。即使使用在线参考，也需要本地索引。关闭配置参考时，工作台将仅使用音频作为编排提示。

```powershell
& $py -m tools.knowledge_catalog --refresh
& $py -m tools.segment_library build --full --online --workers 4
& $py -m tools.segment_library info
```

首次构建时将访问 [DXRating](https://dxrating.net/) 和 [mai-notes](https://mai-notes.com/)，进行所有谱面的逐张解析，可能耗时较长。遇到限流时请等待服务允许后再继续，已缓存的结果可复用。您也可以使用本地谱面转录：去掉 `--online`。其他详细说明参见：[片段库说明](docs/guides/segment-library.md)。

### 2. 连接模型

启动AstraNotes并打开工程，在「模型接入」中选择模型来源，目前兼容的Coding Agent为 Codex，也可以通过API配置兼容 Chat Completions 的接口或环境变量。

> [!TIP]
> 接入模型的最佳选择是同时支持**图像、视频和音频模态**，否则部分工具可能无法被大模型调用，从而损失上下文信息。
>
> 您需要主动选择「允许模型查看 MiaCode 渲染帧」，才能使得模型在创作过程中主动复盘谱面视觉效果。

### 3. 审阅草稿

在「创作完整草稿」中选择监督方式和参考来源。

为了启用Harness监督，需要选择「本地索引」或「本地索引及在线转录」，这会要求已有谱面内容的工程创建副本，才能开始自动写谱流程。

您可以选择逐阶段审核：这允许您在Harness工作流的规划、初稿构建和整曲复核三个阶段提出调整意见，或暂停后直接修改正文。

在工程顶部点「暂停创作」，工作台会在当前操作完成后保存进度并暂停。不要用「结束任务」代替暂停，结束后不能继续。部分流程会等各段写完再更新工程正文，预览为空时可查看任务卡确认目前模型的工作进度。

> [!IMPORTANT]
> 使用模型会把任务、谱面、所选参考及获准的音视频或特征发送给所选服务，可能持续消耗额度。关闭网页后后台任务仍会运行。请只处理有权使用和发送的素材。

## 界面和常用操作

![AstraNotes 工作台，左侧切换工程，中间复核选区，右侧查看谱面和波形](docs/images/studio.png)

点击播放或按空格，可在右侧播放器播放音频/谱面。桌面版的谱面由 MiaCode 原生渲染。

### 对话与本地工具

中间主对话栏，在选用模型后可直接输入谱面编辑要求开始对话。对话默认不附带具体时间信息，模型可以根据要求从全谱判断修改范围。点击「引用位置」或「引用范围」可为本条消息添加具体的时间定位，两者可同时使用。您可以引用本地工具，以更准确地定位谱面，或提供额外分析信息：

| 在「本地工具」输入 | 用途 |
| --- | --- |
| `/frame B2:1` | 查看第 2 小节第 1 拍 |
| `/clip B2:1 8` | 从该拍渲染 8 拍 |
| `/hands C1 C32` | 查看前 32 个 Combo 的手序 |
| `/stem drums B2:1 B4:1` | 试听第 2 至 3 小节的鼓轨 |
| `/review` | 检查当前谱面 |

> 例如，切换到模型，点击「引用范围」插入第 2 至 5 小节，输入「保留鼓点，把第 4 小节的连续双押改成交替单点，最后一拍留给右手接滑星」。先看候选稿，再应用、另存或放弃。

导出前会进行检查，ZIP 包含 `maidata.txt`、`track.mp3` 和已有的 `bg.jpg`、`pv.mp4`。

### 草图转谱

1. 在工程对话框上方点「草图转谱」可调出画板。画板从引用范围、波形选区或当前拍位所在的小节开始，也可以直接输入起始小节。
2. 在舞萌圆盘上点按或拖动画笔。颜色和图形由你定义。
3. 每张默认覆盖 1 小节，也可选半小节（前半或后半）或 2 小节。半小节按工程拍号划分。「添加下一张」会接着上一张的终点开始。点击缩略图可单独修改范围、笔迹和说明，一次最多发送 10 张。
4. 点「附到对话」即可带入草图信息到对话上下文，可额外文字补充整体要求。模型将会输出谱面修改预览，满意后再点「应用改稿」。

「允许模型查看 MiaCode 渲染帧」单独控制渲染截图。普通对话改谱和草图转谱都允许模型连续调用「记忆与工具」里已启用的工具，每轮最多 6 次。每次模型继续处理时会重新收到本轮草图，可能增加用量。快捷按钮和单条斜杠指令仍可单独运行工具。

<a name="分轨与歌词"></a>

### 音频分轨与采音控制

[配置与试听分轨](docs/guides/audio.md) · [编辑采音点](docs/guides/onsets.md) · [让修改进入写谱任务](docs/guides/onsets.md#让修改进入写谱任务)

点击主界面的「分轨试听」播放器，可调用音频模型对音乐轨道进行提取，可试听分轨效果。点击上方「采音控制台」按钮，可进入交互式采音点编辑界面，您可以手动进行采音标记，并提供给模型进行参考。工作流程中，模型会自动选择偏好的分轨，生成采音标记，您随时可以对这些标记进行增加、删除或修改。

> 从源代码安装时，如何配置分轨工具和歌词识别工具，参见下面的说明

<details>
<summary>HDemucs 分轨工具</summary>

建议使用独立的 Python 3.11 环境。下例使用 CPU 版 PyTorch。

```powershell
py -3.11 -m venv .venv-stems
$env:NDUA_STEM_PYTHON = (Resolve-Path .\.venv-stems\Scripts\python.exe).Path
& $env:NDUA_STEM_PYTHON -m pip install "numpy<2"
& $env:NDUA_STEM_PYTHON -m pip install torch==2.3.0 torchaudio==2.3.0 --index-url https://download.pytorch.org/whl/cpu
& $py -m tools.prepare_components --weights
```

约 335 MB 的权重保存在 `.local/hdemucs_high_trained.pt`，可用 `NDUA_DEMUCS_WEIGHTS` 改路径。需要进一步分离吉他和钢琴时，参照[六轨依赖和权重](docs/guides/audio.md#六轨分离)配置 HTDemucs。

</details>

<details>
<summary>本地歌词识别</summary>

```powershell
& $py -m pip install --target .local/lyrics-site "faster-whisper==1.2.1"
& $py -m pip install --target .local/lyrics-ct2 --no-deps "ctranslate2==4.6.0"
```

从 [faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small/tree/main) 获取 `model.bin`、`config.json`、`tokenizer.json` 和 `vocabulary.txt`，直接放在 `.local/lyrics-small/`。也可用 `NDUA_LYRICS_MODEL` 指向模型目录。识别进程离线运行，启用后会向创作模型提供识别文字和词时刻。

</details>

## 开发与测试

请具体参见以下文档

| 主题 | 文档 | 相关代码 |
| --- | --- | --- |
| 工作台与本机服务 | [项目结构与工具构建](docs/development/architecture.md) | [Web 工作台](web/studio.html) · [工具构建](tools/prepare_components.py) |
| 自动制谱 | [编排与校验](docs/guides/authoring.md) | [任务调度](ndua/conductor.py) |
| 音乐与采音 | [视听采音](docs/guides/audio.md) · [采音工作台](docs/guides/onsets.md) | [分轨](ndua/stems.py) · [标注](ndua/onset_desk.py) |
| 参考谱 | [片段库说明](docs/guides/segment-library.md) | [索引工具](tools/segment_library.py) |
| 审谱与导出 | [手顺复核](docs/guides/hand-review.md) | [Simai 解析与导出](ndua/chart.py) |
| 验证与发布 | [测试指南](docs/development/testing.md) · [Windows 构建与发布](docs/desktop.md#从源码构建) | [桌面自检](tests/desktop_smoke.py) · [打包脚本](tools/package_desktop.py) |

> `data/` 包含源素材、工程记忆、谱面版本和模型请求记录。`exports/` 保存导出物，`.local/` 保存第三方组件、权重和缓存。三者均不参与版本控制。备份工程时请自行保留这些本地数据。

## Credits

AstraNotes 桌面发行版采用 [GNU GPL v3.0](desktop/LICENSE)（`GPL-3.0-only`）。第三方组件、版权信息和许可文件请参考[第三方声明](THIRD_PARTY_NOTICES.md)


<details>
<summary><strong>工具依赖及许可证</strong></summary>

| 来源 | 用途 | 许可与使用范围 |
| --- | --- | --- |
| [MiaCode 编辑器](https://github.com/Team-MiaCode/MiaCode/releases/latest) · [FFmpeg 与 FFprobe](https://ffmpeg.org/legal.html) | 皮肤、判定音、导入和视频导出 | MiaCode 程序采用 GPLv3，素材遵循各自声明。命令行工具的许可取决于所选构建 |
| [MaiPlay.Core](https://github.com/Rvosy/MaiPlay/tree/v0.2.2) · [.NET](https://github.com/dotnet/runtime) | 双手模拟 | [MaiPlay GPLv3](https://github.com/Rvosy/MaiPlay/blob/v0.2.2/LICENSE) · .NET 运行时的许可及第三方声明 |
| [PyTorch](https://github.com/pytorch/pytorch) · [TorchAudio](https://github.com/pytorch/audio) · [Demucs](https://github.com/facebookresearch/demucs) | 四轨与六轨分离 | PyTorch、TorchAudio 采用 BSD 类许可，Demucs 代码采用 MIT。权重来源见[音频工具说明](docs/guides/audio.md) |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [CTranslate2](https://github.com/OpenNMT/CTranslate2) · [Whisper small](https://huggingface.co/Systran/faster-whisper-small) | 本机歌词识别 | MIT，模型信息见对应模型卡 |
| [Codex CLI](https://github.com/openai/codex) · 兼容 Chat Completions 的服务 | 模型接入 | Codex CLI 采用 Apache-2.0。账户授权、调用费用与数据处理按所选服务的条款执行 |
| [OpenCV](https://opencv.org/license/) | 源码环境可用的单帧解码工具，未安装时调用 FFmpeg | OpenCV 4.5.0 起采用 Apache-2.0，较早版本采用 BSD-3-Clause |

</details>

<details>
<summary><strong>多音轨扩展依赖构建与测试</strong></summary>

使用单独的 Python 环境。请参考[六轨分离](docs/guides/audio.md#六轨分离)与<code>.dist-info</code> 目录。

</details>
