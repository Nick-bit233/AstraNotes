# AstraNotes 分轨、动作模拟与独立审谱

## 开始创作

在工作台新建或打开工程。接入模型后，在启动窗口选择是否启用「本地 HDemucs 四轨分离」和「签收前独立审谱」。二者可以分别开关。自动复核需要图像输入，若希望模型直接复听原曲、分轨与回放音频，还需要勾选音频并使用支持该模态的连接。API 不支持 WAV 时请关闭音频输入。

- 点击「分轨试听」。可选人声、鼓、贝斯、其他伴奏或原曲。支持按选定区间循环，切换时保留曲内时刻，可以把当前位置引用到对话。
- 点击「双手模拟」。从播放位置或波形选区开始，也可输入起止秒数或点击「整曲」。选择「MaiPlay · 整谱回放判定」，点击「推演」。在列表点一条动作或点左右手峰值可以直接定位。可筛选风险，拖动时间线或跟原曲播放。候选谱和临时 Simai 也可以检查。
- 在离线对话输入 `/hands B1:1 B4:1` 可检查第 1 小节到第 4 小节首拍前的区间。需要比较指定起手时，输入 `/hands B1:1 B4:1 7 2` 使用左 7 右 2 的旧版估算。`/stem vocals 10 24` 提取第 10 至 24 秒的人声。可在「记忆与工具」禁用相应工具。
- 阶段时间线提供模型公开反馈、工具参数、MiaCode 检查日志、历史版本和独立审谱报告。报告中带具体时刻的问题可以直接跳转。

## 工具如何工作

### 四轨感知

