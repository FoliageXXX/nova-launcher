"""Filesystem layout for Nova."""
from __future__ import annotations

import os
import sys

APP_NAME = "Nova"
APP_TITLE = "Nova 启动器"
if getattr(sys, "frozen", False):  # PyInstaller bundle
    ROOT = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(ROOT, "web")


def data_dir() -> str:
    # NOVA_DATA_DIR 只给测试/便携场景用：让一份程序跑在自己独立的数据目录上
    env = os.environ.get("NOVA_DATA_DIR")
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    d = os.path.join(base, "NovaLauncher")
    os.makedirs(d, exist_ok=True)
    return d


def app_dir() -> str:
    """程序自己所在的目录（打包后就是 Nova.exe 那一层）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return ROOT


def update_dir() -> str:
    d = os.path.join(data_dir(), "update")
    os.makedirs(d, exist_ok=True)
    return d


def icon_dir() -> str:
    d = os.path.join(data_dir(), "icons")
    os.makedirs(d, exist_ok=True)
    return d


def cache_path() -> str:
    return os.path.join(data_dir(), "apps.json")


def state_path() -> str:
    return os.path.join(data_dir(), "state.json")


def instance_path() -> str:
    return os.path.join(data_dir(), "instance.json")


def log_path() -> str:
    return os.path.join(data_dir(), "nova.log")


def edge_profile_dir() -> str:
    d = os.path.join(data_dir(), "window")
    os.makedirs(d, exist_ok=True)
    return d
