#!/usr/bin/env python3
"""用真实云端识别引擎回放一段本地 WAV（不播放声音），输出 JSON 报告。

用法：
    set DASHSCOPE_API_KEY=...            # 或在应用设置中保存 ASR Key
    python tools/cloud_audio_test.py --wav test_16k.wav --reference reference.txt --report report.json --speed 1.0

说明：
- WAV 会按 40ms 块送入 CloudStreamingEngine（真实分句 + 真实云端识别），不会占用扬声器或抢占焦点；
- --speed 1.0 表示按真实时间轴回放；>1 为倍速压力测试；
- 结束时等待所有已切分语音段识别完成后再汇总指标。
"""
from __future__ import annotations

import argparse
import difflib
import json
import logging
import os
import re
import statistics
import sys
import threading
import time
import urllib.parse
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from screenscribe.asr import ASR_SAMPLE_RATE, CloudStreamingEngine, resample_to_16k  # noqa: E402
from screenscribe.config import ASR_DEFAULT_ENDPOINT, ASR_DEFAULT_MODEL, AppConfig  # noqa: E402
from screenscribe.logging_setup import get_logger, log_event, setup_logging  # noqa: E402


def read_wav_16k(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getcomptype() != "NONE" or w.getsampwidth() != 2:
            raise ValueError("测试音频仅支持 16-bit PCM WAV")
        sr, ch = w.getframerate(), w.getnchannels()
        raw = w.readframes(w.getnframes())
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        x = x[: (len(x) // ch) * ch].reshape(-1, ch).mean(axis=1)
    if sr != ASR_SAMPLE_RATE:
        x = resample_to_16k(x, sr)
    return np.ascontiguousarray(x, dtype=np.float32)


class WavCapture:
    """替代麦克风/回环采集：按 40ms 块和指定倍速回放本地 16k WAV。"""

    def __init__(self, x: np.ndarray, on_chunk, on_error, speed: float, done_event: threading.Event):
        self.x = x
        self.on_chunk = on_chunk
        self.on_error = on_error
        self.speed = max(0.1, float(speed))
        self.done_event = done_event
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="wav-capture", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def join(self, timeout=None):
        self._thread.join(timeout)

    def _run(self):
        step = int(ASR_SAMPLE_RATE * 0.04)
        t0 = time.monotonic()
        sent = 0
        try:
            for i in range(0, len(self.x), step):
                if self._stop.is_set():
                    return
                chunk = self.x[i:i + step]
                self.on_chunk(chunk, ASR_SAMPLE_RATE)
                sent += len(chunk)
                delay = (sent / float(ASR_SAMPLE_RATE)) / self.speed - (time.monotonic() - t0)
                if delay > 0.002 and self._stop.wait(delay):
                    return
            self.done_event.set()
            # 保持“采集线程”存活直到主线程调用 stop（与真实设备采集行为一致）
            self._stop.wait(600.0)
        except Exception as e:
            try:
                self.on_error(str(e))
            except Exception:
                pass


def normalize_text(text: str) -> str:
    s = (text or "").lower()
    s = re.sub(r"[\s，。！？、；：,.!?;:\"'“”‘’（）()\[\]【】《》<>—\-…·]+", "", s)
    return s


def count_reference_sentences(text: str) -> int:
    parts = [p for p in re.split(r"[。！？!?；;\n]+", text or "") if p.strip()]
    return len(parts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="云端识别引擎长音频测试（本地 WAV 回放，不播放声音）")
    ap.add_argument("--wav", required=True, help="16-bit PCM WAV 测试音频")
    ap.add_argument("--reference", default="", help="参考文本文件（UTF-8），用于计算字符相似度")
    ap.add_argument("--report", default="", help="JSON 报告输出路径")
    ap.add_argument("--speed", type=float, default=1.0, help="回放倍速，1.0 = 按真实时间轴")
    ap.add_argument("--endpoint", default="", help="ASR 接口地址；默认读配置/内置默认值")
    ap.add_argument("--model", default="", help="ASR 模型；默认读配置/内置默认值")
    ap.add_argument("--max-segment", type=float, default=12.0, help="单段最长秒数")
    ap.add_argument("--stop-timeout", type=float, default=240.0, help="等待云端识别完成的最长时间（秒）")
    ap.add_argument("--min-similarity", type=float, default=0.85, help="有参考文本时的最低字符相似度")
    args = ap.parse_args(argv)

    setup_logging()
    tool_log = get_logger("tool.audio_test")
    cfg = AppConfig.load()
    key = (cfg.asr_api_key or "").strip() or os.environ.get("DASHSCOPE_API_KEY", "").strip()
    endpoint = (args.endpoint or cfg.asr_endpoint or ASR_DEFAULT_ENDPOINT).strip()
    model = (args.model or cfg.asr_model or ASR_DEFAULT_MODEL).strip()
    if not key:
        print("错误：未配置 ASR API Key（环境变量 DASHSCOPE_API_KEY 或应用设置中的云端识别 Key）。", file=sys.stderr)
        return 2

    wav_path = Path(args.wav).resolve()
    x = read_wav_16k(wav_path)
    audio_s = len(x) / float(ASR_SAMPLE_RATE)
    ref_text = ""
    if args.reference:
        ref_text = Path(args.reference).read_text(encoding="utf-8")

    lock = threading.Lock()
    events: list[tuple[float, str, object]] = []
    t_start = time.monotonic()
    done_event = threading.Event()
    holder = {}

    def emit(name: str, payload=None):
        now = time.monotonic()
        if name in ("level", "clock", "partial_clear", "started"):
            return
        with lock:
            events.append((now, name, payload))
        if name == "error":
            print(f"[{now - t_start:7.1f}s] ERROR: {payload}", flush=True)

    def factory(source, on_chunk, on_error):
        cap = WavCapture(x, on_chunk, on_error, args.speed, done_event)
        holder["cap"] = cap
        return cap

    eng = CloudStreamingEngine(endpoint=endpoint, api_key=key, model=model, emit=emit, capture_factory=factory,
                               max_segment_s=args.max_segment)
    log_event(tool_log, logging.INFO, "audio_test_start", audio_file=wav_path.name, audio_seconds=round(audio_s, 2),
              speed=args.speed, model=model, reference=bool(ref_text))
    print(f"开始测试：{wav_path.name}  audio={audio_s:.1f}s  speed={args.speed}x  model={model}", flush=True)
    eng.start(None)
    # 等待音频回放完毕
    while not done_event.is_set() and eng.active:
        time.sleep(0.1)
    played_at = time.monotonic()
    # 略微等待队列消费，然后停止并等待所有剩余语音段识别完成
    time.sleep(0.2)
    eng.stop(timeout=args.stop_timeout)
    t_end = time.monotonic()
    if not done_event.is_set():
        print("警告：回放线程未正常完成（引擎可能提前停止）。", flush=True)

    with lock:
        ev = list(events)
    sentences = [(t, p) for t, n, p in ev if n == "sentence"]
    errors = [(t, str(p)) for t, n, p in ev if n == "error"]
    recognizing = [(t, p) for t, n, p in ev if n == "recognizing"]
    stopped = [p for _, n, p in ev if n == "stopped"]

    # 每次识别请求从 recognizing 到首句返回的耗时（队列空时约等于云端响应耗时）
    latencies = []
    sent_times = [t for t, _ in sentences]
    for i, (rt, _) in enumerate(recognizing):
        nxt = next((st for st in sent_times if st >= rt), None)
        if nxt is not None:
            latencies.append(nxt - rt)

    full_text = "".join(p.text for _, p in sentences)
    starts = [float(p.start) for _, p in sentences]
    ends = [float(p.end) for _, p in sentences]
    monotonic_ok = all(starts[i] <= starts[i + 1] for i in range(len(starts) - 1))
    valid_ranges = all(0.0 <= s < e for s, e in zip(starts, ends))
    out_of_bounds = [i for i, e in enumerate(ends) if e > audio_s + 0.75]
    max_overlap = 0.0
    for i in range(len(sentences) - 1):
        max_overlap = max(max_overlap, ends[i] - starts[i + 1])
    ref_norm = normalize_text(ref_text) if ref_text else ""
    hyp_norm = normalize_text(full_text)
    similarity = None
    ref_sentences = count_reference_sentences(ref_text) if ref_text else None
    if ref_text:
        similarity = round(difflib.SequenceMatcher(None, ref_norm, hyp_norm, autojunk=False).ratio(), 4)

    expected_min_sentences = max(1, int(audio_s / 25.0))
    checks = {
        "engine_stopped": bool(stopped),
        "no_errors": len(errors) == 0,
        "has_sentences": len(sentences) > 0,
        "sentence_count_reasonable": len(sentences) >= expected_min_sentences,
        "timestamps_monotonic": monotonic_ok,
        "timestamps_valid_ranges": valid_ranges,
        "timestamps_within_audio": len(out_of_bounds) == 0,
        "timestamps_overlap_lt_0_2s": max_overlap <= 0.2,
    }
    if similarity is not None:
        checks["char_similarity_ok"] = similarity >= args.min_similarity
        checks["sentence_count_near_reference"] = abs(len(sentences) - (ref_sentences or 0)) <= max(3, int((ref_sentences or 0) * 0.15))
    ok = all(checks.values())

    report = {
        "ok": ok,
        "model": model,
        "endpoint_host": urllib.parse.urlsplit(endpoint).hostname or "",
        "audio_file": wav_path.name,
        "audio_seconds": round(audio_s, 2),
        "speed": args.speed,
        "wall_seconds": round(t_end - t_start, 2),
        "played_in_seconds": round(played_at - t_start, 2),
        "requests": len(recognizing),
        "sentences": len(sentences),
        "errors": [{"at_s": round(t - t_start, 1), "message": m} for t, m in errors],
        "response_latency_s": {
            "mean": round(statistics.mean(latencies), 3) if latencies else None,
            "median": round(statistics.median(latencies), 3) if latencies else None,
            "max": round(max(latencies), 3) if latencies else None,
        },
        "timestamps": {
            "first_start_s": round(starts[0], 2) if starts else None,
            "last_end_s": round(ends[-1], 2) if ends else None,
            "max_overlap_s": round(max_overlap, 3),
            "monotonic": monotonic_ok,
            "out_of_bounds_indices": out_of_bounds[:10],
        },
        "reference": {
            "provided": bool(ref_text),
            "char_count": len(ref_norm) if ref_text else None,
            "recognized_char_count": len(hyp_norm),
            "similarity": similarity,
            "reference_sentences": ref_sentences,
        },
        "checks": checks,
        "usage_seconds": (stopped[-1] or {}).get("seconds") if stopped and isinstance(stopped[-1], dict) else None,
        "sample_sentences": [{"start": p.start, "end": p.end, "text": p.text} for _, p in sentences[:5]]
                            + ([{"start": sentences[-1][1].start, "end": sentences[-1][1].end, "text": sentences[-1][1].text}] if len(sentences) > 8 else []),
        "transcript": full_text,
    }
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"报告已写入：{out}", flush=True)

    print(f"回放完成：audio={audio_s:.1f}s  wall={t_end - t_start:.1f}s  requests={len(recognizing)}  sentences={len(sentences)}  errors={len(errors)}")
    if latencies:
        print(f"响应延迟（rec->首句）：mean={statistics.mean(latencies):.2f}s median={statistics.median(latencies):.2f}s max={max(latencies):.2f}s")
    if similarity is not None:
        print(f"字符相似度：{similarity:.4f}（参考 {ref_sentences} 句 / 识别 {len(sentences)} 句）")
    print("检查项：" + ", ".join(f"{k}={'OK' if v else 'FAIL'}" for k, v in checks.items()))
    log_event(tool_log, logging.INFO if ok else logging.ERROR, "audio_test_done", ok=ok, requests=len(recognizing),
              sentences=len(sentences), errors=len(errors), similarity=similarity, wall_seconds=round(t_end - t_start, 2))
    print("RESULT: " + ("PASS" if ok else "FAIL"), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
