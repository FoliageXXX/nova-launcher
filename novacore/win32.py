"""Windows API helpers: launching, icon extraction, window focus, versions."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import threading
import time
from ctypes import wintypes as wt

from PIL import Image

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_ole32 = ctypes.WinDLL("ole32")
_comdlg32 = ctypes.WinDLL("comdlg32", use_last_error=True)
_version = ctypes.WinDLL("version", use_last_error=True)


# --------------------------------------------------------------------------- shell
def shell_execute(target: str, params: str = "", cwd: str = "", verb: str = "open") -> int:
    """Returns ShellExecute result (>32 means success)."""
    r = _shell32.ShellExecuteW(
        None,
        verb,
        target,
        params or None,
        cwd or None,
        1,  # SW_SHOWNORMAL
    )
    return int(r)


def open_containing_folder(path: str) -> bool:
    if not path:
        return False
    if os.path.isfile(path):
        subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(path)])
        return True
    if os.path.isdir(path):
        subprocess.Popen(["explorer.exe", os.path.normpath(path)])
        return True
    folder = os.path.dirname(path)
    if folder and os.path.isdir(folder):
        subprocess.Popen(["explorer.exe", os.path.normpath(folder)])
        return True
    return False


# 选文件走 PowerShell + WinForms 的「打开」对话框：
# 直接用 ctypes 调 GetOpenFileNameW 在本机返回 FNERR_SUBCLASSFAILURE，弹不出来；
# WinForms 的 OpenFileDialog 是同一套系统对话框，但由独立的 STA 进程承载，稳定可用。
_PICK_PS = r"""param([string]$Title, [string]$Filter, [string]$Out)
Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.OpenFileDialog
$d.Title = $Title
$d.Filter = $Filter
$d.CheckFileExists = $true
$d.RestoreDirectory = $true
$d.Multiselect = $false
$r = $d.ShowDialog()
[IO.File]::WriteAllText($Out, $d.FileName, (New-Object System.Text.UTF8Encoding($false)))
"""


def pick_file(title: str = "选择文件", filter_pairs=None, initial_dir: str = "") -> str:
    """弹出系统「打开」对话框，返回所选路径；取消返回空串。"""
    pairs = filter_pairs or [("Nova 更新包", "*.zip"), ("所有文件", "*.*")]
    filter_text = "|".join("%s (%s)|%s" % (label, pattern, pattern) for label, pattern in pairs)
    import shutil
    import subprocess
    import tempfile

    shell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                         "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    if not os.path.isfile(shell):
        shell = shutil.which("powershell") or "powershell.exe"
    tmpdir = tempfile.mkdtemp(prefix="nova-pick-")
    ps1 = os.path.join(tmpdir, "pick.ps1")
    out = os.path.join(tmpdir, "picked.txt")
    with open(ps1, "w", encoding="utf-8-sig") as fh:
        fh.write(_PICK_PS)
    open(out, "w", encoding="utf-8").close()
    cmd = [shell, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
           "-File", ps1, "-Title", title, "-Filter", filter_text, "-Out", out]
    try:
        subprocess.run(cmd, creationflags=0x08000000, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
    except Exception:  # noqa: BLE001
        return ""
    try:
        with open(out, encoding="utf-8") as fh:
            picked = fh.read().strip()
    except OSError:
        picked = ""
    return picked

_PICK_DIR_PS = r"""param([string]$Title, [string]$Out)
Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = $Title
$d.ShowNewFolderButton = $true
$r = $d.ShowDialog()
[IO.File]::WriteAllText($Out, $d.SelectedPath, (New-Object System.Text.UTF8Encoding($false)))
"""


def pick_dir(title: str = "选择文件夹") -> str:
    """弹出系统「选择文件夹」对话框；取消返回空串。"""
    import shutil
    import subprocess
    import tempfile

    shell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                         "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    if not os.path.isfile(shell):
        shell = shutil.which("powershell") or "powershell.exe"
    tmpdir = tempfile.mkdtemp(prefix="nova-pickdir-")
    ps1 = os.path.join(tmpdir, "pickdir.ps1")
    out = os.path.join(tmpdir, "picked.txt")
    with open(ps1, "w", encoding="utf-8-sig") as fh:
        fh.write(_PICK_DIR_PS)
    open(out, "w", encoding="utf-8").close()
    cmd = [shell, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
           "-File", ps1, "-Title", title, "-Out", out]
    try:
        subprocess.run(cmd, creationflags=0x08000000, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
    except Exception:  # noqa: BLE001
        return ""
    try:
        with open(out, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


"""win32.py 中被替换的窗口层（focus_window / place_window / 宿主窗口 / window_action）。"""

def set_owner_pids(pids) -> None:
    """记下本次启动的内核进程号：窗口标题还没变成页面标题时，靠它认自己的窗口。"""
    try:
        _HOST["pids"] = {int(p) for p in pids if p}
    except Exception:  # noqa: BLE001
        _HOST["pids"] = set()


def _win_pid(hwnd) -> int:
    pid = wt.DWORD(0)
    try:
        _user32.GetWindowThreadProcessId(wt.HWND(hwnd), ctypes.byref(pid))
    except Exception:  # noqa: BLE001
        return 0
    return int(pid.value)


def find_window(title_part: str = "nova", class_name: str = "Chrome_WidgetWin_1",
                pids=None) -> int:
    """找浏览器窗口：先看宿主里的子窗口（收编后它不再是顶层窗口），再找顶层窗口。

    认窗口有两条路：标题里带 nova，或者窗口属于本次启动的内核进程。
    全新的内核配置第一次跑时，页面往往还没拿到标题（窗口标题只剩 127.0.0.1/），
    只按标题找就会一直找不到，于是桌面上就浮着那个带提示条的 Chrome 窗口。
    """
    owner = {int(p) for p in (pids if pids is not None else (_HOST.get("pids") or set())) if p}
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _enum(hwnd, _):
        buf = ctypes.create_unicode_buffer(512)
        cls = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(wt.HWND(hwnd), buf, 512)
        _user32.GetClassNameW(wt.HWND(hwnd), cls, 256)
        if class_name and cls.value != class_name:
            return True
        if title_part.lower() in buf.value.lower() or _win_pid(hwnd) in owner:
            found.append(_hwnd_int(hwnd))
        return True

    host = _hwnd_int(_HOST.get("hwnd"))
    if host and _user32.IsWindow(wt.HWND(host)):
        _user32.EnumChildWindows(wt.HWND(host), ctypes.cast(_enum, ctypes.c_void_p), 0)
        if found:
            return found[0]
    _user32.EnumWindows(_enum, 0)
    if not found:
        return 0
    # 万一同时存在多个同名窗口（旧进程残留），优先挑"可见 + 面积最大"的那个
    best, best_score = 0, -1
    for hwnd in found:
        r = wt.RECT()
        _user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
        area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
        score = area + (1 << 30 if _user32.IsWindowVisible(wt.HWND(hwnd)) else 0)
        if score > best_score:
            best, best_score = hwnd, score
    return best


def _hwnd_int(h) -> int:
    """HANDLE 有时候回 int、有时候回 c_void_p，统一成 int 比较。"""
    return int(getattr(h, "value", h) or 0)


def focus_window(title_part: str, class_name: str = "Chrome_WidgetWin_1") -> bool:
    """把启动器提到前台。窗口本体是自建的宿主窗口，Edge 的窗口是它的子窗口。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    if not (host and _user32.IsWindow(wt.HWND(host))):
        return False
    if _user32.IsIconic(wt.HWND(host)):
        _user32.ShowWindow(wt.HWND(host), 9)  # SW_RESTORE
    _user32.ShowWindow(wt.HWND(host), 5)  # SW_SHOW
    _user32.SetForegroundWindow(wt.HWND(host))
    child = _hwnd_int(_HOST.get("child"))
    if child and _user32.IsWindow(wt.HWND(child)):
        _user32.SetFocus(wt.HWND(child))
    return True


def place_window(title_part: str = "nova", width: int = 1520, height: int = 940,
                 class_name: str = "Chrome_WidgetWin_1") -> bool:
    """兼容旧调用：建好宿主 → 把浏览器窗口收进来 → 页面正好铺满客户区。"""
    if not start_host(width, height):
        return False
    for _ in range(40):
        if attach_child():
            return True
        time.sleep(0.2)
    return False


# ------------------------------------------------- 无边框宿主窗口（页面直接铺满整个窗口）
# Chromium 的 --app 窗口会在自己客户区顶端留一条 30px 的自绘标题栏、左右下再留几 px 窗框底色；
# SetWindowRgn 对这类 DirectComposition 窗口在屏幕合成层并不生效（这是此前一直"外面多一圈
# 浅色边/顶上一条蓝条"的真正原因，只在窗口内存位图里看着像裁掉了）。
# 现在改成：自己建一个无边框宿主窗口，把 Edge 的窗口 SetParent 成它的子窗口。
# 子窗口天生被父窗口的客户区裁切 —— 页面正好铺满宿主客户区，Chromium 那圈窗框全落在外面被切掉。
_WC_CLASS = "NovaHostW"
_HOST = {
    "hwnd": 0, "child": 0, "w": 1520, "h": 940,
    "page": (0, 0, 0, 0), "placed": None, "sig": None,
    "probe_at": 0.0, "close_cb": None, "thread": None,
}
_keep_proc = None
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_WM_CLOSE = 0x0010
_WM_SIZE = 0x0005
_WM_ACTIVATE = 0x0006
_WM_NCLBUTTONDOWN = 0x00A1
_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_WM_GETMINMAXINFO = 0x0024
_WM_SETICON = 0x0080

_WS_POPUP = 0x80000000
_WS_CHILD = 0x40000000
_WS_VISIBLE = 0x10000000
_WS_CLIPCHILDREN = 0x02000000
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020
_SWP_SHOWWINDOW = 0x0040


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", ctypes.c_uint),
        ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


class _MINMAXINFO(ctypes.Structure):
    _fields_ = [
        ("ptReserved", wt.POINT),
        ("ptMaxSize", wt.POINT),
        ("ptMaxPosition", wt.POINT),
        ("ptMinTrackSize", wt.POINT),
        ("ptMaxTrackSize", wt.POINT),
    ]


