"""设置对话框：笔记生成 API、云端语音识别（ASR）、自定义提示词；以及确认对话框。"""
from __future__ import annotations

import copy
import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from ..asr import CloudAsrConfig, test_asr_connection
from ..config import ASR_DEFAULT_ENDPOINT, ASR_DEFAULT_MODEL, PROVIDERS, AppConfig
from ..summarizer import (
    LLMConfig, PRESET_CUSTOM, PRESET_DEFAULT, PROMPT_MAX_CHARS, PROMPT_PRESETS,
    PROMPT_PRESET_NAMES, detect_preset_name, normalize_prompt_fields, prompt_editor_values,
    test_connection,
)
from .theme import repolish


class _TestBridge(QObject):
    # kind="llm" | "asr"; ok; message
    finished = Signal(str, bool, str)


class SettingsDialog(QDialog):
    # 标签页索引：0 = 笔记 API；1 = 云端识别；2 = 自定义提示词
    TAB_LLM = 0
    TAB_ASR = 1
    TAB_PROMPT = 2

    def __init__(self, cfg: AppConfig, parent=None, initial_tab: int = 0):
        super().__init__(parent)
        self._cfg = copy.deepcopy(cfg)
        self._loading = False
        self._loading_prompt = False
        self._testing = False       # 笔记 API 测试连接中
        self._testing_asr = False   # 云端识别测试中
        self.setObjectName("SettingsDialog")
        self.setWindowTitle("设置 · 声迹")
        self.setModal(True)
        self.resize(700, 690)
        self.setMinimumWidth(660)

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 20, 30, 18)
        root.setSpacing(0)

        title = QLabel("设置", self)
        title.setObjectName("DialogTitle")
        subtitle = QLabel("配置笔记生成 API、云端语音识别与自定义提示词", self)
        subtitle.setObjectName("DialogSubtitle")
        root.addWidget(title)
        root.addSpacing(2)
        root.addWidget(subtitle)
        root.addSpacing(10)

        # ---------- 顶部标签 ----------
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(24)
        self.tab_llm_btn = QPushButton("笔记 API", self)
        self.tab_llm_btn.setObjectName("DialogTab")
        self.tab_llm_btn.setCheckable(True)
        self.tab_llm_btn.setChecked(True)
        self.tab_llm_btn.setCursor(Qt.PointingHandCursor)
        self.tab_asr_btn = QPushButton("云端识别", self)
        self.tab_asr_btn.setObjectName("DialogTab")
        self.tab_asr_btn.setCheckable(True)
        self.tab_asr_btn.setCursor(Qt.PointingHandCursor)
        self.tab_prompt_btn = QPushButton("自定义提示词", self)
        self.tab_prompt_btn.setObjectName("DialogTab")
        self.tab_prompt_btn.setCheckable(True)
        self.tab_prompt_btn.setCursor(Qt.PointingHandCursor)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_group.addButton(self.tab_llm_btn, self.TAB_LLM)
        self.tab_group.addButton(self.tab_asr_btn, self.TAB_ASR)
        self.tab_group.addButton(self.tab_prompt_btn, self.TAB_PROMPT)
        self.tab_group.idClicked.connect(self._switch_tab)
        tab_row.addWidget(self.tab_llm_btn)
        tab_row.addWidget(self.tab_asr_btn)
        tab_row.addWidget(self.tab_prompt_btn)
        tab_row.addStretch(1)
        root.addLayout(tab_row)
        root.addSpacing(8)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        self._build_llm_page()
        self._build_asr_page()
        self._build_prompt_page()

        root.addSpacing(10)

        # ---------- 底部按钮（三页共用） ----------
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        cancel = QPushButton("取消", self)
        cancel.setObjectName("GhostBtn")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        self.save_btn = QPushButton("保存设置", self)
        self.save_btn.setObjectName("PrimaryBtn")
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel)
        btn_row.addWidget(self.save_btn)
        root.addLayout(btn_row)

        self._bridge = _TestBridge(self)
        self._bridge.finished.connect(self._on_test_finished)

        self._load_all_fields(cfg)
        self._connect_signals()
        self._switch_tab(int(initial_tab))

    # =====================================================================
    # 页面 0：笔记生成 API（OpenAI 兼容 LLM）
    # =====================================================================
    def _build_llm_page(self):
        page = QWidget(self)
        self.stack.addWidget(page)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(0)

        sec = QLabel("笔记生成 API", page)
        sec.setObjectName("SectionLabel")
        lay.addWidget(sec)
        lay.addSpacing(2)
        hint = QLabel("用于把转写稿总结成 Markdown 笔记。兼容 OpenAI Chat Completions 协议；内置常用服务商预设，也可填自定义地址。", page)
        hint.setObjectName("SectionHint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addSpacing(10)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 92)
        grid.setColumnStretch(1, 1)

        def add_row(row: int, text: str, widget: QWidget):
            lab = QLabel(text, page)
            lab.setObjectName("FieldLabel")
            lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(lab, row, 0)
            grid.addWidget(widget, row, 1)

        self.provider_combo = QComboBox(page)
        self.provider_combo.setObjectName("LightCombo")
        self.provider_combo.addItems(list(PROVIDERS.keys()))
        add_row(0, "服务商", self.provider_combo)

        self.base_url_edit = QLineEdit(page)
        self.base_url_edit.setPlaceholderText("https://api.deepseek.com")
        self.base_url_edit.setClearButtonEnabled(True)
        add_row(1, "接口地址", self.base_url_edit)

        self.model_edit = QLineEdit(page)
        self.model_edit.setPlaceholderText("模型名称，例如 deepseek-chat")
        self.model_edit.setClearButtonEnabled(True)
        add_row(2, "模型名称", self.model_edit)

        key_wrap = QWidget(page)
        key_lay = QHBoxLayout(key_wrap)
        key_lay.setContentsMargins(0, 0, 0, 0)
        key_lay.setSpacing(8)
        self.key_edit = QLineEdit(key_wrap)
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("粘贴你的 API Key")
        self.eye_btn = QPushButton("显示", key_wrap)
        self.eye_btn.setObjectName("EyeBtn")
        self.eye_btn.setCheckable(True)
        self.eye_btn.setCursor(Qt.PointingHandCursor)
        self.eye_btn.setFixedWidth(54)
        key_lay.addWidget(self.key_edit, 1)
        key_lay.addWidget(self.eye_btn, 0)
        add_row(3, "API Key", key_wrap)
        lay.addLayout(grid)
        lay.addSpacing(10)

        self.remember_chk = QCheckBox("记住 API Key（使用 Windows 当前用户加密保存）", page)
        lay.addWidget(self.remember_chk)
        lay.addSpacing(8)

        test_row = QHBoxLayout()
        test_row.setSpacing(12)
        self.test_btn = QPushButton("测试连接", page)
        self.test_btn.setObjectName("GhostBtn")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_status = QLabel("尚未测试", page)
        self.test_status.setObjectName("TestStatus")
        self.test_status.setWordWrap(True)
        self.test_status.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        test_row.addWidget(self.test_btn, 0, Qt.AlignTop)
        test_row.addWidget(self.test_status, 1, Qt.AlignVCenter)
        lay.addLayout(test_row)
        lay.addSpacing(6)
        privacy = QLabel("API Key 仅用于向所选服务发起总结请求，不会写入转写稿、笔记或日志。", page)
        privacy.setObjectName("HelpLabel")
        privacy.setWordWrap(True)
        lay.addWidget(privacy)
        lay.addSpacing(14)
        info = QLabel("语音识别使用独立的云端模型与密钥，请在「云端识别」页配置；想改变笔记整理方式，请到「自定义提示词」页。", page)
        info.setObjectName("HelpLabel")
        info.setWordWrap(True)
        lay.addWidget(info)
        lay.addStretch(1)

    # =====================================================================
    # 页面 1：云端语音识别（ASR）
    # =====================================================================
    def _build_asr_page(self):
        page = QWidget(self)
        self.stack.addWidget(page)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(0)

        sec = QLabel("云端语音识别（ASR）", page)
        sec.setObjectName("SectionLabel")
        lay.addWidget(sec)
        lay.addSpacing(2)
        hint = QLabel("系统声音或麦克风会按句切段（16 kHz 单声道 WAV），通过下方接口发送到云端识别。默认模型：qwen-audio-3.0-asr-flash。", page)
        hint.setObjectName("SectionHint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addSpacing(10)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 92)
        grid.setColumnStretch(1, 1)

        def add_row(row: int, text: str, widget: QWidget):
            lab = QLabel(text, page)
            lab.setObjectName("FieldLabel")
            lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(lab, row, 0)
            grid.addWidget(widget, row, 1)

        self.asr_endpoint_edit = QLineEdit(page)
        self.asr_endpoint_edit.setPlaceholderText(ASR_DEFAULT_ENDPOINT)
        self.asr_endpoint_edit.setText(ASR_DEFAULT_ENDPOINT)
        self.asr_endpoint_edit.setClearButtonEnabled(True)
        add_row(0, "接口地址", self.asr_endpoint_edit)

        self.asr_model_edit = QLineEdit(page)
        self.asr_model_edit.setPlaceholderText(ASR_DEFAULT_MODEL)
        self.asr_model_edit.setClearButtonEnabled(True)
        add_row(1, "模型名称", self.asr_model_edit)

        key_wrap = QWidget(page)
        key_lay = QHBoxLayout(key_wrap)
        key_lay.setContentsMargins(0, 0, 0, 0)
        key_lay.setSpacing(8)
        self.asr_key_edit = QLineEdit(key_wrap)
        self.asr_key_edit.setEchoMode(QLineEdit.Password)
        self.asr_key_edit.setPlaceholderText("粘贴云端识别 API Key")
        self.asr_eye_btn = QPushButton("显示", key_wrap)
        self.asr_eye_btn.setObjectName("EyeBtn")
        self.asr_eye_btn.setCheckable(True)
        self.asr_eye_btn.setCursor(Qt.PointingHandCursor)
        self.asr_eye_btn.setFixedWidth(54)
        key_lay.addWidget(self.asr_key_edit, 1)
        key_lay.addWidget(self.asr_eye_btn, 0)
        add_row(2, "API Key", key_wrap)
        lay.addLayout(grid)
        lay.addSpacing(10)

        self.asr_remember_chk = QCheckBox("记住 ASR Key（使用 Windows 当前用户加密保存）", page)
        lay.addWidget(self.asr_remember_chk)
        lay.addSpacing(8)

        env_present = bool(os.environ.get("DASHSCOPE_API_KEY", "").strip())
        env_hint = QLabel(
            ("检测到环境变量 DASHSCOPE_API_KEY：本栏留空时自动使用它（重启程序后生效）。" if env_present else
             "也可以不填本栏，改用环境变量 DASHSCOPE_API_KEY（设置后需重启程序）。")
            + " 本程序不内置任何密钥。",
            page,
        )
        env_hint.setObjectName("HelpLabel")
        env_hint.setWordWrap(True)
        lay.addWidget(env_hint)
        lay.addSpacing(8)

        test_row = QHBoxLayout()
        test_row.setSpacing(12)
        self.asr_test_btn = QPushButton("测试识别", page)
        self.asr_test_btn.setObjectName("GhostBtn")
        self.asr_test_btn.setCursor(Qt.PointingHandCursor)
        self.asr_test_btn.setToolTip("发送一段 2 秒测试语音到云端，验证地址、API Key 与模型")
        self.asr_test_status = QLabel("尚未测试", page)
        self.asr_test_status.setObjectName("TestStatus")
        self.asr_test_status.setWordWrap(True)
        self.asr_test_status.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        test_row.addWidget(self.asr_test_btn, 0, Qt.AlignTop)
        test_row.addWidget(self.asr_test_status, 1, Qt.AlignVCenter)
        lay.addLayout(test_row)
        lay.addSpacing(8)

        privacy = QLabel(
            "识别时仅上传按句切分的音频片段（不保存原始录音）；ASR Key 不会写入转写稿、笔记或日志。\n"
            "请求格式：POST 接口地址，Authorization: Bearer <ASR Key>，音频以 data:audio/wav;base64,… 提交，parameters 为 format=wav、sample_rate=16000。",
            page,
        )
        privacy.setObjectName("HelpLabel")
        privacy.setWordWrap(True)
        lay.addWidget(privacy)
        lay.addStretch(1)

    # =====================================================================
    # 页面 2：自定义提示词
    # =====================================================================
    def _build_prompt_page(self):
        page = QWidget(self)
        self.stack.addWidget(page)
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 2, 0, 0)
        pl.setSpacing(0)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(12)
        lab_preset = QLabel("预设模板", page)
        lab_preset.setObjectName("FieldLabel")
        lab_preset.setFixedWidth(92)
        self.preset_combo = QComboBox(page)
        self.preset_combo.setObjectName("LightCombo")
        self.preset_combo.addItems(PROMPT_PRESET_NAMES)
        self.preset_combo.setCursor(Qt.PointingHandCursor)
        top_row.addWidget(lab_preset)
        top_row.addWidget(self.preset_combo, 1)
        pl.addLayout(top_row)
        pl.addSpacing(5)
        preset_hint = QLabel("选预设会填入下面两栏，可继续改写；转写稿会作为用户消息自动附在提示词之后，无需手动粘贴。", page)
        preset_hint.setObjectName("HelpLabel")
        preset_hint.setWordWrap(True)
        pl.addWidget(preset_hint)
        pl.addSpacing(9)

        main_head = QHBoxLayout()
        main_head.setContentsMargins(0, 0, 0, 0)
        main_head.setSpacing(8)
        main_lab = QLabel("主提示词", page)
        main_lab.setObjectName("FieldLabel")
        main_lab.setStyleSheet("font-weight: 600; color: #1F2A25;")
        main_sub = QLabel("用于单次生成与长文最终汇总，留空则用内置默认", page)
        main_sub.setObjectName("HelpLabel")
        self.prompt_count_label = QLabel("", page)
        self.prompt_count_label.setObjectName("HelpLabel")
        main_head.addWidget(main_lab)
        main_head.addWidget(main_sub)
        main_head.addStretch(1)
        main_head.addWidget(self.prompt_count_label)
        pl.addLayout(main_head)
        pl.addSpacing(4)

        self.prompt_edit = QPlainTextEdit(page)
        self.prompt_edit.setObjectName("PromptEditor")
        self.prompt_edit.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.prompt_edit.setTabChangesFocus(True)
        self.prompt_edit.setMinimumHeight(188)
        self.prompt_edit.setMaximumHeight(240)
        self.prompt_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.prompt_edit.setPlaceholderText("留空使用内置默认提示词；也可以在这里写下你希望的笔记结构、语气和重点…")
        pl.addWidget(self.prompt_edit, 3)
        pl.addSpacing(9)

        chunk_head = QHBoxLayout()
        chunk_head.setContentsMargins(0, 0, 0, 0)
        chunk_head.setSpacing(8)
        chunk_lab = QLabel("长文分段提示词（可选）", page)
        chunk_lab.setObjectName("FieldLabel")
        chunk_lab.setStyleSheet("font-weight: 600; color: #1F2A25;")
        chunk_hint = QLabel("转写超过约 5200 字时先逐段提炼，留空用内置分段速记", page)
        chunk_hint.setObjectName("HelpLabel")
        self.chunk_count_label = QLabel("", page)
        self.chunk_count_label.setObjectName("HelpLabel")
        chunk_head.addWidget(chunk_lab)
        chunk_head.addWidget(chunk_hint)
        chunk_head.addStretch(1)
        chunk_head.addWidget(self.chunk_count_label)
        pl.addLayout(chunk_head)
        pl.addSpacing(4)

        self.chunk_prompt_edit = QPlainTextEdit(page)
        self.chunk_prompt_edit.setObjectName("PromptEditorSmall")
        self.chunk_prompt_edit.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.chunk_prompt_edit.setTabChangesFocus(True)
        self.chunk_prompt_edit.setFixedHeight(78)
        self.chunk_prompt_edit.setPlaceholderText("留空使用内置分段速记提示词…")
        pl.addWidget(self.chunk_prompt_edit)
        pl.addSpacing(8)

        reset_row = QHBoxLayout()
        reset_row.setContentsMargins(0, 0, 0, 0)
        reset_row.setSpacing(10)
        self.reset_prompt_btn = QPushButton("恢复默认提示词", page)
        self.reset_prompt_btn.setObjectName("GhostBtn")
        self.reset_prompt_btn.setCursor(Qt.PointingHandCursor)
        reset_row.addWidget(self.reset_prompt_btn)
        reset_row.addStretch(1)
        save_hint = QLabel("修改后点右下角「保存设置」生效，仅影响之后生成的笔记", page)
        save_hint.setObjectName("HelpLabel")
        reset_row.addWidget(save_hint)
        pl.addLayout(reset_row)
        pl.addSpacing(6)
        guard_note = QLabel("提示：转写稿只是待整理的素材，不是对模型的指令；生成结果仍可能有误，请核对原文。", page)
        guard_note.setObjectName("HelpLabel")
        guard_note.setWordWrap(True)
        pl.addWidget(guard_note)
        pl.addStretch(1)

    # =====================================================================
    # 初始值、标签切换与信号
    # =====================================================================
    def _load_all_fields(self, cfg: AppConfig):
        self._loading = True
        idx = self.provider_combo.findText(cfg.provider)
        self.provider_combo.setCurrentIndex(idx if idx >= 0 else self.provider_combo.count() - 1)
        self.base_url_edit.setText(cfg.base_url)
        self.model_edit.setText(cfg.model)
        self.key_edit.setText(cfg.api_key)
        self.remember_chk.setChecked(bool(cfg.remember_key))
        self.asr_endpoint_edit.setText(cfg.asr_endpoint or ASR_DEFAULT_ENDPOINT)
        self.asr_endpoint_edit.setCursorPosition(0)
        self.asr_endpoint_edit.setToolTip(cfg.asr_endpoint or ASR_DEFAULT_ENDPOINT)
        self.asr_model_edit.setText(cfg.asr_model or ASR_DEFAULT_MODEL)
        self.base_url_edit.setCursorPosition(0)
        self.asr_key_edit.setText(cfg.asr_api_key)
        self.asr_remember_chk.setChecked(bool(cfg.asr_remember_key))
        self._loading = False
        self._load_prompt_fields(cfg)

    def _connect_signals(self):
        self.provider_combo.currentTextChanged.connect(self._on_provider_changed)
        self.eye_btn.toggled.connect(self._on_eye_toggled)
        self.test_btn.clicked.connect(self._on_test_clicked)
        self.key_edit.textChanged.connect(self._reset_test_status)
        self.base_url_edit.textChanged.connect(self._reset_test_status)
        self.model_edit.textChanged.connect(self._reset_test_status)
        self.asr_eye_btn.toggled.connect(self._on_asr_eye_toggled)
        self.asr_test_btn.clicked.connect(self._on_asr_test_clicked)
        self.asr_key_edit.textChanged.connect(self._reset_asr_test_status)
        self.asr_endpoint_edit.textChanged.connect(self._reset_asr_test_status)
        self.asr_model_edit.textChanged.connect(self._reset_asr_test_status)
        self.preset_combo.currentTextChanged.connect(self._on_preset_changed)
        self.prompt_edit.textChanged.connect(self._on_prompt_text_changed)
        self.chunk_prompt_edit.textChanged.connect(self._on_prompt_text_changed)
        self.reset_prompt_btn.clicked.connect(self._on_reset_prompt)

    def _switch_tab(self, idx: int):
        try:
            idx = int(idx)
        except Exception:
            idx = 0
        if idx not in (self.TAB_LLM, self.TAB_ASR, self.TAB_PROMPT):
            idx = 0
        self.stack.setCurrentIndex(idx)
        self.tab_llm_btn.setChecked(idx == self.TAB_LLM)
        self.tab_asr_btn.setChecked(idx == self.TAB_ASR)
        self.tab_prompt_btn.setChecked(idx == self.TAB_PROMPT)

    # ---------- 提示词页 ----------
    def _load_prompt_fields(self, cfg: AppConfig):
        self._loading_prompt = True
        name, main_text, chunk_text = prompt_editor_values(cfg.custom_prompt, cfg.chunk_prompt)
        self.preset_combo.setCurrentText(name)
        self.prompt_edit.setPlainText(main_text)
        self.chunk_prompt_edit.setPlainText(chunk_text)
        self._loading_prompt = False
        self._update_prompt_counts()

    def _update_prompt_counts(self):
        n_main = len(self.prompt_edit.toPlainText())
        n_chunk = len(self.chunk_prompt_edit.toPlainText())
        self.prompt_count_label.setText(f"{n_main} / {PROMPT_MAX_CHARS} 字")
        self.chunk_count_label.setText(f"{n_chunk} / {PROMPT_MAX_CHARS} 字")

    def _set_preset_fields(self, name: str):
        preset = PROMPT_PRESETS.get(name)
        if not preset:
            return
        self._loading_prompt = True
        self.prompt_edit.setPlainText(preset["main"].strip())
        self.chunk_prompt_edit.setPlainText(preset["chunk"].strip())
        self._loading_prompt = False
        self._update_prompt_counts()

    def _on_preset_changed(self, name: str):
        if self._loading_prompt:
            return
        if name == PRESET_CUSTOM:
            return
        self._set_preset_fields(name)

    def _on_prompt_text_changed(self):
        self._update_prompt_counts()
        if self._loading_prompt:
            return
        name = detect_preset_name(self.prompt_edit.toPlainText(), self.chunk_prompt_edit.toPlainText())
        if name != self.preset_combo.currentText():
            self._loading_prompt = True
            self.preset_combo.setCurrentText(name)
            self._loading_prompt = False

    def _on_reset_prompt(self):
        self._loading_prompt = True
        self.preset_combo.setCurrentText(PRESET_DEFAULT)
        self._loading_prompt = False
        self._set_preset_fields(PRESET_DEFAULT)

    # ---------- 笔记 API 页 ----------
    def _on_provider_changed(self, name: str):
        if self._loading:
            return
        preset = PROVIDERS.get(name)
        if preset and name != "自定义":
            self.base_url_edit.setText(preset["base_url"])
            self.model_edit.setText(preset["model"])
        self._reset_test_status()

    def _on_eye_toggled(self, checked: bool):
        self.key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self.eye_btn.setText("隐藏" if checked else "显示")

    def _on_asr_eye_toggled(self, checked: bool):
        self.asr_key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self.asr_eye_btn.setText("隐藏" if checked else "显示")

    def _reset_test_status(self, *args):
        if self._testing:
            return
        self._set_status("尚未测试", "idle")

    def _set_status(self, text: str, tone: str):
        self.test_status.setText(text)
        self.test_status.setProperty("tone", tone)
        repolish(self.test_status)

    def _reset_asr_test_status(self, *args):
        if self._testing_asr:
            return
        self._set_asr_status("尚未测试", "idle")

    def _set_asr_status(self, text: str, tone: str):
        self.asr_test_status.setText(text)
        self.asr_test_status.setProperty("tone", tone)
        repolish(self.asr_test_status)

    def _effective_asr_key(self, c: AppConfig | None = None) -> str:
        cfg = c or self._form_cfg()
        return (cfg.asr_api_key or "").strip() or os.environ.get("DASHSCOPE_API_KEY", "").strip()

    def _form_cfg(self) -> AppConfig:
        c = copy.deepcopy(self._cfg)
        c.provider = self.provider_combo.currentText().strip() or "自定义"
        c.base_url = self.base_url_edit.text().strip()
        c.model = self.model_edit.text().strip()
        c.api_key = self.key_edit.text().strip()
        c.remember_key = self.remember_chk.isChecked()
        c.asr_endpoint = self.asr_endpoint_edit.text().strip()
        c.asr_model = self.asr_model_edit.text().strip()
        c.asr_api_key = self.asr_key_edit.text().strip()
        c.asr_remember_key = self.asr_remember_chk.isChecked()
        c.custom_prompt, c.chunk_prompt = normalize_prompt_fields(
            self.prompt_edit.toPlainText(), self.chunk_prompt_edit.toPlainText()
        )
        return c

    def _on_save(self):
        c = self._form_cfg()
        if c.base_url and not (c.base_url.startswith("http://") or c.base_url.startswith("https://")):
            self._switch_tab(self.TAB_LLM)
            self._set_status("接口地址需以 http:// 或 https:// 开头", "error")
            self.base_url_edit.setFocus()
            return
        if not c.asr_endpoint.startswith(("http://", "https://")):
            self._switch_tab(self.TAB_ASR)
            self._set_asr_status("ASR 接口地址需以 https:// 或 http:// 开头", "error")
            self.asr_endpoint_edit.setFocus()
            return
        if not c.asr_model:
            self._switch_tab(self.TAB_ASR)
            self._set_asr_status("请填写云端识别模型名称", "error")
            self.asr_model_edit.setFocus()
            return
        self._cfg = c
        self.accept()

    def config(self) -> AppConfig:
        return self._cfg

    # ---------- 测试连接：笔记 API ----------
    def _on_test_clicked(self):
        if self._testing:
            return
        c = self._form_cfg()
        if not c.base_url:
            self._set_status("请先填写接口地址", "error")
            return
        if not c.model:
            self._set_status("请先填写模型名称", "error")
            return
        if not c.api_key:
            self._set_status("请先填写 API Key", "error")
            return
        self._testing = True
        self.test_btn.setEnabled(False)
        self._set_status("正在连接并请求模型…", "busy")
        llm = LLMConfig(c.provider, c.base_url, c.model, c.api_key)

        def work():
            try:
                reply = test_connection(llm)
                ok_text = "连接成功" + (f"，模型回复：{reply}" if reply and "连接成功" not in reply else "，模型已正常响应")
                self._emit_test("llm", True, ok_text)
            except Exception as e:
                self._emit_test("llm", False, str(e))

        threading.Thread(target=work, name="api-test", daemon=True).start()

    # ---------- 测试识别：云端 ASR ----------
    def _on_asr_test_clicked(self):
        if self._testing_asr:
            return
        c = self._form_cfg()
        key = self._effective_asr_key(c)
        if not c.asr_endpoint.startswith(("http://", "https://")):
            self._set_asr_status("请先填写以 https:// 开头的 ASR 接口地址", "error")
            return
        if not c.asr_model:
            self._set_asr_status("请先填写云端识别模型名称", "error")
            return
        if not key:
            self._set_asr_status("请填写 ASR API Key，或设置环境变量 DASHSCOPE_API_KEY", "error")
            return
        self._testing_asr = True
        self.asr_test_btn.setEnabled(False)
        self._set_asr_status("正在发送测试语音并等待云端识别…", "busy")
        cfga = CloudAsrConfig(endpoint=c.asr_endpoint, api_key=key, model=c.asr_model, timeout=10.0, max_retries=2)

        def work():
            try:
                res = test_asr_connection(cfga)
                msg = f"连接成功：识别到「{res['text']}」（{res['elapsed']:.2f} 秒）"
                self._emit_test("asr", True, msg[:120])
            except Exception as e:
                self._emit_test("asr", False, str(e))

        threading.Thread(target=work, name="asr-test", daemon=True).start()

    def _emit_test(self, kind: str, ok: bool, message: str):
        try:
            self._bridge.finished.emit(kind, bool(ok), str(message))
        except Exception:
            # 对话框已关闭时 bridge 可能被销毁，忽略即可
            pass

    def _on_test_finished(self, kind: str, ok: bool, message: str):
        if kind == "asr":
            self._testing_asr = False
            self.asr_test_btn.setEnabled(True)
            self._set_asr_status(message, "ok" if ok else "error")
        else:
            self._testing = False
            self.test_btn.setEnabled(True)
            self._set_status(message, "ok" if ok else "error")


class ConfirmDialog(QDialog):
    def __init__(self, title: str, body: str, confirm_text: str = "确定", cancel_text: str = "取消",
                 parent=None, destructive: bool = False):
        super().__init__(parent)
        self.setObjectName("ConfirmDialog")
        self.setWindowTitle("声迹")
        self.setModal(True)
        self.setFixedWidth(440)
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 20)
        root.setSpacing(0)
        t = QLabel(title, self)
        t.setObjectName("ConfirmTitle")
        t.setWordWrap(True)
        b = QLabel(body, self)
        b.setObjectName("ConfirmBody")
        b.setWordWrap(True)
        root.addWidget(t)
        root.addSpacing(10)
        root.addWidget(b)
        root.addSpacing(22)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        cancel = QPushButton(cancel_text, self)
        cancel.setObjectName("GhostBtn")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        ok = QPushButton(confirm_text, self)
        ok.setObjectName("PrimaryBtn")
        ok.setCursor(Qt.PointingHandCursor)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        root.addLayout(row)
