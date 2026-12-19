# <img src="web/logo.svg" width="42" align="absmiddle" alt=""> AstraNotes

**AstraNotes 是一款本地运行的 maimai 谱面编辑器。** 导入音乐或已有的 Simai 谱面，选中几小节试听、改谱，用 MiaCode 看回放。也可以让模型起稿，自己逐段审阅。

[安装](#安装) · [自动写谱](#自动写谱) · [常用操作](#常用操作) · [草图转谱](#草图转谱) · [分轨与歌词](#分轨与歌词) · [开发与测试](#开发与测试)

![AstraNotes 工程首页](docs/welcome.png)

## Windows 原生桌面版

已有 Windows x64 试用包时，完整解压后启动 AstraNotes.exe。首次使用按提示选择 MiaCode 2.0.1 的主程序。试用包包含 Qt 和 Python 运行环境，使用者无需编译。详见[桌面版安装、开发与打包](docs/desktop.md)。

桌面版使用 MiaCode 自身的 Qt Quick 场景、皮肤和判定音，WebView2 负责工作台界面。谱面随原曲实时播放，支持空谱、切换候选稿和逐帧定位。工具调用的取帧和视频导出独立运行。

## 从源码安装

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

<details>
<summary>第一次打开</summary>

- **新建谱面** 选择 3 秒到 10 分钟的音频。可选配与曲首对齐的 BGA，总计最多 1 GiB。
- **导入 Simai** 同时提供音乐和 UTF-8 的 `maidata.txt`，或粘贴正文。一次导入一个难度，默认优先 Master。纯正文需自行校准首拍偏移。
- **打开工程** 继续本机保存的谱面、对话和任务。

</details>

### 按功能准备依赖

仓库只包含源码、构建脚本、界面资源和小型配置表。编辑器、模型、运行库、曲库、音视频和本地工程要在本机准备。

| 需要的功能 | 还要准备 |
| --- | --- |
| 导入、试听、编辑与保存草稿 | 上面的基础环境即可 |
| 桌面版原生全曲预览 | Windows x64 桌面程序、WebView2 运行时、完整的 MiaCode 2.0.1 |
| 浏览器版全曲预览 | MiaCode 时间轴组件，随 MuriDump 一起构建。判定音使用本机 MiaCode 安装目录的 `assets/SFX` |
| 面板检查与 ZIP 导出 | MiaCode MuriDump |
| 取帧、片段回放与自动创作 | MiaCode 2.0.1，自动创作还需要 MuriDump 和支持图像的模型 |
| 参考编排与手顺复核 | 本地片段索引、MaiPlay 和启用的手部工具 |
| 分轨试听、细分乐器、歌词候选 | 按需安装下方的音频模型 |

**MiaCode 与 MuriDump**　从 [MiaCode 2.0.1](https://github.com/Team-MiaCode/MiaCode/releases/tag/2.0.1) 下载 Windows x64 包，完整解压并保留应用目录结构。设置实际路径后，在同一个 PowerShell 会话中启动工作台。

```powershell
$env:NDUA_MIACODE = "D:\MusicTools\MiaCode_2.0.1_win_x64\app\MiaCode.exe"
Test-Path $env:NDUA_MIACODE
```

检查器单独构建。安装 Visual Studio 2022 C++ Build Tools（含 MSVC x64 和 Windows SDK）及 7-Zip。下面的命令下载所需 MiaCode 源文件和 Qt 开发包，编译到 `.local/muri/` 并检查三押检测与轨迹数据。

```powershell
& $py -m tools.prepare_components --source --qt --build --check
```

已有 Qt 6.10 MSVC x64 开发包可设置 `NDUA_QT` 并省略 `--qt`。已有同版本检查器可直接设置 `NDUA_MIACODE_MURI` 指向 `miacode_muri_dump.exe`，`NDUA_SLIDES` 指向 `assets/reference/slide_data.json`。详见[构建与工具说明](docs/performance-tools.md)。

**MaiPlay**　安装 [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0)，运行以下命令。脚本按需下载 [MaiPlay v0.2.2](https://github.com/Rvosy/MaiPlay/tree/v0.2.2) 源码并在本机构建适配程序，无需启动桌面播放器。

```powershell
& $py -m tools.prepare_maiplay
& $py -B -m unittest tests.test_maiplay -v
```

[查看双手模拟界面](docs/hand-review.png)

未安装时，手动模拟可使用指定起手估算。自动任务会标明缺失的求解结果。建议对快速换位、交叉和长按交接进行真人试打。

## 自动写谱

### 1. 建立参考索引

要使用[整段编排与手顺复核](docs/v10.md)，请先编译检查器，再从仓库根目录执行以下命令。即使选在线参考，也需要本地索引。关闭配置参考时，工作台使用乐句编排。

```powershell
& $py -m tools.knowledge_catalog --refresh
& $py -m tools.segment_library build --full --online --workers 4
& $py -m tools.segment_library info
```

首次构建会访问 [DXRating](https://dxrating.net/) 和 [mai-notes](https://mai-notes.com/)，逐张解析，可能耗时较长。遇到限流时请等待服务允许后再继续，已缓存的结果可复用。只使用已准备好的本地转录时，去掉 `--online`。数据来源、可选转录包、批量加速器见[片段库说明](docs/segment-library.md)。Data from DXRating (dxrating.net).

### 2. 连接模型

打开工程，在「模型接入」中选择已登录的 Codex、兼容 Chat Completions 的接口或环境变量。自动复核需要图像输入。支持音频的模型还可复听原曲、分轨和判定音混音。

| 连接方式 | 配置 |
| --- | --- |
| Codex | 在本机完成登录，确保工作台能找到 `codex` 可执行文件 |
| 自定义接口 | 在页面填写服务地址、模型名和密钥。密钥保存在进程内存中，重启后需重新输入 |
| 环境变量 | `OPENAI_BASE_URL`、`OPENAI_MODEL`、`OPENAI_API_KEY`。独立配置用 `NDUA_BASE_URL`、`NDUA_MODEL`、`NDUA_API_KEY` |

设置 `NDUA_BASE_URL` 后只读取对应的 `NDUA_API_KEY`。保留 `NDUA_*` 环境变量、`ndua` 包名和原工程格式，方便已有用户继续使用原配置。更改环境变量后请在该终端运行 `& $py app.py --open`。

### 3. 审阅草稿

在「创作完整草稿」中选择监督方式和参考来源。选用「本地索引」或「本地索引及在线转录」会启用 [V10 harness](docs/v10.md)。已有内容的工程会要求创建副本。逐阶段审核时可以在规划、段落自审和整曲复核后提出意见，或暂停后直接修改正文。

在工程顶部点「暂停创作」，工作台会在当前操作完成后保存进度并暂停。如需放弃本次仍在等待的模型回复，在启动任务的服务中点「中断本次请求」并确认。已发出的请求仍可能计费。重新打开同一份草稿，点「继续创作」查看阶段、模型与暂停原因，确认后继续。Codex 沿用原模型，API 任务需接入相同模型。意外退出后可从最后保存的步骤恢复。不要用「结束任务」代替暂停，结束后不能继续。部分流程会等各段写完再更新工程正文，预览为空时可查看任务卡的已写段数。

> 使用模型会把任务、谱面、所选参考及获准的音视频或特征发送给所选服务，可能持续消耗额度。关闭网页后后台任务仍会运行。请只处理有权使用和发送的素材。

## 常用操作

![AstraNotes 工作台，左侧切换工程，中间复核选区，右侧查看谱面和波形](docs/studio.png)

点击播放或按空格，从当前拍位连续播放至曲末。空谱只播放原曲。点击波形跳转，拖动选择小节，双击清除。点击拍位可以按小节、拍或 Combo 定位。小节和 Combo 包含两端，拍位范围不含结束拍。

桌面版的谱面由 MiaCode 原生渲染。浏览器版使用 MiaCode 的 Simai 解析、首拍偏移和滑轨坐标，按原曲时钟绘图。取帧和片段工具仍用 MiaCode 导出，结果默认折叠。已有 MuriDump 构建目录时，运行 `tools\build_preview.cmd` 可补建浏览器版时间轴组件。也可用 `NDUA_MIACODE_TIMELINE` 指定 `preview_timeline.exe`。只有旧版 MuriDump 时可读取基本音符和轨迹，部分修饰符不会显示。

选用模型后直接输入改谱要求。对话默认不附带播放位置或波形选区，模型可以根据要求从全谱判断修改范围。点击「引用位置」或「引用范围」可为本条消息添加定位，两者可同时使用。点击输入框上方的标签可单独移除，成功发送后引用自动清空，波形选区保留。

对话会显示执行步骤和耗时，可随时停止本轮。已经发送的请求仍可能产生服务商费用。生成的候选谱可以预览、另存或放弃，确认应用才会替换当前版本。在下一次修改前可从同一条消息撤销改稿。

| 在「本地工具」输入 | 用途 |
| --- | --- |
| `/frame B2:1` | 查看第 2 小节第 1 拍 |
| `/clip B2:1 8` | 从该拍渲染 8 拍 |
| `/hands C1 C32` | 查看前 32 个 Combo 的手序 |
| `/stem drums B2:1 B4:1` | 试听第 2 至 3 小节的鼓轨 |
| `/review` | 检查当前谱面 |

例如，切换到模型，点击「引用范围」插入第 2 至 5 小节，输入「保留鼓点，把第 4 小节的连续双押改成交替单点，最后一拍留给右手接滑星」。先看候选稿，再应用、另存或放弃。

导出前会进行检查，ZIP 包含 `maidata.txt`、`track.mp3` 和已有的 `bg.jpg`、`pv.mp4`。

### 草图转谱

1. 在工程对话框上方点「草图转谱」。画板从引用范围、波形选区或当前拍位所在的小节开始，也可以直接输入起始小节。
2. 在舞萌圆盘上点按或拖动画笔。颜色和图形由你定义。例如从 8 号键向 3 号键画蓝色箭头，再点几个粉点，给这张图写上「右手沿蓝线滑动，左手按粉点跟鼓」。
3. 每张默认覆盖 1 小节，也可选半小节（前半或后半）或 2 小节。半小节按工程拍号划分。「添加下一张」会接着上一张的终点开始。点击缩略图可单独修改范围、笔迹和说明，一次最多 10 张。
4. 点「附到对话」，选用支持图片输入的模型，直接发送或补充整体要求。模型按每张图标注的起止拍写谱，含起拍、不含终点。多张图之间可以留空。候选谱经过 Simai 和 MiaCode 检查，若改变拍速或改动标注范围外起拍的音符，工作台会拦下这次修改。预览满意后再点「应用改稿」。

「仅暂存」把笔迹留在当前标签页，按工程版本和候选稿区分。点消息标签旁的 × 可取消附图，仍能回到画板编辑。成功生成候选谱后清空本组，工程对话保留各图范围和说明，不保存图片。停止或失败后可继续编辑并重发。

草图随消息发送给模型。「允许模型查看 MiaCode 渲染帧」单独控制渲染截图。普通对话改谱和草图转谱都允许模型连续调用「记忆与工具」里已启用的工具，每轮最多 6 次。每次模型继续处理时会重新收到本轮草图，可能增加用量。快捷按钮和单条斜杠指令仍可单独运行工具。

## 分轨与歌词

「分轨试听」的播放器默认连续播放至曲末，切换声部会保留当前进度。要单独听一段，可先拖选波形或在面板中填写起止位置，再点「从起点试听」。勾选「循环范围」可反复试听，拖动进度条到范围外即可退出循环。

<details>
<summary>HDemucs 四轨与可选六轨</summary>

建议使用独立的 Python 3.11 环境。下例使用 CPU 版 PyTorch。

```powershell
py -3.11 -m venv .venv-stems
$env:NDUA_STEM_PYTHON = (Resolve-Path .\.venv-stems\Scripts\python.exe).Path
& $env:NDUA_STEM_PYTHON -m pip install "numpy<2"
& $env:NDUA_STEM_PYTHON -m pip install torch==2.3.0 torchaudio==2.3.0 --index-url https://download.pytorch.org/whl/cpu
& $py -m tools.prepare_components --weights
```

约 335 MB 的权重保存在 `.local/hdemucs_high_trained.pt`，可用 `NDUA_DEMUCS_WEIGHTS` 改路径。需要进一步分离吉他和钢琴时，参照[六轨依赖和权重](docs/v9-listening.md)配置 HTDemucs。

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

- [任务调度](ndua/conductor.py) · [视听采音](docs/v9-listening.md) · [编排与校验](docs/v9.md) · [手顺复核](docs/v10.md)
- [Web 工作台](web/studio.html) · [Simai 解析与导出](ndua/chart.py) · [工具构建](tools/prepare_components.py)

`data/` 包含源素材、工程记忆、谱面版本和模型请求记录。`exports/` 保存导出物，`.local/` 保存第三方组件、权重和缓存。三者均不参与版本控制。备份工程时请自行保留这些本地数据。

```powershell
& $py -B -m unittest tests.test_v10 -v
& $py -B -m unittest discover -s tests
& $py -m pip install playwright
& $py -m playwright install chromium
& $py -B -m tests.projects_smoke
& $py -B -m tests.interaction_smoke
& $py -B -m tests.sketch_smoke
& $py -B -m tests.studio_smoke
& $py -B -m tests.practice_smoke
```

完整测试需要本机工具，部分用例依赖片段库。浏览器测试使用临时工程、合成音频和测试模型，不需要付费模型密钥。
