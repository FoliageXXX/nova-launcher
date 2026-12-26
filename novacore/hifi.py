"""高保真独占输出（WASAPI Exclusive）。

为什么要自己播：页面里的 <audio> 走的是 Chromium 音频栈，最终进 Windows 共享
混音器，会被统一重采样到设备当前采样率（多半 48kHz/16bit），96kHz/24bit 的
母带级 WAV 到声卡时已经不是原来的位流。这里绕开浏览器，直接用 Python +
WASAPI 独占模式把 PCM 位流推给声卡：

  * 独占模式下 Windows 不做格式转换，文件是什么位深/采样率就送什么
  * 音量用端点音量（硬件衰减），不在 PCM 上乘系数，位流不被破坏
  * 好处之二：音频会话的主体变成 Nova 自己，音量合成器里能看到 Nova

限制（诚实写在返回值里）：只吃 WAV/PCM（16/24/32bit、float32）。设备不支持
该格式的独占时不会偷偷重采样，而是返回 ok=False，让调用方退回共享播放。
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import threading
import time

from . import audiofix
from .audiofix import GUID, HRESULT, S_OK, _call, _release, _default_device, _device_name, \
    CLSCTX_ALL, ole32

CLSCTX_ALL = CLSCTX_ALL
COINIT_MULTITHREADED = 0x0

IID_IAUDIO_CLIENT = GUID("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2")
IID_IAUDIO_RENDER_CLIENT = GUID("F294ACFC-3146-4483-A7BF-ADDCA7C260E2")
IID_IAUDIO_CLOCK = GUID("CD63314F-3FD1-4EFC-8124-1E2B6EFB7A32")

AUDCLNT_SHAREMODE_EXCLUSIVE = 1
AUDCLNT_E_UNSUPPORTED_FORMAT = 0x88890008
AUDCLNT_S_BUFFER_EMPTY = 0x08890001

KSDATAFORMAT_SUBTYPE_PCM = GUID("00000001-0000-0010-8000-00AA00389B71")
KSDATAFORMAT_SUBTYPE_IEEE_FLOAT = GUID("00000003-0000-0010-8000-00AA00389B71")

FLAG_DATA_DISCONTINUITY = 0x1


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("wFormatTag", ctypes.c_ushort),
        ("nChannels", ctypes.c_ushort),
        ("nSamplesPerSec", ctypes.c_uint32),
        ("nAvgBytesPerSec", ctypes.c_uint32),
        ("nBlockAlign", ctypes.c_ushort),
        ("wBitsPerSample", ctypes.c_ushort),
        ("cbSize", ctypes.c_ushort),
    ]


class WAVEFORMATEXTENSIBLE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("Format", WAVEFORMATEX),
        ("wValidBitsPerSample", ctypes.c_ushort),
        ("dwChannelMask", ctypes.c_uint32),
        ("SubFormat", GUID),
    ]


_CH_MASK = {1: 0x4, 2: 0x3, 3: 0x7, 4: 0x33, 5: 0x37, 6: 0x3F, 8: 0x63F}


def _make_fmt(rate, ch, bits, valid_bits, is_float, container_bits=None):
    """组 WAVEFORMATEXTENSIBLE。24bit 必须走 EXTENSIBLE，否则驱动常直接拒绝。"""
    container_bits = container_bits or bits
    block = ch * (container_bits // 8)
    wfx = WAVEFORMATEXTENSIBLE()
    wfx.Format.wFormatTag = 0xFFFE
    wfx.Format.nChannels = ch
    wfx.Format.nSamplesPerSec = rate
    wfx.Format.wBitsPerSample = container_bits
    wfx.Format.nAvgBytesPerSec = rate * block
    wfx.Format.nBlockAlign = block
    wfx.Format.cbSize = 22
    wfx.wValidBitsPerSample = valid_bits
    wfx.dwChannelMask = _CH_MASK.get(ch, 0)
    wfx.SubFormat = KSDATAFORMAT_SUBTYPE_IEEE_FLOAT if is_float else KSDATAFORMAT_SUBTYPE_PCM
    return wfx


# --------------------------------------------------------------------- WAV 解析
def parse_wav(path):
    """读 WAV 头，返回 (rate, channels, bits, is_float, data_offset, data_bytes, duration)。"""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            return None
        rate = ch = bits = fmt = 0
        doff = dlen = 0
        pos = 12
        while pos + 8 <= size:
            f.seek(pos)
            ck = f.read(8)
            if len(ck) < 8:
                break
            cid, csz = ck[:4], struct.unpack("<I", ck[4:])[0]
            if cid == b"fmt ":
                body = f.read(min(csz, 40))
                fmt, ch, rate = struct.unpack("<HHI", body[:8])
                bits = struct.unpack("<H", body[14:16])[0]
                if fmt == 0xFFFE and len(body) >= 26:
                    sub = struct.unpack("<H", body[24:26])[0]
                    if sub == 3:
                        fmt = 3
            elif cid == b"data":
                doff = pos + 8
                dlen = min(csz or (size - doff), size - doff)
                break
            pos += 8 + csz + (csz & 1)
    if not (rate and ch and bits and doff and dlen):
        return None
    is_float = (fmt == 3)
    block = ch * (bits // 8)
    dur = dlen / float(rate * block) if rate and block else 0.0
    return {"rate": rate, "channels": ch, "bits": bits, "is_float": is_float,
            "offset": doff, "bytes": dlen, "duration": round(dur, 2), "block": block}


# ------------------------------------------------------------------ 播放引擎
class Engine:
    def __init__(self):
        self.lock = threading.RLock()
        self.oplock = threading.RLock()
        self.thread = None
        self.stop_evt = threading.Event()
        self.client = None
        self.render = None
        self.clock = None
        self.buffer_frames = 0
        self.fmt_text = ""
        self.device = ""
        self.exact = False
        self.reason = ""
        self.path = ""
        self.rate = 0
        self.channels = 0
        self.bits = 0
        self.is_float = False
        self.container = 24
        self.frames_total = 0
        self.frames_done = 0
        self.playing = False
        self.opened = False
        self.duration = 0.0
        self._seek_to = None
        self.last_error = ""
        self.last_touch = time.time()
        self._watchdog = None

    def _watchdog_start(self):
        """页面被关掉/崩了的时候不会再有人轮询，独占不能一直占着设备。"""
        if self._watchdog and self._watchdog.is_alive():
            return
        self._watchdog = threading.Thread(target=self._watch_loop, name="nova-hifi-wd", daemon=True)
        self._watchdog.start()

    def _watch_loop(self):
        while True:
            time.sleep(4)
            with self.lock:
                opened = self.opened
                idle = time.time() - self.last_touch
            if opened and idle > 12:
                self.stop()
                return

    # ---------------- 对外
    def state(self):
        with self.lock:
            self.last_touch = time.time()
            pos = (self.frames_done / float(self.rate)) if self.rate else 0.0
            return {
                "ok": self.opened,
                "open": self.opened,
                "playing": self.playing,
                "position": round(pos, 2),
                "duration": self.duration,
                "exact": self.exact,
                "format": self.fmt_text,
                "device": self.device,
                "reason": self.reason,
                "error": self.last_error,
                "path": self.path,
            }

    def open(self, path, autoplay=True):
        with self.oplock:
            return self._open(path, autoplay)

    def _open(self, path, autoplay):
        self.stop()
        info = parse_wav(path)
        if not info:
            self.last_error = "独占通道只吃 WAV（PCM/float）"
            return {"ok": False, "reason": self.last_error, "exact": False}
        with self.lock:
            self.path = path
            self.rate = info["rate"]
            self.channels = info["channels"]
            self.bits = info["bits"]
            self.is_float = info["is_float"]
            self.frames_total = info["bytes"] // max(1, info["block"])
            self.frames_done = 0
            self.duration = info["duration"]
            self._seek_to = None
            self._data_offset = info["offset"]
        res = self._start_device(info)
        if not res.get("ok"):
            with self.lock:
                self.opened = False
            return res
        self.stop_evt.clear()
        self.thread = threading.Thread(target=self._run, name="nova-hifi", daemon=True)
        self.thread.start()
        with self.lock:
            self.last_touch = time.time()
        self._watchdog_start()
        if autoplay:
            self.ctl("play")
        return {"ok": True, "exact": self.exact, "format": self.fmt_text,
                "device": self.device, "duration": self.duration, "reason": self.reason,
                "channels": self.channels, "rate": self.rate, "bits": self.bits}

    def ctl(self, action, sec=None):
        with self.oplock:
            return self._ctl(action, sec)

    def _ctl(self, action, sec=None):
        with self.lock:
            self.last_touch = time.time()
            if not self.client:
                return {"ok": False, "error": "没有打开的音频"}
            if action == "play":
                if self.frames_done >= self.frames_total:
                    self.frames_done = 0
                    self._seek_to = 0
                alive = bool(self.thread and self.thread.is_alive())
                hr = _call(self.client, 10, HRESULT, ())
                self.playing = (hr == S_OK)
                if not alive and self.playing:
                    self.thread = threading.Thread(target=self._run, name="nova-hifi", daemon=True)
                    self.thread.start()
                return {"ok": self.playing, "playing": self.playing}
            if action == "pause":
                _call(self.client, 11, HRESULT, ())
                self.playing = False
                return {"ok": True, "playing": False}
            if action == "seek":
                try:
                    sec = max(0.0, float(sec or 0))
                except (TypeError, ValueError):
                    sec = 0.0
                frames = int(min(sec, max(0.0, self.duration - 0.05)) * self.rate)
                self._seek_to = frames
                return {"ok": True, "position": round(sec, 2)}
            if action == "stop":
                pass
        if action == "stop":
            self.stop()
            return {"ok": True, "playing": False}
        return {"ok": False, "error": "未知动作"}

    def stop(self):
        self.stop_evt.set()
        t = self.thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        self.thread = None
        with self.lock:
            self.playing = False
            if self.client:
                try:
                    _call(self.client, 11, HRESULT, ())   # Stop
                except Exception:  # noqa: BLE001
                    pass
            for name in ("render", "clock", "client"):
                p = getattr(self, name, None)
                if p:
                    _release(p)
                setattr(self, name, None)
            self.opened = False

    # ---------------- 设备
    def _start_device(self, info):
        ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        dev, _ = _default_device()
        if not dev:
            self.last_error = "没有默认输出设备"
            return {"ok": False, "reason": self.last_error}
        self.device = _device_name(dev)
        client = audiofix._activate(dev, IID_IAUDIO_CLIENT)
        if not client:
            self.last_error = "打开音频引擎失败"
            return {"ok": False, "reason": self.last_error}
        rate, ch, bits = info["rate"], info["channels"], info["bits"]
        fl = info["is_float"]
        tries = []
        if bits in (8, 16, 32):
            tries.append((bits, bits, fl, bits))
        elif bits == 24:
            tries.append((24, 24, fl, 24))     # 24bit packed
            tries.append((24, 32, fl, 24))     # 24bit 塞进 32bit 容器（更常见）
        last = ""
        for valid, container, is_f, src_bits in tries:
            wfx = _make_fmt(rate, ch, container, valid, is_f)
            closest = ctypes.c_void_p()
            hr = _call(client.value, 7, HRESULT,
                       (ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)),
                       AUDCLNT_SHAREMODE_EXCLUSIVE,
                       ctypes.cast(ctypes.byref(wfx), ctypes.c_void_p),
                       ctypes.byref(closest))
            if closest.value:
                ole32.CoTaskMemFree(ctypes.c_void_p(closest.value))
            if hr != S_OK:
                last = "设备不支持 %dHz/%dbit 独占（0x%08X）" % (rate, valid, hr & 0xFFFFFFFF)
                continue
            # 独占模式：20ms 缓冲，轮询填充
            hr = _call(client.value, 3, HRESULT,
                       (ctypes.c_int, ctypes.c_uint32, ctypes.c_longlong, ctypes.c_longlong,
                        ctypes.c_void_p, ctypes.c_void_p),
                       AUDCLNT_SHAREMODE_EXCLUSIVE, 0, 200000, 200000,
                       ctypes.cast(ctypes.byref(wfx), ctypes.c_void_p), None)
            if hr != S_OK:
                last = "独占初始化失败（0x%08X），设备可能被其他程序独占" % (hr & 0xFFFFFFFF)
                continue
            buf = ctypes.c_uint32(0)
            _call(client.value, 4, HRESULT, (ctypes.POINTER(ctypes.c_uint32),), ctypes.byref(buf))
            render = ctypes.c_void_p()
            hr = _call(client.value, 14, HRESULT,
                       (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)),
                       ctypes.cast(ctypes.byref(IID_IAUDIO_RENDER_CLIENT), ctypes.c_void_p),
                       ctypes.byref(render))
            if hr != S_OK or not render.value:
                last = "拿不到渲染接口（0x%08X）" % (hr & 0xFFFFFFFF)
                continue
            clock = ctypes.c_void_p()
            _call(client.value, 14, HRESULT,
                  (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)),
                  ctypes.cast(ctypes.byref(IID_IAUDIO_CLOCK), ctypes.c_void_p),
                  ctypes.byref(clock))
            with self.lock:
                self.client = client.value
                self.render = render.value
                self.clock = clock.value if clock.value else None
                self.buffer_frames = int(buf.value)
                self.container = container
                self.exact = (valid == info["bits"])
                khz = ("%dkHz" % (rate // 1000)) if rate % 1000 == 0 else ("%.1fkHz" % (rate / 1000.0))
                self.fmt_text = "%dbit/%s" % (valid, khz)
                self.opened = True
                self.reason = "" if self.exact else "设备没接受原始位宽，已用最近的可用格式"
            # 清掉残留
            _call(client.value, 11, HRESULT, ())
            return {"ok": True}
        _release(client.value)
        self.last_error = last or "独占打开失败"
        return {"ok": False, "reason": self.last_error}

    # ---------------- 推流线程
    def _run(self):
        ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        try:
            with self.lock:
                client, render = self.client, self.render
                buf_frames = self.buffer_frames
                cont = self.container
                src_bytes = self.bits // 8
            if not (client and render and buf_frames):
                return
            fh = open(self.path, "rb")
        except OSError as e:
            self.last_error = "读文件失败: %s" % e
            return
        try:
            need_pad = True
            try:
                fh.seek(self._data_offset + self.frames_done * src_bytes * self.channels)
            except OSError:
                pass
            while not self.stop_evt.is_set():
                with self.lock:
                    seek_to = self._seek_to
                    if seek_to is not None:
                        self._seek_to = None
                if seek_to is not None:
                    try:
                        fh.seek(self._data_offset + seek_to * src_bytes * self.channels)
                    except OSError:
                        break
                    with self.lock:
                        self.frames_done = seek_to
                    _call(client, 11, HRESULT, ())     # Stop → 丢缓冲
                    _call(client, 12, HRESULT, ())     # Reset
                    need_pad = True
                    if self.playing:
                        _call(client, 10, HRESULT, ())
                if not self.playing:
                    time.sleep(0.02)
                    continue
                pad = ctypes.c_uint32(0)
                hr = _call(client, 6, HRESULT, (ctypes.POINTER(ctypes.c_uint32),), ctypes.byref(pad))
                if hr != S_OK:
                    break
                free = buf_frames - int(pad.value)
                if free <= 0:
                    time.sleep(0.004)
                    continue
                if need_pad:
                    # 起播/seek 后先灌满，避免饿死导致爆音
                    free = min(free, buf_frames)
                    need_pad = False
                want = free * src_bytes * self.channels
                raw = fh.read(want)
                if not raw:
                    # 播完了：把剩余缓冲放完再停
                    while True:
                        pad2 = ctypes.c_uint32(0)
                        _call(client, 6, HRESULT, (ctypes.POINTER(ctypes.c_uint32),), ctypes.byref(pad2))
                        if int(pad2.value) == 0 or self.stop_evt.is_set():
                            break
                        time.sleep(0.01)
                    _call(client, 11, HRESULT, ())
                    with self.lock:
                        self.playing = False
                        self.frames_done = self.frames_total
                    break
                frames = len(raw) // max(1, src_bytes * self.channels)
                if frames <= 0:
                    break
                payload = raw
                if cont != src_bytes * 8:
                    # 24bit → 32bit 容器：左移成一个 32bit 样本，数值不变
                    if src_bytes == 3 and cont == 32:
                        b = len(raw) // 3
                        out = bytearray(b * 4)
                        out[1::4] = raw[0::3]
                        out[2::4] = raw[1::3]
                        out[3::4] = raw[2::3]
                        payload = bytes(out)
                    else:
                        break
                pbuf = ctypes.c_void_p()
                hr = _call(render, 3, HRESULT,
                           (ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)),
                           frames, ctypes.byref(pbuf))
                if hr != S_OK or not pbuf.value:
                    time.sleep(0.005)
                    continue
                ctypes.memmove(pbuf.value, payload, len(payload))
                _call(render, 4, HRESULT, (ctypes.c_uint32, ctypes.c_uint32), frames, 0)
                with self.lock:
                    self.frames_done += frames
        except Exception as e:  # noqa: BLE001
            self.last_error = "播放中断: %s" % e
        finally:
            try:
                fh.close()
            except Exception:  # noqa: BLE001
                pass
            ole32.CoUninitialize()

    # ---------------- 端点音量（独占时也不破坏位流）
    def volume(self, value=None):
        ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        dev, _ = _default_device()
        if not dev:
            return {"ok": False, "error": "没有默认输出设备"}
        ev = audiofix._activate(dev, audiofix.IID_ENDPOINT_VOLUME)
        if not ev:
            return {"ok": False, "error": "拿不到端点音量"}
        try:
            if value is None:
                v = ctypes.c_float(0.0)
                _call(ev.value, 9, HRESULT, (ctypes.POINTER(ctypes.c_float),), ctypes.byref(v))
                return {"ok": True, "volume": round(v.value, 3)}
            v = max(0.0, min(1.0, float(value)))
            hr = _call(ev.value, 7, HRESULT, (ctypes.c_float, ctypes.c_void_p), v, None)   # SetMasterVolumeLevelScalar
            return {"ok": hr == S_OK, "volume": v}
        finally:
            _release(ev.value)


ENGINE = Engine()


def capability():
    """前端开播放器时问一句：这条通道能不能用。"""
    ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    dev, _ = _default_device()
    if not dev:
        return {"ok": False, "reason": "没有默认输出设备"}
    return {"ok": True, "device": _device_name(dev), "engine": "WASAPI Exclusive"}
