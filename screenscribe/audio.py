"""Windows 音频采集：WASAPI 回环（系统正在播放的声音）与麦克风。"""
from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np
import pyaudiowpatch as pa


class AudioError(RuntimeError):
    pass


@dataclass(frozen=True)
class AudioSource:
    key: str
    kind: str            # "loopback" | "mic"
    device_index: int
    name: str            # 清洗后的设备名
    samplerate: int
    channels: int
    is_default: bool = False

    @property
    def label(self) -> str:
        if self.kind == "loopback":
            if self.is_default:
                return f"系统声音（当前输出）· {self.name}"
            return f"系统声音 · {self.name}"
        if self.is_default:
            return f"麦克风（默认输入）· {self.name}"
        return f"麦克风 · {self.name}"

    @property
    def compact_label(self) -> str:
        """下拉框中显示的紧凑名称，完整名称放在 tooltip。"""
        if self.kind == "loopback":
            if self.is_default:
                return "系统声音 · 当前输出"
            return "系统声音 · " + (self.name if len(self.name) <= 18 else self.name[:17] + "…")
        short = self.name if len(self.name) <= 20 else self.name[:19] + "…"
        return ("麦克风 · 默认 · " if self.is_default else "麦克风 · ") + short


def _clean_name(name: str) -> str:
    s = " ".join((name or "").split())
    s = s.replace("[Loopback]", "").strip()
    return s or "未知音频设备"


def _is_loopback(info: dict) -> bool:
    if info.get("isLoopbackDevice"):
        return True
    return "loopback" in (info.get("name") or "").lower()


def list_sources() -> list[AudioSource]:
    """枚举系统声音回环源（当前默认输出排第一）与 WASAPI 麦克风。"""
    p = pa.PyAudio()
    sources: list[AudioSource] = []
    try:
        wasapi_index = p.get_host_api_info_by_type(pa.paWASAPI)["index"]
        default_lb_index = None
        try:
            default_lb_index = p.get_default_wasapi_loopback()["index"]
        except Exception:
            default_lb_index = None

        loopbacks = []
        for d in p.get_loopback_device_info_generator():
            try:
                if int(d.get("maxInputChannels", 0)) <= 0:
                    continue
                loopbacks.append(d)
            except Exception:
                continue
        if default_lb_index is not None and not any(d["index"] == default_lb_index for d in loopbacks):
            try:
                loopbacks.insert(0, p.get_device_info_by_index(default_lb_index))
            except Exception:
                pass
        for d in loopbacks:
            idx = int(d["index"])
            is_default = default_lb_index is not None and idx == default_lb_index
            channels = max(1, min(2, int(d.get("maxInputChannels", 2))))
            sources.append(AudioSource(
                key=f"loopback:{idx}", kind="loopback", device_index=idx,
                name=_clean_name(d.get("name", "")),
                samplerate=int(round(float(d.get("defaultSampleRate", 48000)))),
                channels=channels, is_default=is_default,
            ))
        # 默认回环必须排第一
        sources.sort(key=lambda s: 0 if s.is_default else 1)

        default_in_index = None
        try:
            dinfo = p.get_default_input_device_info()
            if dinfo.get("hostApi") == wasapi_index and not _is_loopback(dinfo):
                default_in_index = dinfo["index"]
        except Exception:
            default_in_index = None
        mics = []
        for d in p.get_device_info_generator_by_host_api(host_api_index=wasapi_index):
            try:
                if int(d.get("maxInputChannels", 0)) <= 0 or _is_loopback(d):
                    continue
                mics.append(d)
            except Exception:
                continue
        mics.sort(key=lambda d: 0 if (default_in_index is not None and d["index"] == default_in_index) else 1)
        for d in mics:
            idx = int(d["index"])
            channels = max(1, min(2, int(d.get("maxInputChannels", 1))))
            sources.append(AudioSource(
                key=f"mic:{idx}", kind="mic", device_index=idx,
                name=_clean_name(d.get("name", "")),
                samplerate=int(round(float(d.get("defaultSampleRate", 48000)))),
                channels=channels, is_default=(default_in_index is not None and idx == default_in_index),
            ))
    finally:
        try:
            p.terminate()
        except Exception:
            pass
    return sources


