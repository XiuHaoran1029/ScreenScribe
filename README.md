# 声迹 ScreenScribe v2.1.0

> 把屏幕里的话语，落成纸上的笔记。

**Windows 10/11 x64 · Python 3.10 · 云端语音识别（qwen-audio-3.0-asr-flash）· Apache-2.0**

声迹 ScreenScribe 是一款面向网课、会议、视频与直播场景的 **屏幕声音转写 + Markdown 笔记** 桌面工具：它采集电脑正在播放的声音（或麦克风输入），在本地按停顿切成句子级音频片段，调用云端语音识别模型返回带 **词级时间戳** 的文字，再按句落成带起止时间的转写稿；随后使用你自己的 API Key，通过任意 OpenAI 兼容接口把转写稿整理成可编辑、可导出的 Markdown 笔记。提示词可以完全自定义。

> **v2.1.0 变更**：新增统一滚动文件日志 `%APPDATA%\ScreenScribe\logs\app.log`（单文件 2 MiB，保留 5 个归档）。只记录状态码、耗时、重试次数、片段起止时间、错误摘要等运行元数据；**不记录 API Key、音频数据、转写全文、提示词全文与模型回复全文**。主界面左侧新增「打开日志目录」。
>
> **v2.0.0 变更**：移除了内置的本地语音识别模型（SenseVoice / Silero / sherpa-onnx / onnxruntime），改为 **云端语音识别 API**（默认 `qwen-audio-3.0-asr-flash`）。程序体积从约 384 MB 降到约 125 MB（zip 约 48.7 MB），安装包不再包含任何模型权重，也不再需要下载模型。

- **无需显卡与本地模型**：只依赖 NumPy、Qt 与 PortAudio；首次运行不需要下载几百 MB 的模型文件。
- **句子级时间戳来自云端词级结果**：优先使用接口返回的 `words.begin_time / end_time` 与标点还原句界，句首句尾更准确。
- **隐私与密钥**：项目不内置任何 API Key；ASR Key 与笔记生成 Key 各自独立，勾选「记住」后以 Windows DPAPI（当前用户）加密保存，不写入日志、转写或笔记。
- **自定义提示词**：内置通用笔记、会议纪要、待办清单、学习提纲模板；主提示词与长文分段提示词都可以自由改写并持久保存。

---

## 界面预览

| 实时聆听（已结算两句 + 云端识别第三句） | 带时间戳的按句转写 |
| --- | --- |
| ![实时聆听](docs/screenshots/03_live.png) | ![按句转写](docs/screenshots/02_transcript.png) |

| Markdown 源稿与排版预览 | 云端语音识别设置（测试识别） |
| --- | --- |
| ![Markdown 笔记](docs/screenshots/06_notes.png) | ![云端识别设置](docs/screenshots/08_asr.png) |

| 自定义提示词（预设 + 自由改写） | 笔记空状态（含提示词入口） |
| --- | --- |
| ![自定义提示词](docs/screenshots/09_prompts.png) | ![笔记空状态](docs/screenshots/04_notes_empty.png) |

> 截图中转写内容由中文合成语音经真实云端接口识别得到；笔记来自开发测试用的本地模拟 LLM；设置页为默认配置，未填写真实 API Key。

---

## 功能特性

| 能力 | 说明 |
| --- | --- |
| 屏幕声音采集 | WASAPI 回环采集当前默认输出设备的正在播放声音；也可选择其他输出设备回环或麦克风 |
| 本地端点检测 | 40ms 帧的自适应能量 VAD：0.6 秒静音收句、0.35 秒最短语音、最长 12 秒强制切分；不加载任何本地模型 |
| 云端语音识别 | 按句切段，以 16 kHz 单声道 WAV（`data:audio/wav;base64,…`）提交到多模态生成接口；默认 `qwen-audio-3.0-asr-flash` |
| 按句时间戳 | 使用云端返回的 `words` 词级时间戳与标点还原每一句的起止时间，并为每段音频加上在整场会话中的偏移 |
| 中文适配 | 中文界面；自动清理云端词级结果中的中文词间空格，保留中英混排空格；界面与导出为 `HH:MM:SS` 时间戳 |
| 自动存档 | 每识别出一句即写入存档；关闭再打开自动恢复上次会话 |
| API Key 笔记总结 | 兼容 OpenAI Chat Completions；内置 DeepSeek、通义千问、OpenAI、硅基流动与自定义 |
| 长文分段总结 | 转写超过约 5200 字时先按句分块生成「分段速记」，再汇总去重；分段合计超过约 16000 字时再压缩一次 |
| 自定义提示词 | 通用笔记 / 会议纪要 / 待办清单 / 学习提纲预设；可自由改写主提示词与长文分段提示词 |
| 编辑与导出 | Markdown 源稿与排版预览（宋体 / Times New Roman 小四、纯黑、首行缩进两字符）；复制、导出 `.md` |
| 双密钥保护 | 笔记生成 Key 与云端 ASR Key 独立记忆；DPAPI 加密保存，不落明文；ASR Key 也可改用环境变量 `DASHSCOPE_API_KEY` |
| 统一滚动日志 | `%APPDATA%\ScreenScribe\logs\app.log`，2 MiB × 5 滚动；记录 ASR/LLM 请求的状态码、耗时、重试次数与会话/分段元数据，自动脱敏，不写 Key、音频与文字内容 |
| 诊断自检 | `--self-test` 无界面检查配置加密、提示词模板、回环采集、真实云端识别、存档与笔记 API 连通性 |

