# AstraNotes 片段检索与星星图鉴

在工程侧栏打开「配置资料库」，选择「片段检索」或「星星图鉴」。初次使用请先按 [README](../README.md) 刷新目录和构建索引。本地库规模随数据源和核验结果变化。

## 从查询到谱例

1. 「片段检索」默认示范一笔画。点击标签的 × 可以去掉限制。「清空」同时清除路径和元数据过滤。最多四个标签取**共同事件**，可叠加路径、曲名或别名、谱师、曲师、谱型、难度和等级。同一首歌各处分别出现的两个标签不会直接构成交集。
2. 默认按相关性排序。排序侧重结构证据、完整程度、重复组数以及路径写法匹配程度，分数用于同次检索比较，不是概率。选择「随机参考」后可换一批。翻页保持同一随机种子。
3. 点击命中可看来源、秒数、谱内相对拍位、原格行列、滑行起止与关联片段。有轨迹时，圆盘显示可见事件中的第一组滑星，点为起点，尖端为终点。下方横轴图的连线只连接首尾键。可按秒继续查看或回到命中，长段无需一次载入整谱。
4. 「固定参考」最多四段，开启参考学习的创作模型可读短片段。独立审谱禁用参考查阅。材料只供观察，没有自动写谱或配置配额。

## 形状与组合

