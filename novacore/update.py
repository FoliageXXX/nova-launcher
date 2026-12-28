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
import urllib.request
import zipfile

from . import meta, paths

MANIFEST = "update.json"
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000

# 发布页：在线检查更新只认这里，取不到就当没有新版本，绝不影响启动
REPO = "FoliageXXX/nova-launcher"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASE_PAGE = f"https://github.com/{REPO}/releases/latest"
CHECK_TTL = 6 * 3600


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


# ------------------------------------------------------------------ 在线检查更新
def _cache_path() -> str:
    return os.path.join(paths.data_dir(), "update-check.json")


def _read_cache() -> dict:
    try:
        with open(_cache_path(), "r", encoding="utf-8") as fh:
            return json.load(fh) or {}
    except Exception:  # noqa: BLE001
        return {}


def _write_cache(data: dict) -> None:
    try:
        os.makedirs(paths.data_dir(), exist_ok=True)
        with open(_cache_path(), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
    except Exception:  # noqa: BLE001
        pass


def _pick_asset(assets: list) -> dict:
    """优先挑更新包（名字里带 update），没有才退回名字带 Nova 的 zip。

    完整包也带 zip 后缀，但它没有 update.json，装不了；同名排序时取小的那个，
    因为更新包一定比含渲染内核的完整包小。
    """
    zips = [a for a in assets if str(a.get("name") or "").lower().endswith(".zip")]
    if not zips:
        return {}

    def score(a):
        n = str(a.get("name") or "").lower()
        rank = 3 if ("update" in n or "更新" in n) else 2 if "nova" in n else 1
        return (rank, -int(a.get("size") or 0))

    return sorted(zips, key=score, reverse=True)[0]


def check_online(force: bool = False) -> dict:
    """问一次发布页：有没有比当前版本新的包。取不到就返回错误，不抛异常。"""
    cached = _read_cache()
    now = int(time.time())
    if not force and cached and now - int(cached.get("checked_at") or 0) < CHECK_TTL:
        out = dict(cached)
        out["cached"] = True
        return out
    req = urllib.request.Request(API_LATEST, headers={
        "User-Agent": "Nova-Launcher-Updater",
        "Accept": "application/vnd.github+json",
    })
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": "连不上更新服务：%s" % exc,
            "current": meta.VERSION,
            "page": RELEASE_PAGE,
            "checked_at": now,
        }
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    latest = "".join(ch for ch in tag.lstrip("vV") if ch.isdigit() or ch == ".")
    asset = _pick_asset(data.get("assets") or [])
    res = {
        "ok": True,
        "current": meta.VERSION,
        "latest": latest or tag,
        "newer": bool(latest) and meta.version_tuple(latest) > meta.version_tuple(meta.VERSION),
        "notes": str(data.get("body") or "").strip()[:2000],
        "page": str(data.get("html_url") or RELEASE_PAGE),
        "published": str(data.get("published_at") or ""),
        "asset": {
            "name": str(asset.get("name") or ""),
            "size": int(asset.get("size") or 0),
            "url": str(asset.get("browser_download_url") or ""),
        } if asset else {},
        "checked_at": now,
        "cached": False,
    }
    _write_cache(res)
    return res


def fetch(url: str) -> dict:
    """把发布页上的更新包下到暂存区，然后按离线包同样的流程安装。"""
    url = (url or "").strip()
    if not url.lower().startswith("https://"):
        return {"ok": False, "error": "只接受 https 下载地址"}
    os.makedirs(paths.update_dir(), exist_ok=True)
    name = url.split("?")[0].rstrip("/").split("/")[-1] or "nova-update.zip"
    if not name.lower().endswith(".zip"):
        name += ".zip"
    dest = os.path.join(paths.update_dir(), name)
    req = urllib.request.Request(url, headers={"User-Agent": "Nova-Launcher-Updater"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as out:
            shutil.copyfileobj(r, out, 1024 * 256)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "下载失败：%s" % exc}
    info = inspect(dest)
    if not info.get("ok"):
        return info
    return apply(dest)
