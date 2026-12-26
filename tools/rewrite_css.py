"""把 style.css 从"实时模糊 + 多层渐变阴影"改成"预烘焙贴图"版本。

改动点：
1) 删掉所有 backdrop-filter（大面积实时模糊是 GPU 飙升与滚动掉帧的主因）
2) .tile / .tile:hover 改成贴图，删掉 ::before / ::after 两个伪元素层
3) 删掉磁贴入场动画（269 个元素同时动）与图标 filter: drop-shadow（269 个离屏滤镜）
4) 玻璃主题的磁贴换灰白贴图
5) 面板（.rail/.main）去掉模糊后提高自身不透明度，仍呈现磨砂质感
"""
from __future__ import annotations

import os
import re

CSS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "style.css")


def read() -> str:
    with open(CSS, "r", encoding="utf-8") as f:
        return f.read()


def write(s: str) -> None:
    with open(CSS, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def find_block(css: str, selector: str) -> tuple[int, int] | None:
    """返回 selector 那条规则 { ... } 的起止（含大括号）。"""
    pat = re.compile(r"(^|\n)" + re.escape(selector) + r"\s*\{")
    m = pat.search(css)
    if not m:
        return None
    start = m.start() + (1 if m.group(1) else 0)
    i = css.index("{", start)
    depth = 0
    j = i
    while j < len(css):
        if css[j] == "{":
            depth += 1
        elif css[j] == "}":
            depth -= 1
            if depth == 0:
                return start, j + 1
        j += 1
    return None


def replace_block(css: str, selector: str, new: str) -> str:
    span = find_block(css, selector)
    if not span:
        print("  ! not found:", selector)
        return css
    return css[: span[0]] + new + css[span[1]:]


def drop_block(css: str, selector: str) -> str:
    span = find_block(css, selector)
    if not span:
        print("  ! not found:", selector)
        return css
    # 一并吃掉后面的换行，避免留下空洞
    end = span[1]
    while end < len(css) and css[end] == "\n":
        end += 1
    return css[: span[0]] + css[end:]


def main() -> None:
    css = read()

    # ① 干掉所有实时模糊
    before = css.count("backdrop-filter")
    css = re.sub(r"[ \t]*(-webkit-)?backdrop-filter:[^;\n]*;\n", "", css)
    print("removed backdrop-filter decls:", before - css.count("backdrop-filter"))

    # ② 磁贴本体：一张贴图
    tile = """.tile {
  position: relative; display: flex; flex-direction: column; align-items: center;
  padding: 21px 13px 15px; text-align: center;
  border-radius: 25px;
  /* 玻璃本体是一张预烘焙贴图：镜面白边、冷灰唇线、底边暗边、斜向反光、微量噪点全部烘进像素里。
     运行时每个磁贴只剩一次贴图绘制，不再有 7 层渐变 + 12 层阴影 + 2 个伪元素，
     滚动时不再逐帧重新光栅化——这是"打开就卡、显卡飙升"的根因 */
  background: url("tile-dawn.png") center / 100% 100% no-repeat;
  border: 0;
  /* 只留一道很轻的落地投影，重量感已经烘进贴图 */
  box-shadow: 0 10px 16px -13px rgba(16, 30, 50, 0.42);
  cursor: pointer; outline: none;
  transition: transform 0.22s var(--ease), box-shadow 0.22s var(--ease);
}"""
    css = replace_block(css, ".tile", tile)

    # ③ 两个伪元素层全部删掉
    css = drop_block(css, ".tile::before")
    css = drop_block(css, ".tile::after")
    css = re.sub(r"\n?\.tile:hover::before[^\n]*\n", "\n", css)
    css = re.sub(r"\n?\.tile:hover::after[^\n]*\n", "\n", css)

    # ④ hover：换成更亮的同款贴图（不再起 backdrop-filter）
    hover = """.tile:hover {
  transform: translateY(-3px);
  background-image: url("tile-dawn-hi.png");
  box-shadow: 0 20px 28px -15px rgba(16, 30, 50, 0.46);
}"""
    css = replace_block(css, ".tile:hover", hover)

    # ⑤ focused / active 简化
    css = replace_block(css, ".tile.focused", """.tile.focused {
  box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.9), 0 0 0 5px rgba(46, 196, 182, 0.30),
    0 16px 24px -14px rgba(16, 30, 50, 0.42);
}""")

    # ⑥ 图标不再做实时投影，只用位移
    icon = """.tile-icon {
  display: block; width: 50px; height: 50px; object-fit: contain;
  margin-bottom: 11px; border-radius: 12px;
  transition: transform 0.22s var(--ease);
}"""
    css = replace_block(css, ".tile-icon", icon)
    css = replace_block(css, ".tile:hover .tile-icon", ".tile:hover .tile-icon { transform: scale(1.045); }")

    # ⑦ 去掉磁贴入场动画（269 个元素同时播）
    css = re.sub(r"[ \t]*animation: tile-in[^\n]*\n", "", css)
    css = drop_block(css, "@keyframes tile-in")
    css = re.sub(r"\n?body\.anim-off \.tile \{[^}]*\}\n", "\n", css)
    css = re.sub(r"\n?html\.anim-off \.tile \{[^}]*\}\n", "\n", css)

    # ⑧ 玻璃主题的磁贴 = 灰白贴图
    css = replace_block(css, "body.theme-glass .tile", """body.theme-glass .tile {
  background-image: url("tile-glass.png");
  box-shadow: 0 10px 16px -13px rgba(24, 30, 40, 0.38);
}""")
    css = replace_block(css, "body.theme-glass .tile:hover", """body.theme-glass .tile:hover {
  background-image: url("tile-glass-hi.png");
  box-shadow: 0 20px 28px -15px rgba(24, 30, 40, 0.42);
}""")

    # ⑨ 背景光斑停止永久漂移（静止时也一直在合成）
    css = re.sub(r"\n?  animation: drift-[ab][^\n]*\n", "\n", css)

    # ⑩ 去掉模糊后的面板基底：靠自身不透明度 + 柔光冒充磨砂
    css += """

/* ================================================================
   性能版面板基底
   实时 backdrop-filter 全部移除后，玻璃板的"磨砂"由「自身半透明 + 大面柔光」承担：
   背景本身是极柔的渐变，视觉上等价于被模糊过的壁纸，但零实时模糊成本。
   ================================================================ */
.main {
  background:
    radial-gradient(620px 350px at 2% -8%, rgba(118, 202, 255, 0.18), rgba(118, 202, 255, 0) 68%),
    radial-gradient(560px 370px at 100% -4%, rgba(255, 184, 142, 0.14), rgba(255, 184, 142, 0) 66%),
    radial-gradient(780px 470px at 70% 106%, rgba(96, 236, 198, 0.11), rgba(96, 236, 198, 0) 70%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.64), rgba(255, 255, 255, 0.18) 180px),
    linear-gradient(158deg, rgba(253, 255, 255, 0.68), rgba(238, 246, 255, 0.50) 52%, rgba(249, 253, 255, 0.62));
}
.rail {
  background:
    radial-gradient(300px 240px at 0% -4%, rgba(118, 202, 255, 0.15), rgba(118, 202, 255, 0) 70%),
    radial-gradient(280px 260px at 102% 104%, rgba(126, 236, 206, 0.11), rgba(126, 236, 206, 0) 70%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.62), rgba(255, 255, 255, 0.16) 180px),
    linear-gradient(158deg, rgba(253, 255, 255, 0.64), rgba(236, 245, 254, 0.46) 52%, rgba(247, 252, 255, 0.58));
}
body.theme-glass .main {
  background:
    radial-gradient(1200px 620px at 50% -10%, rgba(255, 255, 255, 0.66), rgba(255, 255, 255, 0) 64%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.64), rgba(255, 255, 255, 0.18) 180px),
    linear-gradient(158deg, rgba(252, 253, 255, 0.70), rgba(230, 234, 240, 0.52) 52%, rgba(247, 249, 252, 0.62));
}
body.theme-glass .rail {
  background:
    radial-gradient(900px 520px at 8% -10%, rgba(255, 255, 255, 0.58), rgba(255, 255, 255, 0) 62%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.62), rgba(255, 255, 255, 0.16) 180px),
    linear-gradient(158deg, rgba(252, 253, 255, 0.66), rgba(228, 232, 239, 0.50) 52%, rgba(246, 248, 251, 0.60));
}
/* 面板顶部那道大面柔光本来就贵，缩一档半径 */
.rail, .main {
  box-shadow:
    inset 0 1.8px 0 rgba(255, 255, 255, 1),
    inset 1.4px 0 0 rgba(255, 255, 255, 0.66),
    inset 0 -2px 0 rgba(104, 130, 166, 0.34),
    inset -1.6px 0 0 rgba(104, 130, 166, 0.22),
    inset 0 0 0 1px rgba(255, 255, 255, 0.42),
    0 2px 4px rgba(18, 34, 58, 0.06),
    0 26px 56px -30px rgba(18, 34, 58, 0.42);
}
"""
    write(css)
    print("style.css bytes:", os.path.getsize(CSS))
    print("backdrop-filter left:", css.count("backdrop-filter"))
    print("blur( left:", css.count("blur("))


if __name__ == "__main__":
    main()
