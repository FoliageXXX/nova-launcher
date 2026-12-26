"""v148 对齐审计（稳健版）：advanced + standard 两套模式的侧栏/横栏/卡片全量量。"""
import base64, ctypes, io, json, os, socket, struct, sys, time, urllib.request
from ctypes import wintypes as wt
from PIL import Image
from collections import Counter

MODE = sys.argv[1] if len(sys.argv) > 1 else "advanced"
TAG = sys.argv[2] if len(sys.argv) > 2 else "a"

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
            return "__ERR__" + json.dumps(r["exceptionDetails"], ensure_ascii=False)[:400]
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
print(cdp.eval("(()=>{S.state.settings.ui_mode='%s';applyLook();return 'mode=%s body='+document.body.className+' advHidden='+document.querySelector('#advBar').hidden})()" % (MODE, MODE)))
time.sleep(1.8)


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


img = shot_window()
img.save(os.path.join(OUT, "v148_%s_page.png" % TAG))

JS = r"""(()=>{
const R=(el)=>{if(!el)return null;const b=el.getBoundingClientRect();
  return [ +b.left.toFixed(1), +b.top.toFixed(1), +b.width.toFixed(1), +b.height.toFixed(1) ]};
const T=(el)=>{if(!el)return null;const rg=document.createRange();rg.selectNodeContents(el);
  const b=rg.getBoundingClientRect();return [ +b.left.toFixed(1), +b.top.toFixed(1), +b.width.toFixed(1), +b.height.toFixed(1) ]};
const CS=(el,ps)=>getComputedStyle(el,ps||null);
const out=[];
document.querySelectorAll('.rail-label.rail-label-big').forEach((el,i)=>{
  const span=el.querySelector('span'), glyph=el.querySelector('.block-glyph');
  const cs=CS(el);
  out.push({k:'rail'+i, name:el.textContent.trim().slice(0,8), box:R(el), glyph:R(glyph),
    text:T(span||el), lh:cs.lineHeight, fs:cs.fontSize, disp:cs.display, ai:cs.alignItems,
    pad:cs.paddingTop+'/'+cs.paddingBottom, h:cs.height, on:el.classList.contains('on')});
});
document.querySelectorAll('.advstat').forEach((el,i)=>{
  const b=el.querySelector('b'), s=el.querySelector('span');
  out.push({k:'stat'+i, name:(b?b.textContent:'')+'|'+(s?s.textContent:''), box:R(el),
    bt:T(b), st:T(s), pad:CS(el).paddingTop+'/'+CS(el).paddingBottom, fs:CS(el).fontSize});
});
document.querySelectorAll('.advseg button').forEach((el,i)=>{
  out.push({k:'seg'+i, name:el.textContent.trim(), box:R(el), text:T(el), fs:CS(el).fontSize, lh:CS(el).lineHeight});
});
(()=>{const sw=document.querySelector('.advsw');if(!sw)return;const i=sw.querySelector('i');
  const a=CS(i,'::after');
  out.push({k:'sw', name:sw.textContent.trim(), box:R(sw), text:T(sw.querySelector('span')), i:R(i),
    after:{top:a.top,left:a.left,w:a.width,h:a.height,tr:a.transform,br:a.borderRadius},
    iBox:CS(i).width+'x'+CS(i).height, iDisp:CS(i).display, iPos:CS(i).position,
    ov:CS(sw).overflow});
})();
document.querySelectorAll('#catRailInner .crail-chip').forEach((el,i)=>{
  const em=el.querySelector('em');
  out.push({k:'chip'+i, name:el.textContent.trim(), box:R(el), text:T(el),
    em:em?T(em):null, fs:CS(el).fontSize, emFs:em?CS(em).fontSize:null, fw:CS(el).fontWeight,
    emFw:em?CS(em).fontWeight:null, on:el.classList.contains('on')});
});
document.querySelectorAll('.tile').forEach((el,i)=>{
  if(i>3)return;
  const ico=el.querySelector('.tile-ico,.tile-icon,.ti'), nm=el.querySelector('.tile-name'), vr=el.querySelector('.tile-ver');
  out.push({k:'tile'+i, name:(nm?nm.textContent:'').trim().slice(0,8), box:R(el), ico:R(ico),
    text:T(nm), ver:vr?R(vr):null, nmFs:nm?CS(nm).fontSize:null, nmLh:nm?CS(nm).lineHeight:null});
});
[['ghead','.ggroup .ghead'],['brand','.brand-text'],['search','#search'],['status','.statusbar'],['topbar','.topbar']].forEach(([k,sel])=>{
  const el=document.querySelector(sel); if(!el)return;
  out.push({k:k, name:(el.textContent||el.value||'').trim().slice(0,10), box:R(el), text:T(el),
    fs:CS(el).fontSize, lh:CS(el).lineHeight});
});
return JSON.stringify(out);
})()"""

data = json.loads(cdp.eval(JS))


def ink(rect, thr=42):
    if not rect:
        return None
    x, y, w, h = [int(round(v)) for v in rect]
    X0, Y0 = x + OX, y + OY
    if w < 2 or h < 2 or X0 < 0 or Y0 < 0:
        return None
    c = img.crop((X0, Y0, X0 + w, Y0 + h))
    px = c.load()
    cnt = Counter()
    for j in range(c.height):
        for i in range(c.width):
            cnt[px[i, j]] += 1
    bg = cnt.most_common(1)[0][0]
    rows = [sum(1 for i in range(c.width) if max(abs(px[i, j][k] - bg[k]) for k in range(3)) > thr)
            for j in range(c.height)]
    nz = [j for j, v in enumerate(rows) if v >= 1]
    if not nz:
        return None
    return nz[0], c.height - 1 - nz[-1]


print("### MODE =", MODE)
for d in data:
    k = d.get("k", "")
    print("%-7s %-12s box=%s textbox=%s ink=%s fs=%s lh=%s h=%s pad=%s %s" %
          (k, d.get("name", ""), d.get("box"), d.get("text"), ink(d.get("text") or d.get("box")),
           d.get("fs"), d.get("lh"), d.get("h", "-"), d.get("pad", "-"),
           ("glyph=%s on=%s" % (d.get("glyph"), d.get("on"))) if d.get("glyph") else ""))
    for kk in ("em", "bt", "st", "ver", "ico"):
        if d.get(kk):
            print("        %-4s %s ink=%s" % (kk, d[kk], ink(d[kk])))
    if k == "sw":
        print("        i=%s iBox=%s iDisp=%s iPos=%s ov=%s" % (d.get("i"), d.get("iBox"), d.get("iDisp"), d.get("iPos"), d.get("ov")))
        print("        after=%s" % (d.get("after"),))
