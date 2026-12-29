"""主工作区页面：转写时间线页与 Markdown 笔记页。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPainterPath, QPen, QTextBlockFormat, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from ..asr import Sentence, format_timestamp
from . import theme
from .theme import body_doc_font, repolish
from .widgets import Chip, EmptyTranscript, LiveRow, NoticeBar, PulsingDot, SentenceRow


class TranscriptView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[SentenceRow] = []
        self._auto_scroll = True
        self._prog_scroll = False
        self._listening = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.card = QFrame(self)
        self.card.setObjectName("PaperCard")
        root.addWidget(self.card)

        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        # ---- 纸页头部 ----
        header = QWidget(self.card)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(26, 19, 26, 15)
        hl.setSpacing(12)
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(4)
        self.title_label = QLabel("屏幕语音笔记", header)
        self.title_label.setObjectName("PaperTitle")
        self.meta_label = QLabel("等待开始 · 云端识别", header)
        self.meta_label.setObjectName("PaperMeta")
        self.meta_label.setWordWrap(True)
        titles.addWidget(self.title_label)
        titles.addWidget(self.meta_label)
        hl.addLayout(titles, 1)
        self.live_badge = QLabel("聆听中", header)
        self.live_badge.setStyleSheet(
            "color: #B4492F; background: #F5E2DA; border: 1px solid #EDCDBF; border-radius: 10px;"
            " padding: 4px 11px; font-size: 11px;"
        )
        self.live_badge.hide()
        hl.addWidget(self.live_badge, 0, Qt.AlignTop)
        cl.addWidget(header)

        line = QFrame(self.card)
        line.setObjectName("PaperHeaderLine")
        line.setFrameShape(QFrame.NoFrame)
        cl.addWidget(line)

        # ---- 提示条 ----
        notice_wrap = QWidget(self.card)
        nwl = QVBoxLayout(notice_wrap)
        nwl.setContentsMargins(20, 12, 20, 0)
        nwl.setSpacing(0)
        self.notice = NoticeBar(notice_wrap)
        nwl.addWidget(self.notice)
        cl.addWidget(notice_wrap)

        # ---- 滚动内容 ----
        self.scroll = QScrollArea(self.card)
        self.scroll.setObjectName("TranscriptScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setStyleSheet("background: transparent;")
        self.scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.content = QWidget()
        self.content.setStyleSheet("background: transparent;")
        content_lay = QVBoxLayout(self.content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)

        self.empty = EmptyTranscript(self.content)
        content_lay.addWidget(self.empty)

        self.list_wrap = QWidget(self.content)
        self.list_wrap.setStyleSheet("background: transparent;")
        ll = QVBoxLayout(self.list_wrap)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        self.live_row = LiveRow(self.list_wrap)
        self.live_row.hide()
        ll.addWidget(self.live_row)
        ll.addStretch(1)
        self.rows_layout = ll
        self.list_wrap.hide()
        content_lay.addWidget(self.list_wrap)

        self.scroll.setWidget(self.content)
        cl.addWidget(self.scroll, 1)
        self.scroll.verticalScrollBar().valueChanged.connect(self._on_scroll)

        foot_line = QFrame(self.card)
        foot_line.setObjectName("PaperHeaderLine")
        foot_line.setFrameShape(QFrame.NoFrame)
        cl.addWidget(foot_line)

        # ---- 纸页底部 ----
        footer = QWidget(self.card)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(26, 11, 26, 12)
        fl.setSpacing(10)
        self.model_dot = PulsingDot(theme.OK, footer)
        self.model_label = QLabel("云端识别 qwen-audio-3.0-asr-flash · 音频仅在识别时上传", footer)
        self.model_label.setObjectName("FooterLabel")
        fl.addWidget(self.model_dot)
        fl.addWidget(self.model_label)
        fl.addStretch(1)
        self.back_btn = QPushButton("回到底部", footer)
        self.back_btn.setObjectName("LinkBtn")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.clicked.connect(self.scroll_to_bottom)
        self.back_btn.hide()
        fl.addWidget(self.back_btn)
        self.count_label = QLabel("共 0 句 · 0 字", footer)
        self.count_label.setObjectName("FooterStrong")
        fl.addWidget(self.count_label)
        cl.addWidget(footer)

    # ---------- 元信息 ----------
    def set_session_meta(self, title: str, meta: str):
        self.title_label.setText(title or "屏幕语音笔记")
        self.meta_label.setText(meta or "")

    def set_listening(self, listening: bool):
        self._listening = listening
        self.live_badge.setVisible(listening)

    # ---------- 空 / 列表切换 ----------
    def reset(self):
        for row in self.rows:
            self.rows_layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self.rows = []
        self.live_row.stop_listening()
        self.live_row.hide()
        self.list_wrap.hide()
        self.empty.show()
        self.notice.clear()
        self.back_btn.hide()
        self.set_footer(0, 0)
        self.set_listening(False)
        self._auto_scroll = True

    def begin_live(self):
        self.empty.hide()
        self.list_wrap.show()
        self.live_row.start_listening()
        self.live_row.show()
        self.notice.clear()
        self.set_listening(True)
        self._auto_scroll = True
        self.scroll_to_bottom()

    def end_live(self):
        self.live_row.stop_listening()
        self.live_row.hide()
        self.set_listening(False)
        if not self.rows:
            self.list_wrap.hide()
            self.empty.show()

    def set_partial(self, text: str, start: float):
        if not self.list_wrap.isVisible():
            self.empty.hide()
            self.list_wrap.show()
        self.live_row.set_partial(text, start)
        if self._auto_scroll:
            self.scroll_to_bottom()

    def clear_partial(self):
        self.live_row.set_partial("", 0.0)

    # ---------- 句子 ----------
    def add_sentence(self, s: Sentence):
        if self.rows:
            self.rows[-1].set_latest(False)
        idx = len(self.rows) + 1
        row = SentenceRow(idx, s, self.list_wrap)
        row.set_latest(True)
        # 始终插在实时行之前
        insert_at = max(0, self.rows_layout.count() - 2)
        self.rows_layout.insertWidget(insert_at, row)
        self.rows.append(row)
        if not self.list_wrap.isVisible():
            self.empty.hide()
            self.list_wrap.show()
        chars = sum(len("".join(r.sentence.text.split())) for r in self.rows)
        self.set_footer(len(self.rows), chars)
        if self._auto_scroll:
            self.scroll_to_bottom()

    def set_footer(self, count: int, chars: int):
        self.count_label.setText(f"共 {count} 句 · {chars} 字")

    # ---------- 滚动 ----------
    def _on_scroll(self, value: int):
        if self._prog_scroll:
            return
        sb = self.scroll.verticalScrollBar()
        self._auto_scroll = value >= sb.maximum() - 36
        self.back_btn.setVisible((not self._auto_scroll) and bool(self.rows))

    def scroll_to_bottom(self):
        QTimer.singleShot(0, self._do_scroll_to_bottom)

    def _do_scroll_to_bottom(self):
        sb = self.scroll.verticalScrollBar()
        self._prog_scroll = True
        sb.setValue(sb.maximum())
        self._prog_scroll = False
        self._auto_scroll = True
        self.back_btn.hide()


class DocGlyph(QWidget):
    """空笔记页的小插画：一张纸，几行字。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(72, 80)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        x, y, w, h = 12.0, 6.0, 46.0, 60.0
        path = QPainterPath()
        fold = 12.0
        path.moveTo(x, y + 4)
        path.quadTo(x, y, x + 4, y)
        path.lineTo(x + w - fold, y)
        path.lineTo(x + w, y + fold)
        path.lineTo(x + w, y + h - 4)
        path.quadTo(x + w, y + h, x + w - 4, y + h)
        path.lineTo(x + 4, y + h)
        path.quadTo(x, y + h, x, y + h - 4)
        path.closeSubpath()
        p.setPen(QPen(QColor("#D8CFBF"), 1.4))
        p.setBrush(QColor("#FBF7EE"))
        p.drawPath(path)
        # 折角
        p.setPen(QPen(QColor("#D8CFBF"), 1.3))
        p.drawLine(QPointF(x + w - fold, y), QPointF(x + w - fold, y + fold))
        p.drawLine(QPointF(x + w - fold, y + fold), QPointF(x + w, y + fold))
        # 文本线
        p.setPen(QPen(QColor("#B9AE9C"), 2.6, Qt.SolidLine, Qt.RoundCap))
        for i, frac in enumerate((0.72, 0.90, 0.62, 0.82)):
            yy = y + 24 + i * 8.5
            p.drawLine(QPointF(x + 8, yy), QPointF(x + 8 + (w - 16) * frac, yy))
        # 朱砂小点
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        p.drawEllipse(QPointF(x + w + 7, y + h - 8), 5.0, 5.0)