def _declare_api() -> None:
    """窗口相关的签名一律显式声明：64 位下 HWND/LPARAM 不声明会 OverflowError 或静默失败。"""
    _k32.GetModuleHandleW.restype = ctypes.c_void_p
    _k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    _user32.DefWindowProcW.restype = ctypes.c_ssize_t
    _user32.DefWindowProcW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
    _user32.CreateWindowExW.restype = ctypes.c_void_p
    _user32.CreateWindowExW.argtypes = [
        wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
    ]
    _user32.RegisterClassW.restype = ctypes.c_ushort
    _user32.RegisterClassW.argtypes = [ctypes.c_void_p]
    _user32.LoadCursorW.restype = ctypes.c_void_p
    _user32.LoadCursorW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _user32.SystemParametersInfoW.restype = wt.BOOL
    _user32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT]
    _user32.SetParent.restype = ctypes.c_void_p
    _user32.SetParent.argtypes = [wt.HWND, wt.HWND]
    _user32.GetParent.restype = ctypes.c_void_p
    _user32.GetParent.argtypes = [wt.HWND]
    _user32.IsWindow.restype = wt.BOOL
    _user32.IsWindow.argtypes = [wt.HWND]
    _user32.IsIconic.restype = wt.BOOL
    _user32.IsIconic.argtypes = [wt.HWND]
    _user32.IsWindowVisible.restype = wt.BOOL
    _user32.IsWindowVisible.argtypes = [wt.HWND]
    _user32.GetWindowRect.restype = wt.BOOL
    _user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    _user32.GetClientRect.restype = wt.BOOL
    _user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    _user32.ClientToScreen.restype = wt.BOOL
    _user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
    _user32.ScreenToClient.restype = wt.BOOL
    _user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
    _user32.SetWindowPos.restype = wt.BOOL
    _user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
    ]
    _user32.ShowWindow.restype = wt.BOOL
    _user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    _user32.UpdateWindow.restype = wt.BOOL
    _user32.UpdateWindow.argtypes = [wt.HWND]
    _user32.SetFocus.restype = ctypes.c_void_p
    _user32.SetFocus.argtypes = [wt.HWND]
    _user32.SetForegroundWindow.restype = wt.BOOL
    _user32.SetForegroundWindow.argtypes = [wt.HWND]
    _user32.ReleaseCapture.restype = wt.BOOL
    _user32.GetWindowLongW.restype = ctypes.c_long
    _user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    _user32.SetWindowLongW.restype = ctypes.c_long
    _user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
    _user32.GetWindowDC.restype = wt.HDC
    _user32.GetWindowDC.argtypes = [wt.HWND]
    _user32.PrintWindow.restype = wt.BOOL
    _user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
    _user32.EnumChildWindows.restype = wt.BOOL
    _user32.EnumChildWindows.argtypes = [wt.HWND, ctypes.c_void_p, wt.LPARAM]
    _user32.PostMessageW.restype = wt.BOOL
    _user32.PostMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
    _user32.SendMessageW.restype = ctypes.c_ssize_t
    _user32.SendMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
    _gdi32.CreateCompatibleDC.restype = wt.HDC
    _gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    _gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    _gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    _gdi32.SelectObject.restype = wt.HGDIOBJ
    _gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    _gdi32.DeleteDC.restype = wt.BOOL
    _gdi32.DeleteDC.argtypes = [wt.HDC]
    _gdi32.CreateSolidBrush.restype = wt.HBRUSH
    _gdi32.CreateSolidBrush.argtypes = [wt.DWORD]
    _shell32.ExtractIconW.restype = ctypes.c_void_p
    _shell32.ExtractIconW.argtypes = [ctypes.c_void_p, wt.LPCWSTR, ctypes.c_int]


def _hit_test(hwnd, lparam) -> int:
    """四条边各留 5px 给系统做缩放，其余交给页面。"""
    v = int(lparam or 0)
    x = ctypes.c_short(v & 0xFFFF).value
    y = ctypes.c_short((v >> 16) & 0xFFFF).value
    r = wt.RECT()
    _user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    edge = 5
    left = x - r.left < edge
    right = r.right - x <= edge
    top = y - r.top < edge
    bottom = r.bottom - y <= edge
    if top and left:
        return 13
    if top and right:
        return 14
    if bottom and left:
        return 16
    if bottom and right:
        return 17
    if left:
        return 10
    if right:
        return 11
    if top:
        return 12
    if bottom:
        return 15
    return 1


def _host_proc(hwnd, msg, wparam, lparam):
    if msg == _WM_CLOSE:
        cb = _HOST.get("close_cb")
        if cb:
            threading.Thread(target=cb, daemon=True).start()
        return 0
    if msg == _WM_NCCALCSIZE:
        return 0  # 客户区 == 整块窗口矩形，一个像素的非客户区都不要
    if msg == _WM_GETMINMAXINFO:
        try:
            mmi = ctypes.cast(ctypes.c_void_p(int(lparam)), ctypes.POINTER(_MINMAXINFO)).contents
            mmi.ptMinTrackSize.x, mmi.ptMinTrackSize.y = 1040, 680
        except Exception:  # noqa: BLE001
            pass
        return 0
    if msg == _WM_ACTIVATE:
        child = _hwnd_int(_HOST.get("child"))
        if (int(wparam or 0) & 0xFFFF) and child and _user32.IsWindow(wt.HWND(child)):
            _user32.SetFocus(wt.HWND(child))
        return 0
    if msg == _WM_NCHITTEST:
        return _hit_test(hwnd, lparam)
    if msg == _WM_SIZE:
        _HOST["sig"] = None  # 尺寸变了，下一轮重新贴合
        return 0
    return _user32.DefWindowProcW(wt.HWND(hwnd), msg, wparam, lparam)


def _register_host_class() -> bool:
    global _keep_proc
    if _keep_proc is not None:
        return True
    _declare_api()
    proc_type = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM
    )
    _keep_proc = proc_type(_host_proc)
    wc = _WNDCLASSW()
    wc.lpfnWndProc = ctypes.cast(_keep_proc, ctypes.c_void_p)
    wc.hInstance = _k32.GetModuleHandleW(None)
    wc.hCursor = _user32.LoadCursorW(None, 32512)
    wc.hbrBackground = _gdi32.CreateSolidBrush(0x00FFFFFF)  # 纯白底：缩放瞬间不会闪黑
    wc.lpszClassName = _WC_CLASS
    if not _user32.RegisterClassW(ctypes.byref(wc)):
        return ctypes.get_last_error() == 1410  # ERROR_CLASS_ALREADY_EXISTS
    return True


def _square_corners(hwnd: int) -> None:
    """让窗口四角是直角、不留系统描边：Win11 默认会给顶层窗口加圆角和一圈外描边，
    那圈描边就在界面外面，看起来就像"多了一圈边"。界面自己画了 1px 线，系统这层必须关掉。"""
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        return
    dwm.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    dwm.DwmSetWindowAttribute.restype = ctypes.c_long

    def _set(attr, value):
        v = ctypes.c_int(value)
        try:
            dwm.DwmSetWindowAttribute(wt.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v))
        except Exception:  # noqa: BLE001
            pass

    _set(33, 1)            # DWMWA_WINDOW_CORNER_PREFERENCE = DONOTROUND
    _set(34, 0xFFFFFFFE)   # DWMWA_BORDER_COLOR = DWMWA_COLOR_NONE


def _set_host_icon(hwnd: int) -> None:
    try:
        hicon = _hwnd_int(_shell32.ExtractIconW(None, sys.executable, 0))
        if hicon > 1:
            _user32.SendMessageW(wt.HWND(hwnd), _WM_SETICON, 1, ctypes.c_void_p(hicon))
            _user32.SendMessageW(wt.HWND(hwnd), _WM_SETICON, 0, ctypes.c_void_p(hicon))
    except Exception:  # noqa: BLE001
        pass


