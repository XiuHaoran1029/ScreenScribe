"""云端实时识别引擎：本地能量端点检测 + 云端 ASR（qwen-audio-3.0-asr-flash，WAV base64）。"""
from __future__ import annotations

import base64
import io
import http.client
import itertools
import json
import logging
import math
import queue
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .audio import AudioSource, CaptureThread
from .config import ASR_DEFAULT_ENDPOINT, ASR_DEFAULT_MODEL
from .logging_setup import get_logger, log_event
from .paths import asset_path

logger = get_logger("asr")
_SESSION_SEQ = itertools.count(1)


def _host_of(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url or "").hostname or ""
    except Exception:
        return ""


def _short_error(err, limit: int = 160) -> str:
    s = str(err or "").replace("\r", " ").replace("\n", " ").strip()
    return s if len(s) <= limit else s[: limit - 3] + "..."

ASR_SAMPLE_RATE = 16000
ASR_MODEL_SHORT = "qwen-audio-3.0-asr-flash"
SENTENCE_END_CHARS = "。！？!?；;…\n"
CLOSING_CHARS = "”’」』）)]】》\"'"
_EN_ABBREV = {"mr", "mrs", "ms", "dr", "prof", "st", "no", "vs", "etc", "e.g", "i.e", "u.s", "u.k", "a.m", "p.m"}


def _is_sentence_end(wtxt: str, punct: str) -> bool:
    s = (wtxt or "") + (punct or "")
    if any(ch in SENTENCE_END_CHARS for ch in s):
        return True
    if "." in (punct or ""):
        return True
    if (wtxt or "").endswith("."):
        base = wtxt.rstrip(".").strip().lower()
        return base not in _EN_ABBREV
    return False

@dataclass
class Sentence:
    start: float
    end: float
    text: str

    def to_dict(self) -> dict:
        return {"start": round(float(self.start), 3), "end": round(float(self.end), 3), "text": self.text}

    @classmethod
    def from_dict(cls, d: dict) -> "Sentence":
        return cls(float(d.get("start", 0.0)), float(d.get("end", 0.0)), str(d.get("text", "")))


@dataclass
class CloudAsrConfig:
    endpoint: str = ASR_DEFAULT_ENDPOINT
    api_key: str = ""
    model: str = ASR_DEFAULT_MODEL
    timeout: float = 15.0
    max_retries: int = 2


class AsrError(RuntimeError):
    """云端识别的一般错误（网络/限流/服务异常，可重试或提示后继续）。"""


class AsrFatalError(AsrError):
    """鉴权/接口/模型等致命错误：继续重试没有意义，应停止识别并提示检查设置。"""


class AsrNoSpeechError(AsrError):
    """该段音频没有可识别语音（接口返回 400 空响应）；属于正常情况，不提示错误。"""


# ============================================================================
# 文本与时间戳辅助
# ============================================================================
_TAG_RE = re.compile(r"<\|[^|]*\|>")
_HAS_WORD_RE = re.compile(r"[0-9A-Za-z\u3400-\u4dbf\u4e00-\u9fff]")
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def clean_text(text: str) -> str:
    if not text:
        return ""
    s = _TAG_RE.sub("", str(text))
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*\n\s*", " ", s).strip()
    # 云端词级结果可能在中文字词之间带空格：去掉汉字之间以及汉字标点旁的空格，保留中英混排空格
    s = re.sub(r"(?<=[\u3400-\u4dbf\u4e00-\u9fff]) +(?=[\u3400-\u4dbf\u4e00-\u9fff])", "", s)
    s = re.sub(r" +(?=[，。！？；：、）】》”’])", "", s)
    s = re.sub(r"(?<=[，。！？；：、（【《“‘]) +", "", s)
    s = re.sub(r"^[，,、；;：:。.\s]+", "", s)
    if not _HAS_WORD_RE.search(s):
        return ""
    return s


def format_timestamp(seconds: float, arrow: bool = False) -> str:
    try:
        s = max(0, int(round(float(seconds))))
    except Exception:
        s = 0
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}"


def _split_english_periods(chunk: str) -> list[str]:
    abbrev = {"mr", "mrs", "ms", "dr", "prof", "st", "no", "vs", "etc", "e.g", "i.e", "u.s", "u.k", "a.m", "p.m"}
    out = []
    start = 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9\"“([])", chunk):
        prev = chunk[:m.start()]
        words = re.findall(r"[A-Za-z.]+$", prev.strip())
        if words and words[-1].lower().rstrip(".") in abbrev:
            continue
        if m.start() - start < 2:
            continue
        out.append(chunk[start:m.start()].strip())
        start = m.end()
    tail = chunk[start:].strip()
    if tail:
        out.append(tail)
    return [x for x in out if x]


def split_sentences(text: str, start: float, end: float) -> list[Sentence]:
    """没有词级时间戳时的兜底：按句末标点/换行拆句，并按字数比例分配时间。"""
    s = clean_text(text)
    if not s:
        return []
    raw_parts: list[str] = []
    last = 0
    for m in re.finditer(r"[。！？!?；;…\n]+[”’」』）)]*", s):
        piece = s[last:m.end()].strip()
        if piece:
            raw_parts.append(piece)
        last = m.end()
    rest = s[last:].strip()
    if rest:
        raw_parts.append(rest)
    parts: list[str] = []
    for piece in raw_parts:
        if _CJK_RE.search(piece):
            parts.append(piece)
        else:
            parts.extend(_split_english_periods(piece))
    parts = [p.strip() for p in parts if clean_text(p)]
    if not parts:
        return []
    if len(parts) == 1:
        return [Sentence(float(start), max(float(start), float(end)), parts[0])]
    total_chars = sum(max(1, len(re.sub(r"\s", "", p))) for p in parts)
    dur = max(0.0, float(end) - float(start))
    cur = float(start)
    acc = 0.0
    result: list[Sentence] = []
    for i, p in enumerate(parts):
        w = max(1, len(re.sub(r"\s", "", p)))
        acc += w
        seg_end = float(end) if i == len(parts) - 1 else float(start) + dur * (acc / total_chars)
        result.append(Sentence(round(cur, 3), round(max(cur, seg_end), 3), p))
        cur = seg_end
    return result


