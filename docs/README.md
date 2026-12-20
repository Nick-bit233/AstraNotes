# AstraNotes 文档

[项目首页](../README.md)　/　[下载 Windows 版](https://github.com/Nick-bit233/AstraNotes/releases)　/　[许可与第三方声明](../THIRD_PARTY_NOTICES.md)

## 第一次使用

| 我想做什么 | 从这里开始 |
| --- | --- |
| 在 Windows 上运行程序 | [解压与首次启动](../README.md#windows-桌面版) → [检查缺少的组件](desktop.md#启动问题与升级备份) |
| 已有音乐或 Simai 谱面 | [新建、导入或打开工程](../README.md#第一次打开) → [定位、试听和编辑](../README.md#界面和常用操作) |
| 只改几小节 | [引用范围与本地指令](../README.md#对话与本地工具) · [用草图告诉模型怎么改](../README.md#草图转谱) |
| 让模型写完整首歌 | [建立索引并连接模型](../README.md#自动制谱工作流程) → [生成、审核和修改草稿](guides/authoring.md) |

## 制谱指南

| 主题 | 常见问题 |
| --- | --- |
| [自动制谱与审核](guides/authoring.md) | 怎样选择参考来源？怎样暂停、返修或保留原谱？ |
| [参考谱与片段库](guides/segment-library.md) | 如何离线构建索引、搜索滑轨、固定参考片段？ |
| [视听采音与音频工具](guides/audio.md) | 什么时候需要分轨？如何配置六轨分离和歌词识别？ |
| [采音工作台](guides/onsets.md) | 如何补一个漏掉的起音？修改后怎样让任务使用新标记？ |
| [双手模拟与手顺复核](guides/hand-review.md) | 怎样读懂缺口、交叉和超速？如何检查跨段接手？ |

## 开发与维护

| 文档 | 内容 |
| --- | --- |
| [项目结构与工具构建](development/architecture.md) | 程序入口、模型配置、检查器、数据文件和模块分工 |
| [测试指南](development/testing.md) | 按改动范围选择单元测试、浏览器测试和桌面自检 |
| [Windows 桌面版](desktop.md) | 启动排错、升级备份、编译、打包和校验 |
| [Release 正文模板](release.md) | 打包脚本据此生成各版本的发布说明 |

文档中的 PowerShell 示例默认在仓库根目录执行。若命令中用到了 `$py`，先完成[源码安装](../README.md#从源码安装)，再在当前终端执行 `$py = ".\.venv\Scripts\python.exe"`。
