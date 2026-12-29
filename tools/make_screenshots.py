import os, sys, time, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
src = ROOT / ".cache" / "qa_profile"
prof = ROOT / ".cache" / "shot_profile"
if prof.exists():
    shutil.rmtree(prof)
shutil.copytree(src, prof)
os.environ["SCREENSCRIBE_DATA_DIR"] = str(prof)
OUT = ROOT / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from screenscribe.config import AppConfig
from screenscribe.ui.theme import apply_theme, repolish, ACCENT
from screenscribe.ui.main_window import MainWindow
from screenscribe.ui.settings_dialog import SettingsDialog

app = QApplication([sys.argv[0]])
apply_theme(app)

def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.02)
    app.processEvents()

def grab(widget, name):
    pump(0.35)
    widget.grab().save(str(OUT / name), "PNG")
    print("saved", name, flush=True)

# 1) 启动空状态：来自最终 exe 的启动截图
shutil.copy2(ROOT / ".cache" / "shots" / "final_exe_empty.png", OUT / "01_empty.png")

cfg = AppConfig.load()
win = MainWindow(cfg)
win.setAttribute(Qt.WA_DontShowOnScreen, True)
win.resize(1320, 860)
win.show()
pump(1.2)
assert win.session is not None and win.notes_view.has_notes()

# 2) 带时间戳的正式转写
win._select_tab(0)
grab(win, "02_transcript.png")

# 3) Markdown 笔记结果页（源稿 + 预览）
win._select_tab(1)
grab(win, "06_notes.png")

# 4) 笔记空状态（已有转写，尚未生成）
win.notes_view.reset_state()
win._notes_error = ""
win._update_notes_empty()
win._select_tab(1)
grab(win, "04_notes_empty.png")

# 5) 生成中
win.notes_view.show_generating("正在生成笔记…", 2, 4, prompt_name="通用笔记（默认）")
grab(win, "05_generating.png")

# 6) 实时聆听态（视觉演示：两句已结算 + 云端正在识别第三句）
win._select_tab(0)
tv = win.transcript_view
win.session.sentences = win.session.sentences[:2]
win.session.duration = 8.0
win._update_tabs()
tv.reset()
tv.set_session_meta(win.session.title, win._meta_text())
for s in win.session.sentences[:2]:
    tv.add_sentence(s)
tv.begin_live()
tv.set_partial("", 4.21)   # 云端没有字级流式预览：显示“正在识别这一句…”
win.elapsed_label.setText("00:00:08")
win.rail_count_label.setText("2 句")
win._set_rail_state("正在识别这一句（云端）…", "live", dot_active=True, dot_color=ACCENT)
win.primary_btn.setText("停止聆听")
win.primary_btn.setProperty("listening", "true")
repolish(win.primary_btn)
win.source_combo.setEnabled(False)
win.refresh_btn.setEnabled(False)
win.settings_btn.setEnabled(False)
win.level_meter.set_active(True)
for v in (0.05, 0.12, 0.24, 0.16, 0.34, 0.58, 0.42, 0.3, 0.48, 0.72, 0.5, 0.28, 0.4, 0.63, 0.36, 0.22, 0.45, 0.6, 0.3, 0.2, 0.42, 0.55, 0.35, 0.62, 0.8, 0.4, 0.3, 0.46):
    win.level_meter.push(v)
    pump(0.015)
grab(win, "03_live.png")
win.level_meter.set_active(False)

# 7) 设置弹窗三个标签页（干净默认值：DeepSeek 预设、空 Key；未设置环境变量时提示更干净）
os.environ.pop("DASHSCOPE_API_KEY", None)
dlg = SettingsDialog(AppConfig(), win)
dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
dlg.show()
grab(dlg, "07_api.png")
dlg.tab_asr_btn.click()
grab(dlg, "08_asr.png")
dlg.tab_prompt_btn.click()
grab(dlg, "09_prompts.png")
dlg.close()
pump(0.2)
win.close()
pump(0.5)
print("all:", sorted(p.name for p in OUT.iterdir()))