def resample_to_16k(mono: np.ndarray, src_rate: int) -> np.ndarray:
    if mono is None or len(mono) == 0:
        return np.zeros(0, dtype=np.float32)
    if int(src_rate) == ASR_SAMPLE_RATE:
        return np.ascontiguousarray(mono, dtype=np.float32)
    n = max(1, int(round(len(mono) * ASR_SAMPLE_RATE / float(src_rate))))
    src_pos = np.arange(len(mono), dtype=np.float64)
    dst_pos = np.linspace(0.0, len(mono) - 1, n, endpoint=True)
    return np.interp(dst_pos, src_pos, mono).astype(np.float32)


# ============================================================================
# WAV 构建与云端接口
# ============================================================================
def wav_bytes_from_pcm16(pcm: np.ndarray, sample_rate: int = ASR_SAMPLE_RATE) -> bytes:
    data = np.ascontiguousarray(np.asarray(pcm, dtype="<i2")).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sample_rate))
        w.writeframes(data)
    return buf.getvalue()


def wav_bytes_from_float(samples: np.ndarray, sample_rate: int = ASR_SAMPLE_RATE) -> bytes:
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    pcm = np.clip(arr * 32768.0, -32768.0, 32767.0).astype("<i2")
    return wav_bytes_from_pcm16(pcm, sample_rate)


def _wav_duration_s(wav_bytes: bytes) -> float:
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as w:
            sr = w.getframerate() or ASR_SAMPLE_RATE
            return w.getnframes() / float(sr)
    except Exception:
        return 0.0


def _redact(text: str, secret: str) -> str:
    s = str(text or "")
    if secret:
        s = s.replace(secret, "***")
    return s


def _parse_error(raw: str) -> tuple[str, str, str]:
    """返回 (code, message, request_id)。"""
    raw = (raw or "").strip()
    if not raw:
        return "", "", ""
    try:
        obj = json.loads(raw)
    except Exception:
        return "", " ".join(raw.split())[:240], ""
    if not isinstance(obj, dict):
        return "", str(obj)[:240], ""
    code = str(obj.get("code") or "")
    request_id = str(obj.get("request_id") or "")
    msg = obj.get("message") or obj.get("msg") or ""
    err = obj.get("error")
    if not msg and isinstance(err, dict):
        msg = err.get("message") or err.get("code") or ""
        code = code or str(err.get("code") or "")
    elif not msg and isinstance(err, str):
        msg = err
    if not code and isinstance(obj.get("output"), dict):
        code = str(obj["output"].get("code") or "")
        msg = msg or obj["output"].get("message") or ""
    return code, str(msg or "").strip(), request_id


_conn_local = threading.local()