---

## 如何启动

### 方式一：从源码运行

#### 1. 环境要求

- Windows 10 / 11 x64
- **Python 3.10 x64**（已在 3.10.11 验证；其他版本未验证）
- 可访问 PyPI、你的云端 ASR 接口与笔记模型接口；需要准备自己的 **ASR API Key**（以及用于生成笔记的 LLM API Key）

#### 2. 获取代码并安装依赖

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

> 不需要下载任何本地模型。仓库只包含少量图标、截图、测试探针音频（2 秒）与验证报告。

#### 3. 配置 API Key

**方式 A（推荐）：界面里填写**

先启动程序，在设置中填写（见下一步）：

- 「云端识别」页：粘贴 ASR API Key（默认接口地址与模型已填好），点「测试识别」确认可用后保存；
- 「笔记 API」页：选择服务商、填写用于总结笔记的 API Key，点「测试连接」。

**方式 B：ASR Key 用环境变量**

```powershell
$env:DASHSCOPE_API_KEY = "你的 ASR API Key"
.\.venv\Scripts\python.exe main.py
```

「云端识别」页的 Key 留空时会自动使用环境变量 `DASHSCOPE_API_KEY`。环境变量不会被写入配置文件；界面中填写并勾选「记住」的 Key 会用 Windows DPAPI 加密保存。

#### 4. 启动程序

```powershell
.\.venv\Scripts\python.exe main.py
```

无需等待模型加载，窗口打开即可看到「云端识别已就绪，等待开始」（未配置 ASR Key 时会提示先配置）。

---

### 方式二：使用打包版 exe

如果你已经拿到 `ScreenScribe_v2.1.0_win64.zip`（约 48.7 MB）：

1. **完整解压**到一个普通目录；
2. 保留 `ScreenScribe.exe` 与 `_internal` 文件夹在同一级；
3. 双击 `ScreenScribe.exe`；首次点击「开始聆听」时若未配置 ASR Key，会自动打开设置的「云端识别」页，填好并「测试识别」通过后保存即可继续。

> 仓库不存放打包 zip 等构建产物，请按需本地构建。

#### 本地自行打包 exe

```powershell
# 1) 安装开发依赖（PyInstaller、Pillow、psutil 等）
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2) 打包为 onedir 程序，并生成交付 zip
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean ScreenScribe.spec
.\.venv\Scripts\python.exe tools\package_release.py
```

产物：

- `dist\ScreenScribe\ScreenScribe.exe`（程序目录约 125 MB；不再包含本地模型）
- `release\ScreenScribe_v2.1.0_win64.zip`（约 48.7 MB）

---

### 首次使用：4 步完成一段笔记

1. **选择声音来源**：左侧默认「系统声音 · 当前输出」，即电脑正在播放的网课、会议、视频或直播；也可选其他输出设备回环或麦克风。左侧会显示当前云端识别模型。
2. **开始聆听**：点击「开始聆听」，播放要记录的内容。检测到说话时状态显示「检测到语音，正在聆听…」；一段话停顿约 0.6 秒后切段并显示「正在识别这一句（云端）…」，约 1 秒后带时间戳的句子出现在时间线上（无需等到整场结束）。
3. **停止并生成笔记**：讲完后再次点击（按钮此时为「停止聆听」），程序会收尾最后一段并等待云端识别完成。切到「Markdown 笔记」，点击「生成 Markdown 笔记」；首次使用先在「笔记 API」页配置 Key。想改变整理方式，点空状态里的「修改提示词」或结果页顶部的「提示词」。
4. **编辑与导出**：左栏是 Markdown 源稿（可直接修改，停止输入约 0.7 秒后自动保存），右栏是排版预览；顶部可「复制笔记」「导出 .md」「提示词」「重新生成」。

