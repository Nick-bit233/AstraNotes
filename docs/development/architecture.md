[文档目录](../README.md) / 开发与维护

# 项目结构与工具构建

修改页面和 Python 服务时，从[源码安装](../../README.md#从源码安装)启动浏览器版即可。修改安装引导、原生预览或桌面窗口时，请按[桌面版构建说明](../desktop.md#从源码构建)重新编译。

## 从入口定位代码

| 要改的功能 | 从这里读起 | 继续追踪 |
| --- | --- | --- |
| 打开工作台 | [启动脚本](../../Start-AstraNotes.cmd) · [浏览器入口](../../app.py) | [桌面宿主](../../desktop/main.cpp)启动[本机服务](../../desktop_server.py)，由 WebView2 加载同一套页面 |
| 首次安装与路径检查 | [安装窗口](../../desktop/setup.cpp) | [依赖检测](../../desktop_setup.py)返回程序、皮肤、音效、媒体工具与扩展状态 |
| 项目与对话 | [页面](../../web/studio.html) · [事件处理](../../web/studio.js) | [工程接口](../../ndua/studio.py)负责对话、候选谱、任务控制与版本检查 |
| 全曲任务 | [创作设置与进度](../../web/direct.js) · [任务调度](../../ndua/conductor.py) | [采音](../../ndua/listening.py) → [点位检查](../../ndua/sampling.py) → [仿写](../../ndua/rehearsal.py) → [动作组校验](../../ndua/action_groups.py) |
| 音频与标注 | [分轨](../../ndua/stems.py) · [音色选择](../../ndua/timbre.py) | [采音工作台](../../web/onsets.js)读写[工程标注](../../ndua/onset_desk.py) |
| 查找参考 | [整谱目录](../../ndua/knowledge.py) · [片段检索](../../ndua/segments.py) | [索引管理](../../tools/segment_library.py) · [滑轨形状](../../ndua/slide_shapes.py) |
| 桌面播放 | [页面与原生窗口通信](../../web/native.js) · [预览场景](../../desktop/stage.cpp) | [Qt 音频](../../desktop/qt_audio.cpp)负责原曲与判定音。[取帧工具](../../ndua/miacode.py)单独调用 MiaCode 导出视频 |
| 谱面与导出 | [Simai 校验](../../ndua/chart.py) · [导出入口](../../app.py) | [位置换算](../../ndua/positions.py)在小节、拍位、Combo 和曲内秒数之间转换 |

## 模型连接

「模型接入」支持本机已登录的 Codex、自定义 API 和环境变量。桌面版与浏览器版分别启动本机 Python 服务，环境变量需要在启动服务之前设置。

| 连接方式 | 配置位置 |
| --- | --- |
| Codex | [Codex 客户端](../../ndua/codex_client.py)负责检测本机登录状态、可用模型和调用结果 |
| 自定义 API | 在工作台录入服务地址、模型 ID 和密钥。连接配置随服务重启失效 |
| 环境变量 | [模型适配器](../../ndua/agent.py)读取 `NDUA_BASE_URL`、`NDUA_API_KEY` 和 `NDUA_MODEL`。未指定自定义地址时，使用 `OPENAI_BASE_URL` 和 `OPENAI_API_KEY`，模型名可回退到 `OPENAI_MODEL` |

授予截图、音频和草图权限时，分别检查普通对话和全曲任务中的发送选项。复现界面问题时，优先用合成数据或测试替身。提交问题报告前请移除密钥、私人对话和未经许可的素材。

## 谱面检查器

Windows 免安装包已包含 MuriDump 与轨迹表。源码开发需要 Visual Studio 2022 C++ Build Tools、MSVC x64、Windows SDK、7-Zip 和 Python 3.11。以下 PowerShell 命令在仓库根目录执行。

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:NDUA_MIACODE = "D:\MusicTools\MiaCode\app\MiaCode.exe"
Test-Path $env:NDUA_MIACODE
& $py -B -m tools.prepare_components --source --qt --build --check
```

先将示例路径换成本机的 `MiaCode.exe`。已有 Qt 6.10 MSVC x64 开发包时，可设置 `NDUA_QT` 指向该目录并省略 `--qt`。使用已有检查器时，请同时指定与它配套的轨迹表。

| 变量 | 默认路径或用途 |
| --- | --- |
| `NDUA_MIACODE` | 外部编辑器的可执行文件，供视频导出和资源检测使用 |
| `NDUA_MIACODE_MURI` | `.local/muri/miacode_muri_dump.exe` |
| `NDUA_SLIDES` | `.local/miacode/assets/reference/slide_data.json` |
| `NDUA_MAIPLAY` | `.local/maiplay/Ndua.MaiPlay.dll`，见[适配程序构建](../guides/hand-review.md#准备-maiplay) |
| `NDUA_STEM_PYTHON` | 分轨环境的解释器，见[音频工具](../guides/audio.md#四轨分离) |

单独执行 `& $py -B -m tools.prepare_components --check` 可验证三押样例和滑轨数据。输出 `MiaCode MuriDump OK` 后若另有分轨权重缺失提示，按需安装分轨组件即可。

检查器返回的 `visible_panel_entries` 对应可见的静态、动态提示。统计时使用这些条目，直接相加内部的原始计数可能重复。工具不可用时，请检查 EXE、轨迹表和 Qt 运行库。原生预览使用的构建源码与运行时选用的编辑器可以有不同版本，构建来源详见[第三方声明](../../THIRD_PARTY_NOTICES.md#原生组件)。

## 手顺测量与校准

[接触轨迹](../../ndua/hand_motion.py)记录一只手离开上个动作到接触下个动作之间的距离和空闲时间。[手顺复核](../../ndua/hand_review.py)结合动作类型、速度、方向和交叉时长定位需要检查的位置。

- 换位均速使用两次接触间的直线距离除以净空闲时间。滑轨本体和空中移手分别统计。
- 优先使用同等级、相近 BPM 的分位数据。某类观测少于 120 次时，依次尝试该等级的全部速度和全库样本。
- 连续单点比较左右手两种交替起手，连续双押比较不同分配方式的最大单步距离。报告用于定位复查区间，不能推断唯一打法。

日常使用直接读取 [hand_profile.json](../../ndua/hand_profile.json)。如需更换模拟器或样本库并重新校准，请在独立工作副本中准备本地官谱片段库和 MaiPlay。校准会写入新的分位表，请勿在含有未保存修改的目录中运行。

<details>
<summary>重新生成手顺校准数据</summary>

```powershell
& $py -B -m tools.v10_official 10 6
& $py -B -m tools.v10_calibrate
& $py -B -m tools.v10_controls
```

原始求解结果只保存在本机。校准使用能完整求解的谱面，样本范围会影响结果。更换模型或谱库后应重新生成样本，不要混用缓存。

</details>

## 本地文件与备份

| 目录或文件 | 内容 | 备份建议 |
| --- | --- | --- |
| `data/<工程 ID>/` | 音视频、`project.json`、`studio.json`、采音参考、候选谱与任务记录 | 先暂停任务并关闭工作台，复制完整工程目录 |
| `data/knowledge/` | 目录、转录缓存与片段索引 | 单独保留自行导入的谱面和不能重新取得的资料 |
| `exports/` | Simai 导出物 | 另存需要交付的 ZIP。导出包不含工程对话和任务记录 |
| `.local/` | 第三方组件、权重、桌面设置和本机缓存 | 按需保留权重与环境配置，避免公开整个目录 |

[按功能选择测试](testing.md) · [打包桌面程序](../desktop.md#生成-github-release-附件)