def _host_thread(width: int, height: int, title: str) -> None:
    if not _register_host_class():
        return
    wa = wt.RECT()
    if not _user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0):
        wa.left, wa.top, wa.right, wa.bottom = 0, 0, 1920, 1080
    avail_w, avail_h = wa.right - wa.left, wa.bottom - wa.top
    w = min(int(width), max(900, avail_w - 80))
    h = min(int(height), max(620, avail_h - 90))
    x = wa.left + (avail_w - w) // 2
    y = wa.top + max(0, (avail_h - h) // 2 - 8)
    hinst = _k32.GetModuleHandleW(None)
    hwnd = _hwnd_int(_user32.CreateWindowExW(
        0x00040000,  # WS_EX_APPWINDOW：任务栏里显示成正常应用
        _WC_CLASS, title,
        _WS_POPUP | _WS_VISIBLE | _WS_CLIPCHILDREN,
        x, y, w, h, None, None, hinst, None,
    ))
    if not hwnd:
        return
    _HOST["hwnd"] = hwnd
    _HOST["w"], _HOST["h"] = w, h
    _set_host_icon(hwnd)
    _square_corners(hwnd)
    _user32.ShowWindow(wt.HWND(hwnd), 5)
    _user32.UpdateWindow(wt.HWND(hwnd))
    _user32.SetForegroundWindow(wt.HWND(hwnd))
    msg = wt.MSG()
    while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        _user32.TranslateMessage(ctypes.byref(msg))
        _user32.DispatchMessageW(ctypes.byref(msg))
    _HOST["hwnd"] = 0


def start_host(width: int = 1520, height: int = 940, title: str = "Nova 启动器") -> bool:
    """建宿主窗口（幂等）。窗口消息循环跑在独立线程上。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    if host and _user32.IsWindow(wt.HWND(host)):
        return True
    t = _HOST.get("thread")
    if not (t and t.is_alive()):
        t = threading.Thread(
            target=_host_thread, args=(int(width), int(height), title), daemon=True
        )
        _HOST["thread"] = t
        t.start()
    deadline = time.time() + 6
    while time.time() < deadline:
        host = _hwnd_int(_HOST.get("hwnd"))
        if host and _user32.IsWindow(wt.HWND(host)):
            return True
        time.sleep(0.05)
    return bool(_HOST.get("hwnd"))


def set_host_close_action(cb) -> None:
    """宿主窗口收到 WM_CLOSE 时要做的事（退出程序）。"""
    _HOST["close_cb"] = cb


def _grab_window(hwnd: int):
    """抓窗口自身表面（用来实测几何，不是给用户看的证据图）。"""
    r = wt.RECT()
    if not _user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r)):
        return None
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0 or w > 5000 or h > 4000:
        return None
    hdc = _user32.GetWindowDC(wt.HWND(hwnd))
    if not hdc:
        return None
    mdc = _gdi32.CreateCompatibleDC(hdc)
    bmp = _gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = _gdi32.SelectObject(mdc, bmp)
    img = None
    try:
        _user32.PrintWindow(wt.HWND(hwnd), mdc, 2)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        if _gdi32.GetDIBits(mdc, wt.HBITMAP(bmp), 0, h, buf, ctypes.byref(bmi), 0):
            img = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")
    finally:
        _gdi32.SelectObject(mdc, old)
        _gdi32.DeleteObject(wt.HGDIOBJ(bmp))
        _gdi32.DeleteDC(mdc)
        _user32.ReleaseDC(wt.HWND(hwnd), hdc)
    return img


def _probe_page(hwnd: int):
    """量出「页面真正绘制的矩形」在窗口坐标系里的位置（x, y, w, h）。

    Chromium 把自绘标题栏和窗框画在页面外围，颜色和页面明显不同（实测 #EEF4F9）。
    从窗口四边往里扫，第一条和窗框色不同的行/列就是页面边界。
    """
    img = _grab_window(hwnd)
    if img is None:
        return None
    W, H = img.size
    px = img.load()
    band = px[W // 2, 2]
    tol = 12

    def differs(c):
        return abs(c[0] - band[0]) + abs(c[1] - band[1]) + abs(c[2] - band[2]) > tol

    top = bottom = left = right = None
    for y in range(H):
        if differs(px[W // 2, y]):
            top = y
            break
    for y in range(H - 1, -1, -1):
        if differs(px[W // 2, y]):
            bottom = y
            break
    for x in range(W):
        if differs(px[x, H // 2]):
            left = x
            break
    for x in range(W - 1, -1, -1):
        if differs(px[x, H // 2]):
            right = x
            break
    if None in (top, bottom, left, right):
        return None
    w, h = right - left + 1, bottom - top + 1
    if w < 400 or h < 300:
        return None
    return left, top, w, h


def _host_client(hwnd: int) -> tuple:
    """宿主客户区在屏幕坐标里的 (x, y, w, h)。"""
    cr = wt.RECT()
    _user32.GetClientRect(wt.HWND(hwnd), ctypes.byref(cr))
    pt = wt.POINT(0, 0)
    _user32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(pt))
    return pt.x, pt.y, cr.right - cr.left, cr.bottom - cr.top


_WS_CAPTION = 0x00C00000
_WS_THICKFRAME = 0x00040000
_WS_SYSMENU = 0x00080000
_WS_MINIMIZEBOX = 0x00020000
_WS_MAXIMIZEBOX = 0x00010000
_WS_CLIPSIBLINGS = 0x04000000
_GWL_STYLE = -16
_RENDER_CLASS = "Chrome_RenderWidgetHostHWND"


def _child_style(child: int) -> int:
    return int(_user32.GetWindowLongW(wt.HWND(child), _GWL_STYLE) or 0)


def _make_real_child(child: int) -> bool:
    """把浏览器窗口变成真正的子窗口：有 WS_CHILD、没有标题栏和边框。

    Chromium 会把自己的样式写回成「带标题栏的顶层窗口」。那一刻它的客户区被自己的边框
    吃掉（实测左右下各 8px、顶 31px），画面上就是一圈白边加顶上一条浅蓝带 ——
    之前所有"多一圈边/顶上又有蓝条"的投诉都是这一个原因。
    """
    if not (child and _user32.IsWindow(wt.HWND(child))):
        return False
    style = _child_style(child)
    want = (style | _WS_CHILD | _WS_VISIBLE | _WS_CLIPCHILDREN | _WS_CLIPSIBLINGS) & ~(
        _WS_POPUP | _WS_CAPTION | _WS_THICKFRAME | _WS_SYSMENU | _WS_MINIMIZEBOX | _WS_MAXIMIZEBOX
    )
    if want == style:
        return True
    _user32.SetWindowLongW(wt.HWND(child), _GWL_STYLE, want)
    _user32.SetWindowPos(
        wt.HWND(child), None, 0, 0, 0, 0,
        _SWP_FRAMECHANGED | _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOZORDER | _SWP_NOACTIVATE,
    )
    return True


def _rect(hwnd: int):
    r = wt.RECT()
    if not hwnd or not _user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r)):
        return None
    return int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)


def _render_widget(child: int) -> int:
    """Chromium 真正承载页面的那个子窗口。它在窗口里的偏移就是窗框厚度——唯一的可信尺子。"""
    hits = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _walk(hwnd, _):
        cls = ctypes.create_unicode_buffer(128)
        _user32.GetClassNameW(wt.HWND(hwnd), cls, 128)
        if cls.value == _RENDER_CLASS:
            hits.append(_hwnd_int(hwnd))
            return False
        return True

    if not (child and _user32.IsWindow(wt.HWND(child))):
        return 0
    _user32.EnumChildWindows(wt.HWND(child), ctypes.cast(_walk, ctypes.c_void_p), 0)
    return hits[0] if hits else 0


def _is_under(host: int, child: int) -> bool:
    """child 是不是真的挂在 host 下面（GetParent 对这类窗口会返回 0，不能作判据）。"""
    if not (host and child):
        return False
    hits = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _walk(hwnd, _):
        if _hwnd_int(hwnd) == child:
            hits.append(True)
            return False
        return True

    _user32.EnumChildWindows(wt.HWND(host), ctypes.cast(_walk, ctypes.c_void_p), 0)
    return bool(hits)


def _page_box(host: int, child: int):
    """页面（渲染面板）在宿主客户区坐标系里的 (x, y, w, h)。"""
    target = _render_widget(child) or child
    box = _rect(target)
    if not box:
        return None
    cx, cy = _host_client(host)[:2]
    return box[0] - cx, box[1] - cy, box[2], box[3]


def _aligned(host: int, child: int, cw: int, ch: int, tol: int = 0) -> bool:
    box = _page_box(host, child)
    if not box:
        return False
    if tol <= 0:
        return box == (0, 0, int(cw), int(ch))
    return (abs(box[0]) <= tol and abs(box[1]) <= tol
            and abs(box[2] - int(cw)) <= tol and abs(box[3] - int(ch)) <= tol)


def layout_child(force: bool = False) -> bool:
    """把页面贴成宿主客户区：窗口矩形 = 客户区 ± 窗框让出的像素（每轮实测，不猜）。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    child = _hwnd_int(_HOST.get("child"))
    if not (host and child):
        return False
    if not (_user32.IsWindow(wt.HWND(host)) and _user32.IsWindow(wt.HWND(child))):
        return False
    _, _, cw, ch = _host_client(host)
    if cw <= 0 or ch <= 0:
        return False
    if not force and _aligned(host, child, cw, ch, 1):
        return True
    for _ in range(5):
        wr = _rect(child)
        box = _rect(_render_widget(child) or child)
        if not wr or not box:
            return False
        # 窗框在四边各让出多少像素
        l = box[0] - wr[0]
        t = box[1] - wr[1]
        r = (wr[0] + wr[2]) - (box[0] + box[2])
        b = (wr[1] + wr[3]) - (box[1] + box[3])
        if max(abs(l), abs(t), abs(r), abs(b)) > 240:  # 量崩了：当作没有窗框
            l = t = r = b = 0
        nx, ny = -l, -t
        nw, nh = cw + l + r, ch + t + b
        if (wr[0], wr[1], wr[2], wr[3]) == (nx, ny, nw, nh):
            break  # 已经推到目标值：再推一次只会让它重画一遍
        _user32.SetWindowPos(
            wt.HWND(child), None, nx, ny, nw, nh,
            _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_SHOWWINDOW,
        )
        time.sleep(0.05)
        # 允许 1px 残差：缩放的屏幕（125%/150%）页面对不齐一个像素，
        # 之前会在这里每 0.5 秒重推一次窗口，画面就一直在抖。
        if _aligned(host, child, cw, ch, 1):
            break
    box = _page_box(host, child)
    if box:
        _HOST["page"] = box
        _HOST["page_in_client"] = box
    _HOST["frame"] = {"page": _HOST.get("page"), "client": (cw, ch)}
    return _aligned(host, child, cw, ch, 1)


def attach_child(force: bool = False) -> bool:
    """找到浏览器窗口 → 收成真子窗口 → 贴满客户区。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    if not (host and _user32.IsWindow(wt.HWND(host))):
        return False
    child = _hwnd_int(_HOST.get("child"))
    if not (child and _user32.IsWindow(wt.HWND(child))):
        child = 0
    if child and _is_under(host, child) and not force:
        _make_real_child(child)
        return layout_child()
    found = child or _hwnd_int(find_window("nova"))
    if not found:
        return False
    _HOST["child"] = found
    # 先加 WS_CHILD 再 SetParent：顺序反了它只算"被拥有"，不会被父窗口裁切
    _make_real_child(found)
    if not _is_under(host, found):
        _user32.SetParent(wt.HWND(found), wt.HWND(host))
    _make_real_child(found)
    return layout_child(force=True)


def _chrome_top_windows() -> list:
    """本次启动的内核进程 + 我们自己的页面，所有顶层浏览器窗口（含还没收编的）。"""
    owner = {int(p) for p in (_HOST.get("pids") or set()) if p}
    out = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _enum(hwnd, _):
        cls = ctypes.create_unicode_buffer(128)
        _user32.GetClassNameW(wt.HWND(hwnd), cls, 128)
        if cls.value not in ("Chrome_WidgetWin_1", "Chrome_WidgetWin_0"):
            return True
        title = ctypes.create_unicode_buffer(512)
        _user32.GetWindowTextW(wt.HWND(hwnd), title, 512)
        low = title.value.lower()
        if _win_pid(hwnd) in owner or "nova" in low or "127.0.0.1" in low or "localhost" in low:
            out.append(_hwnd_int(hwnd))
        return True

    _user32.EnumWindows(_enum, 0)
    return out


def hide_stray_windows(keep: int = 0, close: bool = False) -> int:
    """把还没收进宿主、或者根本不该露面的浏览器顶层窗口藏掉（可选关掉）。

    首启时内核有可能先弹出一个自己的窗口：页面还在导航、首次运行提示、或者
    前一次异常退出留下的空窗口。它不在宿主里，就那样浮在桌面上，看着像「带两条
    提示的空白浏览器」。这里按进程号把不属于宿主的窗口一律收起，收编完再关。
    """
    host = _hwnd_int(_HOST.get("hwnd"))
    child = _hwnd_int(_HOST.get("child"))
    keepers = {h for h in (keep, child) if h}
    n = 0
    for hwnd in _chrome_top_windows():
        if hwnd in keepers:
            continue
        if host:
            parent = _hwnd_int(_user32.GetParent(wt.HWND(hwnd)))
            if parent == host:
                continue  # 已经是宿主的子窗口了
            if _user32.GetWindow(wt.HWND(hwnd), 4) == wt.HWND(host):  # GW_OWNER
                continue
        try:
            if close:
                _user32.PostMessageW(wt.HWND(hwnd), 0x0010, 0, 0)  # WM_CLOSE
            elif _user32.IsWindowVisible(wt.HWND(hwnd)):
                _user32.ShowWindow(wt.HWND(hwnd), 0)  # SW_HIDE
            n += 1
        except Exception:  # noqa: BLE001
            continue
    return n


def watch_stray_windows(timeout: float = 25.0) -> None:
    """收编完成之前死盯着：任何新冒出来的浏览器顶层窗口立刻藏掉。

    内核启动到页面挂进宿主之间有那么一两秒，桌上会先出现一个自己的窗口。
    正常情况下一闪而过没人注意，但在慢机器/首启时它会一直留着。
    """
    from .engine import _log  # noqa: PLC0415 - 避免循环导入

    end = time.time() + timeout
    hidden = 0
    while time.time() < end:
        child = _hwnd_int(_HOST.get("child"))
        host = _hwnd_int(_HOST.get("hwnd"))
        if child and host and _user32.IsWindow(wt.HWND(host)) and _is_under(host, child):
            # 已经挂上了：把剩下那些不属于宿主的全部关掉，别留一个在桌面上
            if hide_stray_windows(close=True):
                _log(f"closed stray renderer windows")
            return
        hidden += hide_stray_windows()
        time.sleep(0.15)
    if hidden:
        _log(f"hid stray renderer windows: {hidden}")


def sync_window() -> bool:
    """守护线程每一轮做的事：宿主在不在、浏览器窗口有没有被抢回样式、页面还铺不铺满。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    if not (host and _user32.IsWindow(wt.HWND(host))):
        return False
    child = _hwnd_int(_HOST.get("child"))
    if not (child and _user32.IsWindow(wt.HWND(child)) and _is_under(host, child)):
        return attach_child()
    style = _child_style(child)
    if not (style & _WS_CHILD) or (style & _WS_CAPTION) or (style & _WS_THICKFRAME):
        _make_real_child(child)
        return layout_child(force=True)
    if _HOST.get("sig") is None:
        _HOST["sig"] = True
        return layout_child(force=True)
    _, _, cw, ch = _host_client(host)
    if _aligned(host, child, cw, ch, 1):
        _HOST["settle"] = None
        return True
    # 同一尺寸连着几轮都对不齐（笔记本 125%/150% 缩放常见），就别再每轮推窗口：
    # 每推一次内核就要重排重画，画面看上去就是一抖一抖。
    st = _HOST.get("settle") or {}
    if st.get("key") == (cw, ch) and st.get("tries", 0) >= 3 and time.time() - st.get("at", 0) < 20:
        return True
    ok = layout_child(force=True)
    if _aligned(host, child, cw, ch, 1):
        _HOST["settle"] = None
        return ok
    tries = (st.get("tries", 0) + 1) if st.get("key") == (cw, ch) else 1
    _HOST["settle"] = {"key": (cw, ch), "tries": tries, "at": time.time()}
    if tries == 3:
        _log(f"page will not settle at {cw}x{ch}, pausing corrections")
    return ok


def apply_window_region(force: bool = False) -> bool:
    """旧入口保留（守护线程照旧调用）：现在做的是贴合父子窗口，而不是设裁剪区。"""
    if force:
        return attach_child(force=True)
    return sync_window()


def set_host_size(width: int, height: int) -> bool:
    """改宿主窗口尺寸（页面自适应宽度）。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    if not host or not _user32.IsWindow(wt.HWND(host)):
        return False
    r = wt.RECT()
    _user32.GetWindowRect(wt.HWND(host), ctypes.byref(r))
    _user32.SetWindowPos(
        wt.HWND(host), None, r.left, r.top, int(width), int(height),
        _SWP_NOZORDER | _SWP_NOACTIVATE,
    )
    _HOST["sig"] = None
    return layout_child(force=True)


def set_chrome_inset(inset: int) -> None:
    """兼容旧入口：宿主模式下不再需要页面报标题栏高度。"""
    _HOST["sig"] = None


def set_viewport_px(px: int, px_w: int = 0) -> int:
    """页面自报视口尺寸（物理像素）：**只记录**，不参与几何计算。

    几何是实测的（渲染面板 vs 客户区）。这里刻意不改 sig ——同一端口上的页面不止窗口里那一份
    （比如用别的浏览器打开预览页），让它去触发重排只会把窗口带歪。
    """
    try:
        _HOST["vp"] = (int(px_w or 0), int(px or 0))
    except Exception:  # noqa: BLE001
        _HOST["vp"] = (0, 0)
    return 0


def window_geometry() -> dict:
    """当前几何（诊断用）：宿主客户区、浏览器窗口矩形、渲染面板矩形、页面自报视口。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    child = _hwnd_int(_HOST.get("child"))
    if not (host and child):
        return {}
    cx, cy, cw, ch = _host_client(host)
    wr = _rect(child) or (0, 0, 0, 0)
    box = _page_box(host, child) or (0, 0, 0, 0)
    vp = _HOST.get("vp") or (0, 0)
    return {
        "host": host,
        "child": child,
        "parented": _is_under(host, child),
        "style": "0x%08X" % _child_style(child),
        "ws_child": bool(_child_style(child) & _WS_CHILD),
        "client": [cx, cy, cw, ch],
        "child_rel": [wr[0] - cx, wr[1] - cy, wr[2], wr[3]],
        "page_in_client": list(box),
        "js_viewport": list(vp),
        "fits": bool(cw and ch and vp[0] == cw and vp[1] == ch),
        "aligned": _aligned(host, child, cw, ch),
    }


def verify_window() -> dict:
    """重新收窗口 + 贴满，再实测回报：页面四边是否正好压在客户区四边上。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    child = _hwnd_int(_HOST.get("child"))
    if not (host and child):
        return {"ok": False, "reason": "no window"}
    _make_real_child(child)
    if not _is_under(host, child):
        _user32.SetParent(wt.HWND(child), wt.HWND(host))
        _make_real_child(child)
    layout_child(force=True)
    _, _, cw, ch = _host_client(host)
    box = _page_box(host, child) or (0, 0, 0, 0)
    return {
        "ok": box == (0, 0, cw, ch),
        "client": [cw, ch],
        "page_in_client": list(box),
        "child_rel": list(window_geometry().get("child_rel") or ()),
        "style": "0x%08X" % _child_style(child),
        "js_viewport": list(_HOST.get("vp") or (0, 0)),
    }


def _drag_now(host: int) -> None:
    """自己搬窗口，不用系统的标题栏拖动循环。

    子窗口铺满整个客户区之后，鼠标事件全被子窗口吃掉，宿主窗口收不到 WM_MOUSEMOVE，
    `WM_NCLBUTTONDOWN + HTCAPTION` 那条路会"按下去没反应"。所以这里直接读全局光标位置
    跟着搬，松手（左键抬起）就停。
    """
    u = _user32
    u.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
    u.GetCursorPos.restype = wt.BOOL
    u.GetAsyncKeyState.argtypes = [ctypes.c_int]
    u.GetAsyncKeyState.restype = ctypes.c_short

    pt = wt.POINT()
    if not u.GetCursorPos(ctypes.byref(pt)):
        return
    if not (u.GetAsyncKeyState(0x01) & 0x8000):  # 左键已经松了，当作单击
        return
    r = wt.RECT()
    u.GetWindowRect(wt.HWND(host), ctypes.byref(r))
    sx, sy, ox, oy = int(pt.x), int(pt.y), int(r.left), int(r.top)
    ww, wh = int(r.right - r.left), int(r.bottom - r.top)
    scr_w, scr_h = int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))
    keep = 180  # 至少留这么多像素在屏幕里，免得拖丢
    for _ in range(9000):  # 上限约 75 秒，防止状态卡死
        if not (u.GetAsyncKeyState(0x01) & 0x8000):
            break
        if not u.GetCursorPos(ctypes.byref(pt)):
            break
        dx, dy = int(pt.x) - sx, int(pt.y) - sy
        if dx or dy:
            nx = min(max(ox + dx, keep - ww), scr_w - keep)
            ny = min(max(oy + dy, 0), scr_h - keep)
            u.SetWindowPos(
                wt.HWND(host), None, nx, ny, 0, 0,
                _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE,
            )
        time.sleep(0.008)


def _work_area() -> tuple[int, int, int, int]:
    """当前显示器的可用工作区（已经扣掉任务栏）。"""
    r = wt.RECT()
    try:
        if _user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):  # SPI_GETWORKAREA
            return int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)
    except Exception:  # noqa: BLE001
        pass
    return 0, 0, int(_user32.GetSystemMetrics(0)), int(_user32.GetSystemMetrics(1))


def toggle_max(host: int) -> bool:
    """在"铺满工作区"和"还原"之间切换。

    这个宿主是无边框自绘窗口（WS_POPUP + 子窗口铺满客户区），
    系统那套 WS_MAXIMIZE 会把客户区算歪、边上一圈被裁掉，所以自己按工作区重设窗口矩形，
    再强制重排一次子窗口，页面就是拿真实的视口尺寸重新布局。
    """
    u = _user32
    r = wt.RECT()
    if not u.GetWindowRect(wt.HWND(host), ctypes.byref(r)):
        return False
    cur = (int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top))
    if _HOST.get("maxed"):
        x, y, w, h = _HOST.get("restore") or cur
        _HOST["maxed"] = False
    else:
        _HOST["restore"] = cur
        _HOST["maxed"] = True
        x, y, w, h = _work_area()
    u.SetWindowPos(
        wt.HWND(host), None, x, y, max(320, w), max(240, h),
        _SWP_NOZORDER | _SWP_NOACTIVATE,
    )
    try:
        layout_child(force=True)
    except Exception:  # noqa: BLE001
        pass
    return True


def window_action(action: str) -> bool:
    """页面自绘的窗口按钮：最小化 / 最大化 / 关闭 / 拖动。"""
    host = _hwnd_int(_HOST.get("hwnd"))
    if not host or not _user32.IsWindow(wt.HWND(host)):
        return False
    if action == "min":
        _user32.ShowWindow(wt.HWND(host), 6)  # SW_MINIMIZE
        return True
    if action in ("max", "toggle"):
        return toggle_max(host)
    if action == "close":
        _user32.PostMessageW(wt.HWND(host), _WM_CLOSE, 0, 0)
        return True
    if action == "drag":
        threading.Thread(target=_drag_now, args=(host,), daemon=True).start()
        return True
    if action == "show":
        return focus_window("nova")
    return False


def _colorref(hex_color: str) -> int:
    """#RRGGBB -> COLORREF (0x00BBGGRR)。"""
    h = (hex_color or "#000000").lstrip("#")
    if len(h) != 6:
        return 0
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


# 标题栏配色：必须和页面最上面一行完全一致，顶上才不会出现一条别的颜色
CAPTION_THEMES = {
    "dawn": ("#f5f5f6", "#131519", "#e4e4e6", 0),
    "glass": ("#101113", "#f1f2f4", "#232629", 1),
}


def glass_titlebar(hwnd, theme: str = "dawn") -> bool:
    """把系统标题栏染成和界面一致的浅玻璃色（Win11 22H2+）。"""
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        return False

    def _set(attr, value):
        v = ctypes.c_int(value)
        dwm.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        return dwm.DwmSetWindowAttribute(wt.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v))

    cap, text, border, dark = CAPTION_THEMES.get(theme or "dawn", CAPTION_THEMES["dawn"])
    try:
        # 20 是 Win10 20H1 起的属性号；1809/1909 用 19，失败时回退一次，
        # 否则旧版 Win10 上暗色主题会配一条白色系统标题栏。
        if _set(20, dark) != 0:
            _set(19, dark)
        _set(35, _colorref(cap))        # DWMWA_CAPTION_COLOR
        _set(36, _colorref(text))       # DWMWA_TEXT_COLOR
        # 关键：系统那 1px 边框整条关掉（DWMWA_COLOR_NONE），边框由页面自己画在最外沿。
        # 注意：这里不要再碰 DWMWA_WINDOW_CORNER_PREFERENCE(33)——它会让 DWM 重建窗口框架，
        # 把 SetWindowRgn 设好的裁剪区冲掉，原生标题栏就会整条冒回来。
        _set(34, 0xFFFFFFFE)            # DWMWA_BORDER_COLOR = DWMWA_COLOR_NONE
        return True
    except Exception:
        return False


