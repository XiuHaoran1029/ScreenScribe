"""程序入口。"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback

from .logging_setup import get_logger, log_event, setup_logging

_log = get_logger("main")


def _set_windows_app_id():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ScreenScribe.Desktop.1")
        except Exception:
            pass


def _write_error_log(text: str) -> str:
    try:
        from .paths import config_dir
        p = config_dir() / "error.log"
        with p.open("a", encoding="utf-8") as f:
            f.write(text + "\n")
        # 同时写入统一滚动日志（不含任何密钥/local 变量；由 RedactFilter 再做一次脱敏）
        log_event(_log, logging.ERROR, "traceback_written", crash_log=str(p), chars=len(text))
        _log.error("traceback_detail\n%s", text)
        return str(p)
    except Exception:
        return ""


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="ScreenScribe", add_help=True)
    parser.add_argument("--version", action="store_true", help="显示版本号后退出")
    parser.add_argument("--screenshot", default="", help="启动后将主窗口截图保存到指定 PNG 路径，然后退出")
    parser.add_argument("--screenshot-delay", type=int, default=4200, help="截图前等待毫秒数（默认 4200）")
    parser.add_argument("--self-test", default="", metavar="REPORT_JSON", help="不显示窗口，运行诊断自检并把 JSON 报告写入指定路径")
    parser.add_argument("--self-test-audio", default="", metavar="WAV", help="自检时用于离线识别校验的 16-bit PCM WAV 文件")
    args, qt_args = parser.parse_known_args(argv)

    from . import APP_NAME_EN, __version__
    from .paths import config_dir, is_frozen

    if args.version:
        try:
            print(f"ScreenScribe {__version__}")
        except Exception:
            pass
        return 0

    # 统一滚动日志：%APPDATA%\ScreenScribe\logs\app.log（可用 SCREENSCRIBE_DATA_DIR 重定向）
    log_path = setup_logging()

    if args.self_test:
        from .selftest import run_self_test
        log_event(_log, logging.INFO, "process_start", mode="self_test", version=__version__,
                  frozen=is_frozen(), log_file=log_path)
        code = run_self_test(args.self_test, args.self_test_audio or None)
        log_event(_log, logging.INFO, "process_exit", mode="self_test", code=code)
        return code

    log_event(_log, logging.INFO, "app_start", version=__version__, frozen=is_frozen(),
              log_file=log_path, data_dir=str(config_dir()))
    _set_windows_app_id()
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")

    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName(APP_NAME_EN)
    app.setOrganizationName(APP_NAME_EN)
    app.setDesktopFileName("ScreenScribe")

    from .config import AppConfig
    from .paths import asset_path
    from .ui.main_window import MainWindow
    from .ui.theme import apply_theme

    ico = asset_path("app.ico")
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    apply_theme(app)

    def excepthook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        crash_path = _write_error_log(text)
        log_event(_log, logging.CRITICAL, "unhandled_exception", error_type=getattr(exc_type, "__name__", "Exception"),
                  error=str(exc_value), crash_log=crash_path)
        try:
            sys.__stderr__.write(text) if sys.__stderr__ else None
        except Exception:
            pass
        try:
            QMessageBox.critical(None, "声迹遇到问题", "程序遇到未预期的错误，已记录到日志：\n" + (crash_path or "（日志写入失败）") + "\n\n" + str(exc_value))
        except Exception:
            pass

    sys.excepthook = excepthook

    try:
        cfg = AppConfig.load()
        win = MainWindow(cfg)
        win.show()
    except Exception as e:
        crash_path = _write_error_log(traceback.format_exc())
        log_event(_log, logging.CRITICAL, "startup_failed", error=str(e), crash_log=crash_path)
        QMessageBox.critical(None, "声迹启动失败", f"启动时发生错误：\n{e}\n\n日志：{crash_path or '（未写入）'}")
        return 1

    if args.screenshot:
        shot_path = os.path.abspath(args.screenshot)
        delay = max(500, int(args.screenshot_delay))

        def take_shot():
            try:
                os.makedirs(os.path.dirname(shot_path) or ".", exist_ok=True)
                win.grab().save(shot_path, "PNG")
            except Exception:
                _write_error_log("screenshot failed:\n" + traceback.format_exc())
            QTimer.singleShot(150, win.close)

        QTimer.singleShot(delay, take_shot)

    code = int(app.exec())
    log_event(_log, logging.INFO, "app_exit", code=code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
