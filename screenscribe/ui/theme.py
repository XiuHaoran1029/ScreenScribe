"""界面主题：纸墨底色 + 松绿侧栏 + 朱砂强调色。"""
from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget

from ..paths import asset_path, resource_dir

# 色板
INK = "#1F2A25"
INK_SOFT = "#2A3832"
INK_LINE = "#3A4A43"
PAPER = "#F4F0E7"
CARD = "#FCFAF5"
CARD_ALT = "#F8F4EC"
LINE = "#E3DCCF"
LINE_SOFT = "#ECE6DA"
TEXT = "#1E2522"
TEXT_SOFT = "#4B544E"
MUTED = "#85877D"
FAINT = "#A8A295"
ACCENT = "#C95436"
ACCENT_HOVER = "#D96546"
ACCENT_PRESSED = "#B4472D"
ACCENT_SOFT = "#F5E2DA"
RAIL_TEXT = "#F3EDDF"
RAIL_MUTED = "#96A69C"
JADE = "#6FA58F"
AMBER = "#D9A15B"
ERROR = "#B23A2A"
OK = "#2F7A5F"

UI_FAMILIES = ["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "Arial"]


def ui_font(size: float = 10.0, weight: QFont.Weight = QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(UI_FAMILIES)
    f.setPointSizeF(size)
    f.setWeight(weight)
    return f


def serif_font(size: float = 14.0, weight: QFont.Weight = QFont.Normal, spacing: float = 0.0) -> QFont:
    f = QFont()
    f.setFamilies(["SimSun", "NSimSun", "STSong", "Microsoft YaHei UI"])
    f.setPointSizeF(size)
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def mono_font(size: float = 10.0, weight: QFont.Weight = QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(["Consolas", "Cascadia Mono", "Courier New"])
    f.setPointSizeF(size)
    f.setWeight(weight)
    return f


def body_doc_font(size: float = 12.0) -> QFont:
    """文档预览正文：中文宋体小四、英文 Times New Roman 小四、纯黑。"""
    f = QFont()
    f.setFamilies(["Times New Roman", "SimSun"])
    f.setPointSizeF(size)
    return f


def repolish(w: QWidget) -> None:
    st = w.style()
    if st is not None:
        st.unpolish(w)
        st.polish(w)
    w.update()


def build_qss() -> str:
    assets = (resource_dir() / "assets").as_posix()
    if not (resource_dir() / "assets").exists():
        assets = asset_path("app.ico").parent.as_posix()
    return """
* { outline: none; }
QWidget { color: #1E2522; font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"; font-size: 13px; }
QMainWindow, QWidget#Root { background: #F4F0E7; }
QDialog { background: #F4F0E7; }
QToolTip { background: #1F2A25; color: #F3EDDF; border: 1px solid #43564D; padding: 6px 9px; font-size: 12px; }

/* ---------- 侧栏 ---------- */
QWidget#Rail { background: #1F2A25; }
QWidget#Rail QLabel { color: #F3EDDF; background: transparent; }
QLabel#BrandName { color: #F8F1E2; }
QLabel#BrandEn { color: #93A399; }
QLabel#RailTagline { color: #9EADA4; font-size: 12px; }
QLabel#RailSection { color: #8C9D93; font-size: 11px; }
QLabel#RailCaption { color: #8C9D93; font-size: 11px; }
QLabel#RailFoot { color: #7F9087; font-size: 11px; }
QLabel#RailAsrPill {
    background: #2A3832; border: 1px solid #3C4D45; border-radius: 9px;
    padding: 9px 12px; color: #F3EDDF; font-family: "Consolas"; font-size: 12px;
}
QFrame#RailDivider { background: #33443C; max-height: 1px; min-height: 1px; border: none; }

QWidget#Rail QComboBox {
    background: #2A3832; border: 1px solid #3C4D45; border-radius: 9px;
    padding: 9px 34px 9px 12px; color: #F3EDDF; font-size: 13px; min-height: 21px;
}
QWidget#Rail QComboBox:hover { border-color: #55695F; background: #2D3C35; }
QWidget#Rail QComboBox:focus { border-color: #C95436; }
QWidget#Rail QComboBox:disabled { background: #24302B; color: #76867D; border-color: #2F3D37; }
QWidget#Rail QComboBox::drop-down { border: none; width: 30px; subcontrol-origin: padding; subcontrol-position: center right; }
QWidget#Rail QComboBox::down-arrow { image: url(__ASSETS__/chevron_down_light.png); width: 12px; height: 12px; }
QWidget#Rail QComboBox::down-arrow:disabled { image: none; }
QWidget#Rail QComboBox QAbstractItemView {
    background: #26332E; color: #F3EDDF; border: 1px solid #43564D; border-radius: 8px;
    padding: 6px; outline: 0; selection-background-color: #40544B; selection-color: #FFFFFF;
}
QWidget#Rail QComboBox QAbstractItemView::item { min-height: 30px; padding: 4px 8px; border-radius: 5px; }

QPushButton#PrimaryRail {
    background: #C95436; color: #FFF8EC; border: none; border-radius: 10px;
    padding: 14px 16px; font-size: 15px; font-weight: 600;
}
QPushButton#PrimaryRail:hover { background: #D96546; }
QPushButton#PrimaryRail:pressed { background: #B4472D; }
QPushButton#PrimaryRail:disabled { background: #3A4741; color: #8B9990; }
QPushButton#PrimaryRail[listening="true"] { background: #E9DFCB; color: #1F2A25; }
QPushButton#PrimaryRail[listening="true"]:hover { background: #F2E9D7; }
QPushButton#PrimaryRail[listening="true"]:pressed { background: #D9CEB7; }
QPushButton#PrimaryRail[listening="true"]:disabled { background: #3A4741; color: #8B9990; }

QPushButton#RailGhost {
    background: transparent; border: 1px solid #3C4D45; border-radius: 9px;
    padding: 9px 10px; color: #D8D2C4; font-size: 12px;
}
QPushButton#RailGhost:hover { background: #2A3832; border-color: #55695F; color: #F3EDDF; }
QPushButton#RailGhost:pressed { background: #24312C; }
QPushButton#RailRefresh {
    background: transparent; border: 1px solid #3C4D45; border-radius: 9px; padding: 0;
    min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px;
}
QPushButton#RailRefresh:hover { background: #2A3832; border-color: #55695F; }
QPushButton#RailRefresh:pressed { background: #24312C; }
QPushButton#RailRefresh:disabled { border-color: #2F3D37; }
QPushButton#RailLink {
    background: transparent; border: none; color: #9EADA4; font-size: 12px;
    padding: 5px 0; text-align: left;
}
QPushButton#RailLink:hover { color: #F3EDDF; }

QFrame#RailCard { background: #25332D; border: 1px solid #31423A; border-radius: 12px; }
QLabel#ElapsedLabel { color: #F8F1E2; font-family: "Consolas"; font-size: 31px; font-weight: 600; }
QLabel#RailCount { color: #B9B5A8; font-size: 12px; }
QLabel#RailState { color: #D5D0C2; font-size: 12px; }
QLabel#RailState[tone="live"] { color: #F2B9A5; }
QLabel#RailState[tone="ok"] { color: #A9D6C3; }
QLabel#RailState[tone="warn"] { color: #E7C38F; }
QLabel#RailState[tone="error"] { color: #F0A494; }

/* ---------- 顶栏 ---------- */
QWidget#TopBar { background: transparent; }
QPushButton#TopTab {
    background: transparent; border: none; border-bottom: 2px solid transparent;
    padding: 6px 2px 10px 2px; color: #8A887E; font-size: 15px; font-weight: 500;
}
QPushButton#TopTab:hover { color: #3F4842; }
QPushButton#TopTab:checked { color: #1E2522; font-weight: 600; border-bottom: 2px solid #C95436; }

QPushButton#GhostBtn {
    background: transparent; border: 1px solid #D9D1C3; border-radius: 8px;
    padding: 7px 13px; color: #3E4842; font-size: 12px;
}
QPushButton#GhostBtn:hover { background: #EDE7DC; border-color: #C9C0B0; color: #1E2522; }
QPushButton#GhostBtn:pressed { background: #E4DDD0; }
QPushButton#GhostBtn:disabled { color: #B3AC9F; border-color: #E6E0D4; }

QPushButton#PrimaryBtn {
    background: #C95436; color: #FFF8EC; border: none; border-radius: 10px;
    padding: 12px 24px; font-size: 14px; font-weight: 600;
}
QPushButton#PrimaryBtn:hover { background: #D96546; }
QPushButton#PrimaryBtn:pressed { background: #B4472D; }
QPushButton#PrimaryBtn:disabled { background: #D8CFC0; color: #9D978A; }

QPushButton#LinkBtn { background: transparent; border: none; color: #B4492F; font-size: 12px; padding: 4px 6px; }
QPushButton#LinkBtn:hover { color: #8F3420; }
QPushButton#LinkBtn:disabled { color: #B9B2A5; }

/* ---------- 卡片与转写 ---------- */
QFrame#PaperCard { background: #FCFAF5; border: 1px solid #E3DCCF; border-radius: 14px; }
QFrame#PaperCard QLabel { background: transparent; }
QFrame#PaperHeaderLine { background: #ECE6DA; max-height: 1px; min-height: 1px; border: none; }
QScrollArea#TranscriptScroll { background: transparent; border: none; }
QScrollArea#TranscriptScroll > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 2px 4px 2px; }
QScrollBar::handle:vertical { background: #D5CCBD; border-radius: 3px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: #BFB5A4; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QLabel#PaperTitle { color: #1E2522; font-family: "SimSun"; font-size: 16px; font-weight: 700; }
QLabel#PaperMeta { color: #8B887D; font-size: 12px; }
QLabel#RowIndex { color: #A8A295; font-family: "Consolas"; font-size: 10px; }
QLabel#RowTimeStart { color: #B4492F; font-family: "Consolas"; font-size: 13px; font-weight: 600; }
QLabel#RowTimeEnd { color: #939083; font-family: "Consolas"; font-size: 10px; }
QLabel#RowText { color: #1E2522; font-family: "SimSun"; font-size: 17px; }
QLabel#RowLiveTag { color: #B4492F; font-size: 11px; }
QLabel#RowLiveTime { color: #B4492F; font-family: "Consolas"; font-size: 12px; font-weight: 600; }
QLabel#RowLiveText { color: #444D47; font-family: "SimSun"; font-size: 17px; }
QLabel#RowLiveHint { color: #9A968A; font-family: "SimSun"; font-size: 15px; }
QLabel#FooterLabel { color: #918E82; font-size: 11px; }
QLabel#FooterStrong { color: #5A625C; font-size: 12px; }

QLabel#EmptyTitle { color: #1E2522; font-family: "SimSun"; font-size: 23px; font-weight: 700; }
QLabel#EmptyDesc { color: #6E7269; font-size: 13px; }
QLabel#ChipLabel { color: #59635C; background: #F3EEE4; border: 1px solid #E2DACB; border-radius: 11px; padding: 5px 12px; font-size: 12px; }
QLabel#EmptyFoot { color: #969285; font-size: 12px; }

QFrame#NoticeBar { background: #FBECE6; border: 1px solid #EFC9BA; border-radius: 10px; }
QLabel#NoticeText { color: #8E3624; font-size: 12px; }

/* ---------- 笔记 ---------- */
QFrame#NotePanel { background: #FCFAF5; border: 1px solid #E3DCCF; border-radius: 14px; }
QFrame#NotePanel QLabel { background: transparent; }
QLabel#PanelTitle { color: #3A443E; font-size: 12px; font-weight: 600; }
QLabel#PanelHint { color: #9A968A; font-size: 11px; }
QPlainTextEdit#NoteEditor {
    background: transparent; border: none; color: #232925;
    font-family: "Microsoft YaHei UI"; font-size: 13px; padding: 2px;
    selection-background-color: #EBC3B5; selection-color: #1E2522;
}
QTextBrowser#NotePreview {
    background: transparent; border: none; color: #000000; padding: 2px 4px 2px 0;
    font-family: "Times New Roman", "SimSun"; font-size: 12pt;
    selection-background-color: #EBC3B5; selection-color: #000000;
}
QFrame#NotesEmptyCard { background: #FCFAF5; border: 1px solid #E3DCCF; border-radius: 14px; }
QFrame#NotesEmptyCard QLabel { background: transparent; }
QLabel#NotesTitle { color: #1E2522; font-family: "SimSun"; font-size: 23px; font-weight: 700; }
QLabel#NotesDesc { color: #636A63; font-size: 13px; }
QLabel#NotesPrivacy { color: #969285; font-size: 12px; }
QLabel#ErrorBanner { color: #8E3624; background: #FBECE6; border: 1px solid #EFC9BA; border-radius: 9px; padding: 10px 12px; font-size: 12px; }
QLabel#StageLabel { color: #5D655F; font-size: 12px; }
QProgressBar#NotesProgress { background: #ECE5D8; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; }
QProgressBar#NotesProgress::chunk { background: #C95436; border-radius: 2px; }

/* ---------- 弹窗 ---------- */
QLabel#DialogTitle { color: #1E2522; font-family: "SimSun"; font-size: 22px; font-weight: 700; }
QLabel#DialogSubtitle { color: #7A7D73; font-size: 12px; }
QLabel#SectionLabel { color: #1F2A25; font-size: 14px; font-weight: 600; }
QLabel#SectionHint { color: #8D8B80; font-size: 12px; }
QLabel#FieldLabel { color: #4B544E; font-size: 12px; }
QLabel#HelpLabel { color: #8D8B80; font-size: 11px; }
QFrame#DialogLine { background: #E1DACD; max-height: 1px; min-height: 1px; border: none; }
QLineEdit, QComboBox#LightCombo, QSpinBox {
    background: #FCFAF5; border: 1px solid #D8D0C2; border-radius: 8px;
    padding: 8px 11px; color: #1E2522; font-size: 13px; min-height: 21px;
    selection-background-color: #EBC3B5; selection-color: #1E2522;
}
QLineEdit:focus, QComboBox#LightCombo:focus, QSpinBox:focus { border-color: #C95436; }
QLineEdit:disabled, QComboBox#LightCombo:disabled, QSpinBox:disabled { background: #EFEAE1; color: #A39C8F; }
QComboBox#LightCombo { padding-right: 30px; }
QComboBox#LightCombo::drop-down { border: none; width: 28px; subcontrol-origin: padding; subcontrol-position: center right; }
QComboBox#LightCombo::down-arrow { image: url(__ASSETS__/chevron_down_dark.png); width: 12px; height: 12px; }
QComboBox#LightCombo QAbstractItemView {
    background: #FCFAF5; color: #1E2522; border: 1px solid #D8D0C2;
    padding: 5px; outline: 0; selection-background-color: #F1E6DB; selection-color: #1E2522;
}
QComboBox#LightCombo QAbstractItemView::item { min-height: 28px; padding: 3px 8px; }
QSpinBox::up-button, QSpinBox::down-button { width: 18px; border: none; background: transparent; }
QCheckBox { color: #3E4641; font-size: 12px; spacing: 8px; }
QCheckBox::indicator { width: 17px; height: 17px; border: 1px solid #BFB7A8; border-radius: 4px; background: #FCFAF5; }
QCheckBox::indicator:hover { border-color: #C95436; }
QCheckBox::indicator:checked { background: #C95436; border-color: #C95436; image: url(__ASSETS__/check_light.png); width: 17px; height: 17px; }
QPushButton#DialogTab {
    background: transparent; border: none; border-bottom: 2px solid transparent;
    padding: 4px 2px 7px 2px; color: #8A887E; font-size: 14px; font-weight: 500;
}
QPushButton#DialogTab:hover { color: #3F4842; }
QPushButton#DialogTab:checked { color: #1E2522; font-weight: 600; border-bottom: 2px solid #C95436; }
QPlainTextEdit#PromptEditor, QPlainTextEdit#PromptEditorSmall {
    background: #FCFAF5; border: 1px solid #D8D0C2; border-radius: 8px;
    padding: 8px 10px; color: #1E2522; font-family: "Microsoft YaHei UI"; font-size: 12px;
    selection-background-color: #EBC3B5; selection-color: #1E2522;
}
QPlainTextEdit#PromptEditor:focus, QPlainTextEdit#PromptEditorSmall:focus { border-color: #C95436; }
QPushButton#EyeBtn {
    background: #FCFAF5; border: 1px solid #D8D0C2; border-radius: 8px;
    padding: 8px 10px; color: #4B544E; font-size: 12px; min-height: 21px;
}
QPushButton#EyeBtn:hover { background: #EFEAE1; }
QLabel#TestStatus { font-size: 12px; color: #8D8B80; }
QLabel#TestStatus[tone="ok"] { color: #2F7A5F; }
QLabel#TestStatus[tone="error"] { color: #B23A2A; }
QLabel#TestStatus[tone="busy"] { color: #8A6A3A; }

QLabel#ConfirmTitle { color: #1E2522; font-family: "SimSun"; font-size: 18px; font-weight: 700; }
QLabel#ConfirmBody { color: #5A625C; font-size: 13px; }

QLabel#Toast { background: #1F2A25; color: #F3EDDF; border-radius: 10px; padding: 10px 18px; font-size: 13px; }
""".replace("__ASSETS__", assets)


def apply_theme(app: QApplication) -> None:
    app.setFont(ui_font(10.0))
    app.setStyleSheet(build_qss())
