"""自绘与组合控件：品牌标、电平表、句子行、空状态、实时识别行、提示条。"""
from __future__ import annotations

import math
from collections import deque

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from ..asr import Sentence, format_timestamp
from . import theme
from .theme import repolish


class BrandMark(QWidget):
    def __init__(self, size: int = 40, parent=None):
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        s = self._size
        rect = QRectF(0.5, 0.5, s - 1, s - 1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        p.drawRoundedRect(rect, s * 0.24, s * 0.24)
        inset = s * 0.045
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 240, 220, 52), max(1.0, s * 0.018)))
        p.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), s * 0.20, s * 0.20)
        heights = [0.24, 0.40, 0.58, 0.36, 0.26]
        bw = s * 0.092
        gap = s * 0.062
        total = len(heights) * bw + (len(heights) - 1) * gap
        x = (s - total) / 2.0
        cy = s * 0.5
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#F7EEDC"))
        for hf in heights:
            h = s * hf
            p.drawRoundedRect(QRectF(x, cy - h / 2, bw, h), bw / 2, bw / 2)
            x += bw + gap


class PulsingDot(QWidget):
    def __init__(self, color: str = theme.ACCENT, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._phase = 0.0
        self._active = False
        self.setFixedSize(10, 10)
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)

    def set_color(self, color: str):
        c = QColor(color)
        if c.isValid() and c != self._color:
            self._color = c
            self.update()

    def set_active(self, active: bool):
        if self._active == active:
            return
        self._active = active
        if active:
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _tick(self):
        self._phase += 0.16
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        c = QColor(self._color)
        if self._active:
            pulse = 0.50 + 0.50 * (0.5 + 0.5 * math.sin(self._phase))
            halo = QColor(c)
            halo.setAlphaF(0.18 + 0.14 * pulse)
            p.setBrush(halo)
            p.drawEllipse(QRectF(0, 0, 10, 10))
            c.setAlphaF(0.65 + 0.35 * pulse)
            p.setBrush(c)
            p.drawEllipse(QRectF(2.6, 2.6, 4.8, 4.8))
        else:
            c.setAlphaF(0.45)
            p.setBrush(c)
            p.drawEllipse(QRectF(2.6, 2.6, 4.8, 4.8))


class LevelMeter(QWidget):
    """用最近的电平历史绘制均衡器，静音时自然衰减。"""

    COUNT = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(42)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._levels: deque[float] = deque([0.0] * self.COUNT, maxlen=self.COUNT)
        self._level = 0.0
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def set_active(self, active: bool):
        self._active = active
        if active:
            self._timer.start()
        else:
            self._timer.stop()
            self._levels = deque([0.0] * self.COUNT, maxlen=self.COUNT)
            self._level = 0.0
        self.update()

    def push(self, level: float):
        try:
            v = float(level)
        except Exception:
            v = 0.0
        self._level = max(self._level, min(1.0, max(0.0, v)))
        self.update()

    def _tick(self):
        self._levels.append(self._level)
        self._level *= 0.55
        if self._level < 0.004:
            self._level = 0.0
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        h = self.height()
        n = self.COUNT
        gap = 4.0
        bw = max(2.0, (w - (n - 1) * gap) / n)
        cy = h / 2.0
        vals = list(self._levels)
        for i, v in enumerate(vals):
            # 让整体看起来更平滑，又不至于失去起伏
            vv = max(0.0, min(1.0, v))
            bh = 3.0 + math.sqrt(vv) * 31.0
            x = i * (bw + gap)
            rect = QRectF(x, cy - bh / 2.0, bw, bh)
            c = QColor("#EADFC8")
            recency = i / max(1, n - 1)
            if not self._active:
                c = QColor("#52645B")
            elif i >= n - 9 and vv > 0.03:
                c = QColor("#E27E60") if i == n - 1 else QColor("#D9C9AE")
            else:
                c.setAlphaF(0.35 + 0.50 * recency)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(rect, bw / 2.0, bw / 2.0)


