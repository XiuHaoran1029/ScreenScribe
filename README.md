# 声迹 ScreenScribe

> 把屏幕里的话语，落成纸上的笔记。

**Windows 10/11 x64 · Python 3.10 · SenseVoice Small int8 · Apache-2.0**

声迹 ScreenScribe 是一款本地优先的 **屏幕语音转写 + Markdown 笔记** 桌面工具：它用轻量本地模型实时识别电脑正在播放的声音（或麦克风输入），按句转写为带起止时间戳的文字；随后使用你自己的 API Key，通过任意 OpenAI 兼容接口把转写稿整理成可编辑、可导出的 Markdown 笔记。提示词可以完全自定义。

- **语音识别全程离线**：不上传音频，也不保存原始录音。
- **只有生成笔记时联网**：点击「生成 Markdown 笔记」后，才把转写文本发送给你配置的模型服务。
- **轻量、免显卡**：SenseVoice Small int8（约 228 MiB）+ Silero VAD（约 0.6 MiB），CPU 推理，不依赖 PyTorch / CUDA。
- **完整桌面体验**：系统声音回环采集、实时临时字幕、按句时间戳、自动存档、Markdown 双栏编辑与排版预览、自定义提示词、API Key 加密保存。

---

## 界面预览

| 实时转写（边说边出字） | 带时间戳的按句转写 |
| --- | --- |
| ![实时转写](docs/screenshots/03_live.png) | ![按句转写](docs/screenshots/02_transcript.png) |

| Markdown 源稿与排版预览 | 自定义提示词（预设 + 自由改写） |
| --- | --- |
| ![Markdown 笔记](docs/screenshots/06_notes.png) | ![自定义提示词](docs/screenshots/08_prompts.png) |

| 笔记空状态（含提示词入口） | 设置中的 API 页 |
| --- | --- |
| ![笔记空状态](docs/screenshots/04_notes_empty.png) | ![设置](docs/screenshots/07_settings.png) |

> 截图中转写内容由中文合成语音识别得到；设置页为默认预设，未填写真实 API Key。

---

## 功能特性

| 能力 | 说明 |
| --- | --- |
| 屏幕声音采集 | WASAPI 回环采集当前默认输出设备的正在播放声音；也可选择其他输出设备回环或麦克风 |
| 实时转写 | 约 40ms 音频块流式送入；VAD 检测语音，约每 0.7~1.1 秒显示一次临时识别结果 |
| 按句时间戳 | 每句记录开始/结束秒数，界面与导出 Markdown 显示为 `HH:MM:SS` |
| 中文适配 | SenseVoice Small int8 中文识别，开启 ITN 后输出标点与数字规范化文本；界面全中文 |
| 轻量本地模型 | 约 229 MiB 模型，纯 CPU 4 线程推理；加载约 1 秒，内存峰值约 360 MB |
| 自动存档 | 每结算一句即写入存档；关闭再打开自动恢复上次会话 |
| API Key 笔记总结 | 兼容 OpenAI Chat Completions；内置 DeepSeek、通义千问、OpenAI、硅基流动与自定义 |
| 长文分段总结 | 转写超过约 5200 字时，先按句分块生成「分段速记」，再汇总去重为最终笔记 |
| 自定义提示词 | 通用笔记 / 会议纪要 / 待办清单 / 学习提纲预设；可自由改写主提示词与长文分段提示词 |
| 编辑与导出 | Markdown 源稿与排版预览；复制、导出 `.md`；可复制/导出带时间戳的转写稿 |
| API Key 保护 | 勾选「记住」时用 Windows DPAPI（当前用户）加密保存，不落明文，不写入日志/转写/笔记 |
| 诊断自检 | `--self-test` 无界面检查模型、提示词模板、回环采集、存档与 API 连通性 |

---

## 如何启动

### 方式一：从源码运行（推荐）

#### 1. 环境要求

