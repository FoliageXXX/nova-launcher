"""作者侧：把 dist\\Nova 打成可导入的更新包。

用法：
    python tools/make_update.py --version 1.1.1 --notes "修复盘符点击" 
    python tools/make_update.py --version 1.1.1 --src dist\\Nova --out ..\\Nova更新-1.1.1.zip

产物是 zip，根目录含 update.json + Nova.exe + _internal/，朋友在「设置 → 关于与更新」里选中即可安装。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novacore import meta  # noqa: E402


def build(src: str, version: str, notes: str, out: str) -> str:
    src = os.path.abspath(src)
    exe = os.path.join(src, "Nova.exe")
    internal = os.path.join(src, "_internal")
    if not os.path.isfile(exe) or not os.path.isdir(internal):
        raise SystemExit("源目录里没有 Nova.exe 或 _internal：%s" % src)
    manifest = {
        "app": meta.APP_ID,
        "version": version,
        "channel": meta.CHANNEL,
        "notes": notes,
        "built": meta.build_stamp(),
    }
    tmp = out + ".part"
    count = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("update.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for base, _dirs, files in os.walk(src):
            for name in files:
                full = os.path.join(base, name)
                rel = os.path.relpath(full, src).replace("\\", "/")
                zf.write(full, rel)
                count += 1
    os.replace(tmp, out)
    return "%s (%d 个文件, %.1f MB)" % (out, count, os.path.getsize(out) / 1048576)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--notes", default="")
    ap.add_argument("--src", default=os.path.join(ROOT, "dist", "Nova"))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = a.out or os.path.join(os.path.dirname(ROOT), "Nova更新-%s.zip" % a.version)
    print(build(a.src, a.version, a.notes, out))


if __name__ == "__main__":
    main()
