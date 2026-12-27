"""本地性能基准：加载耗时、内存占用、模拟流式识别 RTF 与逐句延迟。"""
import sys, time, wave, statistics
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import numpy as np
import psutil
from screenscribe.asr import StreamingEngine, SAMPLE_RATE, VAD_WINDOW, resample_to_16k, split_sentences

def read_wav(path):
    w = wave.open(str(path), 'rb'); sr = w.getframerate(); ch = w.getnchannels(); raw = w.readframes(w.getnframes()); w.close()
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1: x = x.reshape(-1, ch).mean(axis=1)
    return x, sr

proc = psutil.Process()
def rss_mb(): return proc.memory_info().rss / 1024 / 1024

x, sr = read_wav(ROOT / ".cache" / "test_zh.wav")
x16 = resample_to_16k(x, sr)
sil = np.zeros(int(SAMPLE_RATE * 0.45), dtype=np.float32)
audio = np.concatenate([x16, sil, x16, sil, x16, sil, x16, sil])
dur = len(audio) / SAMPLE_RATE
print(f"audio duration {dur:.1f}s, base rss {rss_mb():.1f} MB, threads {psutil.cpu_count(logical=False)}C/{psutil.cpu_count()}T")

results = {}
def emit(name, payload=None):
    if name == "model_loaded":
        results["load"] = payload

eng = StreamingEngine(ROOT / "models", language="zh", num_threads=4, emit=emit)
t0 = time.perf_counter(); eng.load(); load_t = time.perf_counter() - t0
rss_loaded = rss_mb()
print(f"model load {load_t:.2f}s, rss after load {rss_loaded:.1f} MB (+{rss_loaded-rss_mb():.1f} MB vs base)")

# 模拟 40ms 实时音频块 + VAD 断句 + 每句最终识别
rec = eng._recognizer
vad = eng._make_vad()
chunk = int(SAMPLE_RATE * 0.04)
buf = np.zeros(0, dtype=np.float32)
t_start = time.perf_counter()
latencies = []; seg_texts = []; partial_lat = []
next_partial = 0.0
peak = rss_loaded

def recognize(samples):
    tt = time.perf_counter()
    s = rec.create_stream(); s.accept_waveform(SAMPLE_RATE, np.ascontiguousarray(samples, dtype=np.float32)); rec.decode_stream(s)
    return time.perf_counter() - tt, s.result.text

total = len(audio)
for i in range(0, total, chunk):
    part = audio[i:i+chunk]
    pend = np.concatenate((buf, part)) if len(buf) else part
    pos = 0
    while len(pend) - pos >= VAD_WINDOW:
        vad.accept_waveform(pend[pos:pos+VAD_WINDOW]); pos += VAD_WINDOW
        while not vad.empty():
            seg = vad.front; st = int(seg.start); sm = np.array(seg.samples, dtype=np.float32, copy=True); vad.pop()
            lat, text = recognize(sm); latencies.append(lat); seg_texts.append(text.strip())
    buf = np.ascontiguousarray(pend[pos:], dtype=np.float32) if pos < len(pend) else np.zeros(0, dtype=np.float32)
    if vad.is_speech_detected() and (i / SAMPLE_RATE) >= next_partial:
        cs = vad.current_segment
        if cs is not None and cs.start >= 0 and len(cs.samples) >= int(SAMPLE_RATE * 0.35):
            lat, _ = recognize(cs.samples); partial_lat.append(lat)
            next_partial = i / SAMPLE_RATE + (0.7 if len(cs.samples) < SAMPLE_RATE * 6 else 1.1)
    if i % (chunk * 50) == 0:
        peak = max(peak, rss_mb())
vad.flush()
while not vad.empty():
    seg = vad.front; sm = np.array(seg.samples, dtype=np.float32, copy=True); vad.pop()
    lat, text = recognize(sm); latencies.append(lat); seg_texts.append(text.strip())
wall = time.perf_counter() - t_start
peak = max(peak, rss_mb())
print(f"segments {len(seg_texts)}, RTF(no partial) {wall/dur:.3f}, final latency mean {statistics.mean(latencies)*1000:.0f} ms / max {max(latencies)*1000:.0f} ms")
print(f"partial calls {len(partial_lat)}, mean {statistics.mean(partial_lat)*1000:.0f} ms / max {max(partial_lat)*1000:.0f} ms; rss end {rss_mb():.1f} MB, peak sampled {peak:.1f} MB")
for t in seg_texts[:8]: print("  SEG:", t)
