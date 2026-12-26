"""音量合成器里的身份。

界面本体跑在 msedge.exe --app 里，声音天然挂在 "Microsoft Edge" 名下，
用户在音量合成器里只找得到 Edge、找不到 Nova，也没法单独调 Nova 的音量。
这里把 Nova 那棵 Edge 进程树上的音频会话改成 Nova 的名字、图标，并并进
同一个分组，音量合成器里就只剩一条 "Nova 启动器"。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import time

from . import audiofix as A
from . import paths

DISPLAY_NAME = "Nova 启动器"
IID_SESSION_CONTROL2 = A.GUID("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
GROUPING = A.GUID("3F7A1C2E-9B44-4E6A-9C0D-6B1A8E5F2C71")

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def _table() -> dict[int, tuple[int, str]]:
    """{pid: (ppid, exe 名)} —— 一次快照，用来算进程树。"""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE:
        return {}
    out: dict[int, tuple[int, str]] = {}
    try:
        ent = PROCESSENTRY32W()
        ent.dwSize = ctypes.sizeof(ent)
        ok = k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(ent))
        while ok:
            out[int(ent.th32ProcessID)] = (int(ent.th32ParentProcessID), (ent.szExeFile or "").lower())
            ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(ent))
    finally:
        k32.CloseHandle(ctypes.c_void_p(snap))
    return out


def _tree(roots, table) -> set[int]:
    """根 + 所有后代 pid。"""
    kids: dict[int, list[int]] = {}
    for pid, (ppid, _) in table.items():
        kids.setdefault(ppid, []).append(pid)
    out: set[int] = set()
    stack = [int(r) for r in roots if r]
    while stack:
        pid = stack.pop()
        if pid in out:
            continue
        out.add(pid)
        stack.extend(kids.get(pid, ()))
    return out


def _icon_path() -> str:
    for p in (os.path.join(paths.ROOT, "nova.ico"),
              os.path.join(paths.ROOT, "assets", "nova.ico")):
        if os.path.isfile(p):
            return p
    exe = sys.executable
    return exe if os.path.isfile(exe) else ""


def _display_name(ctl) -> str:
    s = ctypes.c_wchar_p()
    if A._call(ctl, 4, A.HRESULT, (ctypes.POINTER(ctypes.c_wchar_p),), ctypes.byref(s)) == 0:
        return s.value or ""
    return ""


def _instance_id(ctl) -> tuple[int | None, str]:
    c2 = A._qi(ctl, IID_SESSION_CONTROL2)
    if not c2:
        return None, ""
    try:
        pid = None
        p = ctypes.c_ulong(0)
        if A._call(c2.value, 14, A.HRESULT, (ctypes.POINTER(ctypes.c_ulong),), ctypes.byref(p)) == 0:
            pid = int(p.value)
        sid = ctypes.c_wchar_p()
        if A._call(c2.value, 12, A.HRESULT, (ctypes.POINTER(ctypes.c_wchar_p),), ctypes.byref(sid)) != 0:
            sid = ctypes.c_wchar_p("")
        return pid, sid.value or ""
    finally:
        A._release(c2.value)


def once(roots, icon: str = "") -> list[dict]:
    """扫一遍会话，把属于 roots 进程树的浏览器会话改名/换图标/并组。"""
    roots = [r for r in (roots or []) if r]
    if not roots:
        return []
    table = _table()
    tree = _tree(roots, table)
    if not tree:
        return []
    renamed: list[dict] = []
    ole32 = A.ole32
    ole32.CoInitialize(None)
    try:
        dev, _ = A._default_device()
        if not dev:
            return []
        mgr = A._activate(dev, A.IID_SESSION_MANAGER2)
        if not mgr:
            return []
        enum = ctypes.c_void_p()
        try:
            if A._call(mgr.value, 5, A.HRESULT, (ctypes.POINTER(ctypes.c_void_p),),
                       ctypes.byref(enum)) != 0 or not enum.value:
                return []
            count = ctypes.c_int(0)
            A._call(enum.value, 3, A.HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(count))
            for i in range(count.value):
                ctl = ctypes.c_void_p()
                if A._call(enum.value, 4, A.HRESULT,
                           (ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)), i,
                           ctypes.byref(ctl)) != 0 or not ctl.value:
                    continue
                try:
                    pid, sid = _instance_id(ctl.value)
                    if pid not in tree:
                        continue
                    low = sid.lower()
                    if "msedge.exe" not in low and "chrome.exe" not in low:
                        continue
                    if _display_name(ctl.value) == DISPLAY_NAME:
                        continue
                    state = ctypes.c_int(0)
                    A._call(ctl.value, 3, A.HRESULT, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(state))
                    h1 = A._call(ctl.value, 5, A.HRESULT, (ctypes.c_wchar_p, ctypes.c_void_p),
                                 DISPLAY_NAME, None)
                    h2 = 0
                    if icon:
                        h2 = A._call(ctl.value, 7, A.HRESULT, (ctypes.c_wchar_p, ctypes.c_void_p),
                                     icon, None)
                    h3 = A._call(ctl.value, 9, A.HRESULT, (ctypes.c_void_p, ctypes.c_void_p),
                                 ctypes.cast(ctypes.byref(GROUPING), ctypes.c_void_p), None)
                    renamed.append({"index": i, "pid": pid, "state": state.value,
                                    "name": _display_name(ctl.value),
                                    "hr": [h1, h2, h3]})
                finally:
                    A._release(ctl.value)
        finally:
            if enum.value:
                A._release(enum.value)
            A._release(mgr.value)
    finally:
        try:
            ole32.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass
    return renamed


class _Brander(threading.Thread):
    def __init__(self, roots_fn, interval=1.2):
        super().__init__(daemon=True, name="nova-brand")
        self._roots_fn = roots_fn
        self._interval = interval
        self._alive = True
        self._icon = _icon_path()
        self._idle = 0

    def run(self):
        while self._alive:
            try:
                roots = self._roots_fn() or []
                if roots:
                    got = once(roots, self._icon)
                    if got:
                        self._idle = 0
                    else:
                        self._idle += 1
                else:
                    self._idle += 1
            except Exception:  # noqa: BLE001
                self._idle += 1
            # 连续没事就把扫描间隔放长，省电；有名字要改时又会回到 1.2s
            time.sleep(self._interval if self._idle < 6 else min(self._interval * 2, 4.0))

    def stop(self):
        self._alive = False


_SINGLE: _Brander | None = None
_LOCK = threading.Lock()


def start(roots_fn) -> None:
    """幂等：只起一个后台线程。roots_fn 返回 Nova 的浏览器主进程 pid 列表。"""
    global _SINGLE
    with _LOCK:
        if _SINGLE and _SINGLE.is_alive():
            return
        _SINGLE = _Brander(roots_fn)
        _SINGLE.start()