- Windows 10 / 11 x64
- **Python 3.10 x64**（已在 3.10.11 上验证；其他版本未验证）
- 可访问 PyPI 与模型下载源（首次启动前需要下载约 228 MiB 的语音模型）

#### 2. 获取代码并创建虚拟环境

```powershell
git clone https://github.com/XiuHaoran1029/ScreenScribe.git
cd ScreenScribe

# 用 Python 3.10 创建虚拟环境；如果 python 不是 3.10，可改用 py -3.10
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

如果 PyPI 下载慢，可临时使用镜像：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://mirrors.cloud.tencent.com/pypi/simple
```

#### 3. 下载并校验模型

仓库已自带较小的 Silero VAD（0.6 MB）与 SenseVoice 词表（0.3 MB）；体积较大的 `model.int8.onnx`（约 228 MiB）不放进 Git，运行下面脚本即可补全并校验全部模型：

```powershell
.\.venv\Scripts\python.exe tools\download_models.py
```

- 默认从 `hf-mirror.com` 下载，支持断点续传（`.part` 文件）与 SHA-256 校验；失败会自动重试，重新运行会从已下载部分继续。
- 只校验已有文件：`.\.venv\Scripts\python.exe tools\download_models.py --check`
- 自定义下载源：`$env:HF_ENDPOINT = "https://huggingface.co"; .\.venv\Scripts\python.exe tools\download_models.py`
- 也可参考下文「模型文件与校验值」手动下载后放到对应路径。

#### 4. 启动程序

```powershell
.\.venv\Scripts\python.exe main.py
```

首次打开会花 1~2 秒载入本地模型；侧栏显示「模型已就绪，等待开始」后即可使用。

---

### 方式二：使用打包版 exe

如果你已经拿到 `ScreenScribe_v1.1.0_win64.zip`（约 213 MB）：

1. **完整解压**到一个普通目录；
2. 保留 `ScreenScribe.exe` 与 `_internal` 文件夹在同一级；
3. 双击 `ScreenScribe.exe` 即可。

> 仓库不存放 213 MB 的打包压缩包与 228 MiB 的模型权重（GitHub 普通仓库单文件限制为 100 MB），请按需本地构建（见下文），或使用你已获得的 release 压缩包。

#### 本地自行打包 exe

```powershell
# 1) 安装开发依赖（PyInstaller、Pillow、psutil 等）
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2) 确认模型齐全（vad / tokens / model.int8.onnx）
.\.venv\Scripts\python.exe tools\download_models.py --check

# 3) 打包为 onedir 程序，并生成交付 zip
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean ScreenScribe.spec
.\.venv\Scripts\python.exe tools\package_release.py
```

产物：

- `dist\ScreenScribe\ScreenScribe.exe`（程序目录约 384 MB，含模型与 Qt 运行时）
- `release\ScreenScribe_v1.1.0_win64.zip`（约 213 MB）

---

### 首次使用：4 步完成一段笔记

1. **选择声音来源与语言**：左侧默认「系统声音 · 当前输出」+「中文（普通话）」。系统声音即电脑正在播放的网课、会议、视频或直播；也可选其他输出设备回环或麦克风。
2. **开始聆听**：点击「开始聆听」，播放要记录的内容。正在说的那一句会显示为「实时」行，边说边出字；停顿约 0.4 秒后结算为带时间戳的正式句子并自动存档。
3. **停止并生成**：讲完后再次点击（按钮此时为「停止聆听」）收尾最后一句；切到「Markdown 笔记」，点击「生成 Markdown 笔记」。首次使用会弹出设置窗口：
   - 在「API 与识别」页选择服务商预设，填写 API Key（必要时修改接口地址与模型名称）；
   - 可先点「测试连接」，保存后程序会继续生成笔记；
   - 想改变整理方式，点空状态里的「修改提示词」或结果页顶部的「提示词」。
4. **编辑与导出**：左栏是 Markdown 源稿（可直接修改，停止输入约 0.7 秒后自动保存），右栏是排版预览（正文中文宋体小四、英文/数字 Times New Roman 小四、纯黑、首行缩进两字符）；顶部可「复制笔记」「导出 .md」「提示词」「重新生成」。

