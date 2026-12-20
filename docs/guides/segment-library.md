[文档目录](../README.md) / 制谱指南

# 参考谱与片段库

在工程侧栏打开「配置资料库」。只想找某张谱时用「整谱目录」，想看一类手法怎么写时用「片段检索」，想比较滑轨走向时用「星星图鉴」。

## 建立本地索引

完整制谱任务选择「本地索引」或「本地索引及在线转录」时都需要本地片段库。请先在完整仓库中[安装 Python 环境](../../README.md#从源码安装)并[构建 MuriDump](../development/architecture.md#谱面检查器)，再从仓库根目录运行。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -B -m tools.knowledge_catalog --refresh
& $py -B -m tools.segment_library build --full --online --workers 4
& $py -B -m tools.segment_library info
```

- **首次构建。** 第一个命令联网刷新目录，第二个命令核验并索引转录。首次解析可能耗时较长。最后一条命令会显示本机索引信息。
- **离线重建。** 已有本地目录和转录时，跳过 `--refresh`，并从第二个命令中去掉 `--online`。不要同时启动两个构建进程。
- **用于免安装版。** 关闭工作台，将已构建的 `data/knowledge/` 复制到程序目录下相同位置。只需复制这一层资料，保留目标机已有的本地资料与工程。重新启动后检查 `data/knowledge/segments/library.sqlite3` 能否被识别。

遇到限流时先看 `data/knowledge/segments/unavailable.json`，等待服务允许后再继续。程序会复用已有缓存。可以用 `& $py -B -m tools.segment_library audit` 核查索引，用 `& $py -B -m tools.segment_review` 检查标签覆盖情况。

## 查找和固定片段

1. 进入「片段检索」，点「清空」移除示例条件。选择「错位」与「拍划」时，两种手法需要在同一个事件里同时出现。最多可选 4 个标签。
2. 需要缩小范围时，再加上曲名、别名、曲师、谱师、谱型、难度、等级或路径。默认按相关性排序，分数用于比较本次结果。选「随机参考」可以换一批。
3. 点开片段，核对来源、小节、拍位、原格行列和动作起止。圆盘显示滑轨形状，横轴图的蓝线只连接首尾键。转录谱的秒数从转录零点计算，可能与自己的录音不一致。
4. 点「固定参考」加入工程，最多 4 段。在完整草稿中启用配置参考后，模型可以查阅短片段。独立审谱时不能查阅这些参考。

### 为什么有整谱标签却搜不到片段

整谱标签可能来自社区，片段标签由程序根据谱面中的事件判断。如果没有结果，先只留一个标签，或仅填滑轨路径。需要看启动瞬间的异键，可以在选择「错位」后勾选「含仅启动拍异键的弱候选」。

- **错位。** 程序主要检查从起星到滑轨启动之间是否有独立的异位起音。它会排除本位补拍、同步双星本位和接续链上的后续星头。仅启动瞬间出现异键的部分单星会列为弱候选。
- **一笔画。** 相邻两轨需首尾同键，交接时间差不超过 45 ms，下一星头晚于上一星头且早于上一滑尾。单头多段属于连接路径。
- **重叠与嵌套。** 同一段可以同时带多个标签，不能把各标签的数量相加当作片段总数。涉及换手、反手或蹭键的判断，建议结合[双手模拟](hand-review.md)和实际试打。

## 星星图鉴

| 要比较的设计 | 查询输入 | 如何读 |
|---|---|---|
| 一个具体折点 | `1V35` | 从 1 经 3 到 5。可直接粘带时长的路径 |
| 单头连续转折 | `- p` 或 `5-2p6[2:1]` | 一轨先直线后绕行，关注交接方向与时长分配 |
| 同头分支 | `pp * qq` 或 `1>5*<5` | 一个头并行多轨，观察两侧展开和收尾 |
| 两头同押 | `pp / qq` | 观察两条独立起点的配合，区别同头分支 |
| 不同星头的先后关系 | `- → p` | 两拍内相邻的两组单轨起星，可能有夹键。另查一笔画核对滑行接续 |
| 搜同类不同位置 | `V`、`qq`、`w` | 去掉具体键号，按形状查其他布局 |

符号区分大小写，`pp` 和 `qq` 各算一个符号。默认允许在更长路径中匹配，勾选「仅完整路径」可限制为整条路径。查询会忽略时长和修饰，保留原格供核对，不自动旋转或镜像。详见 [Simai 滑轨语法](https://w.atwiki.jp/simai/pages/1002.html)。

### 用指令复查

在「本地工具」中试试 `/segments 错位 随机`、`/shape 1V35`、`/shape pp * qq` 和 `/shapes v`。用 `/learn` 可查整谱目录。开发时可以直接从本地索引读取，最后一条命令中的编号请换成实际查询结果中的 `clip` 值。

```powershell
& $py -B -m tools.segment_library search --tag 错位 --tag 拍划 --difficulty master
& $py -B -m tools.segment_library search --shape "pp * qq" --sort random --limit 4
& $py -B -m tools.segment_library shapes --shape p
& $py -B -m tools.segment_library study --clip 1
```

## 数据来源与核验

Data from [DXRating](https://dxrating.net/) (dxrating.net)。本地索引以曲目目录为基础，按谱面 ID 选取通过核验的转录。使用前请确认相应数据源的使用条件。

| 数据源 | 用途与本机位置 |
| --- | --- |
| [mai-notes](https://mai-notes.com/) | 在线读取的转录和解析时间线保存在 `data/knowledge/segments/` 下的 `texts/` 和 `parsed/` |
| [Maichart-Converts](https://github.com/Neskol/Maichart-Converts) | 可选本地转录包 `.local/maichart-texts.zip`。按曲目 ID、曲名、谱型和难度读取 `maidata.txt` |
| [mai-chart-collection](https://github.com/MerryMing/mai-chart-collection) | 可从本地 MA2 文本补充。路径符号参照 [MuConvert](https://github.com/MuNET-OSS/MuConvert)，行列号对应转换后的 Simai |
| [Majdata Net](https://majdata.net/) 和本地导入 | 可在整谱目录查询或阅读。整谱目录中的条目不会自动成为已核验的官谱片段 |

MA2 数据可使用 `1.60-CiRCLE`、`1.65-CiRCLE-PLUS` 和 `main` 分支的源码包，依次放在 `.local/ma2-circle.zip`、`.local/ma2-circle-plus.zip` 和 `.local/ma2-texts.zip`。程序读取 `Music.xml` 和相应难度的 MA2，并核对时间、键位、滑尾和长度。

转录经 MiaCode 解析后，TAP、HOLD、SLIDE、TOUCH、BREAK 和总数都要与目录相符。缺少物量、来源不匹配或路径衔接不明确的谱面不会补猜。双人宴会谱不并入单人索引。

| 文件 | 排查用途 |
| --- | --- |
| `parse-report.json` | 查看每张谱的来源、缺失情况和解析结果 |
| `library.sqlite3` | 查询本机已收录的事件、标签和片段。重建后编号可能变化 |
| `audit.json` · `review.json` | 检查标签数量、错位定位和覆盖率 |

[回到创作设置](authoring.md#选择参考来源) · [运行片段库测试](../development/testing.md)