def _resolve_device(p: "pa.PyAudio", source: AudioSource) -> dict:
    """在开始采集前重新解析设备，设备被拔插/索引变化时按名称或默认设备回退。"""
    if source.kind == "loopback":
        candidates = []
        try:
            candidates = list(p.get_loopback_device_info_generator())
        except Exception:
            candidates = []
        for d in candidates:
            if int(d["index"]) == source.device_index and _clean_name(d.get("name", "")) == source.name:
                return d
        if source.is_default:
            try:
                return p.get_default_wasapi_loopback()
            except Exception:
                pass
        for d in candidates:
            if _clean_name(d.get("name", "")) == source.name:
                return d
        for d in candidates:
            if int(d["index"]) == source.device_index:
                return d
        return p.get_default_wasapi_loopback()
    # 麦克风
    try:
        d = p.get_device_info_by_index(source.device_index)
        if d.get("hostApi") == p.get_host_api_info_by_type(pa.paWASAPI)["index"] and int(d.get("maxInputChannels", 0)) > 0 and not _is_loopback(d):
            return d
    except Exception:
        pass
    wasapi_index = p.get_host_api_info_by_type(pa.paWASAPI)["index"]
    for d in p.get_device_info_generator_by_host_api(host_api_index=wasapi_index):
        if _clean_name(d.get("name", "")) == source.name and not _is_loopback(d) and int(d.get("maxInputChannels", 0)) > 0:
            return d
    return p.get_default_input_device_info()


def _friendly_error(exc: Exception) -> str:
    text = str(exc) or exc.__class__.__name__
    low = text.lower()
    if "unanticipated host error" in low or "-9999" in low:
        return "无法打开音频设备。请确认该设备正在使用，或换一个输出设备后重试。"
    if "invalid device" in low or "device unavailable" in low:
        return "音频设备不可用，可能已被拔出或禁用。请点击刷新后重选。"
    if "invalid sample rate" in low or "sample rate" in low:
        return "当前音频设备不支持该采样率，请换一个输出设备后重试。"
    return f"音频采集失败：{text}"


class CaptureThread(threading.Thread):
    """WASAPI 回环/麦克风采集线程（PortAudio 回调模式）。

    不使用阻塞式 stream.read：当系统当前没有任何音频流时，WASAPI 回环不会产生数据包，
    阻塞读将永远卡住，导致停止后线程无法退出。回调模式下静音时没有回调，线程只是等待
    stop 事件，因此可以随时干净地停止与释放设备。
    """

    def __init__(self, source: AudioSource, on_chunk, on_error):
        super().__init__(name="audio-capture", daemon=True)
        self.source = source
        self.on_chunk = on_chunk
        self.on_error = on_error
        self._stop_event = threading.Event()
        self._opened = threading.Event()
        self._stream = None
        self._pa = None
        self._rate = 16000
        self._channels = 1
        self._use_float = False
        self._callback_error_sent = False

    @property
    def opened(self) -> bool:
        """底层采集流是否已成功打开。"""
        return self._opened.is_set()

    def stop(self) -> None:
        self._stop_event.set()

    def _callback(self, in_data, frame_count, time_info, status):
        if self._stop_event.is_set() or not in_data:
            return (None, pa.paContinue)
        try:
            if self._use_float:
                arr = np.frombuffer(in_data, dtype=np.float32)
            else:
                arr = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0
            channels = self._channels
            if channels > 1:
                usable = (len(arr) // channels) * channels
                if usable > 0:
                    arr = arr[:usable].reshape(-1, channels).mean(axis=1)
                else:
                    return (None, pa.paContinue)
            mono = np.ascontiguousarray(arr, dtype=np.float32)
            if len(mono):
                self.on_chunk(mono, self._rate)
        except Exception as e:
            # 不从 PortAudio 回调线程向外抛异常，避免直接打断音频流
            if not self._stop_event.is_set() and not self._callback_error_sent:
                self._callback_error_sent = True
                self.on_error(_friendly_error(e))
        return (None, pa.paContinue)

    def run(self) -> None:
        p = None
        stream = None
        try:
            p = pa.PyAudio()
            self._pa = p
            info = _resolve_device(p, self.source)
            idx = int(info["index"])
            channels = max(1, min(2, int(info.get("maxInputChannels", 2))))
            rate = int(round(float(info.get("defaultSampleRate", 48000))))
            if rate <= 0:
                raise AudioError("音频设备返回了无效采样率")
            use_float = False
            try:
                use_float = bool(p.is_format_supported(rate, input_device=idx, input_channels=channels, input_format=pa.paFloat32))
            except Exception:
                use_float = False
            fmt = pa.paFloat32 if use_float else pa.paInt16
            frames = max(256, int(rate * 0.04))
            self._rate = rate
            self._channels = channels
            self._use_float = use_float
            stream = p.open(
                format=fmt, channels=channels, rate=rate, input=True,
                input_device_index=idx, frames_per_buffer=frames,
                stream_callback=self._callback,
            )
            self._stream = stream
            if self._stop_event.is_set():
                return
            self._opened.set()
            while not self._stop_event.is_set():
                self._stop_event.wait(0.2)
        except Exception as e:
            if not self._stop_event.is_set():
                self.on_error(_friendly_error(e))
        finally:
            if stream is not None:
                try:
                    stream.stop_stream()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
            self._stream = None
            if p is not None:
                try:
                    p.terminate()
                except Exception:
                    pass