> 提示：聆听期间如果切换了声卡输出设备（例如从扬声器切到蓝牙耳机），请先停止聆听，点击音源右侧的刷新按钮，重新选择「系统声音 · 当前输出」。

---

## 云端语音识别（ASR）说明

### 默认接口与请求格式

- **接口地址**：`https://ws-koqk0lkvu0jjy1oq.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation`（阿里云百炼 / DashScope 多模态生成接口；可在设置中改为其他兼容地址）
- **默认模型**：`qwen-audio-3.0-asr-flash`
- **请求方式**：`POST`；请求头 `Authorization: Bearer <ASR Key>`、`Content-Type: application/json`、`X-DashScope-SSE: disable`、`Connection: keep-alive`
- **请求体**：

```json
{
  "model": "qwen-audio-3.0-asr-flash",
  "input": {"messages": [{"role": "user", "content": [{"type": "input_audio", "input_audio": {"data": "data:audio/wav;base64,<16k 单声道 WAV 的 base64>"}}]}]},
  "parameters": {"format": "wav", "sample_rate": "16000"}
}
```

- 实测直接提交纯 base64 会返回 500，必须带 `data:audio/wav;base64,` 前缀；纯静音或非语音会返回 HTTP 400 空响应，程序将其视为「本段无有效语音」并静默跳过，不提示错误。
- 响应中的 `sentence.words[]` 给出每个词的 `begin_time`、`end_time`（毫秒，相对本次提交的整段 WAV）与 `punctuation`；程序据此拼出句子并把每段的起始偏移加到句首句尾。
- 若某段响应没有 `words`，则退回按句末标点拆分并用字数比例分配时间。

### 本地切段（不依赖本地模型）

- 每 40ms 为一帧，计算 RMS；阈值 `max(0.005, 噪声底 × 2.5 + 0.002)`，噪声底只在非语音帧自适应更新；
- 静音 0.6 秒收句（保留最后 0.2 秒尾音）；最短语音 0.35 秒，过短点击/噪声直接丢弃；
- 单段最长 12 秒，连续说话时从下一帧开始新段（不在段间重复音频）；
- 每段保留 0.2 秒前导静音，从而提高开头字词的完整性；段首时间 = 该段第一帧在整场会话中的绝对时间。
- 当前段先显示为「正在识别这一句…」，识别完成后替换为带起止时间的正式句子。**本版本不提供逐字流式字幕**，而是按句近实时返回（10 分钟实测首个响应延迟均值 0.82 秒）。

### 连接复用、超时与重试

- 实测每次新建 TLS 连接偶发 20~43 秒卡顿；程序为每个线程复用一条 HTTPS 长连接，空闲连接被服务端关闭时会自动重建并重试一次，连续请求恢复正常（4 秒音频 8 次平均 0.45 秒，8 秒音频平均 1.0 秒）。
- 单次请求超时 15 秒；网络错误、超时、HTTP 429、HTTP 5xx 自动重试最多 2 次（退避 0.8 秒、1.6 秒）。
- HTTP 401 / 403 / 404 视为致命错误：立即提示并在「云端识别」页给出原因，同时停止本次采集，避免继续产生无效请求；单段普通错误只提示该段失败，后续句子继续识别。
- 停止聆听后会等待已切分语音段的云端识别全部完成（最长 60 秒），再结束本轮。

### 错误速查

| 现象 | 原因与处理 |
| --- | --- |
| HTTP 401 | ASR API Key 无效或过期，在「云端识别」页重新填写或更新 `DASHSCOPE_API_KEY` |
| HTTP 403 | 没有该接口/模型的访问权限 |
| HTTP 404 | 接口地址或模型名不存在 |
| HTTP 400 空响应 | 该段音频没有可识别语音（静音、纯噪声）；程序自动跳过，不提示 |
| HTTP 400 带 message | 音频或参数不被接受，检查接口是否与默认模型匹配 |
| HTTP 429 / 5xx | 频率限制或服务暂不可用；程序自动重试，仍失败会在页面提示并继续后续段 |
| 测试识别一直失败 | 检查网络与接口地址；界面测试会发送随包的 2 秒中文语音探针并校验真实识别文字 |

---

## 自定义提示词

**两个入口**：

- 「Markdown 笔记」空状态里，生成按钮下方显示「当前提示词：xxx · 修改提示词」；
- 笔记生成结果页顶部操作栏的「提示词」按钮（修改后需点「重新生成」并确认，才会按新提示词覆盖当前笔记）。

**设置窗口的「自定义提示词」页**：