图鉴有 13 个 Simai 符号。直线 `-`，短弧 `^`，指定方向弧线 `>`、`<`，经中心转折 `v`，指定折点 `V`，环绕 `p`、`q`，大环绕 `pp`、`qq`，闪电 `s`、`z`，扇形 `w`。区分大小写，pp/qq 各作一个符号。见 [Simai 的形状、分支和连接语法](https://w.atwiki.jp/simai/pages/1002.html)。图鉴用本机 MiaCode 的路径采样作图。未安装采样数据时仍可查表。

| 要比较的设计 | 查询输入 | 如何读 |
|---|---|---|
| 一个具体折点 | `1V35` | 从 1 经 3 到 5。可直接粘带时长的路径 |
| 单头连续转折 | `- p` 或 `5-2p6[2:1]` | 一轨先直线后绕行，关注交接方向与时长分配 |
| 同头分支 | `pp * qq` 或 `1>5*<5` | 一个头并行多轨，观察两侧展开和收尾 |
| 两头同押 | `pp / qq` | 观察两条独立起点的配合，区别同头分支 |
| 不同星头的先后关系 | `- → p` | 两拍内相邻的两组单轨起星，可能有夹键。另查一笔画核对滑行接续 |
| 搜同类不同位置 | `V`、`qq`、`w` | 去掉具体键号，按形状查其他布局 |

形状序列默认允许包含于更长路径。勾选「仅完整路径」后只匹配整条写法或完整形状串。路径检索忽略时长与修饰，返回原格供复核。精确键位也查 MiaCode 标准化路径，例如某些 ^ 短弧会解析为 > 或 <。不自动进行旋转或镜像替换。图鉴里的单形统计按含该符号的路径计，连接按完整形状串统计，分支与双星组合按同刻组计。直接点击常见搭配可回看实例。

首版 1,000 张样本的历史统计中，直线接直线的两段连接有 548 条，分布于 166 张谱。V 接直线有 153 条，来自 88 张谱。pp 与 qq 同头分支有 170 组，来自 121 张谱。连续三条直线组合有 214 条，但只来自 101 张谱。使用时同时看出现数和覆盖谱面数，避免反复出现的段落主导判断。

## Agent 与本地查询

启用学习后沿用 knowledge 工具。以下请求均只读。取详情时使用实际返回的 id、clip、focus。多标签与路径交集时，focus 可位于长段中间。结果的 start、core、end 分别表示起点、最后一个证据起音与动作结束。每轮作者最多取四个匹配、十二个详情事件。随机翻页保留返回的 seed 并增加 offset。

```json
{"action":"knowledge","op":"segments","tags":["错位","拍划"],"sort":"relevance","summary":"对比等待和启动拍"}
{"action":"knowledge","op":"segments","shape":"pp * qq","difficulty":"remaster","sort":"random","summary":"比较两侧轨迹"}
{"action":"knowledge","op":"shapes","shape":"V","summary":"查看折线路径与常见连接"}
```

桌面对话的本地指令示例为 `/segments 错位 随机`、`/shape 1V35`、`/shape pp * qq`、`/shapes v`。原 `/learn` 仍查整谱目录。命令行示例如下。

```powershell
python -B -m tools.segment_library info
python -B -m tools.segment_library search --tag 错位 --tag 拍划 --difficulty master
python -B -m tools.segment_library search --shape "pp * qq" --sort random --limit 4
python -B -m tools.segment_library shapes --shape p
python -B -m tools.segment_library study --clip 1
```

## 构建与复查

全目录构建逐张处理当前 DXRating 快照，不再从紫白谱里抽样。只发布来源、实际解析物量和时间线核验通过的转录，保留已有谱面 ID。片段编号可能变化，旧固定参考会校验谱面与锚点。构建会先写独立文件并完成审计，再替换本机数据库。不要同时运行两个构建进程。

```powershell
# 已准备完整转录与 parse-report.json 时，只重建标注和索引
python -B -m tools.segment_build --full --workers 6
# 从目录和本地转录重新核验再构建。省略 --online 即完全离线
python -B -m tools.segment_library build --full --online --workers 6
# 可选加速器，需先用 tools/build_muri.cmd 编译本机 MiaCode
.\tools\build_segment_batch.cmd
python -B -m tools.segment_library build --full --batch --workers 6
python -B -m tools.segment_library audit
python -B -m tools.segment_review
python -B -m unittest tests.test_segments tests.test_knowledge tests.test_segment_sources
```

- `data/knowledge/segments/texts/`、`parsed/` 存放 [mai-notes](https://mai-notes.com/) 核验过的转录和时间线。只在 `--online` 时按需请求未缓存的页面。遇 403、429、503 或 Retry-After 暂停，读取异常见 `unavailable.json`。
- `converts/` 读取 `.local/maichart-texts.zip` 里的 [Maichart-Converts](https://github.com/Neskol/Maichart-Converts) 主分支 maidata.txt。按 DXRating 的 internalId、曲名、谱型和难度槽匹配。重复正文不一致时拒收，保留转录方的曲师写法。
- `ma2/` 补充 [mai-chart-collection](https://github.com/MerryMing/mai-chart-collection) 的 MA2 1.05 文本。可将 1.60-CiRCLE、1.65-CiRCLE-PLUS 和 main 分支源码包分别放在 `.local/ma2-circle.zip`、`.local/ma2-circle-plus.zip`、`.local/ma2-texts.zip`。只读取 Music.xml 和相应难度的 MA2。按曲名、谱型、常规谱曲师和难度槽匹配，单人宴会要求曲名唯一。位置与时间另和 MA2 的时钟、键位、滑尾、长度核对。路径符号参照 [MuConvert](https://github.com/MuNET-OSS/MuConvert)。原格行列是转换后的 Simai 位置。烟花等效果取决于转录。
- 三个来源均通过 MiaCode 解析，要求 TAP、HOLD、SLIDE、TOUCH、BREAK 和总数一致。每个 ID 只取一份。缺少目录物量、转录缺失、身份或物量不符、路径衔接不唯一的谱面不会用推断补齐。双人宴会的两侧需要独立手序，暂不并入单人索引。Data from DXRating (dxrating.net)。仅供本机研究。
- `parse-report.json` 逐 ID 列出来源、缺项和换源后恢复的情况。`library.sqlite3` 存放事件、索引和标签。`audit.json` 记录各标签数量、形状和无自动证据的谱面。`review.json` 核对每张谱的错位锚点和覆盖率。给 `tools.segment_review` 传入 `--baseline 旧库路径` 可比较同谱主标签数量。没有机械命中的谱面仍可通过整谱目录阅读。
- `ndua/segment_labels.json` 延续人工审核分类和名称。社区标签展示于整谱目录，不参与片段判断。旧版 `--limit` 仅适合抽样测试。

## 识别规则与边界

先把同头分支合并为一次起音，并排除无头轨迹。按实际滑行时间匹配一笔画，要求相邻两轨首尾同键、交接差不超过 45 ms、下一星头晚于上一星头且早于上一滑尾。允许下一星头早于上一滑行启动。单头多段只属于连接路径。

**错位按每个起星单独判断。** 在起星和启动之间各留 10 ms 边界，扣除本位补拍、同步双星的本位和同一接续链的后续星头。仍有独立异位起音才是等待期错位。没有等待期输入、没有同位拍划、没有接续链的单星，若仅在启动瞬间出现单独异键 TAP 或 HOLD，遵循项目原有启动拍口径，作为弱候选，排序分最多 48。默认检索和整谱观察只采用等待期有独立证据的配置。选中「错位」后可勾选「含仅启动拍异键的弱候选」，命令行传 `--include-weak`，工具请求传 `includeWeak=true`。此处的强弱只指时序证据。

- 多组本位启动拍按拍划处理，双星同拍算一组。保留名誉标签「连续双押错位拍划」和别名「连续双押拍滑」。其名称不触发「错位」。多标签与路径交集只把实际满足错位的星头当作该标签的锚点。
- 真复合仍可命中。例如《ウミユリ海底譚》60.25 秒起，8 号星头等待期间先打 7，启动时又有 8 号本位击打和 1 号新星头。独立的 7 提供错位证据。对照《Future》44.308 秒附近的双押拍划和《Garakuta Doll Play》58.828 秒附近的一笔画。
- 交互和等距串保留变拍交界的首音。伪双押只看两个独立的单 TAP 或 HOLD。双押扫键要求两侧各自沿固定方向走至少三键。二连扫保留每组两次击打，332 保留确认末段长度的第四个起音。
- 交替 HOLD 允许两个异位长按按顺序交接，排除全包含。锁手星星检查滑行与长押的实际时间交集。单个短 HOLD 可独立定位。触摸扫键按同环、单独起音判断。

- 自动标注先提取连续输入、星头、等待、启动瞬间、滑行、末端及重叠关系，再按配置分别堆并。保留嵌套与交叠。孤立滑行仍可通过路径查到。不同标签的候选数量不可相加作为独立片段总数。
- 双手分配采用距离、轨迹和释放时间的近似推演。换手、反手、易蹭等均为候选，无法保证街机实际判定，也不能证明必须使用某种解法。名誉模式只覆盖部分代表形式。「拆弹」「易留尾」「文字押/图形押」暂不自动赋值。
- 事件时间以转录零点计算，未对齐录音，谱内拍位不等于音频重音。长段可按秒回看。极少数压缩同押写法只能还原标准路径，保留原格并标记 normalizedOnly。
- 同曲过滤根据规范化曲名和目录别名，不能保证排除异名翻唱。