def apply_caption_theme(theme: str, title_part: str = "Nova",
                        class_name: str = "Chrome_WidgetWin_1") -> bool:
    """宿主窗口没有系统标题栏，主题切换不需要再给任何窗口染色（保持接口兼容）。"""
    return True


# --------------------------------------------------------------------------- version
def file_version(path: str) -> str:
    if not path or not os.path.isfile(path):
        return ""
    try:
        size = _version.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ""
        data = ctypes.create_string_buffer(size)
        if not _version.GetFileVersionInfoW(path, 0, size, data):
            return ""
        ptr = ctypes.c_void_p()
        length = wt.UINT()
        for sub in ("\\StringFileInfo", "\\"):
            if _version.VerQueryValueW(data, sub, ctypes.byref(ptr), ctypes.byref(length)):
                break
        # read translation table, then ProductVersion / FileVersion
        ptr2 = ctypes.c_void_p()
        len2 = wt.UINT()
        if _version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(ptr2), ctypes.byref(len2)) and len2.value >= 4:
            lang, cp = ctypes.cast(ptr2, ctypes.POINTER(wt.WORD))[0], ctypes.cast(ptr2, ctypes.POINTER(wt.WORD))[1]
            for key in ("ProductVersion", "FileVersion"):
                q = f"\\StringFileInfo\\{lang:04x}{cp:04x}\\{key}"
                if _version.VerQueryValueW(data, q, ctypes.byref(ptr2), ctypes.byref(len2)) and len2.value:
                    val = ctypes.wstring_at(ptr2.value, len2.value).strip("\x00").strip()
                    if val:
                        return val
        if _version.VerQueryValueW(data, "\\", ctypes.byref(ptr), ctypes.byref(length)) and length.value >= 52:
            fixed = ctypes.cast(ptr, ctypes.POINTER(wt.DWORD))
            ms, ls = fixed[2], fixed[3]
            return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return ""
    return ""