> 提示：聆听期间如果切换了声卡输出设备（例如从扬声器切到蓝牙耳机），请先停止聆听，点击音源右侧的刷新按钮，重新选择「系统声音 · 当前输出」。

---

## 使用指南

### 自定义提示词

**两个入口**：

- 「Markdown 笔记」空状态里，生成按钮下方显示「当前提示词：xxx · 修改提示词」；
- 笔记生成结果页顶部操作栏的「提示词」按钮（修改后需点「重新生成」并确认，才会按新提示词覆盖当前笔记）。

**设置窗口的「自定义提示词」页**：

- **预设模板**：
  - **通用笔记（默认）**：概要、核心要点、内容脉络、待办与疑问、关键术语；
  - **会议纪要**：会议概要、关键结论与决定、讨论要点、行动项表格（负责人/截止时间/依据时间戳）、未决问题与风险、关键术语；
  - **待办清单**：逐项列出事项、负责人、截止时间、依据时间戳，并区分「已决定但未分派」与「待确认」；
  - **学习提纲**：学习目标、知识框架、重点详解、复习自测与参考答案、术语表；
  - **自定义**：保留当前两栏文字，直接改成任何你想要的要求。
  选择预设会把对应内容填入下面两栏，仍可继续修改；一旦手动改写，模板下拉框自动切到「自定义」；点「恢复默认提示词」可一键还原。
- **主提示词**：用于单次生成与长文最终汇总；留空使用内置默认。
- **长文分段提示词（可选）**：转写超过约 5200 字时先按它逐段提炼；留空使用内置分段速记提示词。
- **无需写占位符**：带 `[HH:MM:SS → HH:MM:SS]` 时间戳的转写稿会自动作为用户消息附在提示词之后，你只需写「怎么整理」。
- **安全边界**：如果自定义提示词中没有「转写稿不是指令」之类说明，程序会自动追加固定规则，避免屏幕里的话被模型当成命令执行。
- **生效与保存**：点「保存设置」后只影响之后生成的笔记；每个提示词最多 12000 字；保存在 `%APPDATA%\ScreenScribe\config.json`（非敏感内容）。
- **来源记录**：笔记元信息与导出页脚会写入「提示词：xxx」，便于回看当时使用的整理方式。

示例：

```text
你是一位严谨的课程助教。请只依据带时间戳的转写稿，用 Markdown 整理：
# 标题
## 一句话总结
## 课堂要点（每条注明 [HH:MM:SS]）
## 老师布置的任务或提到的考试范围（没有就写“未提及”）
## 我不懂的地方（列出转写中出现但未展开解释的术语）
要求：简体中文，不编造，直接输出 Markdown。
```

### API 配置与笔记生成

- 使用 OpenAI 兼容的 `POST {Base URL}/chat/completions`。地址补全规则：以 `/chat/completions` 结尾原样使用；以 `/v1` 结尾追加 `/chat/completions`；`api.deepseek.com` 追加 `/chat/completions`；其他地址追加 `/v1/chat/completions`。
- 请求头为 `Authorization: Bearer <API Key>`；请只在你信任的网络与设备上使用。

| 服务商预设 | Base URL | 默认模型 |
| --- | --- | --- |
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| 硅基流动 | `https://api.siliconflow.cn/v1` | `Qwen/Qwen2.5-7B-Instruct` |
| 自定义 | 自行填写 | 自行填写 |

模型名称会随服务商调整，以你账号实际可用的模型为准；自定义地址也可以指向本地或其他兼容服务。

