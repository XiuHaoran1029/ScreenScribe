"""自检编排：启动本地模拟 LLM，分别对源码入口与打包 exe 运行 --self-test。"""
import os, sys, json, shutil, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tests.mock_llm import MockLLM

target = sys.argv[1] if len(sys.argv) > 1 else "exe"
profile = ROOT / ".cache" / f"selftest_{target}_profile"
if profile.exists():
    shutil.rmtree(profile)
os.environ["SCREENSCRIBE_DATA_DIR"] = str(profile)
from screenscribe.config import AppConfig

mock = MockLLM(delay=0.05)
cfg = AppConfig(provider="自定义", base_url=mock.base_url, model="mock-chat", api_key=mock.api_key,
                remember_key=True, asr_api_key=os.environ.get("DASHSCOPE_API_KEY", "").strip(),
                asr_remember_key=True)
cfg.save()
report = ROOT / ".cache" / f"selftest_{target}_report.json"
if report.exists():
    report.unlink()
audio = ROOT / ".cache" / "test_zh.wav"
env = os.environ.copy(); env["SCREENSCRIBE_DATA_DIR"] = str(profile); env["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
if target == "exe":
    cmd = [os.environ.get("SCREENSCRIBE_EXE", str(ROOT / "dist" / "ScreenScribe" / "ScreenScribe.exe"))]
else:
    py = os.environ.get("SCREENSCRIBE_PYTHON", str(ROOT / ".venv" / "Scripts" / "python.exe"))
    cmd = [py, str(ROOT / "main.py")]
cmd += ["--self-test", str(report), "--self-test-audio", str(audio)]
try:
    cp = subprocess.run(cmd, env=env, cwd=str(ROOT / ".cache"), timeout=120, capture_output=True, text=True)
    print("TARGET:", target, "exit:", cp.returncode, flush=True)
    if cp.stdout.strip(): print("STDOUT:", cp.stdout.strip()[-800:], flush=True)
    if cp.stderr.strip(): print("STDERR:", cp.stderr.strip()[-800:], flush=True)
    if report.is_file():
        rep = json.loads(report.read_text(encoding="utf-8"))
        print("OK:", rep["ok"], "total_seconds:", rep["total_seconds"], "frozen:", rep["frozen"], flush=True)
        for k, v in rep["checks"].items():
            detail = v.get("detail")
            if isinstance(detail, dict):
                detail = {kk: vv for kk, vv in detail.items() if kk not in ("sample", "bytes", "files")}
            print(f"  [{k}] ok={v.get('ok')} skipped={v.get('skipped', False)} sec={v.get('seconds')} detail={detail or v.get('error')}", flush=True)
        samples = (rep["checks"].get("cloud_asr", {}).get("detail") or {}).get("sample") or []
        for s in samples: print("    SAMPLE:", s["start"], s["end"], s["text"], flush=True)
        print("MOCK requests:", len(mock.requests), "auth ok:", all(r["auth"] == f"Bearer {mock.api_key}" for r in mock.requests), flush=True)
    else:
        print("REPORT MISSING", flush=True)
finally:
    mock.close()