class EmptyArt(QWidget):
    """空状态的小插画：一枚播放键，后面是慢慢落下来的声纹。"""

    def __init__(self, parent=None, width: int = 300, height: int = 78):
        super().__init__(parent)
        self.setFixedSize(width, height)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        cy = h / 2.0
        # 播放圆
        cx = 28.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        p.drawEllipse(QPointF(cx, cy), 17.0, 17.0)
        path = QPainterPath()
        path.moveTo(cx - 4.5, cy - 7.0)
        path.lineTo(cx + 8.0, cy)
        path.lineTo(cx - 4.5, cy + 7.0)
        path.closeSubpath()
        p.setBrush(QColor("#FFF8EC"))
        p.drawPath(path)
        # 声纹条
        pattern = [0.18, 0.32, 0.52, 0.30, 0.70, 0.46, 0.24, 0.60, 0.86, 0.52, 0.34, 0.74, 0.44, 0.22,
                   0.38, 0.64, 0.94, 0.58, 0.40, 0.70, 0.30, 0.50, 0.26, 0.18]
        x0 = 62.0
        bw = 4.0
        gap = 6.4
        for i, a in enumerate(pattern):
            bh = 8.0 + a * 44.0
            fade = 1.0 - min(1.0, i / (len(pattern) + 3.0)) * 0.72
            c = QColor(theme.ACCENT if i == 16 else "#B9AE9C")
            if i == 16:
                c.setAlphaF(0.82)
            else:
                c.setAlphaF(fade * 0.62)
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(x0 + i * (bw + gap), cy - bh / 2.0, bw, bh), bw / 2.0, bw / 2.0)


class Chip(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("ChipLabel")
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


class EmptyTranscript(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 24, 40, 24)
        lay.setSpacing(0)
        lay.addStretch(3)
        art_row = QHBoxLayout()
        art_row.addStretch(1)
        art_row.addWidget(EmptyArt())
        art_row.addStretch(1)
        lay.addLayout(art_row)
        lay.addSpacing(18)
        title = QLabel("这里还没有声音。")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)
        lay.addSpacing(10)
        desc = QLabel("在左侧选好声音来源，点击「开始聆听」，\n播放网课、会议或视频，句子会带着时间戳落在这里。")
        desc.setObjectName("EmptyDesc")
        desc.setAlignment(Qt.AlignCenter)
        desc.setWordWrap(True)
        lay.addWidget(desc)
        lay.addSpacing(22)
        chips = QHBoxLayout()
        chips.setSpacing(9)
        chips.addStretch(1)
        for t in ("系统声音直采", "云端逐句识别", "句子级时间戳"):
            chips.addWidget(Chip(t))
        chips.addStretch(1)
        lay.addLayout(chips)
        lay.addSpacing(18)
        foot = QLabel("识别时音频会发送到云端 ASR 接口；转写与笔记保存在本机，不保存原始录音。")
        foot.setObjectName("EmptyFoot")
        foot.setAlignment(Qt.AlignCenter)
        lay.addWidget(foot)
        lay.addStretch(4)


