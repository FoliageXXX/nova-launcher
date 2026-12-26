"""作者侧：签发 Nova 高级版授权码。

用法：
    python tools/gen_code.py "张三"
    python tools/gen_code.py "某某工作室" --out codes.txt

码不绑机器、不联网校验，激活后长期有效。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from novacore.license import make_code  # noqa: E402


def main(argv):
    if len(argv) < 2:
        print("用法: python tools/gen_code.py <授权名> [--out 文件]")
        return 2
    name = argv[1]
    out = ""
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    code = make_code(name)
    line = "%s\t%s" % (name, code)
    print(line)
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
