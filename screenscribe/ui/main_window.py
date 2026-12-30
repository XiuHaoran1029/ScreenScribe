"""主窗口：把音频采集、实时识别、存档与笔记生成串起来。"""
from __future__ import annotations

import base64
import copy
import logging
import os
import threading
import time
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QPointF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QMainWindow, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import APP_NAME, APP_NAME_EN, __version__
from ..asr import CloudStreamingEngine, Sentence, format_timestamp
from ..audio import AudioSource, list_sources
from ..config import ASR_DEFAULT_MODEL, AppConfig
from ..logging_setup import get_log_dir, get_logger, log_event
from ..paths import asset_path, documents_dir, session_dir
from ..store import (
    TranscriptSession, format_chinese_datetime, load_session, notes_export_markdown,
    save_session, transcript_markdown,
)
from ..summarizer import LLMConfig, SummaryError, effective_prompt_name, notes_meta, summarize
from . import theme
from .pages import NotesView, TranscriptView
from .settings_dialog import ConfirmDialog, SettingsDialog
from .theme import mono_font, repolish, serif_font
from .widgets import BrandMark, LevelMeter, PulsingDot, Toast

ui_log = get_logger("ui")


class TopBar(QWidget):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.drawLine(QPointF(0, self.height() - 0.5), QPointF(self.width(), self.height() - 0.5))


class AsrBridge(QObject):
    event = Signal(object)          # (generation, name, payload)


class SummaryBridge(QObject):
    event = Signal(int, str, object)  # (job_id, kind, payload)


