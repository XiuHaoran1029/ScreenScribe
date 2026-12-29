"""本地模拟 OpenAI 兼容服务，仅用于自动化测试，不访问外网。"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GOOD_NOTE = "# 人工智能在语音识别领域的应用\n\n## 概要\n本次课程围绕“人工智能在语音识别领域的应用”展开，从课程导入切入，介绍了语音识别技术的实际用途，并引导观众查看第一张幻灯片。内容属于导入与概览性质，尚未展开具体算法细节。\n\n## 核心要点\n- **课程主题**：今天的内容聚焦人工智能在语音识别领域的应用 [00:00:04]。\n- **课堂节奏**：开场先问候并说明课程主题，随后进入幻灯片讲解 [00:00:00]。\n- **观看提示**：讲师明确提示大家看屏幕上的第一张幻灯片 [00:00:10]。\n- **云端识别流程**：系统声音按句切分后发送到云端模型，识别结果与时间戳保存在本机。\n\n## 内容脉络\n### 开场问候 [00:00:00]\n讲师向大家问好，并欢迎收听今天的课程。\n\n### 主题引入 [00:00:04]\n讲师点明课程主题——人工智能在语音识别领域的应用，并开始引导课堂互动。\n\n### 幻灯片讲解 [00:00:10]\n讲师提示：“首先，请大家看屏幕上的第一张幻灯片。”随后进入具体内容。\n\n## 待办与疑问\n- 查看屏幕上展示的第一张幻灯片。\n- 转写中未提及课后作业或提交要求。\n\n## 关键术语\n- **语音识别**：把语音信号自动转换为文字的技术。\n- **qwen-audio-3.0-asr-flash**：本项目使用的云端语音识别模型，返回词级时间戳。\n- **时间戳**：标记每句话在录音中起止位置的时间信息。\n\n> 提示：以上内容依据带时间戳的转写稿整理，复习时建议对照原始转写。\n"

CHUNK_NOTE = """- 本段围绕人工智能与语音识别展开，强调本地轻量模型的应用价值。
- 讲师提示观看第一张幻灯片 [00:00:10]。
- 关键术语：语音识别、时间戳、云端 ASR。"""


class MockLLM:
    def __init__(self, delay: float = 0.0, api_key: str = "test-key-123"):
        self.delay = delay
        self.api_key = api_key
        self.requests: list[dict] = []
        self.fail_status: int | None = None
        self.empty_reply: bool = False
        self.reject_temperature: bool = False
        self.chunk_extra: str = ""
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def _send(self, code: int, obj: dict):
                data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8"))
                except Exception:
                    body = {}
                auth = self.headers.get("Authorization", "")
                outer.requests.append({"path": self.path, "auth": auth, "body": body})
                if outer.delay:
                    time.sleep(outer.delay)
                if outer.fail_status is not None:
                    self._send(outer.fail_status, {"error": {"message": "mock failure", "type": "mock"}})
                    return
                if auth != f"Bearer {outer.api_key}":
                    self._send(401, {"error": {"message": "invalid api key"}})
                    return
                if not self.path.endswith("/chat/completions"):
                    self._send(404, {"error": {"message": "not found"}})
                    return
                if outer.reject_temperature and "temperature" in body:
                    self._send(400, {"error": {"message": "temperature is not supported by this model"}})
                    return
                messages = body.get("messages") or []
                system = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
                user = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
                if "只回复四个字" in user:
                    content = "连接成功"
                elif ("段转写：" in user) or ("请进一步压缩要点" in user):
                    # 长文分段/压缩阶段：按用户消息前缀识别，自定义提示词不影响阶段判断
                    content = CHUNK_NOTE + "\n- 原始标记：" + str(len(user))
                    if outer.chunk_extra:
                        content += "\n" + outer.chunk_extra
                else:
                    content = GOOD_NOTE
                if outer.empty_reply:
                    content = ""
                self._send(200, {
                    "id": "chatcmpl-mock", "object": "chat.completion", "model": body.get("model", "mock"),
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                })

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def close(self):
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass
