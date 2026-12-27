import os, sys, time, shutil, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
profile = ROOT / ".cache" / "edge_profile"
if profile.exists():
    shutil.rmtree(profile)
os.environ["SCREENSCRIBE_DATA_DIR"] = str(profile)

from tests.mock_llm import MockLLM
mock = MockLLM(delay=0.0)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QPushButton
from screenscribe.config import AppConfig
from screenscribe.asr import Sentence
from screenscribe.store import TranscriptSession, save_session
from screenscribe.ui.theme import apply_theme
from screenscribe.ui.main_window import MainWindow

base = TranscriptSession.new("系统声音 · 测试输出", "zh")
base.id = "20990101_120000"
for i, t in enumerate(["大家好，欢迎收听今天的课程。", "今天我们来聊一聊人工智能在语音识别领域的应用。", "首先，请大家看屏幕上的第一张幻灯片。"]):
    base.add_sentence(Sentence(0.5 + i * 4.2, 4.0 + i * 4.2, t))
base.notes = ""
save_session(base)
cfg = AppConfig(provider="自定义", base_url=mock.base_url, model="mock-chat", api_key=mock.api_key,
                remember_key=True, language="zh", threads=4, last_session_id=base.id)
cfg.save()
sess_dir = profile / "documents" / "sessions"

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

