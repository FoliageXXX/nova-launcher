"""v149 多区域放大截图：standard 侧栏 / advanced 开关 / 滑轨 / 统计栏。"""
import base64, ctypes, io, json, os, socket, struct, time, urllib.request
from ctypes import wintypes as wt
from PIL import Image

u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
u32.FindWindowW.restype = ctypes.c_void_p
u32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
HWND = u32.FindWindowW("NovaHostW", None)
u32.ShowWindow(ctypes.c_void_p(HWND), 9)
u32.SetForegroundWindow(ctypes.c_void_p(HWND))
time.sleep(0.6)
OUT = os.path.join(os.environ.get("TEMP") or os.path.expanduser("~"), "nova-sp")
DPORT = int(io.open(os.path.expandvars(r"%LOCALAPPDATA%\NovaLauncher\window\uc\DevToolsActivePort"),
                    encoding="utf-8").read().split()[0])


def _rd(s, n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c:
            raise EOFError
        b += c
    return b


def ws_connect(port, path):
    s = socket.create_connection(("127.0.0.1", port), timeout=40)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall(("GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (path, port, key)).encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        buf += s.recv(4096)
    return s


def ws_send(s, text):
    data = text.encode(); hh = bytearray([0x81]); n = len(data)
    if n < 126:
        hh.append(0x80 | n)
    elif n < 65536:
        hh.append(0x80 | 126); hh += struct.pack(">H", n)
    else:
        hh.append(0x80 | 127); hh += struct.pack(">Q", n)
    mask = os.urandom(4); hh += mask
    s.sendall(bytes(hh) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


def ws_recv(s):
    hh = _rd(s, 2); ln = hh[1] & 0x7F
    if ln == 126:
        ln = struct.unpack(">H", _rd(s, 2))[0]
    elif ln == 127:
        ln = struct.unpack(">Q", _rd(s, 8))[0]
    mask = _rd(s, 4) if (hh[1] & 0x80) else None
    data = _rd(s, ln)
    if mask:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    return hh[0] & 0x0F, data


class CDP:
    def __init__(self, port, path):
        self.s = ws_connect(port, path); self.id = 0

    def call(self, m, p=None):
        self.id += 1; mid = self.id
        ws_send(self.s, json.dumps({"id": mid, "method": m, "params": p or {}}))
        while True:
            op, data = ws_recv(self.s)
            if op != 1:
                continue
            msg = json.loads(data.decode("utf-8", "replace"))
            if msg.get("id") == mid:
                return msg.get("result", {})

    def eval(self, e):
        r = self.call("Runtime.evaluate", {"expression": e, "awaitPromise": True,
                                          "returnByValue": True, "userGesture": True})
        if r.get("exceptionDetails"):
            return "__ERR__" + json.dumps(r["exceptionDetails"], ensure_ascii=False)[:300]
        return r.get("result", {}).get("value")


tab = None
for x in json.loads(urllib.request.urlopen("http://127.0.0.1:%d/json/list" % DPORT, timeout=4).read()):
    if x.get("type") == "page":
        tab = x; break
cdp = CDP(DPORT, tab["webSocketDebuggerUrl"].split(str(DPORT), 1)[1])
cdp.call("Runtime.enable")
cdp.call("Page.enable")
cdp.call("Page.reload", {"ignoreCache": True})
time.sleep(3.4)


class RECT(ctypes.Structure):
    _fields_ = [("l", wt.LONG), ("t", wt.LONG), ("r", wt.LONG), ("b", wt.LONG)]
class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]
wr = RECT(); u32.GetWindowRect(ctypes.c_void_p(HWND), ctypes.byref(wr))
pt = POINT(0, 0); u32.ClientToScreen(ctypes.c_void_p(HWND), ctypes.byref(pt))
OX, OY = pt.x - wr.l, pt.y - wr.t
WW, WH = wr.r - wr.l, wr.b - wr.t


def shot_window():
    hdc = u32.GetWindowDC(ctypes.c_void_p(HWND))
    mdc = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, WW, WH)
    g32.SelectObject(mdc, bmp)
    u32.PrintWindow(ctypes.c_void_p(HWND), mdc, 3)
    class BMI(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                    ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                    ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]
    bi = BMI(); bi.biSize = 40; bi.biWidth = WW; bi.biHeight = -WH; bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(WW * WH * 4)
    g32.GetDIBits(mdc, bmp, 0, WH, buf, ctypes.byref(bi), 0)
    g32.DeleteObject(bmp); g32.DeleteDC(mdc); u32.ReleaseDC(ctypes.c_void_p(HWND), hdc)
    return Image.frombuffer("RGBA", (WW, WH), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")


def crop_zoom(img, box, scale, name):
    x, y, w, h = box
    X0, Y0 = x + OX, y + OY
    X0 = max(0, X0); Y0 = max(0, Y0)
    c = img.crop((X0, Y0, X0 + w, Y0 + h))
    c = c.resize((int(c.width * scale), int(c.height * scale)), Image.LANCZOS)
    c.save(os.path.join(OUT, name))
    print("saved", name, c.size)


def rects(js):
    return json.loads(cdp.eval(js))


MODE = "standard"
print(cdp.eval("(()=>{S.state.settings.ui_mode='%s';applyLook();return document.body.className})()" % MODE))
time.sleep(1.3)
img = shot_window()
img.save(os.path.join(OUT, "v149_std_page.png"))
r = rects("(()=>{const R=(e)=>{const b=e.getBoundingClientRect();return [Math.round(b.left),Math.round(b.top),Math.round(b.width),Math.round(b.height)]};"
          "return JSON.stringify({rail:R(document.querySelector('.rail')),"
          "img:R(document.querySelector('#railImages')),fld:R(document.querySelector('#railFolders')),"
          "tiles:R(document.querySelector('.grid'))})})()")
print(r)
rr = r["rail"]
crop_zoom(img, (rr[0], max(0, rr[1]), rr[2], min(rr[3], 900)), 2.2, "v149_std_rail.png")

MODE = "advanced"
print(cdp.eval("(()=>{S.state.settings.ui_mode='advanced';S.state.settings.std_theme='goldwhite';applyLook();return document.body.className})()"))
time.sleep(1.3)
img = shot_window()
img.save(os.path.join(OUT, "v149_adv_page.png"))
r = rects("(()=>{const R=(e)=>{const b=e.getBoundingClientRect();return [Math.round(b.left),Math.round(b.top),Math.round(b.width),Math.round(b.height)]};"
          "return JSON.stringify({sw:R(document.querySelector('.advsw i')),"
          "swb:R(document.querySelector('.advsw')),"
          "rail:R(document.querySelector('#advCatRail')),"
          "bar:R(document.querySelector('#advBar')),"
          "sidebar:R(document.querySelector('.rail'))})})()")
print(r)
s = r["swb"]
crop_zoom(img, (s[0] - 6, s[1] - 6, s[2] + 12, s[3] + 12), 8, "v149_sw.png")
rb = r["rail"]
crop_zoom(img, (rb[0], rb[1] - 4, rb[2], rb[3] + 8), 2.2, "v149_rail.png")
bb = r["bar"]
crop_zoom(img, (bb[0], bb[1], bb[2], bb[3]), 2.0, "v149_bar.png")
sb = r["sidebar"]
crop_zoom(img, (sb[0], sb[1], sb[2], min(sb[3], 620)), 2.2, "v149_adv_rail.png")