- **预设模板**：通用笔记（默认）、会议纪要、待办清单、学习提纲、自定义；选择预设会填入下面两栏，仍可继续改写；一旦手动改写，模板下拉框自动切到「自定义」；点「恢复默认提示词」可一键还原。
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

---

## 笔记生成 API

- 使用 OpenAI 兼容的 `POST {Base URL}/chat/completions`。地址补全规则：以 `/chat/completions` 结尾原样使用；以 `/v1` 结尾追加 `/chat/completions`；`api.deepseek.com` 追加 `/chat/completions`；其他地址追加 `/v1/chat/completions`。
- 请求头 `Authorization: Bearer <API Key>`；请只在信任的网络与设备上使用。

| 服务商预设 | Base URL | 默认模型 |
| --- | --- | --- |
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| 硅基流动 | `https://api.siliconflow.cn/v1` | `Qwen/Qwen2.5-7B-Instruct` |
| 自定义 | 自行填写 | 自行填写 |

- 单次生成：转写不超过约 5200 字时直接调用一次；长文：按句分块生成「分段速记」再汇总去重，分段合计超过约 16000 字时再压缩一次。
- 常见错误：HTTP 401 = API Key 无效或过期；HTTP 404 = 接口地址或模型名有误；HTTP 429 = 请求过于频繁或额度不足；TLS/超时 = 检查网络与地址（程序不内置代理，使用系统网络设置）。若接口提示不支持 `temperature`，程序会自动去掉该参数重试一次。
- AI 笔记可能有误，请以原始转写为准；导出笔记末尾会自动加说明页脚。

---

## 日志系统（v2.1.0 新增）

统一使用 Python 标准库 `logging` + `RotatingFileHandler`，模块见 `screenscribe/logging_setup.py`。

- **文件位置**：`%APPDATA%\ScreenScribe\logs\app.log`；设置 `SCREENSCRIBE_DATA_DIR` 时为 `<该目录>\config\logs\app.log`。
- **滚动策略**：单文件上限 **2 MiB**，保留 **5 个历史归档**（`app.log.1` … `app.log.5`），UTF-8 编码；每行格式为 `时间 级别 logger事件 key=value …`。
- **打开方式**：主界面左侧「打开日志目录」按钮；或直接在资源管理器地址栏输入 `%APPDATA%\ScreenScribe\logs`。
- **记录内容**：

| 事件（event=） | 记录的关键字段（不含内容） |
| --- | --- |
| `app_start` / `app_exit` / `process_start` / `process_exit` | 版本、是否冻结为 exe、日志路径、退出码 |
| `asr_http`（每次尝试一行） | `purpose`、`attempt`、`max_attempts`、`retry`、`status`（HTTP 状态码，或 timeout / network_error / tls_error）、`result`、`elapsed_ms`、`seg_start`、`seg_end`、`audio_ms`、错误摘要 |
| `asr_retry` | 第几次尝试触发重试、`retries`、`next_attempt`、`sleep_ms`、错误摘要 |
| `asr_request_done` / `asr_request_failed` | 最终 `attempts`、`retries`、`status`、`total_elapsed_ms`、`sentences` |
| `asr_result` | 句数 `sentences` 与字符数 `text_chars`（不写文字） |
| `session_start` / `session_stop_requested` / `session_stop` | 会话号、模型、接口主机名、音源名称、分段数、请求数、句数、错误数、时长 |
| `segment_detected` / `segment_recognize_start` / `segment_recognize_done` | 片段起止秒数、时长毫秒、切分原因、队列长度、识别句数与耗时 |
| `llm_http` / `llm_retry` / `llm_request_done` / `llm_request_failed` | 服务商、模型、用途（`summary_single` / `summary_chunk` / `summary_compress` / `summary_final` / `connection_test`）、`attempts`、`retries`、`status`、`elapsed_ms`、`total_elapsed_ms`、输出字符数或错误摘要 |
| `notes_generate_start` / `done` / `failed` / `cancelled` | 任务号、转写字数、提示词名称、耗时、输出字符数、错误摘要 |
| `settings_saved` | ASR 模型、接口主机名、是否已配置 Key（布尔值）、LLM 服务商/模型、提示词名称与字符数 |
| `selftest_check` / `selftest_done` | 检查项名称、是否通过、耗时；不写检查详情中的识别文字 |
| `unhandled_exception` / `startup_failed` / `capture_error` 等 | 异常类型与摘要；完整 traceback 仍写入兼容的 `error.log`，同时追加到 `app.log` |