def _close_thread_conn() -> None:
    conn = getattr(_conn_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    _conn_local.conn = None
    _conn_local.key = None


def _endpoint_conn(endpoint: str, timeout: float):
    parts = urllib.parse.urlsplit(endpoint)
    scheme = (parts.scheme or "").lower()
    host = parts.hostname or ""
    port = parts.port or (443 if scheme == "https" else 80)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    key = (scheme, host, int(port), float(timeout))
    conn = getattr(_conn_local, "conn", None)
    if conn is None or getattr(_conn_local, "key", None) != key:
        _close_thread_conn()
        if scheme == "https":
            conn = http.client.HTTPSConnection(host, int(port), timeout=float(timeout), context=ssl.create_default_context())
        else:
            conn = http.client.HTTPConnection(host, int(port), timeout=float(timeout))
        _conn_local.conn = conn
        _conn_local.key = key
    return conn, path


def _http_post_raw(endpoint: str, body: bytes, headers: dict, timeout: float) -> tuple[int, dict, str]:
    """复用每线程的 HTTP(S) 长连接；空闲连接被服务端关闭时自动重建并重试一次。

    实测每次新建 TLS 连接偶发 20~43 秒卡顿，长连接可把连续识别请求稳定在 0.3~1.7 秒。
    """
    last_exc: Exception | None = None
    for attempt in range(2):
        conn, path = _endpoint_conn(endpoint, timeout)
        try:
            conn.request("POST", path, body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8", errors="replace")
            hdrs = {str(k).lower(): v for k, v in resp.getheaders()}
            if str(hdrs.get("connection", "")).lower() == "close":
                _close_thread_conn()
            return int(resp.status), hdrs, raw
        except (http.client.HTTPException, ConnectionError, OSError) as e:
            last_exc = e
            _close_thread_conn()
            if isinstance(e, (socket.timeout, TimeoutError, ssl.SSLError, socket.gaierror)) or attempt == 1:
                raise
        except Exception:
            _close_thread_conn()
            raise
    if last_exc is not None:
        raise last_exc
    raise AsrError("云端识别请求失败")


def _post_asr(cfg: CloudAsrConfig, wav_bytes: bytes, *, log_ctx: dict | None = None,
               attempt: int = 1, max_attempts: int = 1) -> tuple[dict, float]:
    """单次请求云端识别；按 HTTP 状态与错误体抛出不同异常，并记录状态码/耗时/重试元数据。"""
    endpoint = (cfg.endpoint or "").strip()
    key = (cfg.api_key or "").strip()
    model = (cfg.model or "").strip()
    ctx = dict(log_ctx or {})
    base_fields = dict(ctx, attempt=attempt, max_attempts=max_attempts, retry=attempt - 1)

    def log_http(level: int, status, result: str, elapsed_ms: float | None = None, error: str | None = None):
        log_event(logger, level, "asr_http", **base_fields, status=status, result=result,
                  elapsed_ms=round(elapsed_ms, 1) if elapsed_ms is not None else None,
                  error=_short_error(error) if error else None)

    if not endpoint.startswith(("http://", "https://")):
        log_event(logger, logging.ERROR, "asr_config_error", **ctx, reason="invalid_endpoint")
        raise AsrFatalError("云端识别接口地址需以 https:// 或 http:// 开头，请在设置 → 云端识别中检查")
    if not key:
        log_event(logger, logging.ERROR, "asr_config_error", **ctx, reason="missing_api_key")
        raise AsrFatalError("未配置云端语音识别 API Key，请在设置 → 云端识别中填写")
    if not model:
        log_event(logger, logging.ERROR, "asr_config_error", **ctx, reason="missing_model")
        raise AsrFatalError("未配置云端语音识别模型名称，请在设置 → 云端识别中填写")
    audio_uri = "data:audio/wav;base64," + base64.b64encode(wav_bytes).decode("ascii")
    payload = {
        "model": model,
        "input": {"messages": [{"role": "user", "content": [{"type": "input_audio", "input_audio": {"data": audio_uri}}]}]},
        "parameters": {"format": "wav", "sample_rate": "16000"},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "X-DashScope-SSE": "disable",
        "Accept": "application/json",
        "Connection": "keep-alive",
        "User-Agent": "ScreenScribe/2.1",
    }
    t0 = time.perf_counter()
    try:
        status, _resp_headers, raw = _http_post_raw(endpoint, body, headers, float(cfg.timeout))
    except (socket.timeout, TimeoutError):
        log_http(logging.WARNING, "timeout", "transport_error", (time.perf_counter() - t0) * 1000.0, "请求超时")
        raise AsrError("云端识别请求超时，请检查网络后重试") from None
    except ssl.SSLError as e:
        detail = _redact(str(e), key)[:200]
        log_http(logging.WARNING, "tls_error", "transport_error", (time.perf_counter() - t0) * 1000.0, detail)
        raise AsrError(f"云端识别 TLS/证书校验失败：{detail}") from None
    except Exception as e:
        detail = _redact(str(e), key)[:200]
        log_http(logging.WARNING, "network_error", "transport_error", (time.perf_counter() - t0) * 1000.0, detail)
        raise AsrError(f"无法连接云端识别服务：{detail}") from None
    elapsed = time.perf_counter() - t0
    http = int(status or 200)
    if http >= 400:
        code, msg, rid = _parse_error(raw)
        msg = _redact(msg, key)[:240]
        suffix = f"（request_id: {rid}）" if rid else ""
        err_text = f"HTTP {http} {code + ' ' if code else ''}{msg}".strip()
        if http == 400:
            low = (msg + " " + code).lower()
            if not code and not msg:
                log_http(logging.INFO, 400, "no_speech", elapsed * 1000.0)
                raise AsrNoSpeechError("该段音频未检测到可识别语音（HTTP 400 空响应）")
            if any(k in low for k in ("no speech", "no valid", "silence", "empty", "too short", "audio duration", "no audio")):
                log_http(logging.INFO, 400, "no_speech", elapsed * 1000.0, err_text)
                raise AsrNoSpeechError(f"该段音频未检测到可识别语音：{msg or code}")
            log_http(logging.WARNING, 400, "error", elapsed * 1000.0, err_text)
            raise AsrError(f"云端识别未接受该段音频（HTTP 400）：{msg or code}{suffix}")
        if http == 401:
            log_http(logging.ERROR, 401, "fatal", elapsed * 1000.0, err_text)
            raise AsrFatalError("云端语音识别 API Key 无效（HTTP 401）。请在设置 → 云端识别中检查密钥。")
        if http == 403:
            log_http(logging.ERROR, 403, "fatal", elapsed * 1000.0, err_text)
            raise AsrFatalError(f"云端语音识别没有访问权限（HTTP 403）：{msg or 'AccessDenied'}{suffix}")
        if http == 404:
            log_http(logging.ERROR, 404, "fatal", elapsed * 1000.0, err_text)
            raise AsrFatalError(f"云端识别接口地址或模型不存在（HTTP 404）：{msg or 'NotFound'}{suffix}")
        if http == 429:
            log_http(logging.WARNING, 429, "retryable", elapsed * 1000.0, err_text)
            raise AsrError(f"云端识别请求过于频繁或额度不足（HTTP 429）：{msg or 'TooManyRequests'}{suffix}")
        if 500 <= http <= 599:
            log_http(logging.WARNING, http, "retryable", elapsed * 1000.0, err_text)
            raise AsrError(f"云端识别服务暂时不可用（HTTP {http}）：{msg or 'ServerError'}{suffix}")
        log_http(logging.ERROR, http, "error", elapsed * 1000.0, err_text)
        raise AsrError(f"云端识别请求失败（HTTP {http}）：{msg or code or '未知错误'}{suffix}")
    try:
        obj = json.loads(raw)
    except Exception:
        log_http(logging.WARNING, http, "invalid_response", elapsed * 1000.0, "返回不是有效 JSON")
        raise AsrError("云端识别返回的不是有效 JSON") from None
    if not isinstance(obj, dict):
        log_http(logging.WARNING, http, "invalid_response", elapsed * 1000.0, "返回不是 JSON 对象")
        raise AsrError("云端识别返回格式异常")
    has_text = bool(obj.get("text")) or bool((obj.get("output") or {}).get("text") if isinstance(obj.get("output"), dict) else False)
    if obj.get("code") and not obj.get("output") and not has_text:
        code = str(obj.get("code") or "")
        msg = _redact(str(obj.get("message") or ""), key)[:240]
        if code.lower() in ("invalidapikey", "accessdenied"):
            log_http(logging.ERROR, http, "fatal", elapsed * 1000.0, f"{code} {msg}")
            raise AsrFatalError(f"云端语音识别 API Key 无效：{msg or code}")
        log_http(logging.WARNING, http, "service_error", elapsed * 1000.0, f"{code} {msg}")
        raise AsrError(f"云端识别返回错误：{msg or code}")
    log_http(logging.INFO, 200, "ok", elapsed * 1000.0)
    return obj, elapsed


def _request_asr(cfg: CloudAsrConfig, wav_bytes: bytes, *, log_ctx: dict | None = None) -> tuple[dict, float]:
    """带重试的请求：仅对网络/限流/5xx 等一般错误重试，401/404 等致命错误不重试。"""
    attempts = max(0, int(cfg.max_retries)) + 1
    ctx = dict(log_ctx or {})
    last: AsrError | None = None
    total_t0 = time.perf_counter()

    def total_ms() -> float:
        return round((time.perf_counter() - total_t0) * 1000.0, 1)

    for i in range(attempts):
        try:
            obj, elapsed = _post_asr(cfg, wav_bytes, log_ctx=ctx, attempt=i + 1, max_attempts=attempts)
            log_event(logger, logging.INFO, "asr_request_done", **ctx, attempts=i + 1, retries=i,
                      status=200, total_elapsed_ms=total_ms())
            return obj, elapsed
        except AsrNoSpeechError as e:
            log_event(logger, logging.INFO, "asr_request_done", **ctx, attempts=i + 1, retries=i,
                      status=400, result="no_speech", total_elapsed_ms=total_ms())
            raise
        except AsrFatalError as e:
            log_event(logger, logging.ERROR, "asr_request_failed", **ctx, attempts=i + 1, retries=i,
                      result="fatal", total_elapsed_ms=total_ms(), error=_short_error(e))
            raise
        except AsrError as e:
            last = e
            if i + 1 < attempts:
                delay = min(4.0, 0.8 * (2 ** i))
                log_event(logger, logging.WARNING, "asr_retry", **ctx, attempt=i + 1, retries=i + 1,
                          next_attempt=i + 2, max_attempts=attempts, sleep_ms=round(delay * 1000),
                          error=_short_error(e))
                time.sleep(delay)
    assert last is not None
    log_event(logger, logging.ERROR, "asr_request_failed", **ctx, attempts=attempts, retries=attempts - 1,
              result="error", total_elapsed_ms=total_ms(), error=_short_error(last))
    raise last


def _to_ms(value) -> int | None:
    try:
        f = float(value)
    except Exception:
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return max(0, int(round(f)))


def _extract_output(obj: dict) -> tuple[dict, dict, str]:
    """兼容 {'sentence':..,'output':{...}} 与 {'output': {...}} 两种返回结构。"""
    out = obj.get("output") if isinstance(obj.get("output"), dict) else obj
    sent = out.get("sentence") if isinstance(out.get("sentence"), dict) else {}
    if not sent and isinstance(obj.get("sentence"), dict):
        sent = obj["sentence"]
    text = str(out.get("text") or obj.get("text") or sent.get("text") or "")
    return out, sent, text


def parse_asr_response(obj: dict, offset_s: float = 0.0, audio_duration_s: float = 0.0) -> list[Sentence]:
    """把云端返回解析为句级 Sentence：优先用 words 的词级时间戳与标点，缺失时按标点/字数兜底。"""
    if not isinstance(obj, dict):
        return []
    out, sent, full_text = _extract_output(obj)
    words = sent.get("words") if isinstance(sent.get("words"), list) else []

    def make(start_ms, end_ms, text, last_end_ms=None) -> Sentence | None:
        t = clean_text(text)
        if not t:
            return None
        if start_ms is None:
            start_ms = last_end_ms if last_end_ms is not None else 0
        if end_ms is None or end_ms <= start_ms:
            end_ms = start_ms + max(150, min(3000, int(len(t) * 180)))
        s = offset_s + start_ms / 1000.0
        e = offset_s + end_ms / 1000.0
        if audio_duration_s and audio_duration_s > 0:
            s = min(s, offset_s + max(0.0, audio_duration_s - 0.05))
            e = min(e, offset_s + audio_duration_s + 0.25)
        if e <= s:
            e = s + 0.2
        return Sentence(round(s, 3), round(e, 3), t)

    segments: list[Sentence] = []
    if words:
        cur = ""
        cur_start: int | None = None
        cur_end: int | None = None
        last_end: int | None = None
        i = 0
        n = len(words)

        def flush():
            nonlocal cur, cur_start, cur_end, last_end
            if cur.strip():
                s = make(cur_start, cur_end, cur, last_end)
                if s is not None:
                    segments.append(s)
            if cur_end is not None:
                last_end = cur_end
            cur = ""
            cur_start = None
            cur_end = None

        while i < n:
            w = words[i]
            i += 1
            if not isinstance(w, dict):
                continue
            wtxt = str(w.get("text") or "")
            punct = str(w.get("punctuation") or "")
            if not wtxt and not punct:
                continue
            b = _to_ms(w.get("begin_time"))
            e = _to_ms(w.get("end_time"))
            if cur_start is None:
                cur_start = b
            # 英文/数字词之间自动补空格（中文词之间不补），避免 "Helloworld" 这类拼接
            if cur and wtxt and cur[-1].isascii() and cur[-1].isalnum() and wtxt[0].isascii() and wtxt[0].isalnum():
                cur += " "
            cur += wtxt + punct
            if e is not None and (cur_end is None or e > cur_end):
                cur_end = e
            elif b is not None and cur_end is None:
                cur_end = b
            if _is_sentence_end(wtxt, punct):
                # 把紧随句末标点的右引号/右括号并入当前句，避免产生只有引号的句子
                while i < n:
                    nw = words[i]
                    if not isinstance(nw, dict):
                        break
                    nt = str(nw.get("text") or "").strip()
                    np_ = str(nw.get("punctuation") or "").strip()
                    is_closer = (nt == "" and np_ and all(ch in CLOSING_CHARS for ch in np_)) or (
                        nt and not np_ and all(ch in CLOSING_CHARS for ch in nt)
                    )
                    if not is_closer:
                        break
                    cur += nt + np_
                    e2 = _to_ms(nw.get("end_time"))
                    if e2 is not None and (cur_end is None or e2 > cur_end):
                        cur_end = e2
                    i += 1
                flush()
        flush()

    if not segments:
        cleaned = clean_text(full_text)
        if cleaned:
            b = _to_ms(sent.get("begin_time"))
            e = _to_ms(sent.get("end_time"))
            if b is None:
                b = 0
            if e is None or e <= b:
                e = int(round((audio_duration_s or 0.0) * 1000)) or (b + max(800, len(cleaned) * 180))
            base_start = offset_s + b / 1000.0
            base_end = offset_s + max(b + 100, e) / 1000.0
            segments = split_sentences(cleaned, base_start, base_end)

    if not segments:
        return []
    # 过滤空文本并保证起止合法
    out_segments: list[Sentence] = []
    for s in segments:
        if not s.text.strip():
            continue
        if s.end <= s.start:
            s = Sentence(s.start, s.start + 0.2, s.text)
        out_segments.append(s)
    return out_segments


def recognize_wav_bytes(cfg: CloudAsrConfig, wav_bytes: bytes, offset_s: float = 0.0,
                        duration_s: float | None = None,
                        log_ctx: dict | None = None) -> tuple[list[Sentence], float]:
    """识别一段 WAV（16 kHz 单声道 PCM16），返回 (句级 Sentence 列表, 请求耗时秒)。

    log_ctx 只放安全元数据（purpose / seg_start / seg_end / audio_ms 等），绝不放音频或文字。
    """
    dur = float(duration_s) if duration_s is not None else _wav_duration_s(wav_bytes)
    ctx = {"purpose": "asr"}
    if log_ctx:
        ctx.update(log_ctx)
    ctx.setdefault("audio_ms", round(dur * 1000.0, 1))
    ctx.setdefault("seg_start", round(float(offset_s), 2))
    obj, elapsed = _request_asr(cfg, wav_bytes, log_ctx=ctx)
    sentences = parse_asr_response(obj, offset_s=offset_s, audio_duration_s=dur)
    log_event(logger, logging.INFO, "asr_result", **ctx, sentences=len(sentences),
              text_chars=sum(len(s.text) for s in sentences))
    return sentences, elapsed


def recognize_samples(cfg: CloudAsrConfig, samples: np.ndarray, offset_s: float = 0.0,
                      sample_rate: int = ASR_SAMPLE_RATE) -> tuple[list[Sentence], float]:
    x = resample_to_16k(np.asarray(samples, dtype=np.float32), sample_rate) if sample_rate != ASR_SAMPLE_RATE else np.asarray(samples, dtype=np.float32)
    wav = wav_bytes_from_float(x, ASR_SAMPLE_RATE)
    return recognize_wav_bytes(cfg, wav, offset_s=offset_s, duration_s=len(x) / float(ASR_SAMPLE_RATE))


def test_asr_connection(cfg: CloudAsrConfig) -> dict:
    """用随程序附带的 2 秒中文语音探针验证地址、Key、模型与返回解析。"""
    probe = asset_path("asr_check_zh.wav")
    if not probe.is_file():
        raise AsrError("缺少连接测试音频 assets/asr_check_zh.wav")
    wav = probe.read_bytes()
    test_cfg = CloudAsrConfig(endpoint=cfg.endpoint, api_key=cfg.api_key, model=cfg.model,
                              timeout=min(float(cfg.timeout or 20.0), 20.0), max_retries=1)
    sentences, elapsed = recognize_wav_bytes(test_cfg, wav, log_ctx={"purpose": "asr_test", "probe": True})
    text = "".join(s.text for s in sentences).strip()
    if not text:
        raise AsrError("接口已响应，但测试语音没有识别出文字，请检查模型或音频格式")
    return {"text": text, "sentences": len(sentences), "elapsed": round(elapsed, 3), "model": test_cfg.model}


# ============================================================================
# 本地能量端点检测（不依赖本地模型）
# ============================================================================
@dataclass
class AudioSegment:
    start_sample: int
    end_sample: int
    samples: np.ndarray
    reason: str = "silence"

    @property
    def start_s(self) -> float:
        return self.start_sample / float(ASR_SAMPLE_RATE)

    @property
    def end_s(self) -> float:
        return self.end_sample / float(ASR_SAMPLE_RATE)

    @property
    def duration_s(self) -> float:
        return self.samples.size / float(ASR_SAMPLE_RATE)


class EnergySegmenter:
    """轻量自适应能量 VAD：40ms 帧、80ms 触发、约 0.6s 静音收句、最长约 12s 强制切分。

    用于把连续的系统/麦克风音频切成适合云端识别的短句段；不加载任何本地模型。
    """

    def __init__(self, sample_rate: int = ASR_SAMPLE_RATE, frame_ms: float = 40.0,
                 start_threshold: float = 0.005, noise_gain: float = 2.5, noise_add: float = 0.002,
                 end_silence_s: float = 0.60, min_speech_s: float = 0.35, max_segment_s: float = 12.0,
                 pre_roll_s: float = 0.20, tail_keep_s: float = 0.20):
        self.sample_rate = int(sample_rate)
        self.frame_len = max(1, int(round(self.sample_rate * frame_ms / 1000.0)))
        self.frame_s = self.frame_len / float(self.sample_rate)
        self.start_threshold = float(start_threshold)
        self.noise_gain = float(noise_gain)
        self.noise_add = float(noise_add)
        self.pre_frames = max(1, int(round(pre_roll_s / self.frame_s)))
        self.tail_frames = max(0, int(round(tail_keep_s / self.frame_s)))
        self.end_silence_frames = max(1, int(math.ceil(end_silence_s / self.frame_s - 1e-9)))
        self.min_voiced_frames = max(1, int(math.ceil(min_speech_s / self.frame_s - 1e-9)))
        self.max_frames = max(1, int(round(max_segment_s / self.frame_s)))
        self._noise_floor = 0.0
        self._pending = np.zeros(0, dtype=np.float32)
        self._next_frame = 0
        self._pre_roll: deque[tuple[int, np.ndarray]] = deque(maxlen=self.pre_frames)
        self._in_speech = False
        self._frames: list[np.ndarray] = []
        self._seg_start_frame = 0
        self._voiced = 0
        self._last_voiced_idx = -1
        self._silence_run = 0
        self.total_samples = 0

    @property
    def speech_active(self) -> bool:
        return self._in_speech

    def threshold(self) -> float:
        return max(self.start_threshold, self._noise_floor * self.noise_gain + self.noise_add)

    def feed(self, samples: np.ndarray) -> list[AudioSegment]:
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if arr.size == 0:
            return []
        self.total_samples += int(arr.size)
        data = np.concatenate((self._pending, arr)) if self._pending.size else arr
        n_frames = data.size // self.frame_len
        out: list[AudioSegment] = []
        for k in range(n_frames):
            frame = np.ascontiguousarray(data[k * self.frame_len:(k + 1) * self.frame_len])
            fidx = self._next_frame + k
            rms = float(np.sqrt(np.mean(np.square(frame, dtype=np.float64))))
            seg = self._step(frame, fidx, rms)
            if seg is not None:
                out.append(seg)
        self._next_frame += n_frames
        used = n_frames * self.frame_len
        self._pending = np.ascontiguousarray(data[used:]) if used < data.size else np.zeros(0, dtype=np.float32)
        return out

    def _step(self, frame: np.ndarray, fidx: int, rms: float) -> AudioSegment | None:
        loud = rms > self.threshold()
        if not self._in_speech:
            if not loud:
                self._noise_floor = 0.97 * self._noise_floor + 0.03 * rms
                self._pre_roll.append((fidx, frame))
                return None
            pre = list(self._pre_roll)
            self._pre_roll.clear()
            self._in_speech = True
            self._frames = [f for _, f in pre] + [frame]
            self._seg_start_frame = pre[0][0] if pre else fidx
            self._voiced = 1
            self._last_voiced_idx = len(self._frames) - 1
            self._silence_run = 0
            return None

        self._frames.append(frame)
        if loud:
            self._voiced += 1
            self._last_voiced_idx = len(self._frames) - 1
            self._silence_run = 0
        else:
            self._silence_run += 1

        if self._silence_run >= self.end_silence_frames:
            seg = self._finalize("silence")
            self._reset_speech()
            return seg
        if len(self._frames) >= self.max_frames:
            seg = self._finalize("max")
            if loud:
                # 连续说话：从下一帧开始新段，不重复当前帧
                self._frames = []
                self._seg_start_frame = fidx + 1
                self._voiced = 0
                self._last_voiced_idx = -1
                self._silence_run = 0
            else:
                self._reset_speech(keep_quiet=(fidx, frame))
            return seg
        return None

    def _finalize(self, reason: str) -> AudioSegment | None:
        if self._last_voiced_idx < 0 or self._voiced < self.min_voiced_frames:
            return None
        end_idx = min(len(self._frames), self._last_voiced_idx + 1 + self.tail_frames)
        if end_idx <= 0:
            return None
        samples = np.ascontiguousarray(np.concatenate(self._frames[:end_idx]).astype(np.float32, copy=False))
        start_sample = self._seg_start_frame * self.frame_len
        return AudioSegment(start_sample, start_sample + int(samples.size), samples, reason)

    def _reset_speech(self, keep_quiet: tuple[int, np.ndarray] | None = None):
        self._in_speech = False
        self._frames = []
        self._voiced = 0
        self._last_voiced_idx = -1
        self._silence_run = 0
        self._pre_roll.clear()
        if keep_quiet is not None:
            self._pre_roll.append(keep_quiet)

    def flush(self) -> list[AudioSegment]:
        seg = self._finalize("flush") if (self._in_speech and self._frames) else None
        self._reset_speech()
        return [seg] if seg is not None else []


def segment_audio(samples: np.ndarray, **kwargs) -> list[AudioSegment]:
    seg = EnergySegmenter(**kwargs)
    out = seg.feed(samples)
    out.extend(seg.flush())
    return out


# ============================================================================
# 流式引擎：采集线程 → 端点检测线程 → 云端识别线程
# ============================================================================
class CloudStreamingEngine:
    """一次“开始 → 停止”的云端识别会话。

    事件通过 emit(name, payload) 回调发出（在工作线程中调用）：
      started / clock / level / speech / recognizing / partial_clear /
      sentence(Sentence) / error(str) / stopped
    """

    def __init__(self, endpoint: str = ASR_DEFAULT_ENDPOINT, api_key: str = "", model: str = ASR_DEFAULT_MODEL,
                 emit: Callable | None = None, capture_factory: Callable | None = None,
                 recognizer: Callable[[AudioSegment], list[Sentence]] | None = None,
                 max_segment_s: float = 12.0, end_silence_s: float = 0.60, min_speech_s: float = 0.35,
                 request_timeout: float = 15.0, max_retries: int = 2):
        self.endpoint = (endpoint or "").strip()
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip() or ASR_DEFAULT_MODEL
        self._emit_fn = emit or (lambda name, payload=None: None)
        self._capture_factory = capture_factory or (lambda source, on_chunk, on_error: CaptureThread(source, on_chunk, on_error))
        self._recognizer = recognizer or self._default_recognize
        self._seg_kwargs = dict(max_segment_s=float(max_segment_s), end_silence_s=float(end_silence_s), min_speech_s=float(min_speech_s))
        self.request_timeout = float(request_timeout)
        self.max_retries = int(max_retries)

        self._lock = threading.Lock()
        self._active = False
        self._fatal = False
        self._stop_event: threading.Event | None = None
        self._audio_queue: queue.Queue | None = None
        self._seg_queue: queue.Queue | None = None
        self._capture = None
        self._audio_thread: threading.Thread | None = None
        self._recog_thread: threading.Thread | None = None
        self._audio_stop_signalled = False
        self._total_seconds = 0.0
        self._sentence_count = 0
        self._error_count = 0
        self._request_count = 0
        self._session_id = 0

    # ---------- events ----------
    def _emit(self, name: str, payload=None):
        try:
            self._emit_fn(name, payload)
        except Exception:
            pass

    @property
    def active(self) -> bool:
        return self._active

    @property
    def pending_segments(self) -> int:
        q = self._seg_queue
        return q.qsize() if q is not None else 0

    # ---------- lifecycle ----------
    def start(self, source: AudioSource | None) -> None:
        if not self.endpoint.startswith(("http://", "https://")):
            log_event(logger, logging.ERROR, "session_start_failed", reason="invalid_endpoint")
            raise RuntimeError("云端识别接口地址无效，请在设置 → 云端识别中检查")
        if not self.api_key:
            log_event(logger, logging.ERROR, "session_start_failed", reason="missing_api_key")
            raise RuntimeError("未配置云端识别 API Key，请在设置 → 云端识别中填写")
        with self._lock:
            if self._active:
                return
            self._active = True
            self._fatal = False
            self._audio_stop_signalled = False
            self._total_seconds = 0.0
            self._sentence_count = 0
            self._error_count = 0
            self._request_count = 0
            self._session_id = next(_SESSION_SEQ)
            self._stop_event = threading.Event()
            self._audio_queue = queue.Queue()
            self._seg_queue = queue.Queue()
            self._capture = self._capture_factory(source, self._on_chunk, self._on_capture_error)
            self._audio_thread = threading.Thread(target=self._audio_worker, name="asr-segmenter", daemon=True)
            self._recog_thread = threading.Thread(target=self._recog_worker, name="asr-cloud", daemon=True)
            self._audio_thread.start()
            self._recog_thread.start()
            self._capture.start()
        log_event(logger, logging.INFO, "session_start", session=self._session_id, model=self.model,
                  endpoint_host=_host_of(self.endpoint), source=(source.label if source is not None else "-"),
                  max_segment_s=self._seg_kwargs.get("max_segment_s"), max_retries=self.max_retries)
        self._emit("started", {"model": self.model, "endpoint": self.endpoint})

    def _on_chunk(self, mono: np.ndarray, rate: int) -> None:
        q = self._audio_queue
        if q is not None and self._stop_event is not None and not self._stop_event.is_set() and not self._fatal:
            q.put((mono, rate))

    def _on_capture_error(self, message: str) -> None:
        self._error_count += 1
        log_event(logger, logging.ERROR, "capture_error", session=self._session_id, error=_short_error(message))
        self._emit("error", message)
        self._signal_audio_stop()

    def _signal_audio_stop(self) -> None:
        with self._lock:
            if self._audio_stop_signalled or self._audio_queue is None:
                return
            self._audio_stop_signalled = True
            self._audio_queue.put(None)

    def stop(self, timeout: float = 45.0) -> None:
        """停止采集，冲刷最后一个语音段，并等待剩余云端识别完成。"""
        t0 = time.monotonic()
        with self._lock:
            if not self._active:
                return
            stop_event = self._stop_event
            cap = self._capture
            audio_thread = self._audio_thread
            recog_thread = self._recog_thread
            session_id = self._session_id
            pending = self._seg_queue.qsize() if self._seg_queue is not None else 0
        log_event(logger, logging.INFO, "session_stop_requested", session=session_id, pending_segments=pending)
        if stop_event is not None:
            stop_event.set()
        if cap is not None:
            cap.stop()
            cap.join(timeout=2.5)
        self._signal_audio_stop()
        if audio_thread is not None and audio_thread is not threading.current_thread():
            audio_thread.join(timeout=min(8.0, max(1.0, timeout - (time.monotonic() - t0))))
        if recog_thread is not None and recog_thread is not threading.current_thread():
            remaining = max(0.1, timeout - (time.monotonic() - t0))
            recog_thread.join(timeout=remaining)

    # ---------- recognizer ----------
    def _default_recognize(self, seg: AudioSegment) -> list[Sentence]:
        cfg = CloudAsrConfig(endpoint=self.endpoint, api_key=self.api_key, model=self.model,
                             timeout=self.request_timeout, max_retries=self.max_retries)
        wav = wav_bytes_from_float(seg.samples, ASR_SAMPLE_RATE)
        sentences, _elapsed = recognize_wav_bytes(
            cfg, wav, offset_s=seg.start_s, duration_s=seg.duration_s,
            log_ctx={"purpose": "segment", "session": self._session_id,
                     "seg_start": round(seg.start_s, 2), "seg_end": round(seg.end_s, 2)},
        )
        return sentences

    # ---------- workers ----------
    def _log_segment_detected(self, seg: AudioSegment):
        log_event(logger, logging.INFO, "segment_detected", session=self._session_id,
                  seg_start=round(seg.start_s, 2), seg_end=round(seg.end_s, 2),
                  duration_ms=round(seg.duration_s * 1000.0, 1), reason=seg.reason)

    def _audio_worker(self) -> None:
        seg = EnergySegmenter(**self._seg_kwargs)
        aq = self._audio_queue
        sq = self._seg_queue
        total = 0
        last_clock = 0.0
        last_level = 0.0
        last_speech = False
        try:
            while True:
                item = aq.get()
                if item is None:
                    break
                if self._fatal:
                    break
                mono, rate = item
                x = resample_to_16k(mono, rate)
                if len(x) == 0:
                    continue
                total += len(x)
                now = time.monotonic()
                if now - last_level >= 0.045:
                    last_level = now
                    try:
                        rms = float(np.sqrt(np.mean(np.square(mono[:2048], dtype=np.float64))))
                    except Exception:
                        rms = 0.0
                    self._emit("level", min(1.0, (rms / 0.16) ** 0.65))
                for s in seg.feed(x):
                    self._log_segment_detected(s)
                    sq.put(s)
                if seg.speech_active != last_speech:
                    last_speech = seg.speech_active
                    self._emit("speech", last_speech)
                if now - last_clock >= 0.2:
                    last_clock = now
                    self._total_seconds = total / float(ASR_SAMPLE_RATE)
                    self._emit("clock", self._total_seconds)
            if not self._fatal:
                for s in seg.flush():
                    self._log_segment_detected(s)
                    sq.put(s)
            if last_speech:
                self._emit("speech", False)
            self._total_seconds = total / float(ASR_SAMPLE_RATE)
            self._emit("clock", self._total_seconds)
        except Exception as e:
            self._error_count += 1
            log_event(logger, logging.ERROR, "segmenter_error", session=self._session_id, error=_short_error(e))
            self._emit("error", f"音频分段出错：{e}")
        finally:
            sq.put(None)

    def _recog_worker(self) -> None:
        sq = self._seg_queue
        processed = 0
        try:
            while True:
                item = sq.get()
                if item is None:
                    break
                if self._fatal:
                    continue
                seg: AudioSegment = item
                self._request_count += 1
                pending = sq.qsize()
                t0 = time.perf_counter()
                self._emit("recognizing", {"start": round(seg.start_s, 3), "end": round(seg.end_s, 3)})
                log_event(logger, logging.INFO, "segment_recognize_start", session=self._session_id,
                          request=self._request_count, seg_start=round(seg.start_s, 2),
                          seg_end=round(seg.end_s, 2), duration_ms=round(seg.duration_s * 1000.0, 1),
                          pending_segments=pending)
                try:
                    sentences = self._recognizer(seg)
                except AsrNoSpeechError as e:
                    log_event(logger, logging.INFO, "segment_no_speech", session=self._session_id,
                              request=self._request_count, seg_start=round(seg.start_s, 2),
                              seg_end=round(seg.end_s, 2),
                              elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                              error=_short_error(e))
                    self._emit("partial_clear", None)
                    continue
                except AsrFatalError as e:
                    self._fatal = True
                    self._error_count += 1
                    log_event(logger, logging.ERROR, "segment_recognize_fatal", session=self._session_id,
                              request=self._request_count, seg_start=round(seg.start_s, 2),
                              seg_end=round(seg.end_s, 2),
                              elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                              error=_short_error(e))
                    self._emit("error", str(e))
                    self._stop_capture_after_fatal()
                    break
                except Exception as e:
                    self._error_count += 1
                    log_event(logger, logging.WARNING, "segment_recognize_error", session=self._session_id,
                              request=self._request_count, seg_start=round(seg.start_s, 2),
                              seg_end=round(seg.end_s, 2),
                              elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                              error=_short_error(e))
                    self._emit("error", f"云端识别出错（{format_timestamp(seg.start_s)}–{format_timestamp(seg.end_s)}）：{e}")
                    self._emit("partial_clear", None)
                    continue
                n_sent = sum(1 for s in (sentences or []) if isinstance(s, Sentence))
                log_event(logger, logging.INFO, "segment_recognize_done", session=self._session_id,
                          request=self._request_count, seg_start=round(seg.start_s, 2),
                          seg_end=round(seg.end_s, 2), sentences=n_sent,
                          elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1))
                self._emit("partial_clear", None)
                for s in sentences or []:
                    if isinstance(s, Sentence):
                        processed += 1
                        self._emit("sentence", s)
        except Exception as e:
            self._error_count += 1
            log_event(logger, logging.ERROR, "recognize_worker_error", session=self._session_id, error=_short_error(e))
            self._emit("error", f"云端识别线程出错：{e}")
        finally:
            self._sentence_count = processed
            self._emit("partial_clear", None)
            with self._lock:
                self._active = False
            log_event(logger, logging.INFO, "session_stop", session=self._session_id,
                      seconds=round(self._total_seconds, 3), requests=self._request_count,
                      sentences=processed, errors=self._error_count)
            self._emit("stopped", {"seconds": round(self._total_seconds, 3), "sentences": processed})

    def _stop_capture_after_fatal(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        cap = self._capture
        if cap is not None:
            try:
                cap.stop()
            except Exception:
                pass
        self._signal_audio_stop()
