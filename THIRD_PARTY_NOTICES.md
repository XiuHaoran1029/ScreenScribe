# 第三方组件与许可说明

声迹 ScreenScribe 自身代码仅负责界面、音频采集、流程编排、存档与提示词；随包包含以下第三方组件与模型。各组件遵循其各自许可证，本文件不构成法律意见，也不对上游许可作重新声明。对外分发或商用前请核对上游最新条款。

| 组件 | 用途 | 来源 | 许可/说明（请以上游为准） |
| --- | --- | --- | --- |
| SenseVoice Small（int8 ONNX 转换版） | 中/英/日/韩/粤语音识别模型 | FunAudioLLM/SenseVoice；ModelScope `iic/SenseVoiceSmall`；sherpa-onnx 模型仓库 `csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17` | 模型权重的使用与再分发须遵循上游模型仓库条款；本程序未对模型权重重新授权 |
| sherpa-onnx 2.0.4 | 本地语音识别与 VAD 运行时 | https://github.com/k2-fsa/sherpa-onnx | Apache-2.0（含其依赖 ONNX Runtime，MIT） |
| Silero VAD | 语音活动检测与断句 | https://github.com/snakers4/silero-vad ；模型文件来自 sherpa-onnx 发布页 | MIT（以仓库为准） |
| Qt for Python（PySide6 Essentials 6.12.1 / Qt 6） | 图形界面 | https://www.qt.io/qt-for-python | LGPLv3 / GPLv3（商业使用请遵循 Qt 条款） |
| NumPy 2.2.6 | 数值计算 | https://numpy.org | BSD-3-Clause |
| PyAudioWPatch 0.2.12.9（含 PortAudio） | Windows WASAPI 回环与麦克风采集 | https://github.com/s0d3s/PyAudioWPatch | MIT（PortAudio 为 MIT） |
| Python 3.10 | 运行时 | https://www.python.org | PSF License |
| PyInstaller 6.22.3（含 bootloader） | 打包为 exe | https://pyinstaller.org | GPLv2 with bootloader exception |
| Pillow 12.3.0（仅开发工具） | 生成图标与测试截图 | https://python-pillow.org | MIT-CMU |

备注：
- 程序运行时不访问上述外部链接；仅在你点击「生成笔记 / 测试连接」时访问你在设置中填写的模型服务地址。
- 本程序未内置任何 API Key；API Key 由你自行提供，并由你自行承担使用相应模型服务产生的费用与合规责任。
