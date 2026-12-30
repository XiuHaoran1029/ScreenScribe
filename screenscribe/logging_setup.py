"""统一滚动文件日志：%APPDATA%\\ScreenScribe\\logs\\app.log。

设计约定：
- 使用标准库 logging + RotatingFileHandler（默认单文件 2 MiB，保留 5 个历史文件）；
- 只记录运行元数据（状态码、耗时、重试次数、片段起止时间、错误摘要等）；
- 绝不记录 API Key、请求头、音频数据、转写全文、提示词全文或模型回复全文；
- 日志处理器附带脱敏过滤器，作为防止密钥意外落入日志的最后一道保护。
"""
from __future__ import annotations

import json
import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .paths import config_dir

LOGGER_NAME = "screenscribe"
LOG_DIR_NAME = "logs"
LOG_FILE_NAME = "app.log"
DEFAULT_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 5
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_REDACTIONS = [
    (re.compile(r"sk-[A-Za-z0-9][A-Za-z0-9._-]{6,}"), "***REDACTED***"),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1***REDACTED***"),
    (re.compile(r"(?i)(api[_-]?key\s*[=:]\s*)[^\s,;\"']+"), r"\1***REDACTED***"),
    (re.compile(r"(data:audio/[a-z0-9.+-]+;base64,)[A-Za-z0-9+/=]{16,}", re.I), r"\1***REDACTED***"),
]


def redact_secrets(text: str) -> str:
    s = str(text or "")
    for pat, repl in _REDACTIONS:
        s = pat.sub(repl, s)
    return s


# 未初始化文件日志时用 NullHandler 吞掉消息，避免库/测试场景经 lastResort 打到 stderr
logging.getLogger(LOGGER_NAME).addHandler(logging.NullHandler())


class RedactFilter(logging.Filter):
    """在消息写入文件之前抹掉密钥、Bearer 令牌与内联音频数据。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact_secrets(record.getMessage())
            record.args = ()
        except Exception:
            pass
        return True


def get_log_dir() -> Path:
    d = config_dir() / LOG_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_log_file() -> Path:
    return get_log_dir() / LOG_FILE_NAME


def _close_handlers(logger: logging.Logger) -> None:
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass


def setup_logging(*, level: int = logging.INFO, max_bytes: int = DEFAULT_MAX_BYTES,
                  backup_count: int = DEFAULT_BACKUP_COUNT, force: bool = False) -> str:
    """初始化统一滚动日志，返回 app.log 的路径；初始化失败时降级为 NullHandler，不让主流程崩溃。"""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False
    real_handlers = [h for h in logger.handlers if not isinstance(h, logging.NullHandler)]
    if real_handlers:
        if not force:
            for h in real_handlers:
                base = getattr(h, "baseFilename", "")
                if base:
                    return str(base)
        _close_handlers(logger)
    else:
        for h in list(logger.handlers):
            logger.removeHandler(h)
    try:
        path = get_log_file()
        handler = RotatingFileHandler(str(path), maxBytes=int(max_bytes), backupCount=int(backup_count),
                                      encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
        handler.addFilter(RedactFilter())
        logger.addHandler(handler)
        return str(path)
    except Exception:
        logger.addHandler(logging.NullHandler())
        return ""


def shutdown_logging() -> None:
    """关闭并移除日志处理器（测试与受控退出时使用，确保 Windows 上文件句柄释放）。"""
    logger = logging.getLogger(LOGGER_NAME)
    _close_handlers(logger)
    logger.addHandler(logging.NullHandler())


def get_logger(name: str = "") -> logging.Logger:
    full = f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME
    return logging.getLogger(full)


def _fmt_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".") or "0"
    s = str(value).replace("\r", " ").replace("\n", " ").strip()
    if len(s) > 200:
        s = s[:197] + "..."
    if s == "" or any(ch in s for ch in ' "='):
        return json.dumps(s, ensure_ascii=False)
    return s


def log_event(logger: logging.Logger, level: int, event: str, **fields) -> None:
    """以稳定的 key=value 文本格式记录结构化事件，例如：

    event=asr_http attempt=1 retry=0 status=429 elapsed_ms=120.5 error="HTTP 429 ..."
    """
    try:
        parts = [f"event={event}"]
        for k, v in fields.items():
            if v is None:
                continue
            parts.append(f"{k}={_fmt_value(v)}")
        logger.log(level, " ".join(parts))
    except Exception:
        pass
