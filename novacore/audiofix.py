"""Windows 音频会话自愈。

背景：Windows 会按"应用"记住音量/静音（音量合成器里每个进程那条），一旦
msedge.exe 被记成 0% 或静音，之后每次播放都是没声音的——解码在跑、字幕进度
也在走，就是不出声，而且网页侧完全看不出来（volume=1、muted=false）。

这里的做法：遍历默认输出设备上所有"活跃"会话，只处理**正在出声却听不到**的
那一种（peak > 0 且 mute 或音量≈0），把音量和静音状态恢复正常。用户刻意静音
的程序因为没在出声（peak=0）不会被动。
"""
import ctypes
import ctypes.wintypes as wt
import uuid

ole32 = ctypes.WinDLL("ole32")

CLSCTX_ALL = 23
S_OK = 0
HRESULT = ctypes.c_long


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, text=None):
        super().__init__()
        if text:
            u = uuid.UUID(text)
            self.Data1, self.Data2, self.Data3 = u.fields[0], u.fields[1], u.fields[2]
            for i, b in enumerate(u.bytes[8:]):
                self.Data4[i] = b


CLSID_MMDEVICE_ENUM = GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_MMDEVICE_ENUM = GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_SESSION_MANAGER2 = GUID("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
IID_SIMPLE_VOLUME = GUID("87CE5498-68D6-44E5-9215-6DA47EF883D8")
IID_METER = GUID("C02216F6-8C67-4B5B-9D00-D008E73E0064")
IID_ENDPOINT_VOLUME = GUID("5CDF2C82-841E-4546-9722-0CF74078229A")


def _call(ptr, index, restype, argtypes, *args):
    """按 vtable 下标调用 COM 方法（0=QueryInterface, 1=AddRef, 2=Release）。"""
    vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[index])
    return fn(ctypes.c_void_p(ptr), *args)


def _release(ptr):
    if ptr:
        try:
            _call(ptr, 2, ctypes.c_ulong, ())
        except Exception:  # noqa: BLE001
            pass


def _qi(ptr, iid):
    out = ctypes.c_void_p()
    # 全部按裸指针传：GUID 结构直接编组给 COM 时容易踩到对齐/引用语义的坑
    hr = _call(ptr, 0, HRESULT, (ctypes.c_void_p, ctypes.c_void_p),
               ctypes.cast(ctypes.byref(iid), ctypes.c_void_p),
               ctypes.cast(ctypes.byref(out), ctypes.c_void_p))
    return out if hr == S_OK and out.value else None


def _activate(dev, iid):
    """IMMDevice::Activate 拿端点级接口（对 IMMDevice 直接 QI 拿不到 endpoint volume）。"""
    out = ctypes.c_void_p()
    hr = _call(dev, 3, HRESULT,
               (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)),
               ctypes.cast(ctypes.byref(iid), ctypes.c_void_p), CLSCTX_ALL, None,
               ctypes.byref(out))
    return out if hr == S_OK and out.value else None


class PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("r1", ctypes.c_ushort),
        ("r2", ctypes.c_ushort),
        ("r3", ctypes.c_ushort),
        ("val", ctypes.c_void_p),
        ("pad", ctypes.c_void_p),
    ]


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", ctypes.c_uint32)]


