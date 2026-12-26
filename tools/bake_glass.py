"""把玻璃磁贴预烘焙成 PNG 贴图（SDF 版）。

为什么要烘焙：一块"玻璃"用 CSS 表达需要 7 层渐变 + 12 层阴影 + 2 个伪元素，
269 个磁贴滚动时全都要重新光栅化，这是掉帧的主因。烘焙成一张带 alpha 的贴图后，
每个磁贴只剩"贴一张图"，绘制成本降一个数量级，观感几乎不变。

用解析距离场(sdf)而不是 PIL 腐蚀，边缘的白边/唇线/底部暗边才能精确到亚像素。
"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

W, H = 510, 390          # 磁贴约 170x130 CSS，3x 出图
RADIUS = 66              # 22px CSS × 3

# 竖向主体渐变：上近白 → 中段冷蓝灰（要有灰，不能像白纸）→ 底部回亮
DAWN = [
    (0.00, 253, 254, 255, 244),
    (0.09, 240, 246, 254, 240),
    (0.20, 216, 229, 245, 238),
    (0.34, 179, 198, 224, 240),
    (0.50, 164, 186, 214, 242),
    (0.64, 176, 195, 221, 240),
    (0.80, 199, 216, 238, 238),
    (0.93, 228, 239, 251, 238),
    (1.00, 244, 250, 255, 242),
]
GLASS = [
    (0.00, 253, 254, 255, 246),
    (0.09, 246, 248, 252, 240),
    (0.20, 231, 235, 242, 240),
    (0.34, 199, 206, 217, 242),
    (0.50, 186, 193, 206, 244),
    (0.64, 196, 203, 214, 242),
    (0.80, 214, 220, 230, 240),
    (0.93, 237, 242, 249, 240),
    (1.00, 250, 252, 255, 244),
]


def sdf() -> np.ndarray:
    """圆角矩形的有符号距离场，内部为负。"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    px = xx - (W - 1) / 2.0
    py = yy - (H - 1) / 2.0
    hx = W / 2.0 - 1.0 - RADIUS
    hy = H / 2.0 - 1.0 - RADIUS
    qx = np.abs(px) - hx
    qy = np.abs(py) - hy
    ax = np.maximum(qx, 0.0)
    ay = np.maximum(qy, 0.0)
    return np.sqrt(ax * ax + ay * ay) + np.minimum(np.maximum(qx, qy), 0.0) - RADIUS


def ramp(lo: float, hi: float, v: float) -> float:
    if hi == lo:
        return 1.0 if v >= hi else 0.0
    return float(np.clip((v - lo) / (hi - lo), 0.0, 1.0))


def bake(stops, tint, hi: bool, path: str) -> None:
    d = sdf()                                   # 负=内部
    cover = np.clip(0.5 - d, 0.0, 1.0)          # 1px 抗锯齿
    inside = np.clip(-d, 0.0, None)             # 距边界的像素深度

    ys = np.linspace(0, 1, H)[:, None]          # (H,1)
    xs = np.linspace(-1, 1, W)[None, :]         # (1,W)

    # ① 主体渐变（带极轻横向起伏，避免条带感）
    pos = np.array([s[0] for s in stops])
    fields = []
    for c in range(4):
        vals = np.array([s[c + 1] for s in stops], dtype=float)
        tilt = 3.5 if c < 3 else 0.0
        fields.append(np.clip(np.interp(ys, pos, vals) + tilt * xs, 0, 255))  # (H,W)
    rgb = np.dstack([fields[0], fields[1], fields[2]])
    body_a = fields[3]

    if hi:                                       # hover 版：整体提亮
        rgb = np.clip(rgb + 10, 0, 255)
        body_a = np.clip(body_a + 4, 0, 255)

    # ② 斜向反光（烘焙进贴图，不再用伪元素）
    diag = (xs * 0.30 + 0.5) * 0.62 + ys * 0.38
    sheen = np.clip(1.0 - np.abs(diag - 0.52) / 0.26, 0, 1) ** 1.6
    sheen *= 0.50 if hi else 0.38
    rgb = rgb * (1 - sheen[..., None]) + 255 * sheen[..., None]

    # ③ 左上角柔光
    yy = np.repeat(np.arange(H, dtype=float)[:, None], W, axis=1)
    gl = np.clip(1.0 - np.hypot((xs + 1) * W * 0.5 - W * 0.10, yy - H * 0.04) / (W * 0.62), 0, 1) ** 2
    gl *= 0.26
    rgb = rgb * (1 - gl[..., None]) + 255 * gl[..., None]

    alpha = body_a / 255.0 * cover

    # ④ 顶部镜面白边：2.6px，沿着上边缘走，左右渐弱
    top_side = np.clip(1.0 - ys / 0.42, 0, 1) ** 1.3        # 只有上半圈吃这道光
    rim = np.clip(1.0 - inside / 3.0, 0, 1) ** 1.1 * top_side * (1.0 if hi else 0.92)
    rgb = rgb * (1 - rim[..., None]) + 255 * rim[..., None]

    # ⑤ 白边下方冷灰"唇线"：3~8px，玻璃厚度的关键
    lip = np.clip(1.0 - np.abs(inside - 5.2) / 3.2, 0, 1)
    lip *= np.clip(1.0 - ys / 0.55, 0, 1) ** 1.1
    lip_a = lip * 0.56
    rgb = rgb * (1 - lip_a[..., None]) + np.array(tint, dtype=float) * lip_a[..., None]
    alpha = np.maximum(alpha, np.clip(lip_a * 1.1, 0, 1) * cover)

    # ⑥ 底边暗边 + 内侧一道反光：底部的重量
    bot = np.clip(1.0 - inside / 4.0, 0, 1) ** 1.2 * np.clip((ys - 0.55) / 0.45, 0, 1) ** 1.4
    bot_a = bot * 0.74
    rgb = rgb * (1 - bot_a[..., None]) + np.array(tint, dtype=float) * 0.78 * bot_a[..., None]

    refl = np.clip(1.0 - np.abs(inside - 11.0) / 5.0, 0, 1) * np.clip((ys - 0.62) / 0.38, 0, 1) ** 1.5
    refl_a = refl * 0.34
    rgb = rgb * (1 - refl_a[..., None]) + 255 * refl_a[..., None]

    # ⑦ 极淡噪点，消条带
    noise = np.random.default_rng(11).normal(0, 1.5, (H, W, 1))
    rgb = np.clip(rgb + noise, 0, 255)

    img = Image.fromarray(np.dstack([rgb, alpha * 255]).astype(np.uint8), "RGBA")
    img.save(path, optimize=True)
    print("wrote", os.path.basename(path), os.path.getsize(path) // 1024, "KB")


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    bake(DAWN, (96, 124, 162), False, os.path.join(OUT, "tile-dawn.png"))
    bake(DAWN, (96, 124, 162), True, os.path.join(OUT, "tile-dawn-hi.png"))
    bake(GLASS, (92, 100, 112), False, os.path.join(OUT, "tile-glass.png"))
    bake(GLASS, (92, 100, 112), True, os.path.join(OUT, "tile-glass-hi.png"))


if __name__ == "__main__":
    main()
