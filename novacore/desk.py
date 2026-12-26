"""桌面快捷方式：统计与一键清理。

桌面上那一堆 .lnk 基本都是「已装软件的副本」，Nova 里已经有了，删掉不影响启动。
清理走的是系统回收站（SHFileOperationW + FOF_ALLOWUNDO），随时能还原，
所以这里不做二次备份。只碰 .lnk：桌面上的文件、文件夹、文档、.url 网页链接一律不动。
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

CSIDL_DESKTOPDIRECTORY = 0x0010
CSIDL_COMMON_DESKTOPDIRECTORY = 0x0019

FO_DELETE = 3
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400

# 桌面上的「系统图标」（此电脑、回收站之类）不是 .lnk 文件，天然落在统计之外；
# 这几个名字是 Windows 自己生成的桌面配置快捷方式，删了会被系统重建，顺手跳过。
_SKIP_NAMES = {"desktop.ini"}


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


def _shell_folder(csidl: int) -> str:
    buf = ctypes.create_unicode_buffer(1024)
    try:
        ok = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
        if ok == 0 and buf.value:
            return buf.value
    except Exception:  # noqa: BLE001
        pass
    return ""


def desktop_folders() -> list[str]:
    """当前用户的桌面 + 公共桌面（去重、去不存在的）。"""
    out: list[str] = []
    for csidl in (CSIDL_DESKTOPDIRECTORY, CSIDL_COMMON_DESKTOPDIRECTORY):
        d = _shell_folder(csidl)
        if d and os.path.isdir(d):
            key = d.rstrip("\\").lower()
            if key not in {x.rstrip("\\").lower() for x in out}:
                out.append(d)
    if not out:
        for cand in (
            os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
            os.path.join(os.environ.get("USERPROFILE", ""), "OneDrive", "Desktop"),
            os.path.join(os.environ.get("PUBLIC", ""), "Desktop"),
        ):
            if cand and os.path.isdir(cand):
                out.append(cand)
    return out


def _list_shortcuts() -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for folder in desktop_folders():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name.lower() in _SKIP_NAMES:
                continue
            if not name.lower().endswith(".lnk"):
                continue
            path = os.path.join(folder, name)
            key = os.path.normcase(path)
            if key in seen:
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            if not os.path.isfile(path):
                continue
            seen.add(key)
            items.append(
                {
                    "name": os.path.splitext(name)[0],
                    "file": name,
                    "path": path,
                    "dir": folder,
                    "size": int(st.st_size),
                }
            )
    items.sort(key=lambda it: it["name"].lower())
    return items


def scan() -> dict:
    items = _list_shortcuts()
    return {
        "ok": True,
        "count": len(items),
        "items": items,
        "folders": desktop_folders(),
    }


def _recycle_one(path: str) -> bool:
    """把一个文件送进回收站；失败返回 False。"""
    if not path or not os.path.isfile(path):
        return False
    op = _SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    # SHFileOperation 要求路径列表以两个 \0 结尾
    op.pFrom = os.path.abspath(path) + "\0\0"
    op.pTo = None
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    op.fAnyOperationsAborted = False
    try:
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    except Exception:  # noqa: BLE001
        return False
    if rc != 0 or op.fAnyOperationsAborted:
        return False
    return not os.path.exists(path)


def clean(paths=None) -> dict:
    """把指定（或桌面上全部）.lnk 移到回收站。

    paths 为空 = 清理桌面上所有 .lnk；只接受确实位于桌面目录里的 .lnk，
    传进来的其它路径一律忽略，避免前端出错时误删别处的文件。
    """
    items = _list_shortcuts()
    allowed = {os.path.normcase(it["path"]) for it in items}
    wanted = [p for p in (paths or []) if isinstance(p, str) and p.strip()]
    if wanted:
        targets = [p for p in wanted if os.path.normcase(os.path.abspath(p)) in allowed]
        ignored = len(wanted) - len(targets)
    else:
        targets = [it["path"] for it in items]
        ignored = 0
    done, failed = [], []
    total = 0
    for path in targets:
        try:
            total += os.path.getsize(path)
        except OSError:
            pass
        if _recycle_one(path):
            done.append(path)
        else:
            failed.append(path)
    rest = _list_shortcuts()
    return {
        "ok": not failed,
        "removed": len(done),
        "failed": [os.path.basename(p) for p in failed],
        "ignored": ignored,
        "bytes": total,
        "remain": len(rest),
        "items": rest,
    }
