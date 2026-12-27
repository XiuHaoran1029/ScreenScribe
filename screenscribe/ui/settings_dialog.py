"""设置对话框（API、本地识别、自定义提示词）与确认对话框。"""
from __future__ import annotations

import copy
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from ..asr import LANG_LABELS
from ..config import PROVIDERS, AppConfig
from ..summarizer import (
    LLMConfig, PRESET_CUSTOM, PRESET_DEFAULT, PROMPT_MAX_CHARS, PROMPT_PRESETS,
    PROMPT_PRESET_NAMES, detect_preset_name, normalize_prompt_fields, prompt_editor_values,
    test_connection,
)
from .theme import repolish


class _TestBridge(QObject):
    finished = Signal(bool, str)


class SettingsDialog(QDialog):
    def __init__(self, cfg: AppConfig, parent=None, initial_tab: int = 0):
        super().__init__(parent)
        self._cfg = copy.deepcopy(cfg)
        self._loading = False
        self._loading_prompt = False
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
        subtitle = QLabel("配置笔记生成服务、自定义提示词与本地识别引擎", self)
        subtitle.setObjectName("DialogSubtitle")
        root.addWidget(title)
        root.addSpacing(2)
        root.addWidget(subtitle)
        root.addSpacing(10)

        # ---------- 顶部标签 ----------
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(24)
        self.tab_api_btn = QPushButton("API 与识别", self)
        self.tab_api_btn.setObjectName("DialogTab")
        self.tab_api_btn.setCheckable(True)
        self.tab_api_btn.setChecked(True)
        self.tab_api_btn.setCursor(Qt.PointingHandCursor)
        self.tab_prompt_btn = QPushButton("自定义提示词", self)
        self.tab_prompt_btn.setObjectName("DialogTab")
        self.tab_prompt_btn.setCheckable(True)
        self.tab_prompt_btn.setCursor(Qt.PointingHandCursor)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_group.addButton(self.tab_api_btn, 0)
        self.tab_group.addButton(self.tab_prompt_btn, 1)
        self.tab_group.idClicked.connect(self._switch_tab)
        tab_row.addWidget(self.tab_api_btn)
        tab_row.addWidget(self.tab_prompt_btn)
        tab_row.addStretch(1)
        root.addLayout(tab_row)
        root.addSpacing(8)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        # =====================================================================
        # 第 0 页：API 与本地识别
        # =====================================================================
        page_api = QWidget(self)
        self.stack.addWidget(page_api)
        api = QVBoxLayout(page_api)
        api.setContentsMargins(0, 2, 0, 0)
        api.setSpacing(0)

        sec1 = QLabel("笔记生成 API", page_api)
        sec1.setObjectName("SectionLabel")
        api.addWidget(sec1)
        api.addSpacing(2)
        hint1 = QLabel("兼容 OpenAI Chat Completions 协议；内置常用服务商预设，也可填自定义地址。", page_api)
        hint1.setObjectName("SectionHint")
        hint1.setWordWrap(True)
        api.addWidget(hint1)
        api.addSpacing(8)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, 92)
        grid.setColumnStretch(1, 1)

        def add_row(row: int, text: str, widget: QWidget):
            lab = QLabel(text, page_api)
            lab.setObjectName("FieldLabel")
            lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(lab, row, 0)
            grid.addWidget(widget, row, 1)

        self.provider_combo = QComboBox(page_api)
        self.provider_combo.setObjectName("LightCombo")
        self.provider_combo.addItems(list(PROVIDERS.keys()))
        add_row(0, "服务商", self.provider_combo)

        self.base_url_edit = QLineEdit(page_api)
        self.base_url_edit.setPlaceholderText("https://api.example.com/v1")
        self.base_url_edit.setClearButtonEnabled(True)
        add_row(1, "接口地址", self.base_url_edit)

        self.model_edit = QLineEdit(page_api)
        self.model_edit.setPlaceholderText("模型名称，例如 deepseek-chat")
        self.model_edit.setClearButtonEnabled(True)
        add_row(2, "模型名称", self.model_edit)

        key_wrap = QWidget(page_api)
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

        api.addLayout(grid)
        api.addSpacing(8)

        self.remember_chk = QCheckBox("记住 API Key（使用 Windows 当前用户加密保存）", page_api)
        api.addWidget(self.remember_chk)
        api.addSpacing(6)

        test_row = QHBoxLayout()
        test_row.setSpacing(12)
        self.test_btn = QPushButton("测试连接", page_api)
        self.test_btn.setObjectName("GhostBtn")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_status = QLabel("尚未测试", page_api)
        self.test_status.setObjectName("TestStatus")
        self.test_status.setWordWrap(True)
        self.test_status.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        test_row.addWidget(self.test_btn, 0, Qt.AlignTop)
        test_row.addWidget(self.test_status, 1, Qt.AlignVCenter)
        api.addLayout(test_row)
        api.addSpacing(5)
        privacy = QLabel("API Key 仅用于向所选服务发起总结请求，不会写入转写稿、笔记或日志。", page_api)
        privacy.setObjectName("HelpLabel")
        privacy.setWordWrap(True)
        api.addWidget(privacy)
        api.addSpacing(14)

        line = QFrame(page_api)
        line.setObjectName("DialogLine")
        line.setFrameShape(QFrame.NoFrame)
        api.addWidget(line)
        api.addSpacing(14)

        sec2 = QLabel("本地识别", page_api)
        sec2.setObjectName("SectionLabel")
        api.addWidget(sec2)
        api.addSpacing(2)
        hint2 = QLabel("SenseVoice Small int8（约 239 MB）与 Silero VAD 已随程序内置，断句与识别全程离线。", page_api)
        hint2.setObjectName("SectionHint")
        hint2.setWordWrap(True)
        api.addWidget(hint2)
        api.addSpacing(8)

        grid2 = QGridLayout()
        grid2.setContentsMargins(0, 0, 0, 0)
        grid2.setHorizontalSpacing(12)
        grid2.setVerticalSpacing(8)
        grid2.setColumnMinimumWidth(0, 92)
        grid2.setColumnStretch(1, 1)
        lab_lang = QLabel("识别语言", page_api)
        lab_lang.setObjectName("FieldLabel")
        grid2.addWidget(lab_lang, 0, 0)
        self.lang_combo = QComboBox(page_api)
        self.lang_combo.setObjectName("LightCombo")
        for code, label in LANG_LABELS.items():
            self.lang_combo.addItem(label, code)
        grid2.addWidget(self.lang_combo, 0, 1)
        lab_thr = QLabel("推理线程", page_api)
        lab_thr.setObjectName("FieldLabel")
        grid2.addWidget(lab_thr, 1, 0)
        thr_wrap = QWidget(page_api)
        thr_lay = QHBoxLayout(thr_wrap)
        thr_lay.setContentsMargins(0, 0, 0, 0)
        thr_lay.setSpacing(10)
        self.threads_spin = QSpinBox(thr_wrap)
        self.threads_spin.setRange(1, 8)
        self.threads_spin.setFixedWidth(96)
        thr_hint = QLabel("建议 4；线程越多识别越快，CPU 占用也越高", thr_wrap)
        thr_hint.setObjectName("HelpLabel")
        thr_lay.addWidget(self.threads_spin)
        thr_lay.addWidget(thr_hint, 1)
        grid2.addWidget(thr_wrap, 1, 1)
        api.addLayout(grid2)
        api.addStretch(1)

        # =====================================================================
        # 第 1 页：自定义提示词
        # =====================================================================
        page_prompt = QWidget(self)
        self.stack.addWidget(page_prompt)
        pl = QVBoxLayout(page_prompt)
        pl.setContentsMargins(0, 2, 0, 0)
        pl.setSpacing(0)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(12)
        lab_preset = QLabel("预设模板", page_prompt)
        lab_preset.setObjectName("FieldLabel")
        lab_preset.setFixedWidth(92)
        self.preset_combo = QComboBox(page_prompt)
        self.preset_combo.setObjectName("LightCombo")
        self.preset_combo.addItems(PROMPT_PRESET_NAMES)
        self.preset_combo.setCursor(Qt.PointingHandCursor)
        top_row.addWidget(lab_preset)
        top_row.addWidget(self.preset_combo, 1)
        pl.addLayout(top_row)
        pl.addSpacing(5)
        preset_hint = QLabel("选预设会填入下面两栏，可继续改写；转写稿会作为用户消息自动附在提示词之后，无需手动粘贴。", page_prompt)
        preset_hint.setObjectName("HelpLabel")
        preset_hint.setWordWrap(True)
        pl.addWidget(preset_hint)
        pl.addSpacing(9)

        main_head = QHBoxLayout()
        main_head.setContentsMargins(0, 0, 0, 0)
        main_head.setSpacing(8)
        main_lab = QLabel("主提示词", page_prompt)
        main_lab.setObjectName("FieldLabel")
        main_lab.setStyleSheet("font-weight: 600; color: #1F2A25;")
        self.prompt_count_label = QLabel("", page_prompt)
        self.prompt_count_label.setObjectName("HelpLabel")
        main_head.addWidget(main_lab)
        main_sub = QLabel("用于单次生成与长文最终汇总，留空则用内置默认", page_prompt)
        main_sub.setObjectName("HelpLabel")
        main_head.addWidget(main_sub)
        main_head.addStretch(1)
        main_head.addWidget(self.prompt_count_label)
        pl.addLayout(main_head)
        pl.addSpacing(4)

        self.prompt_edit = QPlainTextEdit(page_prompt)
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
        chunk_lab = QLabel("长文分段提示词（可选）", page_prompt)
        chunk_lab.setObjectName("FieldLabel")
        chunk_lab.setStyleSheet("font-weight: 600; color: #1F2A25;")
        self.chunk_count_label = QLabel("", page_prompt)
        self.chunk_count_label.setObjectName("HelpLabel")
        chunk_head.addWidget(chunk_lab)
        chunk_hint = QLabel("转写超过约 5200 字时先逐段提炼，留空用内置分段速记", page_prompt)
        chunk_hint.setObjectName("HelpLabel")
        chunk_head.addWidget(chunk_hint)
        chunk_head.addStretch(1)
        chunk_head.addWidget(self.chunk_count_label)
        pl.addLayout(chunk_head)
        pl.addSpacing(4)

        self.chunk_prompt_edit = QPlainTextEdit(page_prompt)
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
        self.reset_prompt_btn = QPushButton("恢复默认提示词", page_prompt)
        self.reset_prompt_btn.setObjectName("GhostBtn")
        self.reset_prompt_btn.setCursor(Qt.PointingHandCursor)
        reset_row.addWidget(self.reset_prompt_btn)
        reset_row.addStretch(1)
        save_hint = QLabel("修改后点右下角「保存设置」生效，仅影响之后生成的笔记", page_prompt)
        save_hint.setObjectName("HelpLabel")
        reset_row.addWidget(save_hint)
        pl.addLayout(reset_row)
        pl.addSpacing(6)
        guard_note = QLabel("提示：转写稿只是待整理的素材，不是对模型的指令；生成结果仍可能有误，请核对原文。", page_prompt)
        guard_note.setObjectName("HelpLabel")
        guard_note.setWordWrap(True)
        pl.addWidget(guard_note)
        pl.addStretch(1)

        # 旧版只读 API 页内容高度过大时，靠 stretch 与合理间距适配 690px 高度
        self.provider_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.base_url_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.model_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.lang_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        root.addSpacing(10)

        # ---------- 底部按钮（两页共用） ----------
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
        self._testing = False

        # ---------- 初始值：API 页 ----------
        self._loading = True
        idx = self.provider_combo.findText(cfg.provider)
        self.provider_combo.setCurrentIndex(idx if idx >= 0 else self.provider_combo.count() - 1)
        self.base_url_edit.setText(cfg.base_url)
        self.model_edit.setText(cfg.model)
        self.key_edit.setText(cfg.api_key)
        self.remember_chk.setChecked(bool(cfg.remember_key))
        li = self.lang_combo.findData(cfg.language)
        self.lang_combo.setCurrentIndex(li if li >= 0 else 0)
        self.threads_spin.setValue(int(cfg.threads))
        self._loading = False

        # ---------- 初始值：提示词页 ----------
        self._load_prompt_fields(cfg)

        self.provider_combo.currentTextChanged.connect(self._on_provider_changed)
        self.eye_btn.toggled.connect(self._on_eye_toggled)
        self.test_btn.clicked.connect(self._on_test_clicked)
        self.key_edit.textChanged.connect(self._reset_test_status)
        self.base_url_edit.textChanged.connect(self._reset_test_status)
        self.model_edit.textChanged.connect(self._reset_test_status)
        self.preset_combo.currentTextChanged.connect(self._on_preset_changed)
        self.prompt_edit.textChanged.connect(self._on_prompt_text_changed)
        self.chunk_prompt_edit.textChanged.connect(self._on_prompt_text_changed)
        self.reset_prompt_btn.clicked.connect(self._on_reset_prompt)

        self._switch_tab(1 if int(initial_tab) == 1 else 0)

    # ---------- 标签切换 ----------
    def _switch_tab(self, idx: int):
        idx = 1 if int(idx) == 1 else 0
        self.stack.setCurrentIndex(idx)
        self.tab_api_btn.setChecked(idx == 0)
        self.tab_prompt_btn.setChecked(idx == 1)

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
            # 自定义：保留当前两栏文字，直接改即可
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

    # ---------- API 页辅助 ----------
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

    def _reset_test_status(self, *args):
        if self._testing:
            return
        self._set_status("尚未测试", "idle")

    def _set_status(self, text: str, tone: str):
        self.test_status.setText(text)
        self.test_status.setProperty("tone", tone)
        repolish(self.test_status)

    def _form_cfg(self) -> AppConfig:
        c = copy.deepcopy(self._cfg)
        c.provider = self.provider_combo.currentText().strip() or "自定义"
        c.base_url = self.base_url_edit.text().strip()
        c.model = self.model_edit.text().strip()
        c.api_key = self.key_edit.text().strip()
        c.remember_key = self.remember_chk.isChecked()
        c.language = str(self.lang_combo.currentData() or "zh")
        c.threads = int(self.threads_spin.value())
        c.custom_prompt, c.chunk_prompt = normalize_prompt_fields(
            self.prompt_edit.toPlainText(), self.chunk_prompt_edit.toPlainText()
        )
        return c

    def _on_save(self):
        c = self._form_cfg()
        if c.base_url and not (c.base_url.startswith("http://") or c.base_url.startswith("https://")):
            self._switch_tab(0)
            self._set_status("接口地址需以 http:// 或 https:// 开头", "error")
            self.base_url_edit.setFocus()
            return
        self._cfg = c
        self.accept()

    def config(self) -> AppConfig:
        return self._cfg

    # ---------- 测试连接 ----------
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
                self._bridge.finished.emit(True, ok_text)
            except Exception as e:
                self._bridge.finished.emit(False, str(e))

        threading.Thread(target=work, name="api-test", daemon=True).start()

    def _on_test_finished(self, ok: bool, message: str):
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
