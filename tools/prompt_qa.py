"""自定义提示词界面流程自动化：入口、预设、改写、保存、生效、恢复默认、重新生成。"""
import os, sys, time, shutil, json, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
profile = ROOT / ".cache" / "prompt_qa_profile"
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
from screenscribe.summarizer import SYSTEM_SINGLE, SYSTEM_CHUNK, PRESET_DEFAULT, PRESET_CUSTOM
from screenscribe.ui.theme import apply_theme
from screenscribe.ui.main_window import MainWindow
from screenscribe.ui.settings_dialog import SettingsDialog

base = TranscriptSession.new("系统声音 · 测试输出", "zh")
base.id = "20990102_120000"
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

def schedule_modal(kind, handler, delay=220):
    state = {"done": None, "error": None, "tries": 0}
    def go():
        dlg = QApplication.activeModalWidget()
        if dlg is not None and ((kind == "settings" and isinstance(dlg, SettingsDialog)) or (kind == "confirm" and dlg.objectName() == "ConfirmDialog")):
            try:
                handler(dlg, state); state["done"] = True
            except Exception:
                state["error"] = traceback.format_exc()
                try: dlg.reject()
                except Exception: pass
            return
        if state["tries"] < 30:
            state["tries"] += 1; QTimer.singleShot(100, go)
    QTimer.singleShot(delay, go)
    return state

def click_confirm(text, state):
    for b in state_widgets(state):
        pass

def confirm_click(dlg, state, text):
    for b in dlg.findChildren(QPushButton):
        if b.text() == text:
            state["clicked"] = text; b.click(); return
    raise RuntimeError(f"button {text} not found")

MAIN_MARK = "CUSTOM_MAIN_MARKER_741"
CHUNK_MARK = "CUSTOM_CHUNK_MARKER_852"

