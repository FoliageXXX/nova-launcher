"""更新包：作者打一个 zip 发给朋友，程序里选中它就能覆盖安装并自动重启。

包结构（两种都认）：
    update.json          # {"app":"nova","version":"1.1.1","notes":"..."}
    Nova.exe
    _internal/...
或外面裹一层文件夹：
    Nova启动器-便携版/update.json ...

流程：校验 → 解到数据目录下的暂存区 → 写一个 updater.bat → 拉起它 → 本程序退出。
updater.bat 等 Nova.exe 真正退出后再 robocopy /E 覆盖程序目录，然后重新启动。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import zipfile

from . import meta, paths

MANIFEST = "update.json"
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000


def _prefix_of(names) -> str:
    """更新包可能把整个文件夹压进去：是单一顶层目录就返回 "目录/" 前缀。"""
    tops = {n.split("/")[0] for n in names if n}
    tier = [n for n in names if n.count("/") >= 1]
    if len(tops) == 1 and tier:
        return next(iter(tops)) + "/"
    return ""


def _read_manifest(zf: zipfile.ZipFile, prefix: str) -> dict:
    with zf.open(prefix + MANIFEST) as fh:
        raw = fh.read(64 * 1024)
    return json.loads(raw.decode("utf-8-sig"))


def inspect(path: str) -> dict:
    """只看不动：读出包里的版本与说明，判断能不能装。"""
    path = (path or "").strip().strip('"')
    if not path:
        return {"ok": False, "error": "没有选择更新包"}
    if not os.path.isfile(path):
        return {"ok": False, "error": "找不到该文件"}
    if not path.lower().endswith(".zip"):
        return {"ok": False, "error": "更新包应是 .zip 文件"}
    try:
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if not n.endswith("/")]
            prefix = _prefix_of(names)
            if prefix + MANIFEST not in names:
                return {"ok": False, "error": "这不是 Nova 更新包（缺少 update.json）"}
            manifest = _read_manifest(zf, prefix)
            has_exe = (prefix + "Nova.exe") in names
            has_internal = any(n.startswith(prefix + "_internal/") for n in names)
            if not has_exe or not has_internal:
                return {"ok": False, "error": "更新包不完整（缺少 Nova.exe 或 _internal）"}
            total = sum(i.file_size for i in zf.infolist())
    except zipfile.BadZipFile:
        return {"ok": False, "error": "文件损坏或不是 zip"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "读取失败：%s" % exc}

    if str(manifest.get("app") or meta.APP_ID).lower() not in (meta.APP_ID, ""):
        return {"ok": False, "error": "更新包属于其它程序"}
    version = str(manifest.get("version") or "").strip()
    if not version:
        return {"ok": False, "error": "更新包没有写版本号"}
    newer = meta.version_tuple(version) > meta.version_tuple(meta.VERSION)
    same = meta.version_tuple(version) == meta.version_tuple(meta.VERSION)
    return {
        "ok": True,
        "path": path,
        "version": version,
        "notes": str(manifest.get("notes") or "").strip(),
        "size": total,
        "current": meta.VERSION,
        "newer": newer,
        "same": same,
        "prefix": prefix,
    }


def _writable(folder: str) -> bool:
    probe = os.path.join(folder, ".nova_write_test")
    try:
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


_UPDATER = r"""@echo off
setlocal
set "SRC=%~1"
set "DST=%~2"
set "LOG=%~3"
set "PID=%~4"
set "SYS=%SystemRoot%\System32"
echo [update] src=%SRC% >> "%LOG%"
echo [update] dst=%DST% >> "%LOG%"
echo [update] pid=%PID% >> "%LOG%"
set /a N=0
:wait
"%SYS%\tasklist.exe" /FI "PID eq %PID%" /NH > "%LOG%.pid" 2>nul
"%SYS%\find.exe" "%PID%" "%LOG%.pid" >nul
if errorlevel 1 goto copy
set /a N+=1
if %N% GEQ 80 goto copy
"%SYS%\ping.exe" -n 2 127.0.0.1 >nul
goto wait
:copy
echo [update] copying >> "%LOG%"
"%SYS%\robocopy.exe" "%SRC%" "%DST%" /E /R:6 /W:2 /XF update.json /NFL /NDL /NJH /NJS /NP >> "%LOG%" 2>&1
echo [update] robocopy exit=%ERRORLEVEL% >> "%LOG%"
start "" "%DST%\Nova.exe"
echo [update] relaunched >> "%LOG%"
"%SYS%\ping.exe" -n 2 127.0.0.1 >nul
(goto) 2>nul & del "%~f0"
"""


def apply(path: str) -> dict:
    """校验并落地：解包到暂存区，拉起替换脚本，调用方负责随后退出程序。"""
    info = inspect(path)
    if not info.get("ok"):
        return info
    app_dir = paths.app_dir()
    if not _writable(app_dir):
        return {"ok": False, "error": "程序目录不可写，请把 Nova 放到有权限的位置再更新"}

    stamp = time.strftime("%Y%m%d-%H%M%S")
    work = os.path.join(paths.update_dir(), "pkg-%s-%s" % (info["version"], stamp))
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    try:
        with zipfile.ZipFile(info["path"]) as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                name = member.filename
                if info["prefix"] and name.startswith(info["prefix"]):
                    name = name[len(info["prefix"]):]
                if not name or name.startswith("..") or ":" in name.replace(":", "", 1):
                    continue
                dest = os.path.normpath(os.path.join(work, name))
                if not dest.startswith(os.path.normpath(work)):
                    continue
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with zf.open(member) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 256)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "解包失败：%s" % exc}

    bat = os.path.join(paths.update_dir(), "updater-%s.bat" % stamp)
    log = os.path.join(paths.update_dir(), "updater-%s.log" % stamp)
    with open(bat, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write(_UPDATER)
    try:
        subprocess.Popen(
            ["cmd", "/c", bat, work, app_dir, log, str(os.getpid())],
            cwd=os.path.dirname(bat),
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "无法启动更新脚本：%s" % exc}
    return {
        "ok": True,
        "version": info["version"],
        "notes": info.get("notes") or "",
        "staged": work,
        "log": log,
        "app_dir": app_dir,
    }
