# 第三方组件与许可说明

声迹 ScreenScribe v2.0.0 自身代码负责界面、音频采集、本地端点检测、流程编排、云端 ASR 客户端、存档与提示词；**不包含任何本地语音识别模型权重**。随程序/仓库包含以下第三方组件；云端服务由使用者自行配置并遵循其服务条款。本文件不构成法律意见，也不对上游许可作重新声明；对外分发或商用前请核对上游最新条款。

| 组件 | 用途 | 来源 | 许可/说明（请以上游为准） |
| --- | --- | --- | --- |
| 阿里云百炼 / DashScope 多模态生成接口（qwen-audio-3.0-asr-flash） | 云端语音识别（运行时由用户配置接口与 API Key 调用） | https://help.aliyun.com/zh/model-studio/ | 商业云服务，不随本仓库分发；使用受服务商条款与计费规则约束 |
| OpenAI 兼容 LLM 接口（DeepSeek / 通义千问 / OpenAI / 硅基流动 / 自定义） | 笔记总结（运行时由用户配置接口与 API Key 调用） | 各服务商官网 | 不随本仓库分发；使用受各服务商条款约束 |
| Qt for Python（PySide6 Essentials 6.12.1 / Qt 6） | 图形界面 | https://www.qt.io/qt-for-python | LGPLv3 / GPLv3（商业使用请遵循 Qt 条款） |
| NumPy 2.2.6 | 数值计算、音频重采样、能量端点检测 | https://numpy.org | BSD-3-Clause |
| PyAudioWPatch 0.2.12.9（含 PortAudio） | Windows WASAPI 回环与麦克风采集 | https://github.com/s0d3s/PyAudioWPatch | MIT（PortAudio 为 MIT） |
| Python 3.10 | 运行时 | https://www.python.org | PSF License |
| PyInstaller 6.22.3（含 bootloader，仅打包工具） | 打包为 exe | https://pyinstaller.org | GPLv2 with bootloader exception |
| Pillow 12.3.0（仅开发工具） | 生成图标与测试截图 | https://python-pillow.org | MIT-CMU |

备注：
- 连接测试用的 2 秒中文语音探针 `assets/asr_check_zh.wav` 由 Windows 系统语音合成（Microsoft Huihui Desktop）生成，仅用于验证 ASR 接口连通性，不含第三方录音内容。
- 仓库中的界面截图由开发测试环境生成；测试音频由 Windows 系统语音合成生成，10 分钟测试报告不含任何真实用户音频或密钥。
- 本程序未内置任何 API Key；API Key 由使用者自行提供，并自行承担使用相应服务产生的费用与合规责任。
- 语音识别时，按句切分的音频片段会发送到使用者配置的 ASR 服务；生成笔记时，转写文本会发送到使用者配置的 LLM 服务。程序不保存原始录音，不向其他地址发送数据。
