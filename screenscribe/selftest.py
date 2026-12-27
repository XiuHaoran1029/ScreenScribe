"""诊断自检：不显示窗口、不抢焦点，验证打包后的模型、回环采集、存档与 API 连通性。"""
from __future__ import annotations

import json
import os
import statistics
import tempfile
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from . import __version__
from .asr import SAMPLE_RATE, VAD_WINDOW, Sentence, StreamingEngine, resample_to_16k, split_sentences
from .audio import CaptureThread, list_sources
from .config import AppConfig, decrypt_secret, encrypt_secret
from .paths import config_path, find_models_dir, is_frozen
from .store import TranscriptSession, load_session, notes_export_markdown, save_session, transcript_markdown
from .summarizer import (
    LLMConfig, PRESET_CUSTOM, PRESET_DEFAULT, PROMPT_MAX_CHARS, PROMPT_PRESETS, SYSTEM_CHUNK,
    SYSTEM_SINGLE, detect_preset_name, normalize_prompt_fields, prompt_editor_values, test_connection,
)


def _read_pcm16_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        if w.getcomptype() != "NONE" or w.getsampwidth() != 2:
            raise ValueError("自检音频仅支持 16-bit PCM WAV")
        sr = w.getframerate()
        ch = w.getnchannels()
        raw = w.readframes(w.getnframes())
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        x = x[: (len(x) // ch) * ch].reshape(-1, ch).mean(axis=1)
    return x, sr


def run_self_test(report_path: str, audio_path: str | None = None) -> int:
    t_all = time.perf_counter()
    report: dict = {
        "app": "ScreenScribe",
        "version": __version__,
        "frozen": is_frozen(),
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "checks": {},
    }
    checks = report["checks"]

    def record(name: str, fn):
        t0 = time.perf_counter()
        try:
            detail = fn()
            if isinstance(detail, dict) and detail.get("skipped"):
                checks[name] = {"ok": True, "skipped": True, "detail": detail.get("message", ""), "seconds": round(time.perf_counter() - t0, 3)}
            else:
                checks[name] = {"ok": True, "detail": detail, "seconds": round(time.perf_counter() - t0, 3)}
            return True
        except Exception as e:
            checks[name] = {"ok": False, "error": str(e), "seconds": round(time.perf_counter() - t0, 3)}
            return False

    models_dir = find_models_dir()
    cfg = AppConfig.load()

    # 1. 模型文件
    def check_models():
        if models_dir is None:
            raise FileNotFoundError("未找到 models/sense-voice 与 models/vad")
        files = {
            "sense-voice/model.int8.onnx": (models_dir / "sense-voice" / "model.int8.onnx").stat().st_size,
            "sense-voice/tokens.txt": (models_dir / "sense-voice" / "tokens.txt").stat().st_size,
            "vad/silero_vad.onnx": (models_dir / "vad" / "silero_vad.onnx").stat().st_size,
        }
        return {"dir": str(models_dir), "bytes": files, "total_mb": round(sum(files.values()) / 1048576, 1)}

    record("models", check_models)

    # 2. 配置与 DPAPI
    def check_secret():
        token = encrypt_secret("selftest-密钥-roundtrip")
        if decrypt_secret(token) != "selftest-密钥-roundtrip":
            raise RuntimeError("DPAPI 加解密结果不一致")
        out = {"dpapi_roundtrip": True, "config_path": str(config_path()), "has_api_config": bool(cfg.api_key and cfg.base_url and cfg.model)}
        if cfg.remember_key and cfg.api_key and config_path().is_file():
            raw = config_path().read_text(encoding="utf-8")
            out["key_encrypted_on_disk"] = ("api_key_enc" in raw) and (cfg.api_key not in raw)
            if not out["key_encrypted_on_disk"]:
                raise RuntimeError("配置文件中未发现加密 Key 或出现明文 Key")
        return out

    record("config_secret", check_secret)

    # 2.5 提示词模板与归一化（v1.1.0）
    def check_prompts():
        name, main_text, chunk_text = prompt_editor_values("", "")
        if name != PRESET_DEFAULT or main_text != SYSTEM_SINGLE.strip() or chunk_text != SYSTEM_CHUNK.strip():
            raise RuntimeError("默认提示词模板加载异常")
        if normalize_prompt_fields(SYSTEM_SINGLE, SYSTEM_CHUNK) != ("", ""):
            raise RuntimeError("内置默认提示词归一化异常")
        cp, hp = normalize_prompt_fields("  请整理成行动清单。 ", "只提取待办。")
        if cp != "请整理成行动清单。" or hp != "只提取待办。":
            raise RuntimeError("自定义提示词归一化异常")
        for pname, preset in PROMPT_PRESETS.items():
            if detect_preset_name(preset["main"], preset["chunk"]) != pname:
                raise RuntimeError(f"预设识别异常：{pname}")
        if detect_preset_name("我的整理要求", "") != PRESET_CUSTOM:
            raise RuntimeError("自定义提示词未被识别")
        return {
            "presets": list(PROMPT_PRESETS.keys()), "max_chars": PROMPT_MAX_CHARS,
            "configured_custom": bool((cfg.custom_prompt or "").strip() or (cfg.chunk_prompt or "").strip()),
            "current_prompt": detect_preset_name(cfg.custom_prompt, cfg.chunk_prompt),
        }

    record("prompt_templates", check_prompts)

    # 3. 本地引擎：加载 + 可选音频识别
    engine = None
    loaded_detail = {}

    def check_engine_load():
        nonlocal engine
        if models_dir is None:
            raise FileNotFoundError("缺少模型文件，无法加载引擎")
        holder = {}
        eng = StreamingEngine(models_dir, language=cfg.language, num_threads=cfg.threads,
                              emit=lambda name, payload=None: holder.setdefault(name, payload))
        eng.load()
        engine = eng
        loaded_detail.update(holder.get("model_loaded") or {})
        return {"language": cfg.language, "threads": cfg.threads, "load_seconds": loaded_detail.get("seconds")}

    record("engine_load", check_engine_load)

    def check_audio_recognition():
        if engine is None:
            raise RuntimeError("引擎未加载")
        if not audio_path:
            return {"skipped": True, "message": "未提供 --self-test-audio，跳过离线识别校验"}
        p = Path(audio_path)
        if not p.is_file():
            raise FileNotFoundError(f"自检音频不存在：{p}")
        x, sr = _read_pcm16_wav(p)
        x16 = resample_to_16k(x, sr)
        dur = len(x16) / SAMPLE_RATE
        vad = engine._make_vad()
        buf = np.zeros(0, dtype=np.float32)
        step = int(SAMPLE_RATE * 0.04)
        latencies: list[float] = []
        sentences = []

        def drain():
            while not vad.empty():
                seg = vad.front
                st = int(seg.start)
                sm = np.array(seg.samples, dtype=np.float32, copy=True)
                vad.pop()
                if len(sm) == 0:
                    continue
                tt = time.perf_counter()
                text = engine._recognize(sm)
                latencies.append(time.perf_counter() - tt)
                if text:
                    for s in split_sentences(text, st / SAMPLE_RATE, (st + len(sm)) / SAMPLE_RATE):
                        sentences.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text})

        t0 = time.perf_counter()
        for i in range(0, len(x16), step):
            part = x16[i:i + step]
            pend = np.concatenate((buf, part)) if len(buf) else part
            pos = 0
            while len(pend) - pos >= VAD_WINDOW:
                vad.accept_waveform(pend[pos:pos + VAD_WINDOW])
                pos += VAD_WINDOW
                drain()
            buf = np.ascontiguousarray(pend[pos:], dtype=np.float32) if pos < len(pend) else np.zeros(0, dtype=np.float32)
        if len(buf) > 0:
            vad.accept_waveform(np.concatenate((buf, np.zeros(VAD_WINDOW - len(buf), dtype=np.float32))))
            drain()
        vad.flush()
        drain()
        wall = time.perf_counter() - t0
        if not sentences:
            raise RuntimeError("自检音频未能识别出任何句子")
        return {
            "audio_seconds": round(dur, 2), "sentences": len(sentences), "rtf": round(wall / max(dur, 0.01), 3),
            "latency_ms_mean": round(statistics.mean(latencies) * 1000, 1) if latencies else None,
            "latency_ms_max": round(max(latencies) * 1000, 1) if latencies else None,
            "sample": sentences[:6],
        }

    record("audio_recognition", check_audio_recognition)

    # 4. 回环采集（静默开启约 1 秒，只统计块数，不保存音频）
    def check_loopback():
        sources = list_sources()
        if not sources:
            raise RuntimeError("没有枚举到任何音频来源")
        src = next((s for s in sources if s.kind == "loopback" and s.is_default), None) or next((s for s in sources if s.kind == "loopback"), None)
        if src is None:
            raise RuntimeError("没有可用的系统声音回环设备")
        stats = {"chunks": 0, "samples": 0, "rms_peak": 0.0}
        errors = []

        def on_chunk(mono, rate):
            stats["chunks"] += 1
            stats["samples"] += len(mono)
            if len(mono):
                r = float(np.sqrt(np.mean(np.square(mono[:2048], dtype=np.float64))))
                if r > stats["rms_peak"]:
                    stats["rms_peak"] = r

        cap = CaptureThread(src, on_chunk, errors.append)
        cap.start()
        # 等底层流打开（最多 4 秒），再观察约 0.8 秒；静音时收不到数据块是 WASAPI 回环的正常行为
        opened = False
        end = time.monotonic() + 4.0
        while time.monotonic() < end:
            if errors or cap.opened:
                break
            time.sleep(0.02)
        opened = cap.opened
        if opened and not errors:
            time.sleep(0.8)
        cap.stop()
        cap.join(timeout=3.0)
        if errors:
            raise RuntimeError(errors[0])
        if not opened:
            raise RuntimeError("回环采集流未能在 4 秒内打开")
        if cap.is_alive():
            raise RuntimeError("回环采集线程未能在停止后退出")
        note = "" if stats["chunks"] > 0 else "当前输出端点没有音频播放，未收到数据块（静音时属正常）"
        return {"source": src.label, "stream_opened": True, "thread_stopped_cleanly": True, "chunks": stats["chunks"], "captured_seconds": round(stats["samples"] / max(1, src.samplerate), 2), "rms_peak": round(stats["rms_peak"], 4), "sources_total": len(sources), "note": note}

    record("loopback_capture", check_loopback)

    # 5. 存档读回
    def check_store():
        old_env = os.environ.get("SCREENSCRIBE_DATA_DIR")
        with tempfile.TemporaryDirectory(prefix="screenscribe_selftest_") as td:
            os.environ["SCREENSCRIBE_DATA_DIR"] = td
            try:
                s = TranscriptSession.new("自检音频源", "zh")
                s.add_sentence(Sentence(0.5, 2.5, "这是自检生成的一句转写。"))
                s.notes = "# 自检笔记\n\n- 存档读回正常。"
                s.notes_meta = {"provider": "self-test", "model": "n/a", "generated_at": datetime.now().astimezone().isoformat(timespec="seconds")}
                save_session(s)
                back = load_session(s.id)
                if back is None or len(back.sentences) != 1 or "自检笔记" not in back.notes:
                    raise RuntimeError("会话存档读回不一致")
                folder = Path(td) / "documents" / "sessions"
                files = sorted(p.name for p in folder.iterdir())
                if len(files) != 3:
                    raise RuntimeError(f"存档文件数量异常：{files}")
                if "00:00:00 → 00:00:02" not in transcript_markdown(back):
                    raise RuntimeError("转写 Markdown 缺少时间戳")
                if "AI 笔记可能有误" not in notes_export_markdown(back):
                    raise RuntimeError("笔记导出缺少页脚")
                return {"roundtrip": True, "files": files}
            finally:
                if old_env is None:
                    os.environ.pop("SCREENSCRIBE_DATA_DIR", None)
                else:
                    os.environ["SCREENSCRIBE_DATA_DIR"] = old_env

    record("store_roundtrip", check_store)

    # 6. API 连通性（仅在已有配置时）
    def check_api():
        if not (cfg.api_key and cfg.base_url and cfg.model):
            return {"skipped": True, "message": "未配置 API，跳过连通性检查"}
        reply = test_connection(LLMConfig(cfg.provider, cfg.base_url, cfg.model, cfg.api_key), timeout=25)
        return {"provider": cfg.provider, "model": cfg.model, "reply": reply}

    record("api_connection", check_api)

    report["ok"] = all(c.get("ok") for c in checks.values())
    report["total_seconds"] = round(time.perf_counter() - t_all, 2)
    out = Path(report_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out)
    return 0 if report["ok"] else 1
