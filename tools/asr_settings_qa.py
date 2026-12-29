"""云端识别设置流程自动化：缺失 Key → 自动打开「云端识别」页 → 测试识别 → 保存 → 自动开始 → 停止。"""
import os, sys, time, shutil, json, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
ASR_KEY = os.environ.get("DASHSCOPE_API_KEY", "").strip()
if not ASR_KEY:
    raise SystemExit("请先设置环境变量 DASHSCOPE_API_KEY 再运行本测试")
# 清掉进程环境变量，模拟“未配置 Key”的首次使用场景（Key 只保存到局部变量供对话框填写）
os.environ.pop("DASHSCOPE_API_KEY", None)
profile = ROOT / ".cache" / "asr_settings_qa_profile"
if profile.exists():
    shutil.rmtree(profile)
os.environ["SCREENSCRIBE_DATA_DIR"] = str(profile)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QPushButton
from screenscribe.config import ASR_DEFAULT_ENDPOINT, ASR_DEFAULT_MODEL, AppConfig
from screenscribe.ui.theme import apply_theme
from screenscribe.ui.main_window import MainWindow
from screenscribe.ui.settings_dialog import SettingsDialog

AppConfig(remember_key=False, asr_api_key="", asr_remember_key=True).save()
app = QApplication([sys.argv[0]])
apply_theme(app)

def pump_until(cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            app.processEvents(); return True
        time.sleep(0.02)
    app.processEvents(); return bool(cond())

def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.02)
    app.processEvents()

win = MainWindow(AppConfig.load())
win.resize(1320, 860); win.show(); pump(0.4)
assert not win._asr_ready()
assert "请先配置云端识别 API Key" in win.state_label.text(), win.state_label.text()
assert win.primary_btn.text() == "开始聆听" and win.primary_btn.isEnabled()
print("1 EMPTY KEY STATE OK:", win.state_label.text(), flush=True)

state = {"done": False, "error": None}
def handle_dialog():
    dlg = QApplication.activeModalWidget()
    if not isinstance(dlg, SettingsDialog):
        if state.get("tries", 0) < 30:
            state["tries"] = state.get("tries", 0) + 1; QTimer.singleShot(100, handle_dialog)
        return
    try:
        state["tab_on_open"] = dlg.stack.currentIndex()
        assert dlg.stack.currentIndex() == 1, "应打开「云端识别」页"
        assert dlg.asr_endpoint_edit.text() == ASR_DEFAULT_ENDPOINT
        assert dlg.asr_model_edit.text() == ASR_DEFAULT_MODEL
        dlg.asr_key_edit.setText(ASR_KEY)
        dlg.asr_remember_chk.setChecked(True)
        dlg.asr_eye_btn.click()
        from PySide6.QtTest import QTest
        QTest.mouseClick(dlg.asr_test_btn, Qt.LeftButton)
        ok = pump_until(lambda: not dlg._testing_asr, 45)
        state["test_ok"] = ok
        state["status"] = dlg.asr_test_status.text()
        state["tone"] = dlg.asr_test_status.property("tone")
        state["btn_text"] = dlg.asr_test_btn.text()
        assert ok and state["tone"] == "ok", state
        state["done"] = True
        dlg.save_btn.click()
    except Exception:
        state["error"] = traceback.format_exc()
        try: dlg.reject()
        except Exception: pass

QTimer.singleShot(200, handle_dialog)
win.primary_btn.click()
assert state["done"] and state["error"] is None, state
print("2 DIALOG OK:", {k: state.get(k) for k in ("tab_on_open", "test_ok", "tone", "status")}, flush=True)
# 保存后 _on_primary_clicked 应继续启动
assert pump_until(lambda: win.listening, 8), "保存后未自动开始聆听"
assert win.session is not None and win.session.asr_model == ASR_DEFAULT_MODEL
assert win.asr_model_chip.text() == ASR_DEFAULT_MODEL and win._asr_ready()
print("3 AUTO START OK: listening =", win.listening, "| model =", win.session.asr_model, "| chip =", win.asr_model_chip.text(), flush=True)
pump(0.5)
win.primary_btn.click()
assert pump_until(lambda: not win.listening and not win._stopping and not win._starting, 20), "stop timeout"
pump(0.3)

raw = (profile / "config" / "config.json").read_text(encoding="utf-8")
data = json.loads(raw)
assert ASR_KEY not in raw and data.get("asr_api_key_enc") and "asr_api_key" not in data
back = AppConfig.load()
assert back.asr_api_key == ASR_KEY and back.asr_endpoint == ASR_DEFAULT_ENDPOINT and back.asr_model == ASR_DEFAULT_MODEL
assert "已就绪" in win.state_label.text(), win.state_label.text()
print("4 CONFIG OK: ASR key encrypted on disk, decrypted in memory; state =", win.state_label.text(), flush=True)
win.close(); pump(0.5)
print("ASR_SETTINGS_QA_DONE", flush=True)