- **明确不记录**：API Key（ASR / 笔记）、`Authorization` 请求头、请求/响应正文、音频字节或 base64/data URI、转写句子全文、提示词全文、模型回复全文、剪贴板或用户输入内容。识别/总结请求里的错误摘要最长 160 字符；`asr_result` 等只写数量。
- **脱敏兜底**：日志处理器带 `RedactFilter`，即使异常消息中意外出现 `sk-…`、`Bearer …`、`api_key=…` 或 `data:audio/...;base64,...`，也会在写入前替换为 `***REDACTED***`。
- **示例**（实际行，不含任何密钥/文字内容）：

```text
2026-12-30 16:04:35 INFO screenscribe.asr event=asr_http purpose=asr audio_ms=14319.2 seg_start=0 attempt=1 max_attempts=2 retry=0 status=200 result=ok elapsed_ms=2171.3
2026-12-30 16:04:35 INFO screenscribe.asr event=asr_request_done purpose=asr audio_ms=14319.2 seg_start=0 attempts=1 retries=0 status=200 total_elapsed_ms=2176.9
2026-12-30 16:04:35 INFO screenscribe.asr event=asr_result purpose=asr audio_ms=14319.2 seg_start=0 sentences=3 text_chars=55
2026-12-30 16:04:35 INFO screenscribe.llm event=llm_request_done provider=自定义 model=mock-chat purpose=connection_test attempts=1 retries=0 status=200 result=ok elapsed_ms=65.1 total_elapsed_ms=65.1 chars=4
```

- **重试计数**：ASR 对网络错误、超时、HTTP 429、HTTP 5xx 最多重试 2 次（`attempts` 最大 3、`retries` 最大 2）；401/403/404 不重试（`attempts=1, retries=0`）。笔记 LLM 仅在接口提示不支持 `temperature` 时去掉该参数重试一次（`attempts=2, retries=1`），其余错误按一次请求记录。
- 旧版 `%APPDATA%\ScreenScribe\error.log` 继续保留用于未捕获异常 traceback；相同异常摘要也会进入 `app.log`。日志文件不会自动上传，也不会被放入交付 zip 或 Git 仓库；`SCREENSCRIBE_DATA_DIR` 模式下日志同样重定向。

---

## 文件位置与数据格式

| 内容 | 位置 |
| --- | --- |
| 会话存档 | `文档\ScreenScribe\sessions\`（通常是 `C:\Users\<用户名>\Documents\ScreenScribe\sessions`） |
| 会话 JSON | `{会话ID}.json`：来源、时间、时长、ASR 模型、句子列表（start/end/text）、笔记与生成元信息 |
| 转写 Markdown | `{会话ID}_转写.md`：带每句起止时间戳的完整转写 |
| 笔记 Markdown | `{会话ID}_笔记.md`：仅在已有笔记时存在；清空笔记后该文件会被删除 |
| 配置文件 | `%APPDATA%\ScreenScribe\config.json`：笔记 API、ASR 接口/模型、窗口位置、自定义提示词等；两个 API Key 仅以 DPAPI 密文保存 |
| 运行日志（滚动） | `%APPDATA%\ScreenScribe\logs\app.log`（2 MiB × 5：`app.log`、`app.log.1` … `app.log.5`） |
| 崩溃日志（兼容保留） | `%APPDATA%\ScreenScribe\error.log`（仅未捕获异常时写入完整 traceback；同时写入 `app.log`） |

- 「打开存档目录」按钮会直接在资源管理器中打开 `sessions` 文件夹；「打开日志目录」按钮打开 `logs` 文件夹。
- 可选环境变量 `SCREENSCRIBE_DATA_DIR`：把配置、存档与日志重定向到指定目录（便于测试或多套配置隔离）。
- v1.x 的本地模型历史会话仍可打开，转写 Markdown 会如实标注为「SenseVoice Small（历史本地模型会话）」；新会话使用云端模型名称。

示例转写 Markdown：

```markdown
## 按句转写

- **[00:00:00 → 00:00:03]** 大家好，欢迎收听今天的课程。
- **[00:00:04 → 00:00:09]** 今天我们来聊一聊人工智能在语音识别领域的应用。
```

---

## 工作原理与项目结构

```text
系统声音（WASAPI 回环）/ 麦克风
        │  40ms 音频块（PortAudio 回调；静音端点不会阻塞线程）
        ▼
单声道 float32 ──► 线性重采样到 16 kHz
        │
        ▼
本地能量端点检测（无模型）：0.6s 静音收句 / 最长 12s / 0.2s 前导
        │
        ▼  每段编码为 16 kHz 单声道 PCM16 WAV → data:audio/wav;base64,…
云端多模态生成接口（qwen-audio-3.0-asr-flash，HTTPS 长连接 + 超时重试）
        │  返回 sentence.words[]（词级 begin/end 毫秒 + 标点）
        ▼