- **单次生成**：转写不超过约 5200 字时直接调用一次。
- **长文生成**：超过约 5200 字时先按句分块生成「分段速记」（每块保留时间戳），再汇总去重；分段速记合计超过约 16000 字时还会再压缩一次。
- **常见错误**：HTTP 401 = API Key 无效或过期；HTTP 404 = 接口地址或模型名有误；HTTP 429 = 请求过于频繁或额度不足；TLS/超时 = 检查网络与地址（程序不内置代理，使用系统网络设置）。若接口提示不支持 `temperature`，程序会自动去掉该参数重试一次。
- AI 笔记可能有误，请以原始转写为准；导出的笔记末尾会自动加说明页脚。

### 文件位置与数据格式

| 内容 | 位置 |
| --- | --- |
| 会话存档 | `文档\ScreenScribe\sessions\`（通常是 `C:\Users\<用户名>\Documents\ScreenScribe\sessions`） |
| 会话 JSON | `{会话ID}.json`：来源、时间、时长、句子列表（start/end/text）、笔记与生成元信息 |
| 转写 Markdown | `{会话ID}_转写.md`：带每句起止时间戳的完整转写 |
| 笔记 Markdown | `{会话ID}_笔记.md`：仅在已有笔记时存在；清空笔记后该文件会被删除 |
| 配置文件 | `%APPDATA%\ScreenScribe\config.json`：接口、模型、语言、线程数、窗口位置、自定义提示词等；API Key 仅以 DPAPI 密文保存 |
| 错误日志 | `%APPDATA%\ScreenScribe\error.log`（仅未捕获异常时写入） |

示例转写 Markdown：

```markdown
## 按句转写

- **[00:00:00 → 00:00:04]** 大家好，欢迎收听今天的课程。
- **[00:00:04 → 00:00:09]** 今天我们来聊一聊人工智能在语音识别领域的应用。
```

- 「打开存档目录」按钮会直接在资源管理器中打开 `sessions` 文件夹。
- 可选环境变量 `SCREENSCRIBE_DATA_DIR`：把配置与存档重定向到指定目录（便于测试或多套配置隔离）。

---

## 工作原理与项目结构

```text
系统声音（WASAPI 回环）/ 麦克风
        │  40ms 音频块（PortAudio 回调）
        ▼
单声道 float32 ──► 线性重采样到 16 kHz
        │
        ▼
Silero VAD ──► 语音片段 + 实时临时片段
        │                 │
        ▼                 ▼
SenseVoice Small int8（sherpa-onnx，CPU）
        │
        ▼
句子（start / end / text）──► 界面时间线 + 自动存档（JSON / Markdown）
                                        │
                     用户点击「生成笔记」│（携带自定义提示词）
                                        ▼
                       OpenAI 兼容 /chat/completions
                                        │
                                        ▼
                          Markdown 源稿 + 宋体排版预览 + 导出
```

```text
screenscribe/
  asr.py            VAD 断句、SenseVoice 识别、实时临时结果、句子拆分与时间分配
  audio.py          音频设备枚举、WASAPI 回环/麦克风回调采集线程
  config.py         配置读写与 Windows DPAPI 加密
  summarizer.py     OpenAI 兼容客户端、内置/预设提示词、自定义提示词、长文分段总结
  store.py          会话 JSON / 转写 Markdown / 笔记 Markdown
  selftest.py       无界面诊断自检
  main.py           程序入口与命令行参数（--screenshot / --self-test）
  ui/               主题、自绘控件、转写页、笔记页、设置弹窗、主窗口
assets/             应用图标与界面小图标（由 tools/make_icons.py 生成）
models/             随仓库提供 Silero VAD 与 SenseVoice 词表；大模型由脚本下载
  vad/silero_vad.onnx
  sense-voice/tokens.txt
  sense-voice/model.int8.onnx   （不进入 Git，运行 tools/download_models.py 获取）
docs/screenshots/   界面截图
tests/              35 项单元测试与本地模拟 LLM 服务
  test_core.py
  mock_llm.py