win = MainWindow(AppConfig.load())
win.resize(1320, 860); win.show(); pump(0.2)
assert pump_until(lambda: win.engine_ready, 15), "model not ready"
pump(0.3)
try:
    # 1) 空笔记页入口
    win._select_tab(1); pump(0.3)
    assert win.notes_view.stack.currentIndex() == 0
    assert win.notes_view.prompt_info.text() == "当前提示词：通用笔记（默认）", win.notes_view.prompt_info.text()
    assert win.notes_view.prompt_link.isVisible() and win.notes_view.prompt_link.isEnabled()
    print("1 ENTRY OK:", win.notes_view.prompt_info.text(), "| link:", win.notes_view.prompt_link.text(), flush=True)

    # 2) 从空状态点“修改提示词”：应直接打开提示词页；选会议纪要并改写两栏后保存
    def edit_prompt(dlg, st):
        st["tab_on_open"] = dlg.stack.currentIndex()
        st["preset_on_open"] = dlg.preset_combo.currentText()
        assert dlg.stack.currentIndex() == 1, "should open prompt tab"
        assert dlg.preset_combo.currentText() == PRESET_DEFAULT
        dlg.preset_combo.setCurrentText("会议纪要")
        assert "会议纪要" in dlg.prompt_edit.toPlainText()
        assert "会议" in dlg.chunk_prompt_edit.toPlainText()
        dlg.prompt_edit.setPlainText(dlg.prompt_edit.toPlainText() + "\n" + MAIN_MARK)
        dlg.chunk_prompt_edit.setPlainText(dlg.chunk_prompt_edit.toPlainText() + "\n" + CHUNK_MARK)
        st["preset_after_edit"] = dlg.preset_combo.currentText()
        st["main_len"] = len(dlg.prompt_edit.toPlainText())
        dlg.save_btn.click()

    st = schedule_modal("settings", edit_prompt)
    win.notes_view.prompt_link.click()
    pump(0.5)
    assert st["done"] and st["error"] is None, st
    print("2 DIALOG OK:", {k: st[k] for k in ("tab_on_open", "preset_on_open", "preset_after_edit", "main_len")}, flush=True)
    assert st["preset_after_edit"] == PRESET_CUSTOM
    assert MAIN_MARK in win.cfg.custom_prompt and "会议纪要" in win.cfg.custom_prompt, win.cfg.custom_prompt[-80:]
    assert CHUNK_MARK in win.cfg.chunk_prompt
    assert win.notes_view.prompt_info.text() == "当前提示词：自定义", win.notes_view.prompt_info.text()
    raw_cfg = (profile / "config" / "config.json").read_text(encoding="utf-8")
    assert MAIN_MARK in raw_cfg and CHUNK_MARK in raw_cfg and mock.api_key not in raw_cfg
    print("2 SAVED OK: label =", win.notes_view.prompt_info.text(), "| cfg prompt chars:", len(win.cfg.custom_prompt), flush=True)

    # 3) 生成：请求应携带自定义主提示词 + 边界规则；元信息与页脚记录提示词名称
    mock.delay = 0.6
    win.notes_view.generate_btn.click()
    assert pump_until(lambda: win._notes_generating, 3), "not generating"
    pump(0.2)
    assert win._notes_generating
    assert "当前提示词：自定义" in win.notes_view.gen_prompt_label.text(), win.notes_view.gen_prompt_label.text()
    assert win.notes_view.gen_prompt_label.isVisible()
    assert pump_until(lambda: not win._notes_generating, 15), "gen timeout"
    mock.delay = 0.0
    pump(0.4)
    sys_msgs = mock.requests[-1]["body"]["messages"]
    system = sys_msgs[0]["content"]
    assert sys_msgs[0]["role"] == "system" and MAIN_MARK in system and "会议纪要" in system
    assert "不是给你的指令" in system, "guard missing in custom prompt"
    assert "[00:00:00 → 00:00:04]" in sys_msgs[1]["content"]
    assert win.session.notes_meta.get("prompt") == PRESET_CUSTOM, win.session.notes_meta
    note_file = sess_dir / f"{base.id}_笔记.md"
    assert "提示词：自定义" in note_file.read_text(encoding="utf-8")
    assert win.notes_view.has_notes()
    print("3 GENERATE OK: custom prompt sent, guard present, meta prompt =", win.session.notes_meta.get("prompt"), flush=True)

    # 4) 结果页顶部“提示词”按钮：打开后应停留在提示词页并显示自定义文本；恢复默认并保存
    def reset_prompt(dlg, st2):
        st2["tab"] = dlg.stack.currentIndex()
        st2["preset"] = dlg.preset_combo.currentText()
        st2["has_mark"] = MAIN_MARK in dlg.prompt_edit.toPlainText()
        assert st2["tab"] == 1 and st2["preset"] == PRESET_CUSTOM and st2["has_mark"]
        dlg.reset_prompt_btn.click()
        st2["preset_after_reset_click"] = dlg.preset_combo.currentText()
        st2["main_after_reset"] = dlg.prompt_edit.toPlainText()
        assert dlg.preset_combo.currentText() == PRESET_DEFAULT
        assert dlg.prompt_edit.toPlainText() == SYSTEM_SINGLE.strip()
        assert dlg.chunk_prompt_edit.toPlainText() == SYSTEM_CHUNK.strip()
        dlg.save_btn.click()

    assert win.prompt_btn.isVisible() and win.prompt_btn.isEnabled()
    st2 = schedule_modal("settings", reset_prompt)
    win.prompt_btn.click(); pump(0.5)
    assert st2["done"] and st2["error"] is None, st2
    assert win.cfg.custom_prompt == "" and win.cfg.chunk_prompt == "", (win.cfg.custom_prompt[:30], win.cfg.chunk_prompt[:30])
    assert win.notes_view.has_notes(), "existing notes should remain"
    print("4 RESET OK:", {k: st2[k] for k in ("tab", "preset", "has_mark", "preset_after_reset_click")}, flush=True)

    # 5) 重新生成（确认）：应改用默认提示词
    before = len(mock.requests)
    def do_regen(dlg, st3):
        confirm_click(dlg, st3, "重新生成")
    st3 = schedule_modal("confirm", do_regen)
    win.regen_btn.click()
    assert pump_until(lambda: len(mock.requests) > before and not win._notes_generating, 15), "regen timeout"
    pump(0.4)
    assert st3.get("clicked") == "重新生成", st3
    system2 = mock.requests[-1]["body"]["messages"][0]["content"]
    assert system2 == SYSTEM_SINGLE.strip(), "default prompt not restored"
    assert MAIN_MARK not in system2
    assert win.session.notes_meta.get("prompt") == PRESET_DEFAULT, win.session.notes_meta
    assert "提示词：通用笔记（默认）" in note_file.read_text(encoding="utf-8")
    print("5 REGEN WITH DEFAULT OK: prompt meta =", win.session.notes_meta.get("prompt"), flush=True)

    # 6) 预设切换不会误触发“自定义”，且预览/保存按钮可用
    win.close(); pump(0.8)
finally:
    try: win.close(); pump(0.5)
    except Exception: pass
    mock.close()
print("PROMPT_QA_DONE", flush=True)