解析为句子（start/end 加段偏移）──► 界面时间线 + 自动存档（JSON / Markdown）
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
  asr.py            云端 ASR 客户端（WAV/base64、HTTPS 长连接、重试/错误映射、词级时间戳解析）
                    本地能量端点检测 EnergySegmenter、CloudStreamingEngine 采集/分段/识别三线程引擎
  audio.py          音频设备枚举、WASAPI 回环/麦克风回调采集线程
  config.py         AppConfig（笔记 API / 云端 ASR 双配置）、DPAPI 双密钥加密
  logging_setup.py  统一滚动文件日志（RotatingFileHandler 2 MiB × 5）、RedactFilter 脱敏、log_event 结构化记录
  summarizer.py     OpenAI 兼容客户端、内置/预设/自定义提示词、长文分段总结
  store.py          会话 JSON / 转写 Markdown / 笔记 Markdown（含历史本地会话兼容）
  selftest.py       无界面诊断自检（6 项）
  main.py           程序入口与命令行参数（--screenshot / --self-test）
  ui/               主题、自绘控件、转写页、笔记页、设置弹窗（三标签页）、主窗口
assets/             应用图标、界面小图标、连接测试语音探针 asr_check_zh.wav（2 秒）
docs/screenshots/   9 张界面截图
docs/verification/  10 分钟真实云端识别测试报告 ten_minute_test.json
tests/              75 项单元测试与本地模拟 LLM 服务
  test_core.py
  mock_llm.py
tools/              云端长音频测试、界面自动化、设置流程测试、自检编排、截图、打包脚本
ScreenScribe.spec   PyInstaller 配置（仅收集 pyaudiowpatch 与 assets）
requirements.txt    运行依赖（numpy、PySide6-Essentials、PyAudioWPatch）
requirements-dev.txt 开发/打包依赖
THIRD_PARTY_NOTICES.md 第三方组件与许可说明
```

---

## 测试与验证

### 10 分钟音频真实云端识别测试（v2.0.0 云端引擎；v2.1.0 仅新增日志，未改变识别请求逻辑）

- **测试音频**：由 Windows SAPI（Microsoft Huihui Desktop）合成 38 段中文课程/技术/协作主题文本，组装为 **600.0 秒（恰好 10 分钟）** 16 kHz 单声道 WAV（约 557 秒语音 + 段落间静音 + 末尾静音）；参考文本 79 句。
- **测试方式**：`tools/cloud_audio_test.py` 将 WAV 按 40ms 块以 **1.0 倍速（真实时间轴）** 送入与界面相同的 `CloudStreamingEngine`（本地切段 + 真实云端 ASR），**不播放声音、不抢占焦点**；结束后等待全部语音段识别完成。
- **结果**（完整报告见 [docs/verification/ten_minute_test.json](docs/verification/ten_minute_test.json)）：

| 指标 | 结果 |
| --- | --- |
| 音频时长 / 实际耗时 | 600.0 秒 / 600.22 秒（真实时间轴，结束时无积压） |
| 云端请求次数 / 识别句数 | 79 次 / 80 句（参考文本 79 句） |
| 错误数 | 0 |
| 请求响应延迟（识别开始→首句返回） | 平均 0.817 秒；中位数 0.656 秒；最大 2.469 秒 |
| 字符相似度（去空白与标点后） | **0.9955**（参考 2011 字 / 识别 2011 字） |
| 时间戳 | 首句 0.20 秒，末句结束 586.36 秒；严格单调；最大句间重叠 0.0 秒；全部在音频范围内 |
| 检查项 | 10/10 通过，`RESULT: PASS` |

### 其他自动化验证

| 验证 | 结果 |
| --- | --- |
| 单元测试 `python -m unittest tests.test_core` | **75 项全部通过**（在原有 68 项基础上新增 7 项日志测试：日志文件位置与滚动归档、RedactFilter 密钥/令牌/内联音频脱敏、ASR 429→200 记录状态码/耗时/重试次数且不写响应文字与音频、ASR 401 致命错误不重试、网络错误重试耗尽、LLM 状态码/耗时/温度重试日志且不写提示词/转写原文/回复全文、引擎会话/分段元数据日志且不写转写句子） |
| 主界面流程 `tools/ui_qa.py`（离屏） | 真实回环播放 14 秒中文语音 → 真实云端识别 3 句带时间戳（最大结束 00:00:16）；随后用模拟 LLM 完成笔记生成、编辑自动保存、设置弹窗测试连接与双密钥 DPAPI 保存，全部通过 |
| 边界流程 `tools/ui_edge_qa.py`（离屏） | 重新生成确认/覆盖、取消保留旧笔记、报错与重试、新一轮确认、空会话丢弃、重启恢复、云端识别状态与设备刷新全部通过 |
| 云端识别设置 `tools/asr_settings_qa.py`（离屏） | 空 Key 提示 → 点开始自动打开「云端识别」页 → 点「测试识别」真实返回「大家好，欢迎收听。」（约 0.5 秒）→ 保存后自动开始聆听 → ASR Key 密文落盘可解密，全部通过 |
| 自定义提示词 `tools/prompt_qa.py`（离屏） | 入口直达提示词页、预设切换、改写自动切到自定义、保存后请求携带自定义提示词与边界规则、生成中显示提示词、页脚记录、恢复默认与重新生成，全部通过 |
| 打包 exe `--self-test`（6 项） | 配置加密、提示词模板、回环采集、**真实云端 ASR（14.32 秒探针 → 3 句，请求 2.17 秒）**、存档回读、模拟笔记 API 全部通过；`FileVersion` / `ProductVersion` 均为 2.1.0；从其他工作目录启动并截图成功 |
| 统一滚动日志实测 | 源码自检、界面主流程（真实回环+云端 ASR+模拟笔记 API）与打包 exe 自检/启动均在隔离目录生成 `config/logs/app.log`；日志包含 `asr_http status=200 elapsed_ms=… retry=…`、`asr_request_done attempts=… retries=…`、`llm_request_done … status=200 result=ok elapsed_ms=…`、`notes_generate_done … elapsed_ms=…`、`selftest_done`、`app_start`/`app_exit`；扫描确认不含 API Key、转写文字、`data:audio`/base64 与提示词全文 |
| 90 秒音频 2 倍速压力测试 | 14 次请求 / 14 句 / 0 错误，响应延迟平均 0.68 秒、最大 2.12 秒 |
| 依赖清单 | 在全新 Python 3.10 虚拟环境按 `requirements.txt` 安装（仅 numpy、PySide6-Essentials、PyAudioWPatch 及其依赖，已无 sherpa-onnx）并运行 6 项自检，全部通过（云端识别 14.32 秒 → 3 句，耗时 2.54 秒） |

### 开发辅助脚本

```powershell
# 单元测试
.\.venv\Scripts\python.exe -m unittest tests.test_core -v