PKEY_DEVICE_FRIENDLY_NAME = PROPERTYKEY(GUID("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)


def _device_name(dev):
    """读端点友好名（"扬声器 (Realtek(R) Audio)" 这种），设置页要显示给用户看。"""
    store = ctypes.c_void_p()
    hr = _call(dev, 4, HRESULT, (ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)),
               0, ctypes.byref(store))
    if hr != S_OK or not store.value:
        return ""
    try:
        pv = PROPVARIANT()
        hr = _call(store.value, 5, HRESULT,
                   (ctypes.c_void_p, ctypes.c_void_p),
                   ctypes.cast(ctypes.byref(PKEY_DEVICE_FRIENDLY_NAME), ctypes.c_void_p),
                   ctypes.cast(ctypes.byref(pv), ctypes.c_void_p))
        if hr == S_OK and pv.vt == 31 and pv.val:
            return ctypes.wstring_at(pv.val)
    except Exception:  # noqa: BLE001
        pass
    finally:
        _release(store.value)
    return ""


def _default_device():
    ptr = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(ctypes.byref(CLSID_MMDEVICE_ENUM), None, CLSCTX_ALL,
                                ctypes.byref(IID_MMDEVICE_ENUM), ctypes.byref(ptr))
    if hr != S_OK or not ptr.value:
        return None, None
    dev = ctypes.c_void_p()
    hr = _call(ptr.value, 4, HRESULT, (ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
               0, 0, ctypes.byref(dev))
    _release(ptr.value)
    if hr != S_OK or not dev.value:
        return None, None
    return dev.value, ptr.value


def _endpoint_volume(dev):
    out = _activate(dev, IID_ENDPOINT_VOLUME)
    if not out:
        return None
    vol = ctypes.c_float(0.0)
    mute = ctypes.c_int(0)
    _call(out.value, 9, HRESULT, (ctypes.POINTER(ctypes.c_float),), ctypes.byref(vol))
    _call(out.value, 15, HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(mute))
    _release(out.value)
    return {"volume": round(vol.value, 3), "mute": bool(mute.value)}


def status():
    """当前默认输出端点 + 活跃会话清单（用于设置页展示 / 排查）。"""
    ole32.CoInitialize(None)
    try:
        dev, _ = _default_device()
        if not dev:
            return {"ok": False, "error": "没有默认输出设备"}
        info = {"ok": True, "device": _device_name(dev),
                "endpoint": _endpoint_volume(dev), "sessions": []}
        mgr = _activate(dev, IID_SESSION_MANAGER2)
        if not mgr:
            return info
        enum = ctypes.c_void_p()
        hr = _call(mgr.value, 5, HRESULT, (ctypes.POINTER(ctypes.c_void_p),), ctypes.byref(enum))
        if hr != S_OK or not enum.value:
            _release(mgr.value)
            return info
        count = ctypes.c_int(0)
        _call(enum.value, 3, HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(count))
        for i in range(count.value):
            ctl = ctypes.c_void_p()
            hr = _call(enum.value, 4, HRESULT, (ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
                       i, ctypes.byref(ctl))
            if hr != S_OK or not ctl.value:
                continue
            state = ctypes.c_int(0)
            _call(ctl.value, 3, HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(state))
            name = ctypes.c_wchar_p()
            _call(ctl.value, 4, HRESULT, (ctypes.POINTER(ctypes.c_wchar_p),), ctypes.byref(name))
            info["sessions"].append({
                "active": state.value == 1,
                "name": (name.value or "")[:80],
                "volume": _session_volume(ctl.value),
                "peak": _session_peak(ctl.value),
            })
            _release(ctl.value)
        _release(enum.value)
        _release(mgr.value)
        return info
    finally:
        try:
            ole32.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass


def _session_volume(ctl):
    sv = _qi(ctl, IID_SIMPLE_VOLUME)
    if not sv:
        return None
    vol = ctypes.c_float(0.0)
    mute = ctypes.c_int(0)
    _call(sv.value, 4, HRESULT, (ctypes.POINTER(ctypes.c_float),), ctypes.byref(vol))
    _call(sv.value, 6, HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(mute))
    _release(sv.value)
    return {"volume": round(vol.value, 3), "mute": bool(mute.value)}


def _session_peak(ctl):
    m = _qi(ctl, IID_METER)
    if not m:
        return None
    pk = ctypes.c_float(0.0)
    _call(m.value, 3, HRESULT, (ctypes.POINTER(ctypes.c_float),), ctypes.byref(pk))
    _release(m.value)
    return round(pk.value, 4)


def heal(threshold=0.0003):
    """把"正在出声却被静音/音量≈0"的会话恢复成 100%、未静音。"""
    ole32.CoInitialize(None)
    healed = []
    try:
        dev, _ = _default_device()
        if not dev:
            return {"ok": False, "error": "没有默认输出设备", "healed": []}
        mgr = _activate(dev, IID_SESSION_MANAGER2)
        if not mgr:
            return {"ok": False, "error": "拿不到会话管理器", "healed": []}
        enum = ctypes.c_void_p()
        hr = _call(mgr.value, 5, HRESULT, (ctypes.POINTER(ctypes.c_void_p),), ctypes.byref(enum))
        if hr != S_OK or not enum.value:
            _release(mgr.value)
            return {"ok": False, "error": "枚举会话失败", "healed": []}
        count = ctypes.c_int(0)
        _call(enum.value, 3, HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(count))
        for i in range(count.value):
            ctl = ctypes.c_void_p()
            hr = _call(enum.value, 4, HRESULT, (ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
                       i, ctypes.byref(ctl))
            if hr != S_OK or not ctl.value:
                continue
            try:
                state = ctypes.c_int(0)
                _call(ctl.value, 3, HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(state))
                if state.value != 1:          # 只动正在跑的会话
                    continue
                vol = _session_volume(ctl.value)
                peak = _session_peak(ctl.value)
                if not vol or peak is None:
                    continue
                if peak <= threshold:         # 没在出声，可能用户故意静音，不碰
                    continue
                if not (vol["mute"] or vol["volume"] < 0.05):
                    continue
                sv = _qi(ctl.value, IID_SIMPLE_VOLUME)
                if not sv:
                    continue
                _call(sv.value, 5, HRESULT, (ctypes.c_int, ctypes.c_void_p), 0, None)   # SetMute(false)
                _call(sv.value, 3, HRESULT, (ctypes.c_float, ctypes.c_void_p), 1.0, None)  # SetMasterVolume(1.0)
                _release(sv.value)
                healed.append({"index": i, "peak": peak, "was_volume": vol["volume"], "was_mute": vol["mute"]})
            finally:
                _release(ctl.value)
        _release(enum.value)
        _release(mgr.value)
        return {"ok": True, "healed": healed}
    finally:
        try:
            ole32.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    import json
    print(json.dumps(status(), ensure_ascii=False, indent=1))
    print(json.dumps(heal(), ensure_ascii=False))
