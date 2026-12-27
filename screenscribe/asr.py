"""本地实时识别：Silero VAD 断句 + SenseVoice Small（int8）中文识别。"""
from __future__ import annotations

import queue
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sherpa_onnx as so

from .audio import AudioSource, CaptureThread

SAMPLE_RATE = 16000
VAD_WINDOW = 512

LANG_LABELS = {
    "zh": "中文（普通话）",
    "auto": "自动检测",
    "en": "English",
    "yue": "粤语",
    "ja": "日本語",
    "ko": "한국어",
}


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


_TAG_RE = re.compile(r"<\|[^|]*\|>")
_HAS_WORD_RE = re.compile(r"[0-9A-Za-z\u3400-\u4dbf\u4e00-\u9fff]")
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def clean_text(text: str) -> str:
    if not text:
        return ""
    s = _TAG_RE.sub("", text)
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*\n\s*", " ", s).strip()
    # 去掉孤立的引导标点
    s = re.sub(r"^[，,、；;：:。.\s]+", "", s)
    if not _HAS_WORD_RE.search(s):
        return ""
    return s


def _split_english_periods(chunk: str) -> list[str]:
    """仅在英文句点后接大写字母且前词不是常见缩写时拆分。"""
    abbrev = {"mr", "mrs", "ms", "dr", "prof", "st", "no", "vs", "etc", "e.g", "i.e", "u.s", "u.k", "a.m", "p.m"}
    out = []
    start = 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(\[])", chunk):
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
    """把一段识别文本按句末标点/换行拆成句子，并按字数比例分配时间戳。"""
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
    result: list[Sentence] = []
    acc = 0.0
    for i, p in enumerate(parts):
        w = max(1, len(re.sub(r"\s", "", p)))
        acc += w
        if i == len(parts) - 1:
            seg_end = float(end)
        else:
            seg_end = float(start) + dur * (acc / total_chars)
        result.append(Sentence(round(cur, 3), round(max(cur, seg_end), 3), p))
        cur = seg_end
    return result


def format_timestamp(seconds: float, arrow: bool = False) -> str:
    try:
        s = max(0, int(round(float(seconds))))
    except Exception:
        s = 0
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    out = f"{h:02d}:{m:02d}:{sec:02d}"
    if arrow:
        return out
    return out


def resample_to_16k(mono: np.ndarray, src_rate: int) -> np.ndarray:
    if mono is None or len(mono) == 0:
        return np.zeros(0, dtype=np.float32)
    if int(src_rate) == SAMPLE_RATE:
        return np.ascontiguousarray(mono, dtype=np.float32)
    n = max(1, int(round(len(mono) * SAMPLE_RATE / float(src_rate))))
    src_pos = np.arange(len(mono), dtype=np.float64)
    dst_pos = np.linspace(0.0, len(mono) - 1, n, endpoint=True)
    return np.interp(dst_pos, src_pos, mono).astype(np.float32)