# --------------------------------------------------------------------------- icons
class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wt.LONG), ("cy", wt.LONG)]


class BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wt.LONG),
        ("bmWidth", wt.LONG),
        ("bmHeight", wt.LONG),
        ("bmWidthBytes", wt.LONG),
        ("bmPlanes", wt.WORD),
        ("bmBitsPixel", wt.WORD),
        ("bmBits", ctypes.c_void_p),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


def _guid(s: str) -> GUID:
    g = GUID()
    _ole32.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
    return g


IID_IShellItemImageFactory = "{bcc18b79-ba16-442f-80c4-8a59c30c463b}"
_SIIGBF_BIGGERSIZEOK = 0x1
_SIIGBF_ICONONLY = 0x4

_PROTO_GETIMAGE = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, SIZE, ctypes.c_int, ctypes.POINTER(wt.HBITMAP)
)
_PROTO_RELEASE = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)


def _com_method(this: ctypes.c_void_p, index: int, proto):
    """Fetch method #index from a COM interface pointer's vtable."""
    vtbl = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return proto(vtbl[index])


_shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
_shell32.SHCreateItemFromParsingName.argtypes = [
    ctypes.c_wchar_p,
    ctypes.c_void_p,
    ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p),
]
_shell32.SHDefExtractIconW.restype = ctypes.c_long
_shell32.SHDefExtractIconW.argtypes = [
    ctypes.c_wchar_p,
    ctypes.c_int,
    wt.UINT,
    ctypes.POINTER(wt.HICON),
    ctypes.POINTER(wt.HICON),
    wt.UINT,
]
_ole32.CoInitializeEx.restype = ctypes.c_long
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wt.DWORD]

_gdi32.DeleteObject.restype = wt.BOOL
_gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
_gdi32.GetObjectW.restype = ctypes.c_int
_gdi32.GetObjectW.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p]
_gdi32.GetDIBits.restype = ctypes.c_int
_gdi32.GetDIBits.argtypes = [
    wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT
]
_user32.GetDC.restype = wt.HDC
_user32.GetDC.argtypes = [wt.HWND]
_user32.ReleaseDC.restype = ctypes.c_int
_user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
_user32.DestroyIcon.restype = wt.BOOL
_user32.DestroyIcon.argtypes = [wt.HICON]
_user32.GetIconInfo.restype = wt.BOOL
_user32.GetIconInfo.argtypes = [wt.HICON, ctypes.c_void_p]
_user32.PrivateExtractIconsW.restype = wt.UINT
_user32.PrivateExtractIconsW.argtypes = [
    ctypes.c_wchar_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(wt.HICON),
    ctypes.c_void_p,
    wt.UINT,
    wt.UINT,
]


def _hbitmap_to_image(hbm: int) -> Image.Image | None:
    bm = BITMAP()
    if not _gdi32.GetObjectW(wt.HBITMAP(hbm), ctypes.sizeof(BITMAP), ctypes.byref(bm)):
        return None
    w, h = int(bm.bmWidth), int(bm.bmHeight)
    if w <= 0 or h <= 0 or w > 1024 or h > 1024:
        return None
    hdc = _user32.GetDC(None)
    try:
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        if not _gdi32.GetDIBits(hdc, wt.HBITMAP(hbm), 0, h, buf, ctypes.byref(bmi), 0):
            return None
        img = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).copy()
    finally:
        _user32.ReleaseDC(None, hdc)
    alpha = img.getchannel("A")
    if alpha.getextrema()[1] == 0:
        img.putalpha(255)
    return img


def _icon_via_shellitem(parse_name: str, size: int = 256) -> Image.Image | None:
    _ole32.CoInitializeEx(None, 0x2)  # STA, idempotent per thread
    p = ctypes.c_void_p()
    iid = _guid(IID_IShellItemImageFactory)
    hr = _shell32.SHCreateItemFromParsingName(
        ctypes.c_wchar_p(parse_name), None, ctypes.byref(iid), ctypes.byref(p)
    )
    if hr != 0 or not p:
        return None
    hbm = wt.HBITMAP()
    try:
        get_image = _com_method(p, 3, _PROTO_GETIMAGE)
        hr = get_image(p, SIZE(size, size), _SIIGBF_ICONONLY | _SIIGBF_BIGGERSIZEOK, ctypes.byref(hbm))
        if hr != 0 or not hbm:
            return None
        return _hbitmap_to_image(hbm.value)
    finally:
        if hbm:
            _gdi32.DeleteObject(hbm.value or hbm)
        _com_method(p, 2, _PROTO_RELEASE)(p)


def _hval(h) -> int:
    """HBITMAP/HICON fields surface as int or c_void_p depending on ctypes."""
    if h is None:
        return 0
    return int(getattr(h, "value", h) or 0)


def _icon_via_extract(icon_path: str, index: int = 0, size: int = 256) -> Image.Image | None:
    large = wt.HICON()
    small = wt.HICON()
    packed = (size & 0xFFFF) | (size << 16)
    got = _shell32.SHDefExtractIconW(
        ctypes.c_wchar_p(icon_path), index, 0, ctypes.byref(large), ctypes.byref(small), packed
    )
    img = None
    if got == 0 and large:
        class ICONINFO(ctypes.Structure):
            _fields_ = [
                ("fIcon", wt.BOOL),
                ("xHotspot", wt.DWORD),
                ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP),
                ("hbmColor", wt.HBITMAP),
            ]

        ii = ICONINFO()
        if _user32.GetIconInfo(large, ctypes.byref(ii)):
            color = _hval(ii.hbmColor)
            mask = _hval(ii.hbmMask)
            if color:
                img = _hbitmap_to_image(color)
            if mask:
                _gdi32.DeleteObject(mask)
            if color:
                _gdi32.DeleteObject(color)
        _user32.DestroyIcon(large)
    if small:
        _user32.DestroyIcon(small)
    return img


_IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".ico"}


def _icon_via_private_extract(path: str, index: int = 0, size: int = 256) -> Image.Image | None:
    """PrivateExtractIcons 通常能拿到 exe 里最大的那帧（Vista+ 的 256px PNG 帧）。"""
    hicon = wt.HICON()
    got = _user32.PrivateExtractIconsW(
        ctypes.c_wchar_p(path), index & 0xFFFF, size, size, ctypes.byref(hicon), None, 1, 0
    )
    if not got or not hicon:
        return None
    try:
        class ICONINFO(ctypes.Structure):
            _fields_ = [
                ("fIcon", wt.BOOL),
                ("xHotspot", wt.DWORD),
                ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP),
                ("hbmColor", wt.HBITMAP),
            ]

        ii = ICONINFO()
        if not _user32.GetIconInfo(hicon, ctypes.byref(ii)):
            return None
        color = _hval(ii.hbmColor)
        mask = _hval(ii.hbmMask)
        img = _hbitmap_to_image(color) if color else None
        if color:
            _gdi32.DeleteObject(color)
        if mask:
            _gdi32.DeleteObject(mask)
        return img
    finally:
        _user32.DestroyIcon(hicon)