class NotesView(QWidget):
    generate_requested = Signal()
    cancel_requested = Signal()
    notes_edited = Signal(str)
    prompt_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._programmatic = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(280)
        self._preview_timer.timeout.connect(self._render_from_editor)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(450)
        self._save_timer.timeout.connect(self._emit_edited)
        self._has_notes = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.stack = QStackedWidget(self)
        root.addWidget(self.stack)

        # ---------- 0. 空状态 ----------
        empty_wrap = QWidget(self)
        ew = QVBoxLayout(empty_wrap)
        ew.setContentsMargins(0, 0, 0, 0)
        ew.setSpacing(0)
        card = QFrame(empty_wrap)
        card.setObjectName("NotesEmptyCard")
        ew.addWidget(card)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(40, 24, 40, 24)
        cl.setSpacing(0)
        cl.addStretch(3)
        glyph_row = QHBoxLayout()
        glyph_row.addStretch(1)
        glyph_row.addWidget(DocGlyph(card))
        glyph_row.addStretch(1)
        cl.addLayout(glyph_row)
        cl.addSpacing(10)
        self.empty_title = QLabel("把刚才听到的，整理成可复习的笔记。", card)
        self.empty_title.setObjectName("NotesTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_title.setWordWrap(True)
        cl.addWidget(self.empty_title)
        cl.addSpacing(10)
        self.empty_desc = QLabel("根据带时间戳的转写稿，生成概要、核心要点、内容脉络、待办与关键术语。", card)
        self.empty_desc.setObjectName("NotesDesc")
        self.empty_desc.setAlignment(Qt.AlignCenter)
        self.empty_desc.setWordWrap(True)
        cl.addWidget(self.empty_desc)
        cl.addSpacing(8)
        self.empty_privacy = QLabel("语音识别与笔记生成均通过云端接口；转写与笔记保存在本机。", card)
        self.empty_privacy.setObjectName("NotesPrivacy")
        self.empty_privacy.setAlignment(Qt.AlignCenter)
        self.empty_privacy.setWordWrap(True)
        cl.addWidget(self.empty_privacy)
        cl.addSpacing(16)
        self.error_label = QLabel("", card)
        self.error_label.setObjectName("ErrorBanner")
        self.error_label.setWordWrap(True)
        self.error_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.error_label.setMaximumWidth(560)
        self.error_label.hide()
        err_row = QHBoxLayout()
        err_row.addStretch(1)
        err_row.addWidget(self.error_label)
        err_row.addStretch(1)
        cl.addLayout(err_row)
        cl.addSpacing(4)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.generate_btn = QPushButton("生成 Markdown 笔记", card)
        self.generate_btn.setObjectName("PrimaryBtn")
        self.generate_btn.setCursor(Qt.PointingHandCursor)
        self.generate_btn.clicked.connect(self.generate_requested.emit)
        btn_row.addWidget(self.generate_btn)
        btn_row.addStretch(1)
        cl.addLayout(btn_row)
        cl.addSpacing(10)
        self.empty_hint = QLabel("", card)
        self.empty_hint.setObjectName("HelpLabel")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setWordWrap(True)
        cl.addWidget(self.empty_hint)
        cl.addSpacing(4)
        prompt_row = QHBoxLayout()
        prompt_row.setContentsMargins(0, 0, 0, 0)
        prompt_row.setSpacing(4)
        prompt_row.addStretch(1)
        self.prompt_info = QLabel("当前提示词：通用笔记（默认）", card)
        self.prompt_info.setObjectName("HelpLabel")
        self.prompt_link = QPushButton("修改提示词", card)
        self.prompt_link.setObjectName("LinkBtn")
        self.prompt_link.setCursor(Qt.PointingHandCursor)
        self.prompt_link.setToolTip("打开设置中的「自定义提示词」页")
        self.prompt_link.clicked.connect(self.prompt_requested.emit)
        prompt_row.addWidget(self.prompt_info)
        prompt_row.addWidget(self.prompt_link)
        prompt_row.addStretch(1)
        cl.addLayout(prompt_row)
        cl.addStretch(4)
        self.stack.addWidget(empty_wrap)

        # ---------- 1. 生成中 ----------
        gen_wrap = QWidget(self)
        gw = QVBoxLayout(gen_wrap)
        gw.setContentsMargins(0, 0, 0, 0)
        gw.setSpacing(0)
        gcard = QFrame(gen_wrap)
        gcard.setObjectName("NotesEmptyCard")
        gw.addWidget(gcard)
        gl = QVBoxLayout(gcard)
        gl.setContentsMargins(48, 30, 48, 30)
        gl.setSpacing(0)
        gl.addStretch(4)
        dot_row = QHBoxLayout()
        dot_row.addStretch(1)
        self.gen_dot = PulsingDot(theme.ACCENT, gcard)
        dot_row.addWidget(self.gen_dot)
        dot_row.addStretch(1)
        gl.addLayout(dot_row)
        gl.addSpacing(14)
        self.stage_label = QLabel("正在准备…", gcard)
        self.stage_label.setObjectName("EmptyTitle")
        self.stage_label.setAlignment(Qt.AlignCenter)
        self.stage_label.setWordWrap(True)
        gl.addWidget(self.stage_label)
        gl.addSpacing(10)
        sub = QLabel("正在阅读带时间戳的转写稿，梳理结构并压缩重复内容。", gcard)
        sub.setObjectName("NotesDesc")
        sub.setAlignment(Qt.AlignCenter)
        sub.setWordWrap(True)
        gl.addWidget(sub)
        gl.addSpacing(8)
        self.gen_prompt_label = QLabel("", gcard)
        self.gen_prompt_label.setObjectName("HelpLabel")
        self.gen_prompt_label.setAlignment(Qt.AlignCenter)
        self.gen_prompt_label.setWordWrap(True)
        gl.addWidget(self.gen_prompt_label)
        gl.addSpacing(20)
        bar_row = QHBoxLayout()
        bar_row.addStretch(1)
        self.progress = QProgressBar(gcard)
        self.progress.setObjectName("NotesProgress")
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(340)
        bar_row.addWidget(self.progress)
        bar_row.addStretch(1)
        gl.addLayout(bar_row)
        gl.addSpacing(20)
        cancel_row = QHBoxLayout()
        cancel_row.addStretch(1)
        self.cancel_btn = QPushButton("取消生成", gcard)
        self.cancel_btn.setObjectName("GhostBtn")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        cancel_row.addWidget(self.cancel_btn)
        cancel_row.addStretch(1)
        gl.addLayout(cancel_row)
        gl.addSpacing(12)
        gen_hint = QLabel("长文会先分段速记再汇总；若正在等待接口返回，取消会在当前请求结束后生效。", gcard)
        gen_hint.setObjectName("HelpLabel")
        gen_hint.setAlignment(Qt.AlignCenter)
        gen_hint.setWordWrap(True)
        gl.addWidget(gen_hint)
        gl.addStretch(5)
        self.stack.addWidget(gen_wrap)

        # ---------- 2. 结果 ----------
        result_wrap = QWidget(self)
        rw = QVBoxLayout(result_wrap)
        rw.setContentsMargins(0, 0, 0, 0)
        rw.setSpacing(0)
        self.splitter = QSplitter(Qt.Horizontal, result_wrap)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(12)

        left_panel = QFrame(self.splitter)
        left_panel.setObjectName("NotePanel")
        lpl = QVBoxLayout(left_panel)
        lpl.setContentsMargins(0, 0, 0, 0)
        lpl.setSpacing(0)
        lh = QHBoxLayout()
        lh.setContentsMargins(20, 14, 18, 6)
        lt = QLabel("Markdown 源稿", left_panel)
        lt.setObjectName("PanelTitle")
        lhint = QLabel("可直接编辑 · 自动保存", left_panel)
        lhint.setObjectName("PanelHint")
        lh.addWidget(lt)
        lh.addStretch(1)
        lh.addWidget(lhint)
        lpl.addLayout(lh)
        self.editor = QPlainTextEdit(left_panel)
        self.editor.setObjectName("NoteEditor")
        self.editor.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.editor.setPlaceholderText("Markdown 笔记会显示在这里…")
        self.editor.setTabChangesFocus(True)
        self.editor.textChanged.connect(self._on_editor_changed)
        ew2 = QVBoxLayout()
        ew2.setContentsMargins(18, 0, 14, 16)
        ew2.addWidget(self.editor)
        lpl.addLayout(ew2, 1)

        right_panel = QFrame(self.splitter)
        right_panel.setObjectName("NotePanel")
        rpl = QVBoxLayout(right_panel)
        rpl.setContentsMargins(0, 0, 0, 0)
        rpl.setSpacing(0)
        rh = QHBoxLayout()
        rh.setContentsMargins(20, 14, 18, 6)
        rt = QLabel("排版预览", right_panel)
        rt.setObjectName("PanelTitle")
        rhint = QLabel("宋体 / Times New Roman · 小四", right_panel)
        rhint.setObjectName("PanelHint")
        rh.addWidget(rt)
        rh.addStretch(1)
        rh.addWidget(rhint)
        rpl.addLayout(rh)
        self.preview = QTextBrowser(right_panel)
        self.preview.setObjectName("NotePreview")
        self.preview.setOpenExternalLinks(False)
        self.preview.setOpenLinks(False)
        self.preview.setFrameShape(QFrame.NoFrame)
        doc = self.preview.document()
        doc.setDefaultFont(body_doc_font(12.0))
        doc.setDocumentMargin(8)
        rw2 = QVBoxLayout()
        rw2.setContentsMargins(20, 0, 14, 16)
        rw2.addWidget(self.preview)
        rpl.addLayout(rw2, 1)

        self.splitter.addWidget(left_panel)
        self.splitter.addWidget(right_panel)
        self.splitter.setSizes([560, 560])
        rw.addWidget(self.splitter)
        self.stack.addWidget(result_wrap)

        self.show_empty(has_transcript=False, listening=False, has_api=False)

    # ---------- 状态切换 ----------
    def show_empty(self, has_transcript: bool = False, listening: bool = False,
                   has_api: bool = False, error: str = "",
                   prompt_name: str = "通用笔记（默认）"):
        self._preview_timer.stop()
        self._save_timer.stop()
        self.stack.setCurrentIndex(0)
        self.gen_dot.set_active(False)
        self.prompt_info.setText(f"当前提示词：{prompt_name or '通用笔记（默认）'}")
        if not has_transcript:
            self.generate_btn.setEnabled(False)
            self.empty_hint.setText("先完成一段转写，再回来生成笔记。")
        elif listening:
            self.generate_btn.setEnabled(False)
            self.empty_hint.setText("正在聆听中，停止后即可生成笔记。")
        elif not has_api:
            self.generate_btn.setEnabled(True)
            self.empty_hint.setText("尚未配置 API Key，点击「生成」后会先打开设置。")
        else:
            self.generate_btn.setEnabled(True)
            self.empty_hint.setText("将发送转写文本到你配置的模型服务，通常需要 10~40 秒。")
        if error:
            self.error_label.setText(error)
            self.error_label.show()
        else:
            self.error_label.hide()
            self.error_label.setText("")

    def show_generating(self, stage: str = "正在准备…", cur: int = 0, total: int = 0,
                        prompt_name: str = ""):
        self.stack.setCurrentIndex(1)
        self.gen_dot.set_active(True)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("取消生成")
        self.gen_prompt_label.setText(f"当前提示词：{prompt_name}" if prompt_name else "")
        self.gen_prompt_label.setVisible(bool(prompt_name))
        self.set_generating_progress(stage, cur, total)

    def set_generating_progress(self, stage: str, cur: int, total: int):
        self.stage_label.setText(stage or "正在生成…")
        if total <= 1:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, total)
            self.progress.setValue(max(0, min(total, cur)))

    def set_cancelling(self):
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("正在取消…")
        self.stage_label.setText("正在取消，等待当前请求返回…")

    def show_result(self, markdown: str):
        self._preview_timer.stop()
        self._save_timer.stop()
        self.gen_dot.set_active(False)
        self._has_notes = True
        self._programmatic = True
        self.editor.setPlainText(markdown or "")
        self._programmatic = False
        self.editor.moveCursor(QTextCursor.Start)
        self.editor.verticalScrollBar().setValue(0)
        self.stack.setCurrentIndex(2)
        self._render_preview(markdown or "", reset_scroll=True)
        self.editor.verticalScrollBar().setValue(0)
        self.editor.document().clearUndoRedoStacks()

    def reset_state(self):
        """清空结果标记并回到空状态（新建一轮时调用）。"""
        self._preview_timer.stop()
        self._save_timer.stop()
        self._has_notes = False
        self.gen_dot.set_active(False)
        self._programmatic = True
        self.editor.setPlainText("")
        self._programmatic = False
        self.preview.clear()
        self.show_empty(has_transcript=False, listening=False, has_api=False)

    def has_notes(self) -> bool:
        return self._has_notes

    def markdown(self) -> str:
        return self.editor.toPlainText()

    def flush_edits(self):
        if self._preview_timer.isActive():
            self._preview_timer.stop()
            self._render_from_editor()
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._emit_edited()

    # ---------- 编辑 ----------
    def _on_editor_changed(self):
        if self._programmatic:
            return
        self._preview_timer.start()
        self._save_timer.start()

    def _emit_edited(self):
        self.notes_edited.emit(self.editor.toPlainText())

    def _render_from_editor(self):
        self._render_preview(self.editor.toPlainText())

    def _render_preview(self, md: str, reset_scroll: bool = False):
        bar = self.preview.verticalScrollBar()
        pos = 0 if reset_scroll else bar.value()
        if not md.strip():
            self.preview.setPlainText("（笔记为空）")
        else:
            self.preview.setMarkdown(md)
        _polish_preview_document(self.preview.document())
        if reset_scroll:
            bar.setValue(0)
            self.preview.moveCursor(QTextCursor.Start)
        QTimer.singleShot(0, lambda: bar.setValue(0 if reset_scroll else min(pos, bar.maximum())))