class MainWindow(QMainWindow):
    def __init__(self, cfg: AppConfig):
        super().__init__()
        self.cfg = cfg
        self.engine: CloudStreamingEngine | None = None
        self.engine_gen = 0

        self.listening = False
        self._starting = False
        self._stopping = False
        self._speaking = False
        self._partial_active = False

        self.session: TranscriptSession | None = None
        self._live_seconds = 0.0
        self._sources: list[AudioSource] = []

        self._notes_generating = False
        self._notes_job = 0
        self._notes_cancel: threading.Event | None = None
        self._notes_error = ""

        self.setObjectName("MainWindow")
        self.setWindowTitle(f"{APP_NAME} {APP_NAME_EN} · 屏幕语音笔记")
        self.resize(1320, 860)
        self.setMinimumSize(1080, 680)
        self._fit_to_screen()
        ico = asset_path("app.ico")
        if ico.exists():
            self.setWindowIcon(QIcon(str(ico)))

        self._session_save_timer = QTimer(self)
        self._session_save_timer.setSingleShot(True)
        self._session_save_timer.setInterval(250)
        self._session_save_timer.timeout.connect(self._flush_session_save)

        self._bridge = AsrBridge(self)
        self._bridge.event.connect(self._on_asr_event)
        self._summary_bridge = SummaryBridge(self)
        self._summary_bridge.event.connect(self._on_summary_event)

        self._build_ui()
        self._apply_initial_state()
        self._restore_geometry()
        self._refresh_sources(initial=True)
        self._restore_last_session()
        self._sync_controls()
        self._update_tabs()
        self._update_actions()
        self._update_notes_empty()
        self._update_asr_labels()
        self._set_idle_state()

    # =====================================================================
    # 构建界面
    # =====================================================================
    def _build_ui(self):
        root = QWidget(self)
        root.setObjectName("Root")
        self.setCentralWidget(root)
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        # ------------------------- 侧栏 -------------------------
        rail = QWidget(root)
        rail.setObjectName("Rail")
        rail.setFixedWidth(310)
        side = QVBoxLayout(rail)
        side.setContentsMargins(24, 24, 24, 20)
        side.setSpacing(0)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        brand.addWidget(BrandMark(42, rail), 0, Qt.AlignVCenter)
        btxt = QVBoxLayout()
        btxt.setContentsMargins(0, 0, 0, 0)
        btxt.setSpacing(0)
        self.brand_label = QLabel(APP_NAME, rail)
        self.brand_label.setObjectName("BrandName")
        self.brand_label.setFont(serif_font(21.0, QFont.Bold, 2.5))
        self.brand_en = QLabel("SCREENSCRIBE", rail)
        self.brand_en.setObjectName("BrandEn")
        en_font = mono_font(7.2, QFont.Medium)
        en_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
        self.brand_en.setFont(en_font)
        btxt.addWidget(self.brand_label)
        btxt.addWidget(self.brand_en)
        brand.addLayout(btxt)
        brand.addStretch(1)
        side.addLayout(brand)
        side.addSpacing(14)
        tagline = QLabel("把屏幕里的话语，\n落成纸上的笔记。", rail)
        tagline.setObjectName("RailTagline")
        tagline.setFont(theme.ui_font(9.6))
        tagline.setStyleSheet("line-height: 150%;")
        side.addWidget(tagline)
        side.addSpacing(24)

        cap1 = QLabel("声 音 来 源", rail)
        cap1.setObjectName("RailSection")
        side.addWidget(cap1)
        side.addSpacing(7)
        src_row = QHBoxLayout()
        src_row.setSpacing(8)
        self.source_combo = QComboBox(rail)
        self.source_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.source_combo.setMaxVisibleItems(12)
        self.source_combo.setCursor(Qt.PointingHandCursor)
        self.source_combo.setMinimumWidth(180)
        self.refresh_btn = QPushButton(rail)
        self.refresh_btn.setObjectName("RailRefresh")
        self.refresh_btn.setIcon(QIcon(str(asset_path("refresh_light.png"))))
        self.refresh_btn.setIconSize(QSize(17, 17))
        self.refresh_btn.setToolTip("刷新音频设备列表")
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.setFixedSize(40, 40)
        src_row.addWidget(self.source_combo, 1)
        src_row.addWidget(self.refresh_btn, 0)
        side.addLayout(src_row)
        side.addSpacing(12)

        cap2 = QLabel("云 端 识 别", rail)
        cap2.setObjectName("RailSection")
        side.addWidget(cap2)
        side.addSpacing(7)
        self.asr_model_chip = QLabel("qwen-audio-3.0-asr-flash", rail)
        self.asr_model_chip.setObjectName("RailAsrPill")
        self.asr_model_chip.setTextInteractionFlags(Qt.TextSelectableByMouse)
        side.addWidget(self.asr_model_chip)
        side.addSpacing(20)

        self.primary_btn = QPushButton("开始聆听", rail)
        self.primary_btn.setObjectName("PrimaryRail")
        self.primary_btn.setCursor(Qt.PointingHandCursor)
        self.primary_btn.setMinimumHeight(50)
        self.primary_btn.clicked.connect(self._on_primary_clicked)
        side.addWidget(self.primary_btn)
        side.addSpacing(18)

        card = QFrame(rail)
        card.setObjectName("RailCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 13, 16, 13)
        cl.setSpacing(2)
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        cap = QLabel("本 次 聆 听", card)
        cap.setObjectName("RailCaption")
        self.rail_count_label = QLabel("0 句", card)
        self.rail_count_label.setObjectName("RailCount")
        top_row.addWidget(cap)
        top_row.addStretch(1)
        top_row.addWidget(self.rail_count_label)
        cl.addLayout(top_row)
        self.elapsed_label = QLabel("00:00:00", card)
        self.elapsed_label.setObjectName("ElapsedLabel")
        self.elapsed_label.setFont(mono_font(23.0, QFont.DemiBold))
        cl.addWidget(self.elapsed_label)
        cl.addSpacing(2)
        self.level_meter = LevelMeter(card)
        cl.addWidget(self.level_meter)
        cl.addSpacing(5)
        state_row = QHBoxLayout()
        state_row.setContentsMargins(0, 0, 0, 0)
        state_row.setSpacing(7)
        self.state_dot = PulsingDot(theme.ACCENT, card)
        self.state_label = QLabel("正在准备…", card)
        self.state_label.setObjectName("RailState")
        self.state_label.setWordWrap(True)
        state_row.addWidget(self.state_dot, 0, Qt.AlignTop)
        state_row.addWidget(self.state_label, 1)
        cl.addLayout(state_row)
        side.addWidget(card)
        side.addSpacing(6)

        link_row = QHBoxLayout()
        link_row.setContentsMargins(0, 0, 0, 0)
        link_row.setSpacing(14)
        self.archive_link = QPushButton("打开存档目录", rail)
        self.archive_link.setObjectName("RailLink")
        self.archive_link.setCursor(Qt.PointingHandCursor)
        self.archive_link.clicked.connect(self._open_archive)
        self.logs_link = QPushButton("打开日志目录", rail)
        self.logs_link.setObjectName("RailLink")
        self.logs_link.setCursor(Qt.PointingHandCursor)
        self.logs_link.setToolTip("打开日志目录（app.log 及其滚动归档）")
        self.logs_link.clicked.connect(self._open_logs)
        link_row.addWidget(self.archive_link)
        link_row.addWidget(self.logs_link)
        link_row.addStretch(1)
        side.addLayout(link_row)
        side.addStretch(1)

        self.settings_btn = QPushButton("设置 · API / 云端识别 / 提示词", rail)
        self.settings_btn.setObjectName("RailGhost")
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.clicked.connect(lambda: self._open_settings())
        side.addWidget(self.settings_btn)
        side.addSpacing(10)
        foot = QLabel("云端识别 · 音频仅识别时上传 · 转写与笔记存本机", rail)
        foot.setObjectName("RailFoot")
        foot.setAlignment(Qt.AlignCenter)
        foot.setWordWrap(True)
        side.addWidget(foot)

        rl.addWidget(rail)

        # ------------------------- 主区 -------------------------
        main = QWidget(root)
        ml = QVBoxLayout(main)
        ml.setContentsMargins(30, 10, 30, 24)
        ml.setSpacing(0)
        rl.addWidget(main, 1)

        self.top_bar = TopBar(main)
        self.top_bar.setObjectName("TopBar")
        self.top_bar.setFixedHeight(62)
        tl = QHBoxLayout(self.top_bar)
        tl.setContentsMargins(2, 0, 0, 4)
        tl.setSpacing(26)
        self.transcript_tab = QPushButton("实时转写", self.top_bar)
        self.transcript_tab.setObjectName("TopTab")
        self.transcript_tab.setCheckable(True)
        self.transcript_tab.setChecked(True)
        self.transcript_tab.setCursor(Qt.PointingHandCursor)
        self.notes_tab = QPushButton("Markdown 笔记", self.top_bar)
        self.notes_tab.setObjectName("TopTab")
        self.notes_tab.setCheckable(True)
        self.notes_tab.setCursor(Qt.PointingHandCursor)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_group.addButton(self.transcript_tab, 0)
        self.tab_group.addButton(self.notes_tab, 1)
        self.tab_group.idClicked.connect(self._select_tab)
        tl.addWidget(self.transcript_tab, 0, Qt.AlignBottom)
        tl.addWidget(self.notes_tab, 0, Qt.AlignBottom)
        tl.addStretch(1)

        # 转写操作
        self.transcript_actions = QWidget(self.top_bar)
        tal = QHBoxLayout(self.transcript_actions)
        tal.setContentsMargins(0, 0, 0, 4)
        tal.setSpacing(8)
        self.copy_trans_btn = QPushButton("复制转写", self.transcript_actions)
        self.copy_trans_btn.setObjectName("GhostBtn")
        self.copy_trans_btn.setCursor(Qt.PointingHandCursor)
        self.copy_trans_btn.clicked.connect(self._copy_transcript)
        self.export_trans_btn = QPushButton("导出 .md", self.transcript_actions)
        self.export_trans_btn.setObjectName("GhostBtn")
        self.export_trans_btn.setCursor(Qt.PointingHandCursor)
        self.export_trans_btn.clicked.connect(self._export_transcript)
        tal.addWidget(self.copy_trans_btn)
        tal.addWidget(self.export_trans_btn)
        tl.addWidget(self.transcript_actions, 0, Qt.AlignBottom)

        # 笔记操作
        self.notes_actions = QWidget(self.top_bar)
        nal = QHBoxLayout(self.notes_actions)
        nal.setContentsMargins(0, 0, 0, 4)
        nal.setSpacing(8)
        self.copy_notes_btn = QPushButton("复制笔记", self.notes_actions)
        self.copy_notes_btn.setObjectName("GhostBtn")
        self.copy_notes_btn.setCursor(Qt.PointingHandCursor)
        self.copy_notes_btn.clicked.connect(self._copy_notes)
        self.export_notes_btn = QPushButton("导出 .md", self.notes_actions)
        self.export_notes_btn.setObjectName("GhostBtn")
        self.export_notes_btn.setCursor(Qt.PointingHandCursor)
        self.export_notes_btn.clicked.connect(self._export_notes)
        self.prompt_btn = QPushButton("提示词", self.notes_actions)
        self.prompt_btn.setObjectName("GhostBtn")
        self.prompt_btn.setCursor(Qt.PointingHandCursor)
        self.prompt_btn.setToolTip("修改生成笔记使用的提示词")
        self.prompt_btn.clicked.connect(self._open_prompt_settings)
        self.regen_btn = QPushButton("重新生成", self.notes_actions)
        self.regen_btn.setObjectName("GhostBtn")
        self.regen_btn.setCursor(Qt.PointingHandCursor)
        self.regen_btn.clicked.connect(self._on_regen_clicked)
        nal.addWidget(self.copy_notes_btn)
        nal.addWidget(self.export_notes_btn)
        nal.addWidget(self.prompt_btn)
        nal.addWidget(self.regen_btn)
        tl.addWidget(self.notes_actions, 0, Qt.AlignBottom)
        self.notes_actions.hide()

        ml.addWidget(self.top_bar)
        ml.addSpacing(10)

        self.stack = QStackedWidget(main)
        self.transcript_view = TranscriptView(self.stack)
        self.notes_view = NotesView(self.stack)
        self.stack.addWidget(self.transcript_view)
        self.stack.addWidget(self.notes_view)
        ml.addWidget(self.stack, 1)

        self.notes_view.generate_requested.connect(self._on_generate_clicked)
        self.notes_view.cancel_requested.connect(self._on_cancel_generation)
        self.notes_view.notes_edited.connect(self._on_notes_edited)
        self.notes_view.prompt_requested.connect(self._open_prompt_settings)

        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        self.refresh_btn.clicked.connect(lambda: self._refresh_sources(announce=True))

        self.toast = Toast(self)

    def _fit_to_screen(self):
        try:
            scr = QApplication.primaryScreen()
            if scr is None:
                return
            av = scr.availableGeometry()
            w = max(1080, min(1320, av.width() - 48))
            h = max(680, min(860, av.height() - 64))
            self.resize(w, h)
        except Exception:
            pass

    def _apply_initial_state(self):
        pass

    # =====================================================================
    # 云端 ASR 配置辅助
    # =====================================================================
    def _asr_key(self) -> str:
        return (self.cfg.asr_api_key or "").strip() or os.environ.get("DASHSCOPE_API_KEY", "").strip()

    def _asr_ready(self) -> bool:
        return bool((self.cfg.asr_endpoint or "").strip() and (self.cfg.asr_model or "").strip() and self._asr_key())

    def _update_asr_labels(self):
        model = (self.cfg.asr_model or "").strip() or ASR_DEFAULT_MODEL
        self.asr_model_chip.setText(model)
        self.asr_model_chip.setToolTip(f"云端语音识别模型：{model}\n接口：{self.cfg.asr_endpoint}")
        self.transcript_view.model_label.setText(f"云端识别 {model} · 音频仅在识别时上传")
        if self.session is not None:
            self._refresh_meta()
        elif not (self._starting or self.listening or self._stopping):
            self.transcript_view.set_session_meta("屏幕语音笔记", self._meta_text())

    def _set_idle_state(self):
        if self._asr_ready():
            self._set_rail_state("云端识别已就绪，等待开始", "ok", dot_active=False, dot_color=theme.OK)
        else:
            self._set_rail_state("请先配置云端识别 API Key", "warn", dot_active=False, dot_color=theme.AMBER)

    # =====================================================================
    # 几何与窗口
    # =====================================================================
    def _restore_geometry(self):
        g = (self.cfg.window_geometry or "").strip()
        if g:
            try:
                self.restoreGeometry(QByteArray.fromBase64(g.encode("ascii")))
            except Exception:
                pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()

    def _toast(self, text: str, ms: int = 2600):
        self.toast.popup(text, ms)

    # =====================================================================
    # 控件同步
    # =====================================================================
    def _has_api(self) -> bool:
        return bool(self.cfg.api_key.strip() and self.cfg.base_url.strip() and self.cfg.model.strip())

    def _sync_controls(self):
        busy_capture = self._starting or self.listening or self._stopping
        idle = (not busy_capture) and (not self._notes_generating)

        btn = self.primary_btn
        listening_style = False
        if self._notes_generating:
            btn.setText("正在生成笔记…")
            btn.setEnabled(False)
        elif self._starting:
            btn.setText("正在启动采集…")
            btn.setEnabled(False)
        elif self._stopping:
            btn.setText("正在收尾…")
            btn.setEnabled(False)
        elif self.listening:
            btn.setText("停止聆听")
            btn.setEnabled(True)
            listening_style = True
        else:
            btn.setText("开始聆听")
            btn.setEnabled(True)
        btn.setProperty("listening", "true" if listening_style else "false")
        repolish(btn)

        self.source_combo.setEnabled(idle)
        self.refresh_btn.setEnabled(idle)
        self.settings_btn.setEnabled(idle)

    def _set_rail_state(self, text: str, tone: str = "idle", dot_active: bool = False, dot_color: str | None = None):
        self.state_label.setText(text)
        self.state_label.setProperty("tone", tone)
        repolish(self.state_label)
        if dot_color:
            self.state_dot.set_color(dot_color)
        self.state_dot.set_active(dot_active)

    def _update_tabs(self):
        n = len(self.session.sentences) if self.session else 0
        self.transcript_tab.setText(f"实时转写  {n}" if n else "实时转写")
        self.notes_tab.setText("Markdown 笔记")

    def _update_actions(self):
        tab = self.stack.currentIndex()
        has_sent = bool(self.session and self.session.sentences)
        self.transcript_actions.setVisible(tab == 0)
        self.copy_trans_btn.setEnabled(has_sent)
        self.export_trans_btn.setEnabled(has_sent)
        on_result = tab == 1 and self.notes_view.stack.currentIndex() == 2
        self.notes_actions.setVisible(on_result)
        if on_result:
            ready = not self._notes_generating
            have_md = bool(self.notes_view.markdown().strip())
            busy_capture = self._starting or self.listening or self._stopping
            self.copy_notes_btn.setEnabled(ready and have_md)
            self.export_notes_btn.setEnabled(ready and have_md)
            self.prompt_btn.setEnabled(ready and not busy_capture)
            self.regen_btn.setEnabled(ready and has_sent and not busy_capture)

    def _select_tab(self, idx: int):
        idx = 1 if idx == 1 else 0
        self.stack.setCurrentIndex(idx)
        self.transcript_tab.setChecked(idx == 0)
        self.notes_tab.setChecked(idx == 1)
        if idx == 1:
            self._update_notes_empty()
        self._update_actions()

    def _update_notes_empty(self):
        if self._notes_generating:
            return
        if self.notes_view.has_notes():
            return
        has_sent = bool(self.session and self.session.sentences)
        self.notes_view.show_empty(
            has_transcript=has_sent, listening=(self.listening or self._starting or self._stopping),
            has_api=self._has_api(), error=self._notes_error,
            prompt_name=self._prompt_label(),
        )
        self._update_actions()

    def _prompt_label(self) -> str:
        return effective_prompt_name(self.cfg.custom_prompt, self.cfg.chunk_prompt)

    def _meta_text(self) -> str:
        model = (self.cfg.asr_model or "").strip() or ASR_DEFAULT_MODEL
        if not self.session:
            return f"等待开始  ·  云端识别  ·  {model}"
        return f"{self.session.source}  ·  {self.session.asr_model or model}  ·  逐句时间戳"

    def _refresh_meta(self):
        if self.session:
            self.transcript_view.set_session_meta(self.session.title, self._meta_text())
        else:
            self.transcript_view.set_session_meta("屏幕语音笔记", self._meta_text())

    # =====================================================================
    # 音频设备
    # =====================================================================
    def _current_source(self) -> AudioSource | None:
        data = self.source_combo.currentData()
        return data if isinstance(data, AudioSource) else None

    def _refresh_sources(self, initial: bool = False, announce: bool = False):
        prev_key = self.cfg.source_key if initial else (self._current_source().key if self._current_source() else self.cfg.source_key)
        try:
            sources = list_sources()
            err = ""
        except Exception as e:
            sources = []
            err = str(e)
        self._sources = sources
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        if not sources:
            self.source_combo.addItem("未找到可用的音频设备", None)
            self.source_combo.setToolTip("请确认系统有可用的输出设备（扬声器/耳机），然后点击右侧按钮刷新。")
        else:
            for s in sources:
                self.source_combo.addItem(s.compact_label, s)
                self.source_combo.setItemData(self.source_combo.count() - 1, s.label, Qt.ToolTipRole)
            idx = 0
            for i, s in enumerate(sources):
                if s.key == prev_key:
                    idx = i
                    break
            else:
                for i, s in enumerate(sources):
                    if s.kind == "loopback" and s.is_default:
                        idx = i
                        break
            self.source_combo.setCurrentIndex(idx)
        self.source_combo.blockSignals(False)
        self._update_source_tooltip()
        src = self._current_source()
        if src and src.key != self.cfg.source_key:
            self.cfg.source_key = src.key
            self._save_cfg_quiet()
        if err:
            self.transcript_view.notice.show_message("枚举音频设备失败：" + err)
        if announce:
            if sources:
                self._toast(f"已找到 {len(sources)} 个音频来源")
            else:
                self._toast("没有找到可用的音频设备")

    def _update_source_tooltip(self):
        src = self._current_source()
        self.source_combo.setToolTip(("当前选择：" + src.label + "\n点击下拉可切换系统声音或麦克风。") if src else "未找到可用的音频设备")

    def _on_source_changed(self, index: int):
        self._update_source_tooltip()
        src = self._current_source()
        if src:
            self.cfg.source_key = src.key
            self._save_cfg_quiet()

    def _save_cfg_quiet(self):
        try:
            self.cfg.save()
        except Exception:
            pass

    # =====================================================================
    # 云端识别事件
    # =====================================================================
    def _on_asr_event(self, ev):
        try:
            gen, name, payload = ev
        except Exception:
            return
        if gen != self.engine_gen:
            return
        if name == "started":
            self._on_started(payload or {})
        elif name == "clock":
            self._on_clock(payload)
        elif name == "level":
            if self.listening:
                self.level_meter.push(payload)
        elif name == "speech":
            self._on_speech(bool(payload))
        elif name == "recognizing":
            self._on_recognizing(payload or {})
        elif name == "partial_clear":
            self._partial_active = False
            self.transcript_view.clear_partial()
        elif name == "sentence":
            if isinstance(payload, Sentence):
                self._on_sentence(payload)
        elif name == "error":
            self._on_engine_error(str(payload or "未知错误"))
        elif name == "stopped":
            self._on_stopped(payload or {})

    def _on_started(self, payload: dict):
        self._starting = False
        self._stopping = False
        self.listening = True
        self._speaking = False
        self._partial_active = False
        self.transcript_view.set_listening(True)
        self.level_meter.set_active(True)
        self._set_rail_state("正在聆听屏幕声音…", "live", dot_active=True, dot_color=theme.ACCENT)
        self._sync_controls()
        self._update_notes_empty()
        self._update_actions()

    def _on_clock(self, seconds):
        try:
            sec = float(seconds)
        except Exception:
            return
        if sec > self._live_seconds:
            self._live_seconds = sec
        if self.session:
            self.session.duration = max(self.session.duration, self._live_seconds)
        self.elapsed_label.setText(format_timestamp(max(self._live_seconds, self.session.duration if self.session else 0.0)))

    def _on_speech(self, speaking: bool):
        self._speaking = speaking
        if not (self.listening or self._stopping):
            return
        if self._stopping:
            self._set_rail_state("正在收尾：识别剩余句子…", "live", dot_active=True, dot_color=theme.ACCENT)
        elif speaking:
            self._set_rail_state("检测到语音，正在聆听…", "live", dot_active=True, dot_color=theme.ACCENT)
        else:
            self._set_rail_state("正在聆听，等待下一句…", "live", dot_active=True, dot_color=theme.ACCENT)

    def _on_recognizing(self, data: dict):
        try:
            start = float(data.get("start", 0.0))
        except Exception:
            start = 0.0
        if not (self.listening or self._stopping):
            return
        self._partial_active = True
        self.transcript_view.set_partial("", start)
        if self._stopping:
            self._set_rail_state("正在收尾：识别剩余句子…", "live", dot_active=True, dot_color=theme.ACCENT)
        else:
            self._set_rail_state("正在识别这一句（云端）…", "live", dot_active=True, dot_color=theme.ACCENT)

    def _on_sentence(self, s: Sentence):
        if self.session is None:
            src = self._current_source()
            self.session = TranscriptSession.new(src.label if src else "音频", (self.cfg.asr_model or ASR_DEFAULT_MODEL).strip())
            self.transcript_view.set_session_meta(self.session.title, self._meta_text())
        self.session.add_sentence(s)
        self._live_seconds = max(self._live_seconds, float(s.end))
        self.session.duration = max(self.session.duration, self._live_seconds)
        self.transcript_view.add_sentence(s)
        self._partial_active = False
        self.elapsed_label.setText(format_timestamp(self._live_seconds))
        self.rail_count_label.setText(f"{len(self.session.sentences)} 句")
        try:
            save_session(self.session)
        except Exception as e:
            self.transcript_view.notice.show_message(f"自动存档失败：{e}")
        if self.cfg.last_session_id != self.session.id:
            self.cfg.last_session_id = self.session.id
            self._save_cfg_quiet()
        self._update_tabs()
        self._update_actions()
        self._update_notes_empty()

    def _on_engine_error(self, message: str):
        try:
            log_event(ui_log, logging.WARNING, "ui_engine_error", error=str(message)[:160])
        except Exception:
            pass
        self.transcript_view.notice.show_message("云端识别出错：" + message)
        self._toast("识别出错：" + message, 3800)

    def _on_stopped(self, payload: dict):
        if not (self._starting or self.listening or self._stopping):
            return
        self._starting = False
        self._stopping = False
        self.listening = False
        self._speaking = False
        self._partial_active = False
        self.level_meter.set_active(False)
        self.transcript_view.end_live()
        self.transcript_view.set_listening(False)

        try:
            sec = float(payload.get("seconds", self._live_seconds)) if isinstance(payload, dict) else self._live_seconds
        except Exception:
            sec = self._live_seconds
        self._live_seconds = max(self._live_seconds, sec)
        try:
            log_event(ui_log, logging.INFO, "session_ended",
                      session_id=(self.session.id if self.session else "-"),
                      sentences=(len(self.session.sentences) if self.session else 0),
                      seconds=round(self._live_seconds, 2))
        except Exception:
            pass
        if self.session:
            self.session.duration = max(self.session.duration, self._live_seconds)
            self.elapsed_label.setText(format_timestamp(self.session.duration))
            if self.session.sentences:
                try:
                    save_session(self.session)
                except Exception as e:
                    self.transcript_view.notice.show_message(f"自动存档失败：{e}")
            else:
                # 这次没有识别到任何一句话：恢复为空状态，不留下空会话
                self.session = None
                self._live_seconds = 0.0
                self.elapsed_label.setText("00:00:00")
                self.rail_count_label.setText("0 句")
                self.transcript_view.reset()
                self._refresh_meta()
        self._refresh_meta()
        has_sent = bool(self.session and self.session.sentences)
        if has_sent:
            self._set_rail_state(f"已停止 · 共 {len(self.session.sentences)} 句，可生成笔记", "ok", dot_active=False, dot_color=theme.OK)
        else:
            self._set_idle_state()
        self._sync_controls()
        self._update_tabs()
        self._update_actions()
        self._update_notes_empty()

    # =====================================================================
    # 开始 / 停止
    # =====================================================================
    def _on_primary_clicked(self):
        if self.listening:
            self._stop_listening()
            return
        if self._starting or self._stopping or self._notes_generating:
            return
        if not self._asr_ready():
            self._toast("请先配置云端语音识别 API Key")
            saved = self._open_settings(
                hint="请先在「云端识别」页填写 ASR API Key 并保存",
                initial_tab=SettingsDialog.TAB_ASR,
            )
            if not saved or not self._asr_ready():
                self._set_idle_state()
                return

        source = self._current_source()
        if source is None:
            self._refresh_sources()
            source = self._current_source()
        if source is None:
            self.transcript_view.notice.show_message("没有找到可用的音频设备。请确认系统有扬声器或耳机输出，然后点击刷新。")
            self._toast("没有找到可用的音频设备")
            return

        if self.session is not None and (self.session.sentences or self.session.notes):
            dlg = ConfirmDialog(
                "开始新一轮聆听？",
                "当前工作区的转写和笔记已自动存档，开始新一轮会清空当前页面；之前的存档仍保留在「文档\\ScreenScribe\\sessions」。",
                "开始新一轮", "取消", self,
            )
            if dlg.exec() != QDialog.Accepted:
                return

        self._flush_session_save()
        self._start_new_session(source)

    def _start_new_session(self, source: AudioSource):
        model = (self.cfg.asr_model or "").strip() or ASR_DEFAULT_MODEL
        self.session = TranscriptSession.new(source.label, model)
        self._live_seconds = 0.0
        self._speaking = False
        self._partial_active = False
        self._notes_error = ""
        self.notes_view.reset_state()
        self.transcript_view.reset()
        self.transcript_view.set_session_meta(self.session.title, self._meta_text())
        self.elapsed_label.setText("00:00:00")
        self.rail_count_label.setText("0 句")
        self._select_tab(0)
        self.transcript_view.begin_live()
        self._update_tabs()
        self._update_notes_empty()

        self._starting = True
        self._stopping = False
        self._sync_controls()
        self._set_rail_state("正在启动音频采集…", "idle", dot_active=True, dot_color=theme.ACCENT)
        try:
            log_event(ui_log, logging.INFO, "session_begin", session_id=self.session.id, source=source.label, model=model)
        except Exception:
            pass

        self.engine_gen += 1
        gen = self.engine_gen
        bridge = self._bridge

        def emit(name, payload=None):
            bridge.event.emit((gen, name, payload))

        eng = CloudStreamingEngine(
            endpoint=(self.cfg.asr_endpoint or "").strip(),
            api_key=self._asr_key(),
            model=model,
            emit=emit,
        )
        self.engine = eng
        try:
            eng.start(source)
        except Exception as e:
            self._starting = False
            self.transcript_view.end_live()
            try:
                log_event(ui_log, logging.WARNING, "session_start_failed", error=str(e)[:160])
            except Exception:
                pass
            self.session = None
            self._refresh_meta()
            self.transcript_view.notice.show_message(f"启动云端识别失败：{e}")
            self._toast(f"启动云端识别失败：{e}", 3800)
            self._set_rail_state("启动失败，请检查云端识别设置", "error", dot_active=False, dot_color=theme.ERROR)
            self._sync_controls()
            self._update_tabs()
            self._update_actions()
            self._update_notes_empty()

    def _stop_listening(self):
        if not self.listening or self._stopping:
            return
        eng = self.engine
        gen = self.engine_gen
        self._stopping = True
        self._sync_controls()
        self.transcript_view.set_listening(False)
        self._set_rail_state("正在收尾：等待云端识别完成…", "live", dot_active=True, dot_color=theme.ACCENT)

        bridge = self._bridge

        def stopper():
            try:
                if eng is not None:
                    eng.stop(timeout=60.0)
                    if eng.active:
                        bridge.event.emit((gen, "error", "等待云端识别超时，已停止等待；识别结果可能不完整。"))
                        bridge.event.emit((gen, "stopped", {"seconds": self._live_seconds, "sentences": 0}))
            except Exception as e:
                bridge.event.emit((gen, "error", f"停止采集时出错：{e}"))
                bridge.event.emit((gen, "stopped", {"seconds": self._live_seconds, "sentences": 0}))

        threading.Thread(target=stopper, name="asr-stopper", daemon=True).start()

    # =====================================================================
    # 设置
    # =====================================================================
    def _open_prompt_settings(self):
        """打开设置中的「自定义提示词」页（来自笔记页的入口）。"""
        self._open_settings(initial_tab=SettingsDialog.TAB_PROMPT)

    def _open_settings(self, hint: str = "", initial_tab: int = 0) -> bool:
        if self.listening or self._starting or self._stopping or self._notes_generating:
            self._toast("请先等待当前任务结束，再打开设置")
            return False
        old = copy.deepcopy(self.cfg)
        dlg = SettingsDialog(self.cfg, self, initial_tab=initial_tab)
        if dlg.exec() != QDialog.Accepted:
            if hint:
                self._toast(hint)
            return False
        new_cfg = dlg.config()
        new_cfg.source_key = old.source_key
        new_cfg.last_session_id = old.last_session_id
        new_cfg.window_geometry = old.window_geometry
        self.cfg = new_cfg
        try:
            self.cfg.save()
        except Exception as e:
            self._toast(f"保存设置失败：{e}", 3600)
        if self._has_api():
            self._notes_error = ""
        try:
            log_event(ui_log, logging.INFO, "settings_saved",
                      asr_model=self.cfg.asr_model,
                      asr_endpoint_host=(urllib.parse.urlsplit(self.cfg.asr_endpoint or "").hostname or ""),
                      asr_ready=self._asr_ready(),
                      llm_provider=self.cfg.provider, llm_model=self.cfg.model, llm_ready=self._has_api(),
                      prompt=self._prompt_label(),
                      custom_prompt_chars=len(self.cfg.custom_prompt or ""),
                      chunk_prompt_chars=len(self.cfg.chunk_prompt or ""))
        except Exception:
            pass
        self._update_asr_labels()
        self._update_notes_empty()
        self._update_actions()
        self._sync_controls()
        self._set_idle_state()
        prompt_changed = (old.custom_prompt != self.cfg.custom_prompt) or (old.chunk_prompt != self.cfg.chunk_prompt)
        asr_changed = (old.asr_endpoint != self.cfg.asr_endpoint) or (old.asr_model != self.cfg.asr_model) or (old.asr_api_key != self.cfg.asr_api_key)
        if prompt_changed and self.notes_view.has_notes():
            self._toast("提示词已保存；点「重新生成」后按新提示词整理", 3400)
        elif asr_changed and not self._asr_ready():
            self._toast("设置已保存；云端识别尚未配置完整，开始前请补全", 3400)
        else:
            self._toast("设置已保存")
        return True

    # =====================================================================
    # 转写存档
    # =====================================================================
    def _restore_last_session(self):
        sess = load_session(self.cfg.last_session_id)
        if sess is None or not (sess.sentences or sess.notes):
            return
        self.session = sess
        self._live_seconds = float(sess.duration or 0.0)
        self.transcript_view.reset()
        self.transcript_view.set_session_meta(sess.title, self._meta_text())
        self.transcript_view._auto_scroll = False
        for s in sess.sentences:
            self.transcript_view.add_sentence(s)
        self.transcript_view._auto_scroll = True
        self.transcript_view.scroll_to_bottom()
        self.elapsed_label.setText(format_timestamp(self._live_seconds))
        self.rail_count_label.setText(f"{len(sess.sentences)} 句")
        if sess.notes.strip():
            self.notes_view.show_result(sess.notes)
        self._notes_error = ""

    def _flush_session_save(self):
        if self._session_save_timer.isActive():
            self._session_save_timer.stop()
        if self.session and (self.session.sentences or self.session.notes):
            try:
                save_session(self.session)
            except Exception as e:
                self._toast(f"保存失败：{e}", 3600)

    def _open_archive(self):
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(session_dir())))
        except Exception as e:
            self._toast(f"无法打开存档目录：{e}")

    def _open_logs(self):
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(get_log_dir())))
        except Exception as e:
            self._toast(f"无法打开日志目录：{e}")

    def _copy_transcript(self):
        if not (self.session and self.session.sentences):
            self._toast("还没有可复制的转写")
            return
        QApplication.clipboard().setText(transcript_markdown(self.session))
        self._toast("已复制带时间戳的转写 Markdown")

    def _export_transcript(self):
        if not (self.session and self.session.sentences):
            self._toast("还没有可导出的转写")
            return
        documents_dir().mkdir(parents=True, exist_ok=True)
        default = str(documents_dir() / f"声迹转写_{self.session.id}.md")
        path, _ = QFileDialog.getSaveFileName(self, "导出转写 Markdown", default, "Markdown 文件 (*.md);;所有文件 (*.*)")
        if not path:
            return
        if not Path(path).suffix:
            path += ".md"
        try:
            Path(path).write_text(transcript_markdown(self.session), encoding="utf-8", newline="\n")
            self._toast(f"已导出转写：{Path(path).name}")
        except Exception as e:
            self._toast(f"导出失败：{e}", 3600)

    # =====================================================================
    # 笔记生成
    # =====================================================================
    def _on_generate_clicked(self):
        self._begin_generation()

    def _on_regen_clicked(self):
        if self._notes_generating or self.listening or self._starting or self._stopping:
            return
        if not (self.session and self.session.sentences):
            self._toast("还没有可总结的转写内容")
            return
        if self.notes_view.has_notes():
            dlg = ConfirmDialog(
                "重新生成笔记？",
                f"将按当前提示词「{self._prompt_label()}」重新调用接口，并用新结果覆盖当前源稿中已编辑的内容。",
                "重新生成", "取消", self,
            )
            if dlg.exec() != QDialog.Accepted:
                return
        self._begin_generation()

    def _begin_generation(self):
        if self._notes_generating:
            return
        if self.listening or self._starting or self._stopping:
            self._toast("请先停止聆听，再生成笔记")
            return
        if not (self.session and self.session.sentences):
            self._toast("还没有可总结的转写内容")
            self._update_notes_empty()
            return
        if not self._has_api():
            self._toast("请先完成 API 配置")
            self._open_settings(hint="请先填写并保存 API 配置，再生成笔记")
            if not self._has_api():
                self._update_notes_empty()
                return
        if self._notes_generating:
            return

        # 先落盘当前编辑，避免被覆盖丢失
        self.notes_view.flush_edits()
        self._flush_session_save()

        snap = [Sentence(s.start, s.end, s.text) for s in self.session.sentences]
        llm = LLMConfig(self.cfg.provider, self.cfg.base_url.strip(), self.cfg.model.strip(), self.cfg.api_key.strip())
        prompt_main = self.cfg.custom_prompt
        prompt_chunk = self.cfg.chunk_prompt
        prompt_name = self._prompt_label()
        self._notes_job += 1
        job = self._notes_job
        cancel = threading.Event()
        self._notes_cancel = cancel
        self._notes_generating = True
        self._notes_error = ""
        self._select_tab(1)
        self.notes_view.show_generating("正在准备…", 0, 0, prompt_name=prompt_name)
        self._sync_controls()
        self._update_actions()
        threading.Thread(
            target=self._summary_worker,
            args=(job, llm, snap, cancel, prompt_main, prompt_chunk, prompt_name),
            name="notes-worker", daemon=True,
        ).start()

    def _summary_worker(self, job: int, llm: LLMConfig, sentences: list[Sentence], cancel: threading.Event,
                        custom_prompt: str = "", chunk_prompt: str = "", prompt_name: str = ""):
        bridge = self._summary_bridge
        started = time.perf_counter()
        source_chars = sum(len(s.text) for s in sentences)

        def elapsed_ms() -> float:
            return round((time.perf_counter() - started) * 1000.0, 1)

        try:
            log_event(ui_log, logging.INFO, "notes_generate_start", job=job, sentences=len(sentences),
                      source_chars=source_chars, prompt=prompt_name, provider=llm.provider, model=llm.model,
                      custom_prompt_chars=len(custom_prompt or ""), chunk_prompt_chars=len(chunk_prompt or ""))
        except Exception:
            pass

        def progress(stage: str, cur: int, total: int):
            bridge.event.emit(job, "progress", (stage, cur, total))

        try:
            md = summarize(llm, sentences, cancel_event=cancel, progress=progress,
                           custom_prompt=custom_prompt, chunk_prompt=chunk_prompt)
            try:
                log_event(ui_log, logging.INFO, "notes_generate_done", job=job, chars=len(md),
                          elapsed_ms=elapsed_ms(), prompt=prompt_name, provider=llm.provider, model=llm.model)
            except Exception:
                pass
            bridge.event.emit(job, "done", (md, notes_meta(llm, prompt_name=prompt_name)))
        except SummaryError as e:
            cancelled = cancel.is_set() or str(e) == "已取消生成"
            try:
                log_event(ui_log, logging.INFO if cancelled else logging.WARNING, "notes_generate_cancelled" if cancelled else "notes_generate_failed",
                          job=job, elapsed_ms=elapsed_ms(), prompt=prompt_name, error=str(e)[:160])
            except Exception:
                pass
            bridge.event.emit(job, "error", (str(e), cancelled))
        except Exception as e:
            try:
                log_event(ui_log, logging.WARNING, "notes_generate_failed", job=job, elapsed_ms=elapsed_ms(),
                          prompt=prompt_name, error=str(e)[:160])
            except Exception:
                pass
            bridge.event.emit(job, "error", (f"生成失败：{e}", cancel.is_set()))

    def _on_cancel_generation(self):
        if not self._notes_generating or self._notes_cancel is None:
            return
        self._notes_cancel.set()
        self.notes_view.set_cancelling()

    def _on_summary_event(self, job: int, kind: str, payload):
        if job != self._notes_job:
            return
        if kind == "progress":
            if not self._notes_generating:
                return
            if self._notes_cancel is not None and self._notes_cancel.is_set():
                self.notes_view.set_cancelling()
                return
            try:
                stage, cur, total = payload
                self.notes_view.set_generating_progress(str(stage), int(cur), int(total))
            except Exception:
                pass
            return

        self._notes_generating = False
        self._notes_cancel = None

        if kind == "done":
            try:
                md, meta = payload
            except Exception:
                md, meta = "", {}
            self._notes_error = ""
            if self.session is None:
                self._sync_controls()
                return
            self.session.notes = str(md or "")
            self.session.notes_meta = dict(meta or {})
            self.notes_view.show_result(self.session.notes)
            try:
                save_session(self.session)
            except Exception as e:
                self._toast(f"笔记保存失败：{e}", 3600)
            self._select_tab(1)
            self._sync_controls()
            self._update_actions()
            self._update_notes_empty()
            self._toast("笔记已生成，并自动保存到存档目录")
            return

        # 出错或取消
        msg, cancelled = (payload if isinstance(payload, tuple) and len(payload) == 2 else (str(payload), False))
        msg = str(msg)
        cancelled = bool(cancelled)
        has_old = bool(self.session and self.session.notes.strip())
        if cancelled:
            self._notes_error = ""
            if has_old:
                self.notes_view.show_result(self.session.notes)
                self._toast("已取消生成，保留原笔记")
            else:
                self._notes_error = ""
                self._toast("已取消生成")
        else:
            self._notes_error = msg
            if has_old:
                self.notes_view.show_result(self.session.notes)
                self._toast("生成失败：" + msg + "（已保留原笔记）", 4200)
            else:
                self._toast("生成失败：" + msg, 4200)
        self._select_tab(1)
        self._sync_controls()
        self._update_actions()
        self._update_notes_empty()

    def _on_notes_edited(self, text: str):
        if self.session is None:
            return
        self.session.notes = text
        if not self.session.notes_meta:
            self.session.notes_meta = {}
        self._session_save_timer.start()
        self._update_actions()

    def _copy_notes(self):
        self.notes_view.flush_edits()
        md = self.notes_view.markdown().strip()
        if not md:
            self._toast("还没有可复制的笔记")
            return
        QApplication.clipboard().setText(md + "\n")
        self._toast("已复制 Markdown 笔记")

    def _export_notes(self):
        self.notes_view.flush_edits()
        if self.session is None:
            return
        self.session.notes = self.notes_view.markdown()
        md = notes_export_markdown(self.session)
        if not md.strip():
            self._toast("还没有可导出的笔记")
            return
        documents_dir().mkdir(parents=True, exist_ok=True)
        default = str(documents_dir() / f"声迹笔记_{self.session.id}.md")
        path, _ = QFileDialog.getSaveFileName(self, "导出 Markdown 笔记", default, "Markdown 文件 (*.md);;所有文件 (*.*)")
        if not path:
            return
        if not Path(path).suffix:
            path += ".md"
        try:
            Path(path).write_text(md, encoding="utf-8", newline="\n")
            self._toast(f"已导出笔记：{Path(path).name}")
        except Exception as e:
            self._toast(f"导出失败：{e}", 3600)

    # =====================================================================
    # 关闭
    # =====================================================================
    def closeEvent(self, event):
        try:
            log_event(ui_log, logging.INFO, "window_close",
                      sentences=(len(self.session.sentences) if self.session else 0))
        except Exception:
            pass
        try:
            self.notes_view.flush_edits()
        except Exception:
            pass
        self._flush_session_save()
        if self._notes_cancel is not None:
            self._notes_cancel.set()
        self._notes_job += 1
        eng = self.engine
        if eng is not None and (eng.active or self.listening or self._starting or self._stopping):
            try:
                eng.stop(timeout=25.0)
            except Exception:
                pass
        if self.session and self.session.sentences:
            try:
                self.cfg.last_session_id = self.session.id
                save_session(self.session)
            except Exception:
                pass
        try:
            self.cfg.window_geometry = base64.b64encode(bytes(self.saveGeometry())).decode("ascii")
            self.cfg.save()
        except Exception:
            pass
        event.accept()