def _icon_from_image_file(path: str, size: int = 256) -> Image.Image | None:
    try:
        img = Image.open(path)
        if getattr(img, "format", "") == "ICO":
            try:
                sizes = sorted(img.ico.sizes(), key=lambda s: s[0] * s[1], reverse=True)
                if sizes:
                    img = img.ico.getimage(sizes[0])
            except Exception:
                pass
        return img.convert("RGBA")
    except Exception:
        return None


def _icon_from_aumid(aumid: str, size: int = 256) -> Image.Image | None:
    for prefix in ("shell:AppsFolder\\", "shell:Applications\\"):
        img = _icon_via_shellitem(prefix + aumid, size)
        if img and img.width >= 32:
            return img
    return None


def _opaque_area(img: Image.Image) -> float:
    """非透明像素占比，用来识别"几乎空白"的坏图。"""
    try:
        alpha = img.getchannel("A")
        hist = alpha.histogram()
        total = img.width * img.height
        solid = sum(hist[16:])
        return solid / max(1, total)
    except Exception:
        return 1.0


def _candidate_score(img: Image.Image) -> float:
    """按"看得见的图形有多大"打分，而不是画布有多大。

    系统给图标补的透明边距很常见（48px 图塞进 256 画布），按画布算会让
    这种空壳胜出，最后裁出来只有 48px，只好退回字标。
    """
    w, h = img.size
    if w < 8 or h < 8:
        return 0
    fill = _opaque_area(img)
    if fill < 0.02:
        return 0
    rgba = img.convert("RGBA")
    bb = rgba.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    if not bb:
        return 0
    content = min(bb[2] - bb[0], bb[3] - bb[1])
    if content < 8:
        return 0
    # 图形分辨率是主导因素；整块不透明（没有透明通道）的更可能是截图，扣一点
    return content * (1.0 if fill < 0.97 else 0.82)


