import os, sys, time, shutil, threading, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
profile = ROOT / ".cache" / "qa_profile"
if profile.exists():
    shutil.rmtree(profile)
os.environ["SCREENSCRIBE_DATA_DIR"] = str(profile)
SHOTS = Path(os.environ.get("QA_SHOTS_DIR", str(ROOT / ".cache" / "shots"))); SHOTS.mkdir(parents=True, exist_ok=True)

from tests.mock_llm import MockLLM
mock = MockLLM(delay=1.2)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from screenscribe.config import AppConfig
from screenscribe.ui.theme import apply_theme
from screenscribe.ui.main_window import MainWindow
from screenscribe.ui.settings_dialog import SettingsDialog
from screenscribe.logging_setup import setup_logging
import winsound

setup_logging()

ASR_KEY = os.environ.get("DASHSCOPE_API_KEY", "").strip()
if not ASR_KEY:
    raise SystemExit("请先设置环境变量 DASHSCOPE_API_KEY（云端语音识别 Key）再运行本测试")
cfg0 = AppConfig(provider="自定义", base_url=mock.base_url, model="mock-chat", api_key=mock.api_key,
                 remember_key=True, asr_api_key=ASR_KEY, asr_remember_key=True)
cfg0.save()
app = QApplication([sys.argv[0]])
apply_theme(app)
win = MainWindow(AppConfig.load())
win.resize(1320, 860)
win.show(); win.raise_(); win.activateWindow()

def pump_until(cond, timeout=15.0, step=0.02):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            app.processEvents()
            return True
        time.sleep(step)
    app.processEvents()
    return bool(cond())

def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.02)
    app.processEvents()

def shot(name):
    app.processEvents(); pump(0.15)
    p = SHOTS / name
    win.grab().save(str(p), "PNG")
    print("SHOT", name, flush=True)

pump(0.6); shot("qa_empty.png")
print("STATE cloud ready:", win._asr_ready(), "| state:", win.state_label.text(), "| sources:", len(win._sources), flush=True)

# 开始聆听并播放测试语音
win.primary_btn.click()
assert pump_until(lambda: win.listening, 5), "not listening"
done = threading.Event()
def play():
    winsound.PlaySound(str(ROOT / ".cache" / "test_zh.wav"), winsound.SND_FILENAME)
    done.set()
threading.Thread(target=play, daemon=True).start()
pump(6.8); shot("qa_live.png")
print("LIVE rows:", len(win.session.sentences if win.session else []), "state:", win.state_label.text(), flush=True)
assert pump_until(done.is_set, 20), "playback not done"
pump(1.8)
win.primary_btn.click()
assert pump_until(lambda: (not win.listening and not win._stopping and not win._starting), 25), "stop timeout"
pump(0.3); shot("qa_transcript.png")
n = len(win.session.sentences) if win.session else 0
print("STOPPED sentences:", n, "duration:", round(win.session.duration, 2) if win.session else None, flush=True)
for s in (win.session.sentences if win.session else []):
    print("  ", round(s.start, 2), round(s.end, 2), s.text, flush=True)
assert n >= 3, "too few sentences"

# 笔记空状态
win._select_tab(1); pump(0.3); shot("qa_notes_empty.png")
# 生成中
win.notes_view.generate_btn.click()
pump(0.5); shot("qa_generating.png")
print("GENERATING:", win._notes_generating, win.notes_view.stage_label.text(), flush=True)
assert pump_until(lambda: not win._notes_generating, 25), "summary timeout"
pump(0.5); shot("qa_notes.png")
assert win.notes_view.has_notes(), "no notes"
print("NOTES chars:", len(win.notes_view.markdown()), "requests:", len(mock.requests), "meta:", win.session.notes_meta, flush=True)

# 编辑自动保存
ed = win.notes_view.editor
ed.setPlainText(ed.toPlainText() + "\n## 手动补充\n\n这是测试追加的一段文字。\n")
pump(1.6)
sess_dir = profile / "documents" / "sessions"
note_file = sess_dir / f"{win.session.id}_笔记.md"
assert note_file.is_file() and "手动补充" in note_file.read_text(encoding="utf-8"), "edited note not saved"
assert "手动补充" in win.session.notes
print("EDIT SAVED:", note_file.name, "size", note_file.stat().st_size, flush=True)

# 设置弹窗 + 测试连接
dlg_result = {}
def auto_dialog():
    dlg = QApplication.activeModalWidget()
    if not isinstance(dlg, SettingsDialog):
        dlg_result["error"] = f"unexpected modal: {type(dlg)}"
        return
    try:
        dlg.provider_combo.setCurrentText("自定义")
        dlg.base_url_edit.setText(mock.base_url)
        dlg.model_edit.setText("mock-chat")
        dlg.key_edit.setText(mock.api_key)
        dlg.remember_chk.setChecked(True)
        dlg.eye_btn.click()
        QTest.mouseClick(dlg.test_btn, Qt.LeftButton)
        ok = pump_until(lambda: not dlg._testing, 12)
        dlg_result["test_ok"] = ok
        dlg_result["status"] = dlg.test_status.text()
        dlg_result["tone"] = dlg.test_status.property("tone")
        pump(0.2)
        dlg.grab().save(str(SHOTS / "qa_settings.png"), "PNG")
        QTest.mouseClick(dlg.save_btn, Qt.LeftButton)
    except Exception as e:
        import traceback; dlg_result["error"] = traceback.format_exc()
        dlg.reject()

QTimer.singleShot(350, auto_dialog)
win.settings_btn.click()
pump(0.4)
print("SETTINGS:", dlg_result, flush=True)
raw_cfg = (profile / "config" / "config.json").read_text(encoding="utf-8")
assert mock.api_key not in raw_cfg, "plaintext key leaked to config"
raw_data = json.loads(raw_cfg)
assert raw_data.get("api_key_enc") and raw_data.get("asr_api_key_enc"), "both keys should be encrypted on disk"
assert "api_key" not in raw_data and "asr_api_key" not in raw_data, "no plaintext key fields"
assert "asr_api_key_enc" in raw_cfg and ASR_KEY not in raw_cfg, "ASR key encrypted in config"
cfg_back = AppConfig.load()
assert cfg_back.api_key == mock.api_key, "dpapi load mismatch"
assert cfg_back.asr_api_key == ASR_KEY, "ASR dpapi load mismatch"
print("CONFIG OK: encrypted key roundtrip, plaintext absent; files:", sorted(p.name for p in sess_dir.iterdir()), flush=True)

win.close(); pump(0.8)
mock.close()
print("QA_DONE", flush=True)