class SentenceRow(QFrame):
    def __init__(self, index: int, sentence: Sentence, parent=None):
        super().__init__(parent)
        self.setObjectName("sentenceRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_Hover, True)
        self._hovered = False
        self.latest = False
        self._index = index
        self.sentence = sentence
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(22, 15, 24, 15)
        lay.setSpacing(18)

        left = QWidget(self)
        left.setFixedWidth(88)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 2, 0, 0)
        ll.setSpacing(2)
        self.idx_label = QLabel(f"{index:02d}", left)
        self.idx_label.setObjectName("RowIndex")
        self.start_label = QLabel(format_timestamp(sentence.start), left)
        self.start_label.setObjectName("RowTimeStart")
        self.end_label = QLabel("→ " + format_timestamp(sentence.end), left)
        self.end_label.setObjectName("RowTimeEnd")
        ll.addWidget(self.idx_label)
        ll.addWidget(self.start_label)
        ll.addWidget(self.end_label)
        ll.addStretch(1)

        self.text_label = QLabel(sentence.text, self)
        self.text_label.setObjectName("RowText")
        self.text_label.setWordWrap(True)
        self.text_label.setTextFormat(Qt.PlainText)
        self.text_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.text_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.text_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        lay.addWidget(left, 0, Qt.AlignTop)
        lay.addWidget(self.text_label, 1, Qt.AlignTop)

    def set_latest(self, latest: bool):
        if self.latest != latest:
            self.latest = latest
            self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if not self._hovered:
            p.setPen(QPen(QColor(theme.LINE_SOFT), 1))
            p.drawLine(QPointF(22, self.height() - 0.5), QPointF(self.width() - 24, self.height() - 0.5))
        if self.latest:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(QRectF(9, 17, 3, max(8, self.height() - 34)), 1.5, 1.5)


class LiveRow(QWidget):
    """当前正在说的那句：实时临时结果，句末结算后变成正式句子行。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._start = 0.0
        lay = QHBoxLayout(self)
        lay.setContentsMargins(22, 14, 24, 16)
        lay.setSpacing(18)

        left = QWidget(self)
        left.setFixedWidth(88)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 2, 0, 0)
        ll.setSpacing(4)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(5)
        self.dot = PulsingDot(theme.ACCENT, left)
        self.tag = QLabel("实时", left)
        self.tag.setObjectName("RowLiveTag")
        head.addWidget(self.dot)
        head.addWidget(self.tag)
        head.addStretch(1)
        self.time_label = QLabel("00:00:00", left)
        self.time_label.setObjectName("RowLiveTime")
        ll.addLayout(head)
        ll.addWidget(self.time_label)
        ll.addStretch(1)

        self.text_label = QLabel("正在聆听，等待下一句话…", self)
        self.text_label.setObjectName("RowLiveHint")
        self.text_label.setWordWrap(True)
        self.text_label.setTextFormat(Qt.PlainText)
        self.text_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.text_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        lay.addWidget(left, 0, Qt.AlignTop)
        lay.addWidget(self.text_label, 1, Qt.AlignTop)

    def start_listening(self):
        self._text = ""
        self._start = 0.0
        self.time_label.setText("00:00:00")
        self.text_label.setText("正在聆听，等待下一句话…")
        self.text_label.setObjectName("RowLiveHint")
        repolish(self.text_label)
        self.dot.set_active(True)

    def stop_listening(self):
        self._text = ""
        self.dot.set_active(False)

    def set_partial(self, text: str, start: float):
        self._text = text or ""
        self._start = start
        self.time_label.setText(format_timestamp(start))
        if self._text:
            self.text_label.setText(self._text)
            self.text_label.setObjectName("RowLiveText")
        else:
            self.text_label.setText("正在识别这一句…")
            self.text_label.setObjectName("RowLiveHint")
        repolish(self.text_label)


class Toast(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def popup(self, text: str, ms: int = 2600):
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(ms)

    def reposition(self):
        parent = self.parentWidget()
        if parent is None:
            return
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - 34
        self.move(max(12, x), max(12, y))


class NoticeBar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NoticeBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 9, 8, 9)
        lay.setSpacing(10)
        self.label = QLabel("", self)
        self.label.setObjectName("NoticeText")
        self.label.setWordWrap(True)
        self.close_btn = QPushButton("关闭", self)
        self.close_btn.setObjectName("LinkBtn")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.clear)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.close_btn, 0, Qt.AlignTop)
        self.hide()

    def show_message(self, text: str):
        self.label.setText(text)
        self.show()

    def clear(self):
        self.hide()
        self.label.setText("")