def _key_out_background(img: Image.Image, tolerance: int = 42) -> Image.Image:
    """老式图标常见"纯色大方块里放个小图形"且没有透明通道。

    只把与四角连通的那片背景抠成透明（四角同色时才动手），这样既能把
    小图形放大到撑满，又不会在图标内部戳洞（比如浅色文字）。
    """
    from PIL import ImageChops, ImageDraw

    w, h = img.size
    if w < 8 or h < 8:
        return img
    rgba = img.convert("RGBA")
    px = rgba.load()
    corners = [(1, 1), (w - 2, 1), (1, h - 2), (w - 2, h - 2)]
    cols = [px[x, y][:3] for x, y in corners]
    bg = tuple(sum(c[i] for c in cols) // 4 for i in range(3))
    if max(max(abs(c[i] - bg[i]) for i in range(3)) for c in cols) > 14:
        return img  # 四角不同色，不是纯色画布，别猜
    if not (max(bg) > 238 or max(bg) < 26):
        return img  # 只处理近白/近黑底，彩色整块图标保持原样

    diff = ImageChops.difference(rgba.convert("RGB"), Image.new("RGB", rgba.size, bg))
    r, g, b = diff.split()
    mx = ImageChops.lighter(ImageChops.lighter(r, g), b)
    region = mx.point(lambda v: 0 if v <= tolerance else 255)  # 0 = 像背景
    for xy in corners:
        if region.getpixel(xy) == 0:
            ImageDraw.floodfill(region, xy, 128, thresh=0)
    key = region.point(lambda v: 0 if v == 128 else 255)
    rgba.putalpha(ImageChops.multiply(rgba.getchannel("A"), key))
    return rgba


def _crop_to_content(img: Image.Image) -> tuple[Image.Image, int]:
    """裁到"实心内容"边界，返回 (图, 内容短边)。"""
    alpha = img.getchannel("A")
    # 用"实心内容"取边界，忽略系统给图标加的极淡外框/光晕，否则小图形永远放不大
    solid = alpha.point(lambda v: 255 if v > 128 else 0)
    bbox = solid.getbbox() or alpha.getbbox()
    if bbox:
        img = img.crop(bbox)
    else:
        return img, 0  # 整张全透明：没有内容可裁，交给上层当"取不到"
    return img, (min(img.size) if img.size[0] and img.size[1] else 0)


def normalize_icon(img: Image.Image, size: int = 256) -> Image.Image | None:
    """统一到正方形画布：抠掉画布底色 → 裁到内容 → 等比缩放 → 必要时锐化。

    返回 None 表示原图内容太小/太糊，放大只会更丑，交给字标兜底。
    """
    from PIL import ImageFilter

    src = img.convert("RGBA")
    # 先试扣底（老图标"纯色大方块里放个小图形"，扣掉才能放大到撑满）
    keyed, content = _crop_to_content(_key_out_background(src))
    if content < 64:
        # 扣底反而把深/浅底色的成套图标抠剩一个小字形（墨刀、N 卡驱动这类深色 Logo），
        # 那就退回不扣底的整块图标 —— 原样显示也远比一个字标好。
        plain, plain_content = _crop_to_content(src)
        if plain_content >= 64:
            keyed, content = plain, plain_content
    if content < 64:
        # 40~60px 的老图标放大到 46px 显示只会是马赛克，不如用统一字标
        return None
    img, w, h = keyed, keyed.size[0], keyed.size[1]

    box = int(size * 0.94)
    scale = min(box / w, box / h)
    tw, th = max(1, round(w * scale)), max(1, round(h * scale))
    img = img.resize((tw, th), Image.LANCZOS)
    if scale > 2:
        # 小图放大：先柔化再锐化，避免硬边马赛克
        img = img.filter(ImageFilter.GaussianBlur(0.6))
    if scale > 1.15:
        img = img.filter(ImageFilter.UnsharpMask(radius=1.1, percent=80, threshold=2))
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(img, ((size - tw) // 2, (size - th) // 2), img)
    return canvas


def extract_icon(
    icon_spec: str, exe_path: str = "", aumid: str = "", size: int = 256, lnk_path: str = ""
) -> Image.Image | None:
    """icon_spec: 'C:\\path\\app.exe' or 'C:\\x\\icons.exe,3' or ',0'."""
    targets: list[tuple[str, int]] = []
    # 开始菜单里大量条目的图标位置带 %windir% / %ProgramFiles% 这类变量
    # （例如 Taskmgr.exe 的 ",-30651"），不展开就会变成"不存在的文件"，
    # 而 shell 对不存在的路径会老实返回一张"空白文档"图，把真正的好图标顶掉。
    spec = os.path.expandvars((icon_spec or "").strip().strip('"'))
    exe_path = os.path.expandvars(exe_path or "")
    lnk_path = os.path.expandvars(lnk_path or "")
    if spec:
        m = re.match(r"^(.*?),\s*(-?\d+)\s*$", spec)
        if m:
            p = os.path.expandvars(m.group(1).strip().strip('"'))
            try:
                idx = abs(int(m.group(2)))
            except ValueError:
                idx = 0
            if p:
                targets.append((p, idx))
        else:
            targets.append((spec, 0))
    # 控制面板 / 本地安全策略 / 计算机管理 / 任务计划程序 这类"开始菜单里的虚拟条目"，
    # 没有可执行文件，只有 AUMID；交给 shell:AppsFolder 让资源管理器自己给出图标。
    for pid in (aumid, spec):
        if not pid or pid.startswith("shell:"):
            continue
        if re.match(r"^[A-Za-z]:", pid) or pid.startswith("\\\\"):
            continue  # 是文件路径，走正常流程
        # 非文件路径的标识（UWP 的"包名!App"、控制面板/计算机管理这类 Microsoft.* 虚拟条目、
        # Anaconda 那种自定义开始菜单 ID）都让 shell:AppsFolder 去解析；
        # 解析不出来就是 None，不会污染结果。
        if os.path.splitext(pid)[1].lower() in (".exe", ".lnk", ".ico", ".dll", ".png"):
            continue
        targets.insert(0, ("shell:AppsFolder\\" + pid, 0))
    if lnk_path and os.path.isfile(lnk_path):
        # 快捷方式本身就是资源管理器的对象，图标最权威（含图标位置覆盖的情况）
        targets.append((lnk_path, 0))
    if exe_path:
        targets.append((exe_path, 0))

    best: Image.Image | None = None
    best_score = 0.0
    seen: set[tuple[str, int]] = set()
    for path, idx in targets:
        if not path or (path, idx) in seen:
            continue
        seen.add((path, idx))
        if not path.startswith("shell:") and not os.path.exists(path):
            # 路径不存在时 shell 会返回一张"空白文档"占位图，且分数不低，
            # 会把别的候选挤掉——直接跳过，让后面的候选说话。
            continue
        ext = os.path.splitext(path)[1].lower()
        if ext in _IMG_EXT and os.path.isfile(path):
            img = _icon_from_image_file(path, size)
            s = _candidate_score(img) * 1.1 if img else 0
            if img and s > best_score:
                best, best_score = img, s
            if best_score >= 200:
                break
        for fn in (_icon_via_shellitem, _icon_via_private_extract, _icon_via_extract):
            try:
                img = fn(path, idx, size) if fn is not _icon_via_shellitem else fn(path, size)
            except Exception:
                img = None
            s = _candidate_score(img) if img else 0
            if img is not None and s > best_score:
                best, best_score = img, s
        if best_score >= 200:
            break

    if (best is None or best_score < 128) and aumid and "!" in aumid:
        img = _icon_from_aumid(aumid, size)
        if img is not None and _candidate_score(img) > best_score:
            best, best_score = img, _candidate_score(img)

    if best is None or _candidate_score(best) <= 0 or best.width < 40:
        return None
    return normalize_icon(best, size)


_first_letter = re.compile(r"[0-9A-Za-z]")
_DISPLAY_PREFIX = re.compile(r"^\s*(卸载|移除|uninstall(er)?)\s*", re.I)

# 找图标时不要被这些"边角料"带偏：卸载器 / 安装器 / 更新器 / 运行库的图标基本都一样。
_JUNK_EXE = re.compile(
    r"(unins|uninstall|setup|installer|update|updater|helper|crash|report|vc_redist|dxsetup|"
    r"elevat|service|daemon|node|python\d|7z|zip)",
    re.I,
)


def _safe_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _is_system_dir(path: str) -> bool:
    """系统目录不适合"回安装目录翻图标"：里面成千上万个 exe 的图标彼此高度相似，
    翻出来的往往是同一枚"通用程序"图，反而把真正的图标顶掉。"""
    if not path:
        return False
    p = os.path.normpath(path).lower()
    root = os.path.normpath(os.environ.get("SystemRoot") or r"C:\Windows").lower()
    if p == root or p.startswith(root + os.sep):
        return True
    return "\\windowsapps" in p or p.endswith("\\windows\\winsxs")


def _dhash(img: Image.Image, n: int = 8) -> int:
    """64 位感知哈希：用来判断两张图标是不是"同一个图形"（缩放/压缩不影响）。"""
    try:
        g = img.convert("L").resize((n + 1, n), Image.LANCZOS)
    except Exception:  # noqa: BLE001
        return 0
    px = list(g.getdata())
    bits = 0
    for row in range(n):
        base = row * (n + 1)
        for col in range(n):
            bits = (bits << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
    return bits


def _same_art(a: Image.Image, b: Image.Image, tolerance: int = 6) -> bool:
    if a is None or b is None:
        return False
    try:
        return bin(_dhash(a) ^ _dhash(b)).count("1") <= tolerance
    except Exception:  # noqa: BLE001
        return False


# 应用自己带的图标资产（WinUI / Electron / Qt 目录里几乎都有）
_BRAND_ASSET = re.compile(
    r"^(app|application)?[-_ ]?(icon|logo)|^(icon|logo)|[-_ ](icon|logo)$|^brand",
    re.I,
)
_ASSET_DIRS = ("assets", "asset", "resources", "resource", "res", "images", "image",
               "img", "icons", "icon", "media", "static", "wwwroot", "app")


def _icon_assets(exe_path: str, install_dir: str, limit: int = 40) -> list[str]:
    """找出"应用自带的图标资产"：AppIcon.ico / logo.png / 与程序同名的 .ico 等。

    这些文件是开发者主动放进去的品牌图，比在安装目录里翻某个 exe 的图标可靠得多
    （图吧工具箱、Electron 应用、Qt 应用都属于这种结构）。
    """
    roots: list[str] = []
    for d in (install_dir, os.path.dirname(exe_path or "")):
        if d and os.path.isdir(d) and d not in roots and not _is_system_dir(d):
            roots.append(d)
    stems = set()
    if exe_path:
        stems.add(os.path.splitext(os.path.basename(exe_path))[0].lower())
    for d in roots:
        stems.add(os.path.basename(os.path.normpath(d)).lower())

    found: list[tuple[int, int, str]] = []  # (优先级, -大小, 路径)
    for root in roots:
        scan_dirs = [root]
        try:
            for name in os.listdir(root):
                if name.lower() in _ASSET_DIRS and os.path.isdir(os.path.join(root, name)):
                    scan_dirs.append(os.path.join(root, name))
        except OSError:
            pass
        for d in scan_dirs:
            try:
                names = os.listdir(d)
            except OSError:
                continue
            for fn in names:
                low = fn.lower()
                ext = os.path.splitext(low)[1]
                if ext not in (".ico", ".png", ".jpg", ".jpeg", ".bmp"):
                    continue
                stem = os.path.splitext(low)[0]
                # 排除 splash / 商店角标缩放切片这类"不是主图标"的图
                if re.search(r"splash|scale-\d|targetsize|storelogo|smalllogo|badge|wide310|square\d", low):
                    continue
                pri = 9
                if stem in stems:
                    pri = 0
                elif _BRAND_ASSET.search(stem):
                    pri = 1 if ext == ".ico" else 2
                elif ext == ".ico" and _is_app_icon_name(stem):
                    pri = 3
                if pri < 9:
                    try:
                        sz = os.path.getsize(os.path.join(d, fn))
                    except OSError:
                        sz = 0
                    found.append((pri, -sz, os.path.join(d, fn)))
    found.sort()
    return [f[2] for f in found[:limit]]


def _is_app_icon_name(stem: str) -> bool:
    s = stem.lower().replace("-", "").replace("_", "").replace(" ", "")
    return s in ("app", "main", "application", "program", "client", "launcher", "appicon", "logo")


def _brand_match(img: Image.Image | None, exe_path: str, install_dir: str) -> str:
    """这张图是不是安装目录里那份"官方图标资产"本身？是则返回资产路径。"""
    if img is None:
        return ""
    for p in _icon_assets(exe_path, install_dir, limit=12)[:12]:
        try:
            asset = _icon_from_image_file(p, 256)
        except Exception:  # noqa: BLE001
            asset = None
        if asset is not None and _same_art(img, asset, 5):
            return p
    return ""


def extract_icon_deep(
    icon_spec: str = "",
    exe_path: str = "",
    aumid: str = "",
    size: int = 256,
    lnk_path: str = "",
    install_dir: str = "",
) -> Image.Image | None:
    """取图标：先信程序自己，实在没有才去安装目录里找。

    这里曾经出过一个很坑的错：只要"翻目录"翻到一枚分辨率更大的图就直接换上去，
    于是像图吧工具箱这种"主程序带着官方图标、目录里又躺着几十个工具 exe"的软件，
    会被换成某个测试工具（2^P-1）的图标。现在改成两道闸：

    1. 主程序（exe / lnk / 商店清单）自己给得出图标 → 直接用，不再翻目录；
       顺带核对一下它是否就是安装目录里那份 appicon/logo 资产（是就更确定）。
    2. 只有主程序完全给不出图标时，才按"应用自带图标资产 → 目录根层 .ico →
       目录根层 exe → 目录图标"的顺序找，且必须明显优于现有结果才采纳。
    """
    base = None
    try:
        base = extract_icon(icon_spec, exe_path, aumid, size, lnk_path)
    except Exception:  # noqa: BLE001
        base = None
    base_score = _candidate_score(base) if base is not None else 0.0

    if base is not None and base_score >= 128:
        # 程序自己有图标，就用它。翻目录只会翻出别人的图标。
        return base

    deadline = time.time() + 6.0
    roots: list[str] = []
    for d in (install_dir, os.path.dirname(exe_path or "")):
        if d and os.path.isdir(d) and d not in roots and not _is_system_dir(d):
            roots.append(d)

    best = base
    best_score = base_score
    # 只有在"什么都没有"的情况下，才允许替补图明显更好（+40）才换
    need = 128.0 if best is None else max(128.0, best_score + 40.0)

    # 第一优先：应用自带的图标资产
    for path in _icon_assets(exe_path, install_dir):
        if time.time() > deadline:
            break
        try:
            img = _icon_from_image_file(path, size)
        except Exception:  # noqa: BLE001
            img = None
        if img is None:
            continue
        score = _candidate_score(img)
        if score >= need:
            best, best_score = img, score
            break

    # 第二优先：安装目录根层的 .ico，然后根层的 exe（不进子目录，避免撞上别的工具）
    if best_score < need:
        ico_files: list[str] = []
        exe_files: list[str] = []
        for root in roots:
            try:
                names = os.listdir(root)
            except OSError:
                continue
            for fn in names:
                low = fn.lower()
                full = os.path.join(root, fn)
                if not os.path.isfile(full):
                    continue
                if low.endswith(".ico"):
                    ico_files.append(full)
                elif low.endswith(".exe") and not _JUNK_EXE.search(fn):
                    exe_files.append(full)
                    continue
        ico_files.sort(key=_safe_size, reverse=True)
        exe_files.sort(key=_safe_size, reverse=True)
        for path in ico_files[:8] + exe_files[:8]:
            if time.time() > deadline:
                break
            img = None
            try:
                if path.lower().endswith(".ico"):
                    img = _icon_from_image_file(path, size)
                else:
                    img = _icon_via_shellitem(path, size) or _icon_via_private_extract(path, 0, size)
            except Exception:  # noqa: BLE001
                img = None
            score = _candidate_score(img) if img is not None else 0.0
            if score >= need and score > best_score:
                best, best_score = img, score
        # 目录里的 exe 可能是同目录的"兄弟程序"，宁可不要也别拿错图：
        # 只有当原图完全没有时，才允许用根层 exe 的图标兜底。

    # 最后才是"目录本身的图标"（浏览器/资源管理器的文件夹图）
    if best_score < 96:
        for root in roots:
            if time.time() > deadline:
                break
            img = None
            try:
                img = _icon_via_shellitem(root, size)
            except Exception:  # noqa: BLE001
                img = None
            score = _candidate_score(img) if img is not None else 0.0
            if score > best_score:
                best, best_score = img, score

    if best is None or best_score <= 0:
        return base
    try:
        return normalize_icon(best, size)
    except Exception:  # noqa: BLE001
        return base


def _is_light_art(img: Image.Image) -> bool:
    """整枚图形是不是"为深色背景画的白色 Logo"（放在白玻璃上会直接消失）。"""
    rgba = img.convert("RGBA")
    px = rgba.load()
    w, h = rgba.size
    total = count = 0
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            r, g, b, a = px[x, y]
            if a > 40:
                total += 0.2126 * r + 0.7152 * g + 0.0722 * b
                count += 1
    if count < 40:
        return False
    return total / count >= 206


def _visible_ratio(img: Image.Image, bg: tuple = (250, 250, 251)) -> float:
    """把图标贴到磁贴底色上，还剩多少"看得出形状"的像素。

    这才是"要不要垫底板"的真正判据：白卡片图标（白底 + 彩色图形）贴上去依然清楚，
    只有那种"透明底上的白色细线 Logo"才会整片糊掉。
    """
    im = img.convert("RGBA")
    canvas = Image.new("RGBA", im.size, bg + (255,))
    canvas.alpha_composite(im)
    px = canvas.load()
    w, h = im.size
    bg_lum = 0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]
    tot = vis = 0
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            r, g, b, _a = px[x, y]
            tot += 1
            if abs(0.2126 * r + 0.7152 * g + 0.0722 * b - bg_lum) >= 16:
                vis += 1
    return vis / max(1, tot)


def ensure_contrast(img: Image.Image, size: int = 256) -> Image.Image:
    """只在图标"贴到浅色磁贴上真的会消失"时，才垫一层深色圆角底板。

    以前用的是"图形平均亮度高就垫"，结果把所有"白色卡片 + 彩色图形"的应用图标
    （腾讯元宝、百度网盘、ToDesk 这类）全垫成了黑框。现在改成按实际可见度判断：
    可见内容占比低于 12% 才算看不见，才需要底板。
    """
    if not _is_light_art(img):
        return img
    try:
        if _visible_ratio(img) >= 0.12:
            return img
    except Exception:  # noqa: BLE001
        return img
    from PIL import ImageDraw

    ss = max(64, size * 3)
    chip = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    grad = Image.new("RGB", (1, ss))
    gp = grad.load()
    for y in range(ss):
        t = y / max(1, ss - 1)
        gp[0, y] = (
            round(45 + (21 - 45) * t),
            round(53 + (27 - 53) * t),
            round(70 + (39 - 70) * t),
        )
    mask = Image.new("L", (ss, ss), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, ss - 1, ss - 1], radius=int(ss * 0.235), fill=255
    )
    chip.paste(grad.resize((ss, ss)), (0, 0), mask)

    art = img.convert("RGBA")
    bb = art.getchannel("A").point(lambda v: 255 if v > 32 else 0).getbbox()
    if bb:
        art = art.crop(bb)
    inner = int(ss * 0.58)
    scale = min(inner / art.width, inner / art.height)
    art = art.resize(
        (max(1, round(art.width * scale)), max(1, round(art.height * scale))), Image.LANCZOS
    )
    chip.alpha_composite(art, ((ss - art.width) // 2, (ss - art.height) // 2))

    # 一圈极淡的内描边，和磁贴的玻璃语言对齐
    line = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ImageDraw.Draw(line).rounded_rectangle(
        [0, 0, ss - 1, ss - 1], radius=int(ss * 0.235), outline=(255, 255, 255, 46), width=max(1, ss // 170)
    )
    chip.alpha_composite(line)
    return chip.resize((size, size), Image.LANCZOS)


_FOLDER_ICON_CACHE: dict[int, Image.Image] = {}


def folder_icon(size: int = 256) -> Image.Image | None:
    """安装目录型条目（驱动、组件）没有 exe，用系统文件夹图标也好过一个字母。"""
    hit = _FOLDER_ICON_CACHE.get(size)
    if hit is not None:
        return hit
    probes = [os.environ.get("ProgramFiles") or "", os.environ.get("ProgramFiles(x86)") or ""]
    for probe in probes:
        if not probe or not os.path.isdir(probe):
            continue
        raw = _icon_via_shellitem(probe, size)
        if raw is None:
            continue
        out = normalize_icon(raw, size)
        if out is not None:
            _FOLDER_ICON_CACHE[size] = out
            return out
    return None


# --------------------------------------------------------------------------- shortcut (.lnk)
_CLSID_ShellLink = "{00021401-0000-0000-C000-000000000046}"
_IID_IShellLinkW = "{000214F9-0000-0000-C000-000000000046}"
_IID_IPersistFile = "{0000010b-0000-0000-C000-000000000046}"

_P_QI = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
_P_LOAD = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, wt.DWORD)
_P_GETSTR = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int)
_P_GETPATH = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, wt.DWORD
)
_P_GETICON = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)
)
_ole32.CoCreateInstance.restype = ctypes.c_long
_ole32.CoCreateInstance.argtypes = [
    ctypes.POINTER(GUID),
    ctypes.c_void_p,
    wt.DWORD,
    ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p),
]


