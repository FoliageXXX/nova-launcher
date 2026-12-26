"""Product identity: 版本号、通道名。发更新前把 VERSION 改掉再打包。"""
from __future__ import annotations

import os
import sys
import time

APP_ID = "nova"
TITLE = "Nova 启动器"
VERSION = "1.2.4"
CHANNEL = "stable"


def build_stamp() -> str:
    """构建时间取可执行文件（或源码）的修改时间，不写死，也不依赖打包脚本。"""
    try:
        if getattr(sys, "frozen", False):
            target = os.path.abspath(sys.executable)
        else:
            target = os.path.abspath(__file__)
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(target)))
    except OSError:
        return ""


def version_tuple(value: str) -> tuple:
    out = []
    for chunk in str(value or "").replace("-", ".").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        out.append(int(digits) if digits else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out[:4])
