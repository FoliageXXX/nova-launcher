"""Entry point: single instance, window, hotkey, lifecycle."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

from . import paths, server
from .engine import Engine, _log

CREATE_NO_WINDOW = 0x08000000
WM_CLOSE = 0x0010

# 界面进程（msedge --app）的 pid：音量合成器改名、进程树回收都要用
_BROWSER_PIDS: set[int] = set()


def browser_pids() -> list[int]:
    return [p for p in _BROWSER_PIDS if p]


def _find_browser() -> str:
    # 自带渲染内核优先：<程序目录>\renderer\chrome.exe。
    # 有它就不碰系统浏览器，整个软件断网、无 Edge 也能跑。
    own = os.path.join(paths.app_dir(), "renderer", "chrome.exe")
    if os.path.isfile(own):
        return own
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     r"Google\Chrome\Application\chrome.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"Google\Chrome\Application\chrome.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Edge\Application\msedge.exe"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return ""


def _place_window() -> None:
    """浏览器窗口一出现就收进宿主窗口，让页面正好铺满客户区。

    首次运行时内核可能被「首次运行流程」顶住：窗口出来了，页面却停在
    about:blank，标题还认不出来，于是那个窗口就浮在宿主外面（用户看到的就是
    「第一次打开显示异常，全关掉第二次打开就正常」）。这里除了照旧重试收编，
    还做两件兜底：等待期间把不属于宿主的内核窗口全部藏起来；十几秒都收不进来
    就把这次的内核关掉重开一次——相当于自动替用户做了「关掉再开」。
    """
    from .win32 import attach_child, hide_stray_windows, start_host, watch_stray_windows  # noqa: PLC0415

    threading.Thread(target=watch_stray_windows, kwargs={"timeout": 30.0}, daemon=True).start()
    began = time.time()
    restarts = 0
    while time.time() - began < 120:
        time.sleep(0.4)
        try:
            if start_host(1520, 940) and attach_child():
                _log("window attached")
                hide_stray_windows(close=True)
                return
        except Exception as exc:  # noqa: BLE001
            _log(f"attach retry: {exc}")
        # 12 秒还没收进来：主窗口多半停在首次运行的空白页上，重开一次内核
        if restarts < 1 and time.time() - began > 12:
            restarts += 1
            try:
                hide_stray_windows(close=True)
                _restart_browser()
                _log("renderer restarted after 12s without attach")
            except Exception as exc:  # noqa: BLE001
                _log(f"renderer restart failed: {exc}")


def _restart_browser() -> None:
    """把本次启动的内核进程全部关掉，再用同一份参数重开一个。"""
    _LAUNCH_LOCK.acquire()
    try:
        import ctypes
        from ctypes import wintypes as wt

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        for pid in list(_BROWSER_PIDS):
            h = k32.OpenProcess(0x0001, False, int(pid))  # PROCESS_TERMINATE
            if h:
                k32.TerminateProcess(h, 0)
                k32.CloseHandle(h)
        _BROWSER_PIDS.clear()
        time.sleep(1.0)
        info = _LAUNCH
        if info.get("exe") and info.get("profile") and info.get("port"):
            _spawn_browser(info["exe"], info["profile"], info["port"], info.get("args"))
    finally:
        _LAUNCH_LOCK.release()


def start_chrome_watch() -> None:
    """守护线程：宿主窗口在不在、子窗口有没有被 Edge 抢回顶层、几何还对不对。"""
    from .win32 import sync_window  # noqa: PLC0415

    def loop():
        last_err = 0.0
        while True:
            try:
                sync_window()
            except Exception as exc:  # noqa: BLE001
                # 别把异常吞干净：不然窗口贴不上时日志里什么都看不到
                if time.time() - last_err > 60:
                    last_err = time.time()
                    _log(f"window sync failed: {exc}")
            time.sleep(0.5)

    threading.Thread(target=loop, daemon=True).start()


_PROFILE_JUNK = (
    "component_crx_cache", "ProvenanceData", "ProvenanceDataTensors", "Edge Wallet",
    "Edge Entity Extraction", "Subresource Filter", "Edge Shopping", "BrowserMetrics",
    "DeferredBrowserMetrics", "GPUPersistentCache", "ShaderCache", "Crashpad",
    r"Default\Cache", r"Default\Code Cache", r"Default\GPUCache",
    r"Default\Service Worker\CacheStorage", r"Default\Service Worker\ScriptCache",
)


def _prune_profile() -> None:
    """这个 Edge profile 只显示本地页面，它的组件缓存/download 全是白占磁盘，启动前清掉。"""
    import shutil  # noqa: PLC0415

    base = paths.edge_profile_dir()
    if not os.path.isdir(base):
        return
    freed = 0
    for rel in _PROFILE_JUNK:
        target = os.path.join(base, rel)
        if not os.path.isdir(target):
            continue
        try:
            freed += sum(
                os.path.getsize(os.path.join(root, f))
                for root, _dirs, files in os.walk(target)
                for f in files
                if os.path.isfile(os.path.join(root, f))
            )
        except OSError:
            pass
        shutil.rmtree(target, ignore_errors=True)
    if freed > 8 * 1024 * 1024:
        _log(f"pruned edge profile cache: {freed / 1048576:.1f} MB")


def _kill_stale_windows(profile: str) -> int:
    """启动前先关掉上一次遗留的窗口进程。

    界面窗口其实是 msedge.exe 的 --app 窗口，杀掉 Nova.exe 并不会带走它；
    留着就会出现"新实例一套、旧实例一套"两套界面，旧的那套里标题栏还在。

    这里用纯 Win32 枚举窗口 + 取进程映像名来判断，不启动 powershell：
    以前用 `powershell -Command Get-CimInstance` 做这件事，虽然带了隐藏标志，
    但每次启动都会先拉起一个 powershell 控制台宿主，在部分机器上会闪一下黑框。
    """
    try:
        k32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        found = []

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        PROCESS_TERMINATE = 0x0001

        def _image_name(pid):
            h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not h:
                return ""
            try:
                size = ctypes.c_ulong(1024)
                buf = ctypes.create_unicode_buffer(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    return buf.value.lower()
                return ""
            finally:
                k32.CloseHandle(h)

        def _cb(hwnd, _lp):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                cls = ctypes.create_unicode_buffer(128)
                user32.GetClassNameW(hwnd, cls, 128)
                if cls.value not in ("Chrome_WidgetWin_1", "Chrome_WidgetWin_0"):
                    return True
                n = user32.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                title = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, title, n + 1)
                t = title.value.strip()
                tl = t.lower()
                # 我们的 app 窗口标题要么是页面标题（Nova 启动器），要么还没加载完时就是本地地址
                if "nova" not in tl and "127.0.0.1" not in tl and "localhost" not in tl:
                    return True
                # 排除普通浏览器窗口（标题里带 " - Microsoft Edge"/" - Google Chrome" 那种）
                if "microsoft edge" in tl or "google chrome" in tl or " - " in t or "—" in t:
                    return True
                if len(t) > 28:
                    return True
                pid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                exe = _image_name(pid.value)
                if exe.endswith("msedge.exe") or exe.endswith("chrome.exe"):
                    found.append(pid.value)
            except Exception:  # noqa: BLE001
                pass
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        n = 0
        for pid in found:
            h = k32.OpenProcess(PROCESS_TERMINATE, False, pid)
            if h:
                k32.TerminateProcess(h, 0)
                k32.CloseHandle(h)
                n += 1
        if n:
            _log(f"closed stale window processes: {n}")
        return n
    except Exception as exc:  # noqa: BLE001
        _log(f"stale window cleanup skipped: {exc}")
        return 0


def _profile_ready(profile: str) -> bool:
    """配置算不算「已经跑旧」：Local State 与 Default/Preferences 都得落盘。"""
    return (os.path.isfile(os.path.join(profile, "Local State"))
            and os.path.isfile(os.path.join(profile, "Default", "Preferences")))


def _age_profile(exe: str, profile: str) -> None:
    """先把全新的内核配置"跑旧"一遍，再开正式窗口。

    配置是全新的时，--app 窗口的导航会被首次运行流程顶掉，页面停在 about:blank：
    桌面上就是一个带"仅适用于自动测试 / 不受支持的命令行标记"两条提示的空白 Chrome，
    而且标题还是 127.0.0.1/，按标题认窗口也认不到，于是它一直浮在宿主窗口外面。
    用一次无界面实例把首次运行该做的事做完，正式窗口就是干净的。

    判定不能只看 Local State：上一次被强行结束的实例可能只写了一半，Local State
    在、Default 还没建出来，照样会触发首次运行流程，所以两个都得在才算准备好。
    准备工作本身失败也会重试一次——这一步做不好，首启就会露出那个空白窗口。
    """
    if _profile_ready(profile):
        return
    cmd = [
        exe, "--headless", f"--user-data-dir={profile}",
        "--no-first-run", "--no-default-browser-check",
        "--disable-gpu", "--disable-extensions", "--no-pings",
        "--disable-sync", "--disable-background-networking",
        "--disable-component-update", "--disable-domain-reliability",
        "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
        "--dump-dom", "about:blank",
    ]
    for attempt in range(2):
        try:
            subprocess.run(cmd, creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40)
        except Exception as exc:  # noqa: BLE001
            _log(f"profile prepare attempt {attempt + 1} failed: {exc}")
            continue
        if _profile_ready(profile):
            _log("prepared a fresh renderer profile")
            return
    _log("renderer profile still not ready; first window may flash a blank page")


# 这一次启动用的内核参数：收编失败要重开时照着再来一遍
_LAUNCH: dict = {}
_LAUNCH_LOCK = threading.Lock()


def _spawn_browser(exe: str, profile: str, port: int, args: list[str] | None = None):
    cmd = args or _LAUNCH.get("args") or []
    if not cmd:
        raise RuntimeError("no renderer args")
    proc = subprocess.Popen(cmd, creationflags=CREATE_NO_WINDOW,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _BROWSER_PIDS.add(proc.pid)
    # 页面标题出来之前，靠这次启动的进程号认窗口（否则全新配置首启会认不到）
    try:
        from .win32 import set_owner_pids  # noqa: PLC0415
        set_owner_pids(_BROWSER_PIDS)
    except Exception as exc:  # noqa: BLE001
        _log(f"owner pids skipped: {exc}")
    # 音量合成器里显示成 Nova（否则那条只叫 Microsoft Edge）
    try:
        from . import brand  # noqa: PLC0415
        brand.start(browser_pids)
    except Exception as exc:  # noqa: BLE001
        _log(f"brand start skipped: {exc}")
    return proc


def open_window(port: int) -> bool:
    exe = _find_browser()
    if not exe:
        _log("no browser engine found (Edge/Chrome)")
        return False
    from .win32 import start_host  # noqa: PLC0415

    # 先建宿主窗口：界面本体是它，Edge 的窗口只是被收进来的子窗口
    if not start_host(1520, 940):
        _log("host window failed to create")
    profile = paths.edge_profile_dir()
    # 自带内核和系统 Edge 的配置格式不完全一样，各用各的目录，互不污染
    if os.path.isfile(os.path.join(paths.app_dir(), "renderer", "chrome.exe")):
        profile = os.path.join(profile, "uc")
        os.makedirs(profile, exist_ok=True)
    _kill_stale_windows(profile)
    _prune_profile()
    if os.path.isfile(os.path.join(paths.app_dir(), "renderer", "chrome.exe")):
        _age_profile(exe, profile)
    args = [
        exe,
        f"--app=http://127.0.0.1:{port}/",
        "--window-size=1520,940",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-domain-reliability",
        "--disable-client-side-phishing-detection",
        "--disable-features=msEdgeSidebarV2,msEdgeFirstRunExperience,Translate,msEdgeUndoBugReport,"
        "msEdgeShoppingAssistant,msEdgeWallet,msEdgeAutofill,OptimizationHints,InterestFeedContentSuggestions,"
        "CalculateNativeWinOcclusion,MediaRouter,SafeBrowsingEnhancedProtection",
        # 这个 profile 只用来显示本地页面：缓存和组件下载全部掐掉，否则会在 %LOCALAPPDATA%\NovaLauncher\window 里越滚越大
        "--disk-cache-size=33554432",
        "--media-cache-size=8388608",
        "--disk-cache-dir=Cache",
        # 关掉 Chromium 自绘的标题栏：换回系统标题栏，才能用 DWM 染成和页面同一个颜色
        "--disable-windows10-custom-titlebar",
        "--hide-crash-restore-bubble",
        "--noerrdialogs",
        "--autoplay-policy=no-user-gesture-required",
        # 真断网：除了本机回环，任何域名一律解析失败。内核自己的遥测、变体、
        # 安全浏览、组件更新就算想连也连不上，这台机器拔了网线界面照跑。
        "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
        "--no-pings",
        "--disable-breakpad",
        "--metrics-recording-only",
        # 不因为窗口被判定“被遮挡/在后台”而降帧：启动器一直贴着桌面，必须保持满帧
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        "--disable-features=CalculateNativeWinOcclusion",
    ]
    # 只给自检用：置 NOVA_DEVTOOLS=1 时开一个随机的本机调试口，端口号由 Edge
    # 写进 profile 下的 DevToolsActivePort，外部脚本据此连真实窗口做验收。
    if os.environ.get("NOVA_DEVTOOLS") == "1":
        args.append("--remote-debugging-port=0")
    try:
        _LAUNCH.update({"exe": exe, "profile": profile, "port": port, "args": args})
        _spawn_browser(exe, profile, port, args)
        threading.Thread(target=_place_window, daemon=True).start()
        return True
    except Exception as exc:  # noqa: BLE001
        _log(f"open_window failed: {exc}")
        return False


def _health(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.6) as r:
            return json.loads(r.read().decode("utf-8")).get("ok") is True
    except Exception:
        return False


def _instance() -> dict:
    try:
        with open(paths.instance_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# ----------------------------------------------------- 旧实例自愈（避免把旧构建当新构建）
def _build_time() -> float:
    """当前程序的构建时间：打包后取 exe 的修改时间，源码运行取本文件时间。"""
    try:
        target = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
        return os.path.getmtime(target)
    except OSError:
        return 0.0


def _pid_exe(pid: int) -> str:
    """取某个进程的 exe 全路径（拿不到就返回空串）。"""
    if not pid:
        return ""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.QueryFullProcessImageNameW.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint32)
        ]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k32.OpenProcess(0x1000, 0, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            size = ctypes.c_uint32(1024)
            buf = ctypes.create_unicode_buffer(1024)
            if k32.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(size)):
                return buf.value
            return ""
        finally:
            k32.CloseHandle(ctypes.c_void_p(h))
    except Exception:  # noqa: BLE001
        return ""


def _kill_pid(pid: int) -> None:
    """结束我们自己启动过的旧实例（PID 被系统复用时靠 exe 名兜底判断）。"""
    if not pid or pid == os.getpid():
        return
    exe = _pid_exe(pid)
    if exe:
        name = os.path.basename(exe).lower()
        if name not in ("nova.exe", "python.exe", "pythonw.exe"):
            return
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k32.OpenProcess(0x0001, 0, pid)  # PROCESS_TERMINATE
        if h:
            k32.TerminateProcess(ctypes.c_void_p(h), 0)
            k32.CloseHandle(ctypes.c_void_p(h))
            _log(f"terminated stale instance pid={pid}")
    except Exception as exc:  # noqa: BLE001
        _log(f"terminate pid={pid} failed: {exc}")


def _retire_stale_instance(inst: dict) -> None:
    """把旧构建的进程和窗口一起收掉：否则新构建启动后只是把旧窗口提到前台。"""
    try:
        _kill_pid(int(inst.get("pid") or 0))
    except Exception:  # noqa: BLE001
        pass
    _close_window()
    time.sleep(1.2)
    try:
        os.remove(paths.instance_path())
    except OSError:
        pass


def _instance_is_stale(inst: dict) -> bool:
    """运行中的实例是否早于当前程序（换了新版本 / 换了另一个 exe）。"""
    try:
        started = float(inst.get("started") or 0)
    except (TypeError, ValueError):
        started = 0.0
    built = _build_time()
    if built and started and started + 1.0 < built:
        return True
    running_exe = _pid_exe(int(inst.get("pid") or 0))
    if running_exe and getattr(sys, "frozen", False):
        if os.path.normcase(running_exe) != os.path.normcase(sys.executable):
            return True
    return False


def _close_window() -> None:
    from .win32 import _user32  # noqa: PLC0415

    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _enum(hwnd, _):
        buf = ctypes.create_unicode_buffer(512)
        _user32.GetWindowTextW(hwnd, buf, 512)
        if "nova" in buf.value.lower():
            found.append(hwnd)
        return True

    _user32.EnumWindows(_enum, 0)
    for hwnd in found:
        _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


# --------------------------------------------------------------------------- hotkey
def start_hotkey(port: int) -> None:
    """Ctrl+Alt+Space summons the launcher (registered on a dedicated thread)."""
    from .win32 import _user32, focus_window  # noqa: PLC0415

    def loop():
        MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
        VK_SPACE = 0x20
        try:
            if not _user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE):
                _log("hotkey register failed (already in use)")
                return
        except Exception:
            return
        msg = ctypes.wintypes.MSG() if hasattr(ctypes, "wintypes") else None
        import ctypes.wintypes as wintypes  # noqa: PLC0415

        msg = wintypes.MSG()
        while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:  # WM_HOTKEY
                if not focus_window("nova"):
                    open_window(port)
            _user32.TranslateMessage(ctypes.byref(msg))
            _user32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=loop, daemon=True).start()


# --------------------------------------------------------------------------- main
def main() -> int:
    inst = _instance()
    if inst.get("port") and _health(int(inst["port"])):
        if _instance_is_stale(inst):
            _log("running instance predates this build -> restarting")
            _retire_stale_instance(inst)
        else:
            from .win32 import focus_window  # noqa: PLC0415

            if not focus_window("nova"):
                open_window(int(inst["port"]))
            return 0
    else:
        # 没有可用实例：顺手清掉上次异常退出留下的窗口，避免两个窗口叠着
        _close_window()

    engine = Engine()
    httpd = server.serve(engine, 0)
    port = int(httpd.server_address[1])

    with open(paths.instance_path(), "w", encoding="utf-8") as f:
        json.dump({"port": port, "pid": os.getpid(), "started": int(time.time())}, f)

    def shutdown():
        try:
            engine.stop()
            _close_window()
            httpd.shutdown()
        finally:
            try:
                os.remove(paths.instance_path())
            except OSError:
                pass
            time.sleep(0.4)
            os._exit(0)

    server.Handler.on_shutdown = shutdown

    from .win32 import set_host_close_action  # noqa: PLC0415

    set_host_close_action(shutdown)  # 关窗口 = 退出程序（页面上的关闭按钮走同一条路）

    # 启动即全量扫描的代价是 40–50 秒的 CPU 与磁盘读取，而缓存通常刚写过。
    # 缓存未过期（默认 10 分钟）时不再重扫：需要立刻刷新可按「扫描软件」或设短扫描间隔。
    def _cache_age():
        try:
            return time.time() - os.path.getmtime(paths.cache_path())
        except OSError:
            return 1e9

    if not engine.apps:
        engine.scan_async("startup")
    elif _cache_age() > 600:
        def _later():
            time.sleep(8)
            engine.scan("startup")
        threading.Thread(target=_later, daemon=True).start()
    else:
        _log("startup scan skipped: cache is fresh (%.0fs)" % _cache_age())
    engine.start_watcher()

    if not open_window(port):
        _log("window failed to open")
    start_chrome_watch()
    start_hotkey(port)
    _log(f"started on port {port}")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        shutdown()
    return 0