def read_lnk_info(path: str) -> dict | None:
    """Resolve a .lnk through IShellLinkW — always returns the *current* target."""
    if not path or not os.path.isfile(path):
        return None
    _ole32.CoInitializeEx(None, 0x2)
    p_link = ctypes.c_void_p()
    clsid = _guid(_CLSID_ShellLink)
    iid = _guid(_IID_IShellLinkW)
    hr = _ole32.CoCreateInstance(
        ctypes.byref(clsid), None, 0x1, ctypes.byref(iid), ctypes.byref(p_link)
    )
    if hr != 0 or not p_link:
        return None
    p_file = ctypes.c_void_p()
    try:
        qi = _com_method(p_link, 0, _P_QI)
        if qi(p_link, ctypes.byref(_guid(_IID_IPersistFile)), ctypes.byref(p_file)) != 0 or not p_file:
            return None
        load = _com_method(p_file, 5, _P_LOAD)
        if load(p_file, path, 0) != 0:
            return None

        buf = ctypes.create_unicode_buffer(2048)
        get_path = _com_method(p_link, 3, _P_GETPATH)
        get_path(p_link, buf, 2048, None, 0)
        target = buf.value

        # IShellLinkW vtable：3 GetPath / 6 GetDescription / 8 GetWorkingDirectory /
        # 10 GetArguments / 16 GetIconLocation（之前整体串了位，参数和目录读成了垃圾串）
        abuf = ctypes.create_unicode_buffer(2048)
        _com_method(p_link, 10, _P_GETSTR)(p_link, abuf, 2048)
        args = abuf.value

        wbuf = ctypes.create_unicode_buffer(2048)
        _com_method(p_link, 8, _P_GETSTR)(p_link, wbuf, 2048)
        workdir = wbuf.value

        ibuf = ctypes.create_unicode_buffer(1024)
        idx = ctypes.c_int(0)
        _com_method(p_link, 16, _P_GETICON)(p_link, ibuf, 1024, ctypes.byref(idx))
        icon = f"{ibuf.value},{idx.value}" if ibuf.value else ""

        dbuf = ctypes.create_unicode_buffer(1024)
        _com_method(p_link, 6, _P_GETSTR)(p_link, dbuf, 1024)
        desc = dbuf.value

        return {"target": target, "args": args, "cwd": workdir, "icon": icon, "desc": desc}
    finally:
        if p_file:
            _com_method(p_file, 2, _PROTO_RELEASE)(p_file)
        _com_method(p_link, 2, _PROTO_RELEASE)(p_link)


# --------------------------------------------------------------------------- move detection
_SKIP_DIRS = {
    "windows", "winsxs", "$recycle.bin", "system volume information", "temp", "tmp",
    "node_modules", ".git", "cache", "caches", "__pycache__", ".venv", "venv",
    "microsoft", "windowsapps", "packages", "installer", "assembly",
}


def search_exe(basename: str, roots: list[str], max_depth: int = 5, time_budget: float = 4.0) -> str:
    """Bounded breadth-first search for a moved executable."""
    if not basename:
        return ""
    target = basename.lower()
    deadline = time.time() + time_budget
    seen = set()
    queue: list[tuple[str, int]] = [(r, 0) for r in roots if r and os.path.isdir(r)]
    best = ""
    visited = 0
    while queue:
        if time.time() > deadline or visited > 60000:
            break
        path, depth = queue.pop(0)
        key = os.path.normcase(path)
        if key in seen:
            continue
        seen.add(key)
        visited += 1
        try:
            with os.scandir(path) as it:
                for e in it:
                    if time.time() > deadline:
                        break
                    try:
                        if e.is_file(follow_symlinks=False):
                            if e.name.lower() == target:
                                best = e.path
                                queue.clear()
                                break
                        elif e.is_dir(follow_symlinks=False) and depth < max_depth:
                            if e.name.lower() in _SKIP_DIRS:
                                continue
                            queue.append((e.path, depth + 1))
                    except OSError:
                        continue
        except (OSError, PermissionError):
            continue
        if best:
            break
    return best


def search_exe_all(basename: str, roots: list[str], max_depth: int = 5,
                   time_budget: float = 4.0, want: int = 6) -> list[str]:
    """把「所有」同名 exe 都找出来，而不是撞见第一个就认定是它。

    正式版和便携版的 exe 通常都叫同一个名字，谁在前谁被选中全看目录顺序。
    找到多个时应该让用户自己选，选完再写回记录。
    """
    if not basename:
        return []
    target = basename.lower()
    deadline = time.time() + time_budget
    seen: set[str] = set()
    hits: list[str] = []
    queue: list[tuple[str, int]] = [(r, 0) for r in roots if r and os.path.isdir(r)]
    visited = 0
    while queue:
        if time.time() > deadline or visited > 80000 or len(hits) >= want:
            break
        path, depth = queue.pop(0)
        key = os.path.normcase(path)
        if key in seen:
            continue
        seen.add(key)
        visited += 1
        try:
            with os.scandir(path) as it:
                for e in it:
                    if time.time() > deadline or len(hits) >= want:
                        break
                    try:
                        if e.is_file(follow_symlinks=False):
                            if e.name.lower() == target:
                                k = os.path.normcase(e.path)
                                if k not in seen:
                                    seen.add(k)
                                    hits.append(e.path)
                        elif e.is_dir(follow_symlinks=False) and depth < max_depth:
                            if e.name.lower() in _SKIP_DIRS:
                                continue
                            queue.append((e.path, depth + 1))
                    except OSError:
                        continue
        except (OSError, PermissionError):
            continue
    return hits


def fallback_tile(name: str, size: int = 256) -> Image.Image:
    """字标瓷砖：取不到可用图标时，用一个克制、统一的字母块兜底。"""
    from PIL import ImageDraw, ImageFont

    # "卸载微信" → "微"：字标要有辨识度，不能被统一的"卸"字吃掉
    shown = _DISPLAY_PREFIX.sub("", (name or "").strip()) or (name or "?")
    palette = [
        ((94, 129, 172), (63, 92, 130)),
        ((113, 156, 148), (74, 116, 110)),
        ((154, 130, 178), (114, 90, 141)),
        ((190, 132, 128), (150, 96, 94)),
        ((198, 152, 96), (156, 116, 68)),
        ((122, 133, 152), (88, 98, 116)),
        ((102, 140, 176), (70, 106, 143)),
        ((140, 160, 122), (104, 126, 88)),
    ]
    key = sum(ord(c) for c in (name or "?")) % len(palette)
    top, bottom = palette[key]
    ss = 4  # 超采样，边缘更干净
    big = size * ss
    grad = Image.new("RGBA", (big, big))
    px = grad.load()
    for y in range(big):
        t = y / max(1, big - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,)
        for x in range(big):
            px[x, y] = c
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, big - 1, big - 1], radius=int(big * 0.26), fill=255)
    grad = grad.resize((size, size), Image.LANCZOS)
    mask = mask.resize((size, size), Image.LANCZOS)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    letter = ""
    for ch in shown.strip():
        if ch.strip() and not ch.isspace():
            letter = ch.upper() if ch.isascii() else ch
            break
    if not letter:
        letter = "?"
    draw = ImageDraw.Draw(img)
    cjk = bool(letter) and ord(letter[0]) > 0x2E80
    cands = (
        ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"]
        if cjk
        else ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/inter_semibold.ttf", "C:/Windows/Fonts/arialbd.ttf"]
    )
    font = None
    for cand in cands:
        if os.path.isfile(cand):
            try:
                font = ImageFont.truetype(cand, int(size * (0.46 if cjk else 0.44)), index=0)
                break
            except Exception:
                continue
    if font is None:
        font = ImageFont.load_default()
    box = draw.textbbox((0, 0), letter, font=font)
    draw.text(
        ((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1] - size * 0.01),
        letter,
        font=font,
        fill=(255, 255, 255, 242),
    )
    # 顶部一道极淡的内高光，避免大面积纯色显得廉价
    hl = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(hl).rounded_rectangle(
        [0, 0, size - 1, int(size * 0.5)], radius=int(size * 0.26), fill=(255, 255, 255, 26)
    )
    img.alpha_composite(Image.composite(hl, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask))
    return img
