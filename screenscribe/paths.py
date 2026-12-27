"""运行路径：兼容源码运行与 PyInstaller 冻结后的 exe。"""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """exe 所在目录（源码运行时为项目根目录）。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """打包资源的根目录（onedir 下为 _internal）。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return app_dir()


def find_models_dir() -> Path | None:
    """按优先级查找内置模型目录。"""
    candidates = [
        resource_dir() / "models",
        app_dir() / "models",
        app_dir() / "_internal" / "models",
    ]
    for c in candidates:
        if (c / "sense-voice" / "model.int8.onnx").is_file() and (c / "vad" / "silero_vad.onnx").is_file():
            return c
    return None


def _windows_documents() -> Path | None:
    if sys.platform != "win32":
        return None
    try:
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_PERSONAL = 5
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    return None


def _data_override() -> Path | None:
    v = os.environ.get("SCREENSCRIBE_DATA_DIR", "").strip()
    return Path(v) if v else None


def documents_dir() -> Path:
    ov = _data_override()
    if ov is not None:
        return ov / "documents"
    base = _windows_documents() or (Path.home() / "Documents")
    return base / "ScreenScribe"


def session_dir() -> Path:
    d = documents_dir() / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_dir() -> Path:
    ov = _data_override()
    if ov is not None:
        d = ov / "config"
        d.mkdir(parents=True, exist_ok=True)
        return d
    if sys.platform == "win32":
        root = os.environ.get("APPDATA")
        base = Path(root) if root else (Path.home() / "AppData" / "Roaming")
    else:
        base = Path.home() / ".config"
    d = base / "ScreenScribe"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return config_dir() / "config.json"


def asset_path(name: str) -> Path:
    for base in (resource_dir() / "assets", app_dir() / "assets"):
        p = base / name
        if p.exists():
            return p
    return resource_dir() / "assets" / name