本机使用 [TorchAudio HDemucs](https://github.com/pytorch/audio/blob/v2.3.0/src/torchaudio/pipelines/_source_separation_pipeline.py) 的 HDemucs High MUSDB Plus 权重。单独 Python 进程读取原始音频，解码为 44.1 kHz 立体声，在 GPU 或 CPU 上按 8 秒一窗、1 秒重叠处理。末窗补零后裁回原样本数，重叠区交叉淡化。四轨使用同一个防削峰增益。原始曲目和 BGA 不改动。分轨输出保存在工程的 `stems/` 目录，复用依据为原曲大小、修改时间和处理版本。此实现不会从本地谱库获取乐谱。

模型在理解、规划、写段和独立复核时收到紧凑的四条相对能量序列。每个声部单独归一化，不能横向比较绝对音量。模型可按需请求下列只读动作。

```json
{"action":"stem","stem":"drums","start":32.5,"end":40.5,"summary":"核对这段鼓组的起音"}
```

下一次观察会带回指定声部的频谱和音频，受用户音频授权限制。单次复听最长 150 秒，长曲可选择多段。保存在磁盘的 WAV 为已知 PCM 格式，片段按样本定位后重采样到 16 kHz 单声道，避免通用格式探测对低频 PCM 的误判。分离存在串音，「其他伴奏」包含吉他、键盘等未独立分离的声源。

### 双手推演

![双手模拟，左侧显示选区内的手位，右侧列出每次判定](hand-review.png)

```json
{"action":"hands","start":32.5,"end":40.5,"offset":0,"summary":"检查跨段占用和接手"}
```

默认调用本机 [MaiPlay.Core v0.2.2](https://github.com/Rvosy/MaiPlay/tree/v0.2.2/src/MaiPlay.Core)。工具只向本地子进程传入 Simai 正文和首拍秒数。它用 `SimaiParser.ParseChart` 解析当前全部正文，用默认参数运行 `HumanPlanner.Plan`，以接触轨迹回放判定。窗口按曲内绝对秒数计算，包含起点，排除终点。写段时「整谱」只涵盖已写出的内容。换选区或翻页可复用最近一次成功的整谱结果，改谱或改变首拍会重新求解。

- **整谱**。`fullChart` 包含 DX 分、判定统计、缺口、碰撞、超速和交叉。已解要求所有音符均为 Critical Perfect、无动作缺口且通过平面运动约束。投影交叉不一定发生碰撞。求解器可能漏掉其他可行手顺，模型内已解也不保证真人能稳定执行。
- **选区**。动作采用实际起落手时间，跨入或跨出时按关键帧插值裁切。接触秒数按每只手的接触状态累计，覆盖多个音符也只算一次。`windowPeaks` 记录两手最快的相邻关键帧及起止秒数，包含离屏移手。单位为外圈按键中心半径每秒。整谱运动数据和超速记录中的物理速度单位为毫米每秒。
- **逐音判定**。`windowGrades` 对选区内有动作的音符按编号去重。无独立动作时按目标时刻或目标区间统计。Wi-Fi 和换手可有多行，数行共享同一个判定。星头和轨迹分开计分。覆盖行的 `coveredBy` 指向代为触发的动作编号。悬停可查行列、手法和失误原因。
- **风险**。`gap` 表示本次搜索没能分配动作，`?` 标出目标位置。一个缺口也可能产生一次 Miss，不能把两者相加当作失误数。Perfect、Great、Good、Miss 都低于理论值。碰撞与超速按区间另列，包含没有音符落点的回手过程。

模型调用后只返回一页摘要，包含 16 条记录、前 8 条音符风险和前 8 段运动风险。用 `offset` 翻页。完整结果保存在 `sessions/<会话>/tools/`。手动模拟不更改正文。开启手部工具时，V10 自动任务另行调用 MaiPlay 生成[签收复核项](v10.md)，并通过 MiaCode 执行面板检查。

### 指定起手估算

```json
{"action":"hands","engine":"estimate","start":32.5,"end":40.5,"left":"7","right":"2","offset":0,"summary":"对照指定起手"}
```

MaiPlay 自行决定分手和回位。需要人为指定起点或参考速度时，选择「起手估算」。起点可以是外圈 1–8 或触摸区 A1–A8、B1–B8、C、D1–D8、E1–E8。旧客户端只要传入 `left`、`right` 或 `speed` 也会选择这个模式。显式指定 `engine="maiplay"` 不接受这些参数。

时间参数按曲内绝对秒数解释，起点包含，终点不包含。先用 MiaCode 的 `--with-markers` 解析当前完整文本，再把物件动作裁到观察窗，保留从窗外延续的长按和滑星。标准起星和滑行分开计算。同头多轨只按一次星头，扇形轨迹拆成两条手部路径。采用 MiaCode 轨迹数据，对每个分段取 33 个点。位置以外圈半径为 1。

算法在两个手位、两只手的释放时刻和新增动作之间搜索。每步最多保留 32 种候选状态，首先降低无法分配的动作数量，再考虑移动距离、跨手和快速移动。轻击占用估算 35 ms。默认参考速度 12 个面板半径每秒，移手预留 0.32 个半径的容差。界面可以调整参考速度。所有参数只用于估算。

| 提示 | 含义 |
| --- | --- |
| busy | 当前候选手序里两手都忙，新增动作无法分配 |
| initial | 窗口开始时已经在持续中的动作远离指定起手位置 |
| reach | 上个动作结束后留出的移手时间较短 |
| trace | 轨迹平均滑行速度超过参考值 |

起手估算无法完整描述掌面覆盖、共轨、蹭键和判定宽限。它也用于资料库原有的动作特征提取以及旧实验的速度对照。

### 独立审谱

在全部段落由作者验收、完成整曲检查和渲染后，开启新的同模型只读会话。输入包括当前匿名正文、首拍、标记等级、原始音频或声学观察、MiaCode 渲染拼图和面板诊断。作者早先的规划、记忆、反馈、修订理由和旧版作品均不提供。审谱方可观察原曲、指定声轨、模拟双手或要求另一组渲染帧。审谱提示要求按需选取具体片段做动作检查，启用分轨时也复听至少一轨。工具请求与回复保留在该轮日志中。

审谱方只能以 `critique` 提交公开的审阅意见。写入、替换、签收等作者动作不会执行。审谱结果与提交版本绑定，由原作者决定采纳、保留或返回任一段落修改。改稿后先重新检查和渲染，再对新版本独立复核。只有原作者能以 `finish` 和明确满意标志签收。使用同一个模型仍可能存在共同偏差。

### 无理检测

运行路径改用 [MiaCode 2.0.1 MuriDump](https://github.com/Team-MiaCode/MiaCode/blob/2.0.1/src/devtools/MuriDump.cpp)，编译其原生分析库、Simai 解析器和轨迹资源。AstraNotes 使用 `visible_panel_entries` 区分面板静态、动态提示，同时保留解析错误、警告和原生计数。内部未合并的静态参考数与动态诊断数不直接相加。启用默认检查设置，个别自定义编辑器设置可能产生差异。工具缺失或运行异常时会报告，自动审谱不会悄悄改用旧检测器。通过面板检查不保证实机手感。

## 安装与复现

### MaiPlay

在装有 [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0) 的环境中，从 AstraNotes 根目录构建。脚本也识别解压在 `.local/dotnet10/` 中的 SDK。构建后运行只需 .NET 10 运行时。

```powershell
python -m tools.prepare_maiplay
python -B -m unittest tests.test_maiplay -v
```

首次构建下载 [v0.2.2 源码包](https://github.com/Rvosy/MaiPlay/releases/tag/v0.2.2) 到 `.local/MaiPlay-0.2.2.zip`。已有该文件时可用 `python -m tools.prepare_maiplay --offline` 离线重建。脚本只编译 Core 和 [本地适配程序](../tools/maiplay/Program.cs)。在临时源码中为解析器和音符补充原文位置，保留上游求解、运动和判定规则。无需桌面应用、皮肤、音效或曲库。

默认入口为 `.local/maiplay/Ndua.MaiPlay.dll`，可用 `NDUA_MAIPLAY` 指向同协议的适配程序。未构建时自动模式会注明使用起手估算。指定 MaiPlay 时组件缺失会报错。已启动的 MaiPlay 发生解析错误、求解失败或超过 120 秒时返回错误，用户可自行切换估算。

MaiPlay 采用 [GPL-3.0](https://github.com/Rvosy/MaiPlay/blob/v0.2.2/LICENSE)，包括 MajdataPlay 派生代码和数据。构建目录附带上游许可及[第三方声明](https://github.com/Rvosy/MaiPlay/blob/v0.2.2/THIRD-PARTY-NOTICES.md)。如需分发适配程序，应一并提供许可、归属、对应上游源码包、`tools/maiplay/` 和构建脚本。

### MiaCode 与分轨

仓库仅提供构建脚本和所需文件清单。MiaCode 源码和内置参考数据来自 [Team-MiaCode/MiaCode 2.0.1](https://github.com/Team-MiaCode/MiaCode/tree/2.0.1)，其许可文件位于 `.local/miacode/LICENSE`。检测器优先使用同目录的 Qt 运行库，也可使用 MiaCode 应用目录中的 Qt 运行库。源码包不包含歌曲、已有工程、Qt、MiaCode 编辑器、Torch 或分轨权重。新环境先安装主项目依赖和 MiaCode 2.0.1 的视频导出程序。可使用已有的检测工具，设置 `NDUA_MIACODE_MURI` 指向 miacode_muri_dump.exe，设置 `NDUA_SLIDES` 指向同版本 assets/reference/slide_data.json。默认分别查找工程内的 `.local/muri/miacode_muri_dump.exe` 和 `.local/miacode/assets/reference/slide_data.json`。

若需要自行构建检测器，在 Windows x64 下准备 Visual Studio 2022 C++ Build Tools、Windows SDK 与 7-Zip。下列脚本只下载显式选择的组件，已有文件跳过。已有 Qt 6.10 MSVC 开发包时设置 `NDUA_QT` 指向包含 bin、lib、include 的目录，并省略 --qt。

```powershell
python -m tools.prepare_components --source --qt --build
```

用于分轨的独立 Python 环境需要 NumPy、PyTorch、匹配版本的 TorchAudio。本机实测 Torch 2.3.0+cu118 和 TorchAudio 2.3.0+cu118。通过 `NDUA_STEM_PYTHON` 指定该环境的 python.exe。建议明确指定独立环境，避免加载其他 Python 的包。通过 `NDUA_DEMUCS_WEIGHTS` 指定权重文件或安装默认权重。首个命令按需下载约 335 MB。

```powershell
python -m tools.prepare_components --weights
python -m tools.prepare_components --check
python -B -m unittest discover -s tests
python -B -m tests.practice_smoke
python -B -m tests.studio_smoke
```