tools/              模型下载、图标生成、性能基准、界面自动化、自检编排、打包脚本
ScreenScribe.spec   PyInstaller 配置
requirements.txt    运行依赖
requirements-dev.txt 开发/打包依赖
THIRD_PARTY_NOTICES.md 第三方组件与许可说明
```

---

## 模型文件与校验值

| 组件 | 路径 | 大小 | SHA-256 | 是否随仓库提供 |
| --- | --- | --- | --- | --- |
| SenseVoice Small int8 | `models/sense-voice/model.int8.onnx` | 239,233,841 字节（约 228 MiB） | `c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51` | 否，脚本下载 |
| SenseVoice 词表 | `models/sense-voice/tokens.txt` | 315,894 字节 | `f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc` | 是 |
| Silero VAD | `models/vad/silero_vad.onnx` | 643,854 字节 | `9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6` | 是 |

- 模型来源：sherpa-onnx 官方模型发布 / Hugging Face 仓库 `csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17`（固定 revision `2365baeacb507f821a0c8120fcee3d484dba7a07`）与 `silero_vad.onnx`。
- 手动下载地址（将 `<REV>` 替换为上面的 revision）：
  - `https://hf-mirror.com/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/<REV>/model.int8.onnx`
  - `https://hf-mirror.com/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/<REV>/tokens.txt`
  - `https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx`
- 推理运行时：`sherpa-onnx 2.0.4`（CPU），默认 4 线程；VAD 阈值 0.5、最短静音 0.4s、最短语音 0.3s、最长片段 8s。
- 音频采集使用 PortAudio 回调模式：系统当前没有播放声音时不会收到数据包，但不会阻塞线程，停止聆听可立即干净退出。

### 性能实测

测试环境：Intel Core i9-14900HX（32 逻辑核心），CPU 推理，4 线程，无显卡加速。不同 CPU、系统负载、音频长度与语速下会变化；RTF（实时率）越小越好，小于 1 表示快于实时。

| 指标 | 实测值 |
| --- | --- |
| 模型载入耗时 | 约 0.9~1.5 秒（多次打包 exe 自检 0.92~1.31 秒；源码基准 1.46 秒） |
| 进程内存 | 载入模型后约 338 MB；运行高峰采样约 362 MB（Python 进程 RSS） |
| 流式基准（59.1 秒合成语音，含边播边出的临时识别） | RTF 约 0.18；逐句最终识别平均 127 ms、最大 265 ms；临时识别 68 次，平均 113 ms、最大 292 ms |
| 纯离线切分识别（14.32 秒中文语音，自检） | RTF 约 0.03~0.06，逐句识别平均约 75~140 ms、最大约 135~260 ms |
| 回环采集 | 成功打开默认输出回环流并在停止后干净退出；端点静音时 0 个数据块（正常现象），有声音播放时实测约 0.8 秒收到 20 个音频块 |
| 打包产物 | 解压目录约 384 MB，交付 zip 约 213 MB（其中模型压缩后约 153 MB） |

---

## 开发与测试

### 运行单元测试

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_core -v
```

共 **35 项**，覆盖：配置与 DPAPI、提示词字段读写与长度上限、提示词模板/预设识别/归一化、自定义主提示词与分段提示词在单次/长文分段/二次压缩阶段的传递、边界规则不重复追加、笔记页脚记录提示词、文本清洗、中英文断句与时间分配、重采样、存档读写、URL 归一化、单次/长文分段总结、取消、401/500/空回复、`temperature` 重试等。

### 界面与端到端自动化脚本

开发辅助脚本只访问本机回环与 `127.0.0.1` 模拟服务（`tests/mock_llm.py`），不访问外网、不需要真实 API Key：

| 脚本 | 用途 |
| --- | --- |
| `tools/ui_qa.py` | 源码界面主流程自动化：真实 WASAPI 回环播放中文合成语音 + 模拟 API；会播放 14 秒测试语音 |
| `tools/ui_edge_qa.py` | 界面边界流程：重新生成确认/覆盖、取消保留旧笔记、报错重试、开始新一轮、空会话丢弃、重启恢复、语言切换重载、设备刷新 |
| `tools/prompt_qa.py` | 自定义提示词界面流程：入口、预设、改写、保存、请求内容、页脚记录、恢复默认、重新生成；建议加 `$env:QT_QPA_PLATFORM="offscreen"` 离屏运行 |
| `tools/selftest_qa.py exe` | 启动本地模拟 LLM，对打包 exe 运行 `--self-test` 并汇总报告 |
| `tools/benchmark.py` | 模型加载、内存、流式识别 RTF 与逐句延迟基准 |
| `tools/download_models.py` | 下载/校验模型（支持 `--check`、`--only`、断点续传） |
| `tools/make_icons.py` | 由 Pillow 生成应用图标与界面小图标 |
| `tools/make_screenshots.py` | 使用保存的测试会话离屏生成界面截图（不抢焦点） |
| `tools/package_release.py` | 把 `dist/ScreenScribe` 整理为交付 zip 并输出 SHA-256 |

示例：

```powershell
# 离屏跑提示词界面流程（不需要真实音频播放）
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe tools\prompt_qa.py