class StreamingEngine:
    """负责模型加载与一次“开始→停止”的完整识别会话。

    事件通过 emit(name, payload) 回调发出（在工作线程中调用）：
      model_loaded / started / clock / speech / partial / partial_clear /
      sentence(Sentence) / error(str) / stopped
    """

    def __init__(self, models_dir: Path, language: str = "zh", num_threads: int = 4, emit=None):
        self.models_dir = Path(models_dir)
        self.language = language
        self.num_threads = max(1, min(8, int(num_threads)))
        self._emit_fn = emit or (lambda name, payload=None: None)
        self._recognizer = None
        self._load_seconds = 0.0
        self._state_lock = threading.Lock()
        self._active = False
        self._stop_event = None
        self._queue = None
        self._capture = None
        self._worker = None
        self._vad = None
        self._seg_count = 0
        self._error_sentinel = False
        self._last_total_samples = 0
        self._last_level_emit = 0.0

    # ---------- events ----------
    def _emit(self, name: str, payload=None):
        try:
            self._emit_fn(name, payload)
        except Exception:
            pass

    # ---------- model ----------
    @property
    def loaded(self) -> bool:
        return self._recognizer is not None

    def model_files(self) -> tuple[Path, Path, Path]:
        base = self.models_dir
        model = base / "sense-voice" / "model.int8.onnx"
        tokens = base / "sense-voice" / "tokens.txt"
        vad = base / "vad" / "silero_vad.onnx"
        return model, tokens, vad

    def load(self) -> None:
        """加载 SenseVoice 与 VAD 配置（耗时约 0.5~2 秒，应放在后台线程调用）。"""
        if self._recognizer is not None:
            return
        model, tokens, vad_model = self.model_files()
        missing = [str(p) for p in (model, tokens, vad_model) if not p.is_file()]
        if missing:
            raise FileNotFoundError("缺少本地模型文件：\n" + "\n".join(missing))
        t0 = time.perf_counter()
        rec = so.OfflineRecognizer.from_sense_voice(
            model=str(model), tokens=str(tokens), num_threads=self.num_threads,
            use_itn=True, language=self.language or "zh", debug=False, provider="cpu",
        )
        self._recognizer = rec
        self._load_seconds = time.perf_counter() - t0
        self._emit("model_loaded", {
            "seconds": round(self._load_seconds, 2), "threads": self.num_threads,
            "language": self.language,
        })

    def _make_vad(self):
        model, _, vad_model = self.model_files()
        cfg = so.VadModelConfig()
        cfg.silero_vad.model = str(vad_model)
        cfg.silero_vad.threshold = 0.5
        cfg.silero_vad.min_silence_duration = 0.4
        cfg.silero_vad.min_speech_duration = 0.3
        cfg.silero_vad.max_speech_duration = 8.0
        cfg.silero_vad.window_size = VAD_WINDOW
        cfg.sample_rate = SAMPLE_RATE
        cfg.num_threads = 1
        cfg.provider = "cpu"
        return so.VoiceActivityDetector(cfg, buffer_size_in_seconds=60)

    def _recognize(self, samples: np.ndarray) -> str:
        if self._recognizer is None:
            return ""
        arr = np.ascontiguousarray(samples, dtype=np.float32)
        if len(arr) == 0:
            return ""
        stream = self._recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, arr)
        self._recognizer.decode_stream(stream)
        return clean_text(stream.result.text)

    # ---------- lifecycle ----------
    @property
    def active(self) -> bool:
        return self._active

    def start(self, source: AudioSource) -> None:
        if self._recognizer is None:
            raise RuntimeError("本地识别模型尚未就绪")
        with self._state_lock:
            if self._active:
                return
            self._active = True
            self._seg_count = 0
            self._error_sentinel = False
            self._last_total_samples = 0
            self._stop_event = threading.Event()
            self._queue = queue.Queue()
            self._vad = self._make_vad()
            self._capture = CaptureThread(source, self._on_chunk, self._on_capture_error)
            self._worker = threading.Thread(target=self._run, name="asr-worker", daemon=True)
            self._worker.start()
            self._capture.start()
        self._emit("started", {"source": source.label, "language": self.language})

    def _on_chunk(self, mono: np.ndarray, rate: int) -> None:
        if self._queue is None or self._stop_event.is_set():
            return
        now = time.monotonic()
        if now - self._last_level_emit >= 0.045:
            self._last_level_emit = now
            try:
                rms = float(np.sqrt(np.mean(np.square(mono[:2048], dtype=np.float64))))
            except Exception:
                rms = 0.0
            # 把常见说话音量映射到 0~1，让电平条有层次
            self._emit("level", min(1.0, (rms / 0.16) ** 0.65))
        self._queue.put((mono, rate))

    def _on_capture_error(self, message: str) -> None:
        self._emit("error", message)
        q = self._queue
        if q is not None and not self._error_sentinel:
            self._error_sentinel = True
            q.put(None)

    def stop(self, timeout: float = 12.0) -> None:
        """停止采集，冲刷 VAD 尾句并等待工作线程结束。"""
        with self._state_lock:
            if not self._active:
                return
            self._stop_event.set()
            cap = self._capture
            q = self._queue
            worker = self._worker
        if cap is not None:
            cap.stop()
            cap.join(timeout=2.5)
        if q is not None and not self._error_sentinel:
            self._error_sentinel = True
            q.put(None)
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=timeout)

    def _drain_vad(self) -> None:
        vad = self._vad
        while not vad.empty():
            seg = vad.front
            # 先复制起点与采样，再 pop；pop 之后原 segment 的底层缓冲可能失效
            seg_start = int(seg.start)
            seg_samples = np.array(seg.samples, dtype=np.float32, copy=True)
            vad.pop()
            self._emit("partial_clear", None)
            if len(seg_samples) == 0:
                continue
            try:
                text = self._recognize(seg_samples)
            except Exception as e:
                self._emit("error", f"识别失败：{e}")
                continue
            if not text:
                continue
            start = seg_start / float(SAMPLE_RATE)
            end = (seg_start + len(seg_samples)) / float(SAMPLE_RATE)
            for s in split_sentences(text, start, end):
                self._seg_count += 1
                self._emit("sentence", s)

    def _run(self) -> None:
        vad = self._vad
        q = self._queue
        buf = np.zeros(0, dtype=np.float32)
        last_speech = False
        next_partial = 0.0
        last_clock = 0.0
        total = 0
        try:
            while True:
                item = q.get()
                if item is None:
                    break
                mono, rate = item
                x = resample_to_16k(mono, rate)
                if len(x) == 0:
                    continue
                total += len(x)
                pend = np.concatenate((buf, x)) if len(buf) else x
                pos = 0
                n = len(pend)
                while n - pos >= VAD_WINDOW:
                    vad.accept_waveform(pend[pos:pos + VAD_WINDOW])
                    pos += VAD_WINDOW
                    self._drain_vad()
                buf = np.ascontiguousarray(pend[pos:], dtype=np.float32) if pos < n else np.zeros(0, dtype=np.float32)

                speech = bool(vad.is_speech_detected())
                if speech != last_speech:
                    last_speech = speech
                    self._emit("speech", speech)

                now = time.monotonic()
                # 进行中的片段：每 0.7~1.1 秒用当前片段做一次临时识别，给界面“边说边出字”
                if speech and now >= next_partial:
                    cs = vad.current_segment
                    try:
                        cs_len = len(cs.samples) if cs is not None and cs.start >= 0 else 0
                    except Exception:
                        cs_len = 0
                    if cs_len >= int(SAMPLE_RATE * 0.35):
                        try:
                            partial_samples = np.ascontiguousarray(cs.samples, dtype=np.float32)
                            ptext = self._recognize(partial_samples)
                            if ptext:
                                self._emit("partial", {
                                    "text": ptext,
                                    "start": cs.start / float(SAMPLE_RATE),
                                    "end": (cs.start + cs_len) / float(SAMPLE_RATE),
                                })
                        except Exception:
                            pass
                        next_partial = now + (0.7 if cs_len < SAMPLE_RATE * 6 else 1.1)

                if now - last_clock >= 0.2:
                    last_clock = now
                    self._emit("clock", total / float(SAMPLE_RATE))

            # 冲刷：补零到整窗后 flush，拿到最后一句
            if len(buf) > 0:
                pad = np.zeros(VAD_WINDOW - len(buf), dtype=np.float32)
                vad.accept_waveform(np.concatenate((buf, pad)))
                self._drain_vad()
            vad.flush()
            self._drain_vad()
        except Exception as e:
            self._emit("error", f"识别线程出错：{e}")
        finally:
            self._last_total_samples = total
            if last_speech:
                self._emit("speech", False)
            self._emit("partial_clear", None)
            self._emit("clock", total / float(SAMPLE_RATE))
            with self._state_lock:
                self._active = False
            self._emit("stopped", {"seconds": total / float(SAMPLE_RATE), "sentences": self._seg_count})