def _polish_preview_document(doc) -> None:
    """让预览严格呈现：正文中文宋体小四、英文 Times New Roman 小四、纯黑、首行缩进两字符。"""
    try:
        from PySide6.QtGui import QTextFormat
    except Exception:
        QTextFormat = None
    body_pt = 12.0
    block = doc.begin()
    while block.isValid():
        bf = block.blockFormat()
        level = bf.headingLevel()
        try:
            in_list = block.textList() is not None
        except Exception:
            in_list = False
        is_quote = False
        if QTextFormat is not None:
            try:
                prop = int(QTextFormat.BlockQuoteLevel)
                is_quote = bool(bf.hasProperty(prop) and bf.property(prop))
            except Exception:
                is_quote = False
        text = block.text()
        cur = QTextCursor(block)
        cur.movePosition(QTextCursor.StartOfBlock, QTextCursor.MoveAnchor)
        cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)

        fmt = QTextCharFormat()
        # setLineHeight 的第二个参数在 PySide6 中必须是 int：1 = ProportionalHeight
        if level == 1:
            bf.setTopMargin(4)
            bf.setBottomMargin(12)
            bf.setLineHeight(132, 1)
            bf.setTextIndent(0.0)
            fmt.setFontFamilies(["Times New Roman", "SimSun"])
            fmt.setFontPointSize(18.0)
            fmt.setFontWeight(700)
            fmt.setForeground(QColor("#1E2522"))
        elif level == 2:
            bf.setTopMargin(20)
            bf.setBottomMargin(8)
            bf.setLineHeight(132, 1)
            bf.setTextIndent(0.0)
            fmt.setFontFamilies(["Times New Roman", "SimSun"])
            fmt.setFontPointSize(14.0)
            fmt.setFontWeight(700)
            fmt.setForeground(QColor("#1E2522"))
        elif level >= 3:
            bf.setTopMargin(14)
            bf.setBottomMargin(6)
            bf.setLineHeight(132, 1)
            bf.setTextIndent(0.0)
            fmt.setFontFamilies(["Times New Roman", "SimSun"])
            fmt.setFontPointSize(12.5)
            fmt.setFontWeight(700)
            fmt.setForeground(QColor("#2B3832"))
        elif in_list:
            bf.setTopMargin(1)
            bf.setBottomMargin(5)
            bf.setLineHeight(165, 1)
            bf.setTextIndent(0.0)
            fmt.setFontFamilies(["Times New Roman", "SimSun"])
            fmt.setFontPointSize(body_pt)
            fmt.setForeground(QColor("#000000"))
        elif is_quote:
            bf.setLeftMargin(22)
            bf.setTopMargin(8)
            bf.setBottomMargin(10)
            bf.setLineHeight(168, 1)
            bf.setTextIndent(0.0)
            fmt.setFontFamilies(["Times New Roman", "SimSun"])
            fmt.setFontPointSize(11.0)
            fmt.setForeground(QColor("#4B544E"))
        else:
            bf.setTopMargin(0)
            bf.setBottomMargin(10)
            bf.setLineHeight(175, 1)
            bf.setTextIndent(32.0 if text.strip() else 0.0)
            fmt.setFontFamilies(["Times New Roman", "SimSun"])
            fmt.setFontPointSize(body_pt)
            fmt.setForeground(QColor("#000000"))
        if text:
            cur.mergeCharFormat(fmt)
        cur.setBlockFormat(bf)
        block = block.next()