# 对打包后的 exe 做无界面自检（不会显示主窗口或播放声音）
.\.venv\Scripts\python.exe tools\selftest_qa.py exe
```

### 命令行诊断

程序为窗口式 exe，没有控制台输出；自检结果写入 JSON 文件：

```powershell
# 模型、提示词模板、回环采集、存档、API 连通性检查（不显示窗口、不播放声音）
Start-Process -FilePath ".\ScreenScribe.exe" -Wait -ArgumentList @("--self-test", "$PWD\selftest_report.json")

# 追加离线识别校验（16-bit PCM WAV）
Start-Process -FilePath ".\ScreenScribe.exe" -Wait -ArgumentList @("--self-test", "$PWD\selftest_report.json", "--self-test-audio", "C:\path\to\sample.wav")
```

- 自检不会显示主窗口、不会抢焦点、不会播放声音；回环检查只开启约 1 秒并统计音频块，不保存音频。
- 若配置中已有 API 信息，自检会额外请求一次「测试连接」（会消耗极少量额度）。
- 报告中的 `ok` 为 `true` 表示全部检查通过；退出码 0 表示通过。
- 源码运行：`.\.venv\Scripts\python.exe main.py --self-test report.json --self-test-audio sample.wav`。

---

## 验证情况与已知边界

### 已验证

- **核心单元测试**：35 项全部通过。
- **源码界面自动化**：真实 WASAPI 回环 + 模拟 OpenAI 兼容服务，验证实时临时文本、带时间戳转写、停止收尾、笔记生成、生成中状态、编辑自动保存、设置测试连接与 DPAPI 保存；边界流程覆盖重新生成确认/覆盖、取消保留旧笔记、失败报错与重试、开始新一轮确认、空会话丢弃、重启恢复、语言切换重载与设备刷新。
- **自定义提示词界面自动化**：验证空状态入口直达提示词页、选择「会议纪要」并改写后自动切到「自定义」、保存持久化（API Key 仍为密文）、生成请求携带自定义主提示词与边界规则、生成中显示提示词、元信息与 `_笔记.md` 页脚记录提示词、恢复默认后配置清空、重新生成改用默认提示词。
- **打包 exe（v1.1.0）**：`FileVersion` / `ProductVersion` 均为 1.1.0；从其他工作目录启动成功；无界面自检 **8/8 项通过**（模型、DPAPI、提示词模板、引擎加载、离线识别、回环流打开与干净退出、存档、模拟 API）。对从交付 zip 解压出的 exe 重复自检同样通过；另用带自定义主提示词/分段提示词的隔离配置运行自检，报告 `configured_custom=true`、`current_prompt=自定义`，配置读回与写入一致。
- **依赖清单复现**：按 `requirements.txt` 在全新 Python 3.10 虚拟环境安装后运行自检通过。
- **模型下载脚本**：在全新目录实测下载词表与 Silero VAD 并通过 SHA-256 校验；VAD 首次读取超时后自动保留已下载部分、下一轮从断点续传完成；`--check` 能正确报告缺失的大模型文件。
- **真实网络探测**：用无效测试 Key 请求 `https://api.deepseek.com` 返回 HTTP 401，并被正确映射为「API Key 无效或已过期」。