# 10 分钟/长音频云端识别测试（需设置 DASHSCOPE_API_KEY；不播放声音）
$env:DASHSCOPE_API_KEY = "你的 ASR API Key"
.\.venv\Scripts\python.exe tools\cloud_audio_test.py --wav .\ten_min.wav --reference .\reference.txt --report .\report.json --speed 1.0

# 界面流程（会播放约 14 秒测试语音；需真实 ASR Key，以及脚本内置的本地模拟 LLM）
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe tools\ui_qa.py
.\.venv\Scripts\python.exe tools\asr_settings_qa.py
.\.venv\Scripts\python.exe tools\ui_edge_qa.py
.\.venv\Scripts\python.exe tools\prompt_qa.py

# 对打包后的 exe 做 6 项无界面自检
.\.venv\Scripts\python.exe tools\selftest_qa.py exe
```

命令行自检（窗口式 exe 无控制台输出，结果写入 JSON）：

```powershell
# 不显示窗口、不播放声音；有 ASR Key 时会真实请求一次云端识别（约 2 秒探针或 --self-test-audio 指定音频）
Start-Process -FilePath ".\ScreenScribe.exe" -Wait -ArgumentList @("--self-test", "$PWD\selftest_report.json")

# 追加指定音频的云端识别校验（16-bit PCM WAV，任意常见采样率/声道数会被转换到 16k 单声道）
Start-Process -FilePath ".\ScreenScribe.exe" -Wait -ArgumentList @("--self-test", "$PWD\selftest_report.json", "--self-test-audio", "C:\path\to\sample.wav")
```

---

## 验证情况与已知边界

### 已验证

- 云端 ASR 接口使用真实提供的 API Key 完成了 10 分钟音频（600 秒，79 次请求，0 错误，字符相似度 0.9955）与 14 秒回环界面流程测试；密钥未写入仓库、安装包或报告。
- 打包后的 v2.1.0 exe 通过 6 项自检（含真实云端识别）与启动截图验证，并从交付 zip 解压后再次复验；自检与启动生成的 `app.log` 已检查包含状态码、耗时、重试次数等事件且不含 Key、音频、转写文字。
- 笔记生成链路、长文分段与二次压缩、自定义提示词边界规则等通过本地模拟 OpenAI 兼容服务与单元测试验证。
- HTTP 401 / 403 / 404 / 429 / 5xx、400 空响应、超时、长连接复用等通过本地 HTTP 桩与真实接口探测验证。

### 未验证 / 注意事项

- **未用真实有效的「笔记生成 API Key」调用真实总结服务**：笔记总结、长文分段与提示词遵循度使用本地模拟 LLM 验证；首次使用请在「笔记 API」页点「测试连接」。
- **云端 ASR 依赖网络与第三方服务**：识别时音频会发送到你在「云端识别」页配置的接口；接口地址、模型名与计费规则由服务商决定，当前默认地址带有工作空间标识，如失效请在设置中更换。离线或接口故障时无法转写。
- **本版本不是逐字流式字幕**：识别以句为单位返回（停顿约 0.6 秒收句，实测响应约 0.3~2.5 秒）；连续说话超过 12 秒会被强制切段，跨段的半句可能分成两行，请以时间戳对齐原文。
- **中文/英文自动识别**：接口不接收语言参数，由模型自动判定；纯音乐、噪声或多人同时说话可能识别为空或出现错字。
- **未做说话人分离**：不会标注「谁在说话」，也不保存原始音频（仅上传切分后的片段用于识别，不落盘）。
- **打包 exe 的完整界面点击流程未用真实鼠标在打包产物上复验**：完整界面流程在源码离屏环境验证，打包 exe 通过启动截图与 `--self-test` 验证，两者使用同一套业务代码。
- **exe 未签名**：首次运行可能触发 Windows SmartScreen「已保护你的电脑」提示；确认来源后选择「更多信息 → 仍要运行」。
- **打包目录依赖**：必须保留 `_internal` 文件夹；仅复制 `ScreenScribe.exe` 无法运行。
- **历史会话兼容**：v1.x 本地模型产生的旧存档可正常打开，其转写 Markdown 标注为历史本地模型会话；新会话使用云端模型。

---

## 常见问题（FAQ）

**点击开始后弹出设置？**
说明还没有配置 ASR API Key。程序会自动打开「云端识别」页；填好 Key，点「测试识别」看到「连接成功：识别到…」后保存，就会继续开始聆听。也可以设置环境变量 `DASHSCOPE_API_KEY` 后重启程序。

**为什么句子要等一两秒才出现？**
云端识别以句为单位：检测到约 0.6 秒静音后收句并发送，实测响应平均约 0.8 秒（10 分钟测试）。这能换取更准确的句界与时间戳；本版本不提供逐字实时字幕。

**为什么仓库里没有 `.onnx` 或模型文件？**
v2.x 已改为云端语音识别，不再包含本地模型。程序只使用你在设置中填写的 ASR 接口与 Key。

**测试识别报 HTTP 401 / 404 / 429？**
401 检查 ASR Key 是否有效；404 检查接口地址与模型名；429 稍后重试或检查额度；界面底部会给出具体错误说明。

**识别结果里为什么偶尔有中英混排空格或数字差异？**
云端返回的是词级文本，程序会去掉中文词之间的多余空格；数字、英文缩写可能被归一化为不同写法，均属正常，可在左侧 Markdown 源稿中直接修改笔记。

**为什么停止聆听后要等几秒？**
停止后程序会把最后一段语音切出来并等待云端返回结果（最多 60 秒），确保不丢最后一句。

**日志在哪里？会记录我的音频或转写内容吗？**
日志在 `%APPDATA%\ScreenScribe\logs\app.log`（单文件 2 MiB，保留 5 个滚动归档），主界面左侧点「打开日志目录」即可；只记录状态码、耗时、重试次数、片段起止秒数、字符数、错误摘要等元数据，不记录 API Key、音频数据、转写全文、提示词全文或模型回复全文。

**可以完全离线使用吗？**
v2.x 的语音识别与笔记总结都依赖云端接口，不能离线识别。若需离线，请使用 v1.x 的本地模型版本（历史提交）。

---

## 第三方组件与许可

本项目采用 **Apache License 2.0**，见 [LICENSE](LICENSE)。云端语音识别由你在设置中配置的第三方服务提供，本项目不包含其模型权重；随程序/仓库包含的第三方组件（PySide6 / Qt、NumPy、PyAudioWPatch / PortAudio、PyInstaller 等）归各自权利人所有，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。如需对外再分发或商用，请先核对上游最新许可条款。

- 本程序不内置任何 API Key；ASR 与笔记 API Key 由你自行提供，并自行承担使用相应服务产生的费用与合规责任。
- 识别时音频片段会发送到你配置的 ASR 服务，生成笔记时转写文本会发送到你配置的笔记模型服务；转写、笔记与配置中除 Key 外的内容保存在本机。
