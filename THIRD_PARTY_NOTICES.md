# AstraNotes 桌面版许可与第三方声明

Copyright © 2026 AstraNotes 贡献者。AstraNotes 是独立项目，由贡献者维护。MiaCode、Qt 和 Microsoft 等项目及其商标分别归各自权利人所有。

## 桌面发行版

本次桌面发行版中的 AstraNotes 程序代码（原生窗口、工作台、随附的 Python 服务和构建脚本）按 **GNU General Public License, version 3 only（GPL-3.0-only）** 提供。你可以按该许可运行、研究、修改和再分发程序。程序在适用法律允许的范围内不提供担保，包括适销性或特定用途适用性的默示担保。完整条款见免安装包的 `LICENSE.txt` 或源码中的 [desktop/LICENSE](desktop/LICENSE)。

本声明只适用于桌面发行版。第三方代码、库、字体及美术资源保留各自的权利和条款。用户的音频、谱面、模型服务和另行取得的软件不随本声明重新授权。

从[同一发行页](https://github.com/Nick-bit233/AstraNotes/releases)免费下载与 `VERSION` 对应的 **AstraNotes-v版本号-source.zip**。该附件含本次使用的 AstraNotes 代码、构建和安装脚本、MiaCode 源文件以及 Qt、FFmpeg、zlib 源码包。GitHub 自动生成的仓库快照不含这些第三方源码。重建步骤见源码的 `docs/desktop.md`。允许依照相应许可替换动态库、重新链接和调试修改过的版本。

## 原生组件

| 组件 | 用途和随附材料 |
| --- | --- |
| [MiaCode 2.0.1](https://github.com/Team-MiaCode/MiaCode/tree/2.0.1) | Team-MiaCode 和贡献者，项目代码为 GPLv3。原生场景、Simai 解析、判定音时间线、MuriDump 及滑轨参考数据。参见 `notices/MiaCode-LICENSE` 和 `notices/MiaCode-THIRD_PARTY_NOTICES.md`。上游声明涵盖整个编辑器，部分组件未随此包发行。 |
| [Qt 6.10.2](https://www.qt.io/development/open-source-lgpl-obligations) | © The Qt Company Ltd. 和贡献者。动态使用 Core、GUI、Widgets、Quick、QML、Network、OpenGL、SVG、Multimedia 和相应插件，按适用的 GPLv3、LGPLv3 或兼容条款提供。许可文本、各模块 SPDX 清单及第三方声明位于 `notices/Qt/`。Shader Tools 用于构建。 |
| [FFmpeg 7.1.2](https://ffmpeg.org/) 和 [zlib 1.3.1](https://zlib.net/) | 使用 Qt 随附的 FFmpeg 共享库，采用 LGPL 2.1 或更高版本，未作修改。详见 `notices/LGPL-2.1.txt`、`notices/Qt/FFmpeg-build.txt` 及 `notices/zlib-LICENSE.txt`。另行调用的 ffmpeg.exe 和 ffprobe.exe 不在 ZIP 内。 |
| [Microsoft WebView2 SDK 1.0.4402.50](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50) | 链接 WebView2LoaderStatic，版权和条款见 `notices/WebView2-LICENSE.txt`、`notices/WebView2-NOTICE.txt`。WebView2 Evergreen 运行时由用户系统提供。 |
| [Microsoft Visual C++ 运行库](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) | 包含 Windows x64 VC143 可再发行运行库，适用 Microsoft 的软件许可条款。 |

2026-12-20，AstraNotes 贡献者将 MiaCode 的预览模块接入独立的 Qt 窗口和 WebView2，以 Qt Multimedia 实现原曲与判定音播放，并独立构建 MuriDump。随附的上游源文件保持原样，使用的子集位于源码包的 `.local/desktop-sdk/MiaCode-2.0.1/`。本程序并非 MiaCode 编辑器的官方发行版。

## 字体和素材

预览使用 MiaCode 的判定特效资源（`resources/preview/judge_effects`）、滑轨参考表及以下两套字体。字体依 SIL Open Font License 1.1 分发，条款见 `notices/MapleMono-OFL.txt`。

- Maple Mono Normal NL CN，Copyright 2022 The Maple Mono Project Authors。
- Xiaolai Mono 子集，Copyright 2020–2024 LXGW and 2014 Nozomi Seto。

工作台图标由项目的 `web/logo.svg` 转换。MiaCode 编辑器、皮肤、背景和判定音文件需由用户另行取得。公开版不链接或捆绑 BASS，不随附曲库、分轨权重或用户工程。

## Python 环境

[CPython 3.11.9 Windows embeddable](https://www.python.org/downloads/release/python-3119/) 使用 PSF 许可，详见 `runtime/LICENSE.txt`。内含 [OpenSSL 3.0.13](https://www.openssl.org/)（© The OpenSSL Project Authors，Apache-2.0，文本见 `notices/Qt/Apache-2.0.txt`）。

Python 包的精确版本见 `notices/python-packages.txt`，许可及原始声明位于 `runtime/packages/` 内相应的 `.dist-info` 目录或其 `licenses` 子目录。

- Flask、Werkzeug、Jinja2、Click、ItsDangerous、MarkupSafe 和 idna 使用 BSD 类许可。
- NumPy、SciPy 的声明还涵盖 OpenBLAS、LAPACK 和相关运行库。Pillow 的声明列出所用图像库及字体库。
- Requests 使用 Apache-2.0，[Blinker](https://pypi.org/project/blinker/1.9.0/)、urllib3 和 charset-normalizer 使用 MIT。certifi 包含按 MPL 2.0 提供的 Mozilla 公共根证书集合，源文件位于 `runtime/packages/certifi/cacert.pem`。
