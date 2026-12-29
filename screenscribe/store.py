"""会话存档：JSON 数据、带时间戳的转写 Markdown 与笔记文件。"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .asr import Sentence, format_timestamp
from .config import ASR_DEFAULT_MODEL
from .paths import session_dir

MODEL_LABEL = ASR_DEFAULT_MODEL
LEGACY_LOCAL_LABEL = "SenseVoice Small（历史本地模型会话）"


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def format_chinese_datetime(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
    except Exception:
        return iso
    return dt.strftime("%Y年%m月%d日 %H:%M")


@dataclass
class TranscriptSession:
    id: str
    title: str
    created_at: str
    source: str
    asr_model: str = ASR_DEFAULT_MODEL
    sentences: list[Sentence] = field(default_factory=list)
    duration: float = 0.0
    notes: str = ""
    notes_meta: dict = field(default_factory=dict)
    updated_at: str = ""

    @classmethod
    def new(cls, source: str, asr_model: str = ASR_DEFAULT_MODEL) -> "TranscriptSession":
        now = datetime.now().astimezone()
        sid = now.strftime("%Y%m%d_%H%M%S")
        return cls(
            id=sid,
            title=f"屏幕语音笔记 · {now.strftime('%Y年%m月%d日 %H:%M')}",
            created_at=now.isoformat(timespec="seconds"),
            source=source,
            asr_model=asr_model or ASR_DEFAULT_MODEL,
            updated_at=now.isoformat(timespec="seconds"),
        )

    def add_sentence(self, s: Sentence) -> None:
        self.sentences.append(s)
        self.duration = max(self.duration, float(s.end))
        self.updated_at = _now_iso()

    def char_count(self) -> int:
        return sum(len(re.sub(r"\s", "", s.text)) for s in self.sentences)

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "id": self.id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at or _now_iso(),
            "source": self.source,
            "asr_model": self.asr_model,
            "duration": round(float(self.duration), 3),
            "model": self.asr_model,
            "engine": "cloud",
            "sentences": [s.to_dict() for s in self.sentences],
            "notes": self.notes,
            "notes_meta": self.notes_meta or {},
        }

    @classmethod
    def from_dict(cls, d: dict) -> "TranscriptSession":
        raw_model = str(d.get("asr_model") or d.get("model") or ASR_DEFAULT_MODEL)
        # v1.x 的本地模型历史会话保留真实来源标注，不冒充云端识别结果
        asr_model = LEGACY_LOCAL_LABEL if "sensevoice" in raw_model.lower() else raw_model
        return cls(
            id=str(d.get("id", "")),
            title=str(d.get("title", "屏幕语音笔记")),
            created_at=str(d.get("created_at", "")),
            source=str(d.get("source", "")),
            asr_model=asr_model,
            sentences=[Sentence.from_dict(x) for x in d.get("sentences", []) if isinstance(x, dict)],
            duration=float(d.get("duration", 0.0)),
            notes=str(d.get("notes", "")),
            notes_meta=dict(d.get("notes_meta") or {}),
            updated_at=str(d.get("updated_at", "")),
        )


def _atomic_write(path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def transcript_markdown(session: TranscriptSession) -> str:
    lines = [
        f"# {session.title}",
        "",
        f"- 来源：{session.source or '未记录'}",
        f"- 时间：{format_chinese_datetime(session.created_at)}",
        f"- 时长：{format_timestamp(session.duration)}",
        f"- 识别模型：{session.asr_model}",
        "",
        "## 按句转写",
        "",
    ]
    if not session.sentences:
        lines.append("（暂无转写内容）")
    for s in session.sentences:
        lines.append(f"- **[{format_timestamp(s.start)} → {format_timestamp(s.end)}]** {s.text}")
    return "\n".join(lines) + "\n"


def notes_export_markdown(session: TranscriptSession) -> str:
    body = (session.notes or "").strip()
    if not body:
        return ""
    if not body.startswith("# "):
        body = f"# {session.title}\n\n{body}"
    meta = session.notes_meta or {}
    bits = ["由 声迹 ScreenScribe 辅助整理"]
    prov = str(meta.get("provider", "")).strip()
    model = str(meta.get("model", "")).strip()
    if prov or model:
        bits.append(f"模型：{prov}/{model}".rstrip("/"))
    if meta.get("generated_at"):
        try:
            dt = datetime.fromisoformat(str(meta["generated_at"]))
            bits.append(dt.strftime("%Y-%m-%d %H:%M"))
        except Exception:
            pass
    prompt_name = str(meta.get("prompt", "") or "").strip()
    if prompt_name:
        bits.append(f"提示词：{prompt_name}")
    footer = "*" + " · ".join(bits) + "。AI 笔记可能有误，请以原始转写为准。*"
    return body.rstrip() + "\n\n---\n\n" + footer + "\n"


def save_session(session: TranscriptSession) -> None:
    """保存 JSON、转写 Markdown；若已有笔记，同时保存笔记 Markdown。"""
    d = session_dir()
    session.updated_at = _now_iso()
    _atomic_write(d / f"{session.id}.json", json.dumps(session.to_dict(), ensure_ascii=False, indent=2))
    _atomic_write(d / f"{session.id}_转写.md", transcript_markdown(session))
    notes = notes_export_markdown(session)
    note_path = d / f"{session.id}_笔记.md"
    if notes:
        _atomic_write(note_path, notes)
    elif note_path.exists():
        try:
            note_path.unlink()
        except OSError:
            pass


def load_session(session_id: str) -> Optional[TranscriptSession]:
    if not session_id or not re.fullmatch(r"[0-9A-Za-z_\-]+", session_id):
        return None
    p = session_dir() / f"{session_id}.json"
    if not p.is_file():
        return None
    try:
        return TranscriptSession.from_dict(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return None
