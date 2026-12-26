"""Nova 图标 v2：白瓷底 + 哑光石墨圆环 + 青色信号点。"""
import io
import struct
from PIL import Image, ImageDraw, ImageFilter

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets") + os.sep
WEB = os.path.join(ROOT, "web") + os.sep
SS = 8
N_EXP = 4.2


def vgrad(S, c1, c2, power=1.0):
    img = Image.new("RGB", (1, S))
    px = img.load()
    for i in range(S):
        t = (i / (S - 1)) ** power
        px[0, i] = tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3))
    return img.resize((S, S), Image.BICUBIC)


def squircle(S, inset):
    a = S / 2 - S * inset
    cx = cy = S / 2
    m = Image.new("L", (S, S), 0)
    px = m.load()
    for y in range(S):
        ny = abs((y + 0.5 - cy) / a) ** N_EXP
        if ny > 1:
            continue
        row = px
        for x in range(S):
            if abs((x + 0.5 - cx) / a) ** N_EXP + ny <= 1.0:
                row[x, y] = 255
    return m


def annulus(S, r, w):
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    d.ellipse([S / 2 - r - w / 2, S / 2 - r - w / 2, S / 2 + r + w / 2, S / 2 + r + w / 2], fill=255)
    d.ellipse([S / 2 - r + w / 2, S / 2 - r + w / 2, S / 2 + r - w / 2, S / 2 + r - w / 2], fill=0)
    return m


def build(size):
    S = size * SS
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sq = squircle(S, 0.055)

    # 落地阴影（小尺寸不画，避免变成灰边）
    if size > 48:
        sh = sq.filter(ImageFilter.GaussianBlur(S * 0.016)).point(lambda v: int(v * 0.16))
    else:
        sh = Image.new('L', (S, S), 0)
    shl = Image.new("RGBA", (S, S), (40, 56, 86, 255))
    shl.putalpha(sh)
    c.alpha_composite(shl, (0, int(S * 0.010)))

    # 白瓷底
    body = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    body.paste(vgrad(S, (255, 255, 255), (228, 236, 246), 1.15), (0, 0))
    # 顶部柔光（无斜切）
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([-S * 0.3, -S * 0.62, S * 1.3, S * 0.42], fill=(255, 255, 255, 160))
    body.alpha_composite(glow.filter(ImageFilter.GaussianBlur(S * 0.10)))
    # 底部内阴影
    inset = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(inset).ellipse([-S * 0.2, S * 0.78, S * 1.2, S * 1.42], fill=(64, 84, 118, 60))
    inset = inset.filter(ImageFilter.GaussianBlur(S * 0.07))
    inset.putalpha(Image.composite(inset.getchannel("A"), Image.new("L", (S, S), 0), sq))
    body.alpha_composite(inset)
    body.putalpha(sq)
    c.alpha_composite(body)

    # 1px 描边（按最终像素宽度计算，保证 16px 也看得见）+ 顶部内高光
    k = 17  # 8 倍超采样下 ≈ 1px 成品描边
    outline = sq.filter(ImageFilter.MaxFilter(k))
    ed = Image.new("L", (S, S), 0)
    ep, op_, sp = ed.load(), outline.load(), sq.load()
    for y in range(S):
        for x in range(S):
            if op_[x, y] and not sp[x, y]:
                ep[x, y] = 255
    alpha_edge = 0.24 if size <= 24 else (0.15 if size <= 48 else 0.11)
    edge = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    edge.paste(Image.new("RGB", (S, S), (17, 25, 39)), (0, 0), ed.point(lambda v: int(v * alpha_edge)))
    c.alpha_composite(edge)

    small = size < 32
    cx = cy = S / 2

    r_out = S * (0.264 if small else 0.262)
    w_out = S * (0.070 if small else 0.040)

    # 环体
    rm = annulus(S, r_out, w_out)
    body_ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    body_ring.paste(vgrad(S, (66, 75, 89), (30, 37, 49), 0.85), (0, 0))
    body_ring.putalpha(rm)
    c.alpha_composite(body_ring)

    # 环的内外细边：外侧压暗、内侧提亮（做出哑光金属的转折）
    d = ImageDraw.Draw(c)
    d.ellipse([cx - r_out - w_out / 2, cy - r_out - w_out / 2,
               cx + r_out + w_out / 2, cy + r_out + w_out / 2],
              outline=(22, 28, 38, 120), width=max(1, int(S * 0.0035)))
    d.ellipse([cx - r_out + w_out / 2, cy - r_out + w_out / 2,
               cx + r_out - w_out / 2, cy + r_out - w_out / 2],
              outline=(255, 255, 255, 46), width=max(1, int(S * 0.0035)))

    # 顶部一段柔和反光（沿环渐变，不做硬切）
    hm = annulus(S, r_out, w_out * 0.42)
    grad = Image.new("L", (S, S), 0)
    gp = grad.load()
    for y in range(S):
        t = max(0.0, 1 - (y / (S * 0.62)))
        v = int(150 * t * t)
        for x in range(S):
            gp[x, y] = v
    a = Image.composite(hm, Image.new("L", (S, S), 0), hm)
    a = Image.composite(a, Image.new("L", (S, S), 0), Image.new("L", (S, S), 255))
    m = Image.new("L", (S, S), 0)
    am, gm = a.load(), gp
    mm = m.load()
    for y in range(S):
        for x in range(S):
            if am[x, y]:
                mm[x, y] = min(255, gm[x, y])
    hi = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hi.paste(Image.new("RGB", (S, S), (255, 255, 255)), (0, 0), m.point(lambda v: int(v * 0.34)))
    c.alpha_composite(hi.filter(ImageFilter.GaussianBlur(S * 0.004)))

    if not small:
        r_in = S * 0.136
        w_in = S * 0.0095
        im_ = annulus(S, r_in, w_in)
        ir = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ir.paste(vgrad(S, (186, 196, 212), (212, 220, 232)), (0, 0))
        ir.putalpha(im_)
        c.alpha_composite(ir)

    # 青色点，压在环中心线上
    r_dot = S * (0.046 if small else 0.030)
    dx, dy = cx, cy - r_out
    dot = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dot)
    dd.ellipse([dx - r_dot, dy - r_dot, dx + r_dot, dy + r_dot], fill=(24, 182, 165, 255))
    dd.ellipse([dx - r_dot, dy - r_dot * 0.1, dx + r_dot, dy + r_dot], fill=(14, 146, 133, 255))
    c.alpha_composite(dot)
    spec = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(spec).ellipse(
        [dx - r_dot * 0.42, dy - r_dot * 0.56, dx + r_dot * 0.10, dy - r_dot * 0.06],
        fill=(255, 255, 255, 110))
    c.alpha_composite(spec.filter(ImageFilter.GaussianBlur(S * 0.0025)))

    return c.resize((size, size), Image.LANCZOS)


sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
imgs = {s: build(s) for s in sizes}

build(1024).save(ASSETS + "nova.png")


def write_ico(path, items):
    items = sorted(items, key=lambda kv: -kv[0])
    n = len(items)
    head = struct.pack("<HHH", 0, 1, n)
    ent, pay, off = b"", b"", 6 + 16 * n
    for s, im in items:
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        data = buf.getvalue()
        pay += data
        w = 0 if s >= 256 else s
        ent += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(data), off)
        off += len(data)
    open(path, "wb").write(head + ent + pay)


write_ico(ASSETS + "nova.ico", list(imgs.items()))
write_ico(WEB + "favicon.ico", list(imgs.items()))
print("ok")
