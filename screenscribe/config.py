"""应用配置与 API Key 的 Windows DPAPI 加密存储。"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from .paths import config_path

# 预设均为 OpenAI 兼容的 /chat/completions 接口，可在界面中改地址与模型名。
PROVIDERS: dict[str, dict[str, str]] = {
    "DeepSeek": {"base_url": "https://api.deepseek.com", "model": "deepseek-chat"},
    "通义千问": {"base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus"},
    "OpenAI": {"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    "硅基流动": {"base_url": "https://api.siliconflow.cn/v1", "model": "Qwen/Qwen2.5-7B-Instruct"},
    "自定义": {"base_url": "", "model": ""},
}


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """调用 CryptProtectData / CryptUnprotectData，仅当前 Windows 用户可解密。"""
    if sys.platform != "win32":
        raise RuntimeError("DPAPI 仅在 Windows 上可用")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DataBlob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if protect:
        ok = fn(ctypes.byref(blob_in), None, None, None, None, 0x01, ctypes.byref(blob_out))
    else:
        ok = fn(ctypes.byref(blob_in), None, None, None, None, 0x01, ctypes.byref(blob_out))
    if not ok:
        raise OSError("DPAPI 调用失败")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def encrypt_secret(secret: str) -> str:
    return base64.b64encode(_dpapi(secret.encode("utf-8"), protect=True)).decode("ascii")


def decrypt_secret(token: str) -> str:
    if not token:
        return ""
    return _dpapi(base64.b64decode(token.encode("ascii")), protect=False).decode("utf-8")


@dataclass
class AppConfig:
    provider: str = "DeepSeek"
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    api_key: str = ""
    remember_key: bool = True
    language: str = "zh"          # zh / auto / en / yue / ja / ko
    threads: int = 4              # SenseVoice 推理线程数
    source_key: str = ""          # 上次使用的音频源
    last_session_id: str = ""
    window_geometry: str = ""     # 主窗口位置与大小（Base64）
    custom_prompt: str = ""       # 自定义主提示词；空 = 使用内置默认
    chunk_prompt: str = ""        # 自定义长文分段提示词；空 = 使用内置默认

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        p = path or config_path()
        cfg = cls()
        if not p.is_file():
            return cfg
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return cfg
        allowed = set(cls.__dataclass_fields__.keys())
        for k, v in raw.items():
            if k in allowed and k != "api_key":
                try:
                    setattr(cfg, k, v)
                except Exception:
                    pass
        enc = raw.get("api_key_enc", "")
        if enc and cfg.remember_key:
            try:
                cfg.api_key = decrypt_secret(enc)
            except Exception:
                cfg.api_key = ""
        # 数据边界保护
        if cfg.provider not in PROVIDERS:
            cfg.provider = "自定义"
        if cfg.language not in ("zh", "auto", "en", "yue", "ja", "ko"):
            cfg.language = "zh"
        try:
            cfg.threads = max(1, min(8, int(cfg.threads)))
        except Exception:
            cfg.threads = 4
        if not isinstance(cfg.custom_prompt, str):
            cfg.custom_prompt = ""
        if not isinstance(cfg.chunk_prompt, str):
            cfg.chunk_prompt = ""
        cfg.custom_prompt = cfg.custom_prompt[:12000]
        cfg.chunk_prompt = cfg.chunk_prompt[:12000]
        return cfg

    def save(self, path: Path | None = None) -> None:
        p = path or config_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("api_key", None)
        if self.remember_key and self.api_key:
            try:
                data["api_key_enc"] = encrypt_secret(self.api_key)
            except Exception:
                # 加密失败时绝不降级为明文写入
                data["api_key_enc"] = ""
        else:
            data["api_key_enc"] = ""
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