def find_modal(timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        w = QApplication.activeModalWidget()
        if w is not None:
            return w
        time.sleep(0.01)
    return None

def schedule_confirm(text, delay=250):
    state = {"clicked": None, "tries": 0}
    def go():
        dlg = QApplication.activeModalWidget()
        if dlg is not None and dlg.objectName() == "ConfirmDialog":
            for b in dlg.findChildren(QPushButton):
                if b.text() == text:
                    state["clicked"] = text; b.click(); return
        if state["tries"] < 25:
            state["tries"] += 1; QTimer.singleShot(100, go)
    QTimer.singleShot(delay, go)
    return state

def open_window():
    w = MainWindow(AppConfig.load())
    w.resize(1320, 860); w.show(); w.raise_(); w.activateWindow(); pump(0.2)
    assert pump_until(lambda: w.engine_ready, 15), "model not ready"
    pump(0.3)
    return w

win = open_window()
try:
    # --- 1. 恢复上次会话 ---
    assert win.session is not None and win.session.id == base.id, "session not restored"
    assert len(win.transcript_view.rows) == 3, f"rows={len(win.transcript_view.rows)}"
    assert win.elapsed_label.text() == "00:00:12", win.elapsed_label.text()
    print("1 RESTORE OK:", win.session.id, len(win.transcript_view.rows), "rows", flush=True)

    # --- 2. 首次生成 ---
    win._select_tab(1); pump(0.2)
    win.notes_view.generate_btn.click()
    assert pump_until(lambda: not win._notes_generating, 15), "gen timeout"
    pump(0.4)
    assert win.notes_view.has_notes() and "人工智能" in win.notes_view.markdown()
    first_note = win.notes_view.markdown()
    print("2 GENERATE OK: chars", len(first_note), "actions visible", win.notes_actions.isVisible(), flush=True)

    # --- 3. 编辑后点“重新生成”，先取消确认框：内容应保留 ---
    win.notes_view.editor.setPlainText(first_note + "\n## 临时补充\n\n待覆盖的文字。\n")
    pump(1.5)
    assert "待覆盖的文字" in win.session.notes
    st = schedule_confirm("取消")
    win.regen_btn.click()
    pump(0.4)
    assert st["clicked"] == "取消", st
    assert "待覆盖的文字" in win.notes_view.markdown() and not win._notes_generating
    print("3 REGEN-CANCEL OK: edit preserved", flush=True)

    # --- 4. 重新生成并确认：覆盖编辑 ---
    st = schedule_confirm("重新生成")
    win.regen_btn.click()
    assert pump_until(lambda: not win._notes_generating, 15), "regen timeout"
    pump(0.4)
    assert st["clicked"] == "重新生成", st
    assert win.notes_view.has_notes() and "待覆盖的文字" not in win.notes_view.markdown()
    regen_note = win.notes_view.markdown()
    assert regen_note == first_note or regen_note.strip() == first_note.strip()
    print("4 REGEN-OK: overwritten", flush=True)

    # --- 5. 生成途中取消：保留旧笔记 ---
    mock.delay = 1.2
    st = schedule_confirm("重新生成")
    win.regen_btn.click()
    assert pump_until(lambda: win._notes_generating, 4), "not generating"
    pump(0.25)
    win.notes_view.cancel_btn.click()
    pump(0.1)
    assert win.notes_view.cancel_btn.text() == "正在取消…"
    assert pump_until(lambda: not win._notes_generating, 10), "cancel timeout"
    pump(0.3)
    assert win.notes_view.has_notes() and win.notes_view.stack.currentIndex() == 2
    assert win.notes_view.markdown().strip() == regen_note.strip(), "old note lost after cancel"
    mock.delay = 0.0
    print("5 CANCEL-KEEP-OLD OK", flush=True)

    # --- 6. 无旧笔记时报错 → 错误条，可重试成功 ---
    win.session.notes = ""
    win.session.notes_meta = {}
    win.notes_view.reset_state()
    win._notes_error = ""
    win._update_notes_empty(); pump(0.2)
    mock.fail_status = 401
    assert win.notes_view.generate_btn.isEnabled()
    win.notes_view.generate_btn.click()
    assert pump_until(lambda: not win._notes_generating, 10), "err timeout"
    pump(0.4)
    assert not win.notes_view.has_notes() and win.notes_view.stack.currentIndex() == 0
    assert "401" in win._notes_error and win.notes_view.error_label.isVisible(), (win._notes_error, win.notes_view.error_label.isVisible())
    print("6 ERROR BANNER OK:", win.notes_view.error_label.text()[:42], flush=True)
    mock.fail_status = None
    win.notes_view.generate_btn.click()
    assert pump_until(lambda: not win._notes_generating, 15), "retry timeout"
    pump(0.4)
    assert win.notes_view.has_notes() and not win.notes_view.error_label.isVisible()
    print("6 RETRY OK", flush=True)

    # --- 7. 开始新一轮：取消，再确认 ---
    st = schedule_confirm("取消")
    win.primary_btn.click(); pump(0.4)
    assert st["clicked"] == "取消" and win.session.id == base.id and not win.listening
    st = schedule_confirm("开始新一轮")
    win.primary_btn.click()
    assert pump_until(lambda: win.listening, 6), "new round not listening"
    assert win.session.id != base.id and len(win.transcript_view.rows) == 0
    new_id = win.session.id
    print("7 NEW ROUND OK:", new_id, "listening", win.listening, flush=True)
    pump(0.9)
    win.primary_btn.click()  # stop
    assert pump_until(lambda: (not win.listening and not win._stopping and not win._starting), 14), "stop timeout"
    pump(0.4)
    assert win.session is None and win.transcript_view.empty.isVisible(), f"empty round not cleaned: {win.session}"
    assert (sess_dir / f"{base.id}_笔记.md").is_file(), "old archive lost"
    print("7 EMPTY ROUND DISCARDED OK; old archive kept:", (sess_dir / f"{base.id}_笔记.md").name, flush=True)
finally:
    win.close(); pump(0.8)

# --- 8. 重新打开：恢复上次有内容的会话（空轮不应覆盖 last_session） ---
win2 = open_window()
try:
    assert win2.session is not None and win2.session.id == base.id, f"restore failed: {win2.session and win2.session.id}"
    assert win2.notes_view.has_notes(), "notes not restored"
    assert len(win2.transcript_view.rows) == 3
    print("8 REOPEN RESTORE OK:", win2.session.id, "notes", len(win2.session.notes), flush=True)

    # --- 9. 切换语言触发重载，再切回 ---
    idx_auto = win2.lang_combo.findData("auto")
    win2.lang_combo.setCurrentIndex(idx_auto)
    assert pump_until(lambda: (not win2._loading_engine and win2.engine_ready and win2.engine is not None and win2.engine.language == "auto"), 15), "reload auto failed"
    assert win2.cfg.language == "auto" and win2.session is not None
    print("9 LANGUAGE RELOAD OK: engine.language =", win2.engine.language, flush=True)
    idx_zh = win2.lang_combo.findData("zh")
    win2.lang_combo.setCurrentIndex(idx_zh)
    assert pump_until(lambda: (not win2._loading_engine and win2.engine_ready and win2.engine is not None and win2.engine.language == "zh"), 15), "reload zh failed"
    pump(0.3)

    # --- 10. 刷新音源保持选择 ---
    before = win2._current_source().key if win2._current_source() else None
    win2.refresh_btn.click(); pump(0.5)
    after = win2._current_source().key if win2._current_source() else None
    assert before == after and after is not None, (before, after)
    print("10 REFRESH SOURCES OK:", after, "sources", len(win2._sources), flush=True)
finally:
    win2.close(); pump(0.8)
    mock.close()
print("EDGE_QA_DONE", flush=True)
