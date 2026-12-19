# V9 视听采音

## 范围

新的参考创作任务在开启音频时使用此流程。[V9 完整流程与约束](v9.md)涵盖编排、仿写、改写和成谱审查。旧任务按原协议继续，自由对话和关闭资料库的创作方式不变。工作台的分轨复选框可关闭。若关闭分轨，模型仍能标注原混，页面不把它称为已分离的音轨。

## 本轮选择

V9 按用户选择默认使用目标分轨、波形和频谱，优先保留可用的音乐细节。写谱与排键时再按乐句减密。手选原四轨会跳过六轨扩展和候选盲听。旧版消融实验按原评审方式选用过原四轨和波形，属于历史记录。所有视觉模式均在本地保存同步频谱，波形模式初次落点仅发送波形。

## 调用次序

1. 先听原混。模型用小节号和具体乐器或音色说明切入点，必要时提供一个音色清楚的小节、主要频段和声响类型。模型不参与音源文件的下载或执行。
2. 本地生成四轨基线和可选的六轨。要求进一步分离时，程序根据实听示例的谱包络、对照背景、声部频段以及谐波和瞬态占比，制作保留原始相位的软掩膜。音色可跨物理轨，例如合成器有时会被分进人声。示例弱、乐器叠奏或人声合唱时仍可能串音或丢音。
3. 在乐句中截取同一处，模型听原混并盲选该音色的候选。候选按不同顺序排列，模型看不到算法名字。用选出的音轨按整段拼接并校准电平。音轨切换位置与点位都由模型决定。程序只做分离、渲染、时间换算和格式校验。
4. 波形、时频图和分轨录音共用同一小节时钟。一次连续标注若干乐句。时间窗受模型输入大小、拍号与 BPM 变化限制，切窗优先靠近声部交接。格式为全曲小节号、全音符分母、从 0 开始的格号。单次模型的输入不附候选谱、密度指标、星星目标、逐词歌词、能量建议点或参考答案。
5. 自动重排为编排段落，保留时间精度。锁定时把综合窗分配给已有合适采音的段落，不增加音头。下游从这些位置选择实际起音，可按组舍音。没有全点覆盖要求。异常细分可以留在诊断里，取消按字数解释每个点、强制先听鼓、固定换轨频率、每个空小节填写分类、固定峰值和逐个声部强制回修的要求。

## 本地模型

扩展依赖放在 `.local/`。基础四轨继续使用项目已有的 HDemucs 和 TorchAudio 环境。六轨采用 [Meta 的 HTDemucs 六轨模型](https://github.com/facebookresearch/demucs)，专用的钢琴源仍可能损失细节。[官方权重清单](https://github.com/facebookresearch/demucs/blob/main/demucs/remote/files.txt)和[六轨配置](https://github.com/facebookresearch/demucs/blob/main/demucs/remote/htdemucs_6s.yaml)可供复核。缺少此扩展时改用四轨与可用的局部音色掩膜。所有拆分在本机完成。

先按 [README](../README.md) 安装四轨分离环境，设置 `NDUA_STEM_PYTHON`，再在仓库根目录执行以下命令。

```powershell
$stemPython = $env:NDUA_STEM_PYTHON
& $stemPython -m pip install PyYAML wheel "setuptools<81"
& $stemPython -B -m pip install --target .local/target-stems --no-deps --no-compile --no-build-isolation demucs==4.0.1 einops==0.8.1 julius==0.2.7 openunmix==1.3.0 omegaconf==2.3.0 antlr4-python3-runtime==4.9.3 dora-search==0.1.12 retrying==1.3.4 treetable==0.2.6 submitit==1.5.2 cloudpickle==3.1.1
curl.exe --fail --location https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/5c90dfd2-34c22ccb.th --output .local/htdemucs_6s.th
```

## 实现

- [采音调度](../ndua/listening.py)负责选轨、试听、打点与签收。
- [音色分离](../ndua/timbre.py)按需调用[六轨进程](../ndua/target_worker.py)。[观察窗口](../ndua/listening_view.py)生成与音频对齐的波形和时频图。