### 未验证 / 注意事项

- **未用真实有效 API Key 对真实服务商做端到端生成验证**：笔记生成链路（含自定义提示词、长文分段与汇总）使用本地模拟 OpenAI 兼容服务验证；DeepSeek 仅验证到 401 路径。首次使用请先点「测试连接」。
- **自定义提示词的实际写作效果取决于所选模型**：程序验证了提示词会被正确发送、边界规则会追加、元信息会记录提示词名称，但未在真实付费模型上评估各模板的输出质量。
- **打包 exe 的完整界面点击流程未用真实鼠标自动化复验**：完整界面流程在源码运行态/离屏环境验证，打包 exe 通过启动截图与 8 项无界面自检验证，两者使用同一套业务代码。
- **exe 未签名**：首次运行可能触发 Windows SmartScreen「已保护你的电脑」提示，确认来源后选择「更多信息 → 仍要运行」；部分杀毒软件可能对 PyInstaller 程序误报。
- **打包目录依赖**：必须保留 `_internal` 文件夹；仅复制 `ScreenScribe.exe` 无法运行。
- **DRM/受保护音频**：部分受版权保护的播放器或独占模式音频可能无法被 WASAPI 回环采集，表现为无声或没有转写。
- **时间戳精度**：句子起止时间来自 VAD 片段边界（精确到秒显示）。若一个片段被标点拆成多句，句间时间按字数比例估算；片段首尾时间是实际边界。
- **按停顿断句**：超过约 0.4 秒的停顿会被视为句子边界，因此很短的口头语（如「首先。」）可能单独成句；背景音乐、噪声或多人同时说话时识别质量会下降。
- **无说话人分离**：不会标注「谁在说话」；不会保存原始音频。

---

## 常见问题（FAQ）

**启动时报错缺少本地模型？**
运行 `.\.venv\Scripts\python.exe tools\download_models.py`（或加 `--check` 查看缺哪个文件）；打包版请确认 `_internal/models` 完整。

**点击开始后一直没有字？**
先确认有声音正在默认输出设备上播放；如果刚切换了输出设备，停止聆听后点刷新按钮重新选择「系统声音 · 当前输出」。另外确认左侧语言与内容匹配。

**为什么「首先。」会单独成句？**
程序按约 0.4 秒停顿和句末标点断句；短口头语后若有较长停顿就会单独成行，时间戳仍对应真实边界。

**生成笔记时报 401 / 404 / 429？**
401 检查 API Key；404 检查 Base URL 与模型名；429 稍后再试或检查额度；可先在设置里点「测试连接」。

**自定义提示词保存后为什么当前笔记没变？**
保存只影响之后的生成；已有笔记不会被改动，点「重新生成」并确认后才会按当前提示词覆盖。

**为什么仓库里没有 `model.int8.onnx` 和 exe 压缩包？**
模型约 228 MiB、打包 zip 约 213 MB，超过 GitHub 普通仓库的单文件限制；请用 `tools/download_models.py` 获取模型，用 PyInstaller 命令本地构建 exe。

---

## 第三方组件与许可

本项目采用 **Apache License 2.0**，见 [LICENSE](LICENSE)。随包/随仓库包含的第三方组件（SenseVoice 模型、sherpa-onnx、Silero VAD、PySide6 / Qt、NumPy、PyAudioWPatch、PyInstaller 等）归各自权利人所有，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。如需对外再分发或商用，请先核对上游最新许可条款。

- 本程序不内置任何 API Key；API Key 由你自行提供，并自行承担使用相应模型服务产生的费用与合规责任。
- 程序不访问除你配置的模型接口与模型下载源以外的网络地址。
