[文档目录](../README.md) / 制谱指南

# 视听采音与音频工具

要听清一段鼓点，先在主界面拖选波形，点「分轨试听」，选「鼓」和「从起点试听」。勾选「循环范围」后可以来回切换原曲与鼓轨，对照同一处的节奏。切换声部会保留播放位置，拖到范围外可退出循环。

| 需要的功能 | 准备什么 | 如何确认 |
| --- | --- | --- |
| 按原曲手动打点 | 能在工程里播放音频 | 打开[采音工作台](onsets.md)，在波形上添加一个点并试听 |
| 分离人声、鼓、贝斯和其他伴奏 | [四轨分离](#四轨分离) | 在「分轨试听」中切换四个声部 |
| 尝试分开吉他和钢琴 | [六轨分离](#六轨分离) | 在安装引导中复查「吉他和钢琴分轨」，自动采音时选择目标分轨 |
| 给模型提供歌词和时间 | [本地歌词识别](#本地歌词识别) | 启动完整草稿前检查歌词选项是否可用 |

## 选择采音输入

「采音输入」决定模型听到哪条音轨、看到哪些图。启用分轨和音频发送后可以调整。原曲里的旋律、切分或弱起已经很清晰时，也可以关闭分轨，直接使用原混。

| 输入 | 适合的情况 |
| --- | --- |
| 目标分轨＋波形＋频谱 | 想让模型跟随具体乐器，结合声音和图像分辨起音。这是默认的自动选择 |
| 目标分轨＋波形 | 音轨清楚，希望对照波形找出音头 |
| 原四轨＋波形或频谱 | 希望直接比较四个声部，跳过六轨扩展与候选盲听 |
| 目标分轨 · 仅音频 | 采音步骤只发送选出的音频。全曲视觉复核仍需图像输入 |

模型先从原混选择一段乐句要跟随的音色。程序在本机分轨，必要时根据示例小节和频段进一步分离，再让模型试听同一位置的多个候选。一个合成器音色可能同时出现在人声和伴奏轨里，试听时请留意串音、丢音和残响。

随后，程序按拍号、速度和声部切换位置把音乐分成连续区间。音频、波形和频谱使用同一时间轴。模型先标出听到的起音，写谱时再根据手顺和密度选择要用的点。想先检查节奏，可以勾选「采音后暂停」。

## 四轨分离

按 [README 中的 HDemucs 分轨工具](../../README.md#音频分轨与采音控制)准备独立的 Python 环境、PyTorch、TorchAudio 和权重。四轨使用 [TorchAudio HDemucs High](https://docs.pytorch.org/audio/2.3.0/generated/torchaudio.pipelines.HDEMUCS_HIGH_MUSDB_PLUS.html)。下载位置由[组件准备脚本](../../tools/prepare_components.py)指定。

在仓库根目录打开 PowerShell。若沿用 README 的目录名，可用以下命令检查安装。

```powershell
$env:NDUA_STEM_PYTHON = (Resolve-Path .\.venv-stems\Scripts\python.exe).Path
& $env:NDUA_STEM_PYTHON -c "import torch, torchaudio; print(torch.__version__, torchaudio.__version__)"
Test-Path .\.local\hdemucs_high_trained.pt
```

前一条命令应输出两个库的版本，最后一条应返回 `True`。如果权重在其他目录，设置 `NDUA_DEMUCS_WEIGHTS` 并检查该文件。用本次会话中的环境变量启动工作台，另开终端后需重新设置。

首次分离可能需要几分钟。程序按 44.1 kHz 立体声处理，分窗交叠，裁回原曲长度。工程里的 `stems/` 保存分轨和特征。切换声部时可以复用已有结果，原曲和 BGA 保持不变。

## 六轨分离

需要进一步区分吉他和钢琴时，再安装 [HTDemucs 六轨扩展](https://github.com/facebookresearch/demucs/blob/main/demucs/remote/htdemucs_6s.yaml)。缺少扩展时，程序仍可使用四轨和局部音色分离。六轨不保证能把重叠演奏的乐器完全分开。

完成四轨配置后，在同一 PowerShell 窗口运行以下命令。[官方权重清单](https://github.com/facebookresearch/demucs/blob/main/demucs/remote/files.txt)列出了所用模型文件。

```powershell
$stemPython = $env:NDUA_STEM_PYTHON
& $stemPython -m pip install PyYAML wheel "setuptools<81"
& $stemPython -B -m pip install --target .local/target-stems --no-deps --no-compile --no-build-isolation demucs==4.0.1 einops==0.8.1 julius==0.2.7 openunmix==1.3.0 omegaconf==2.3.0 antlr4-python3-runtime==4.9.3 dora-search==0.1.12 retrying==1.3.4 treetable==0.2.6 submitit==1.5.2 cloudpickle==3.1.1
curl.exe --fail --location https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/5c90dfd2-34c22ccb.th --output .local/htdemucs_6s.th
```

检查 `.local/target-stems/demucs/htdemucs.py` 和 `.local/htdemucs_6s.th` 是否存在。若选择「原四轨」，任务不会使用这套扩展。

## 本地歌词识别

按 [README 中的本地歌词识别](../../README.md#音频分轨与采音控制)安装 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 和 [CTranslate2](https://github.com/OpenNMT/CTranslate2)，将 [small 模型](https://huggingface.co/Systran/faster-whisper-small)放在 `.local/lyrics-small/` 或设置 `NDUA_LYRICS_MODEL` 指向模型目录。

识别过程在本机离线运行。勾选「发送本地识别的歌词及时间戳」后，创作模型会收到识别结果。歌声可能错听、漏字或时间不准，请对照原曲核实。

## 常见问题

- **引导中能找到分轨组件，运行时仍失败。** 检查 `NDUA_STEM_PYTHON` 指向的解释器是否能同时导入 PyTorch 和 TorchAudio，再确认型号、权重路径与文件名。启动检查只能确认部分文件存在。
- **只想听选中的几小节。** 点「从起点试听」。普通播放默认会继续到曲末。也可以在「本地工具」输入 `/stem vocals 10 24`，只听第 10 至 24 秒的人声。
- **希望模型按修改后的点位写谱。** 先在[采音工作台](onsets.md#让修改进入写谱任务)确认保存，再根据任务进度选择继续或返修。
