"""软件内部的文件浏览与预览：列目录、取原始文件流、生成缩略图。

设计口径：
- 一律在 Nova 自己页面里看，不把用户甩到资源管理器 / 系统播放器；
- 看图片给的是**原始字节**，不缩不压，4K 图就按 4K 解码；
- 视频/音频同样走原始字节 + Range，交给浏览器内核硬解。
"""
from __future__ import annotations

import hashlib
import os
import time

from . import paths
from .media import (
    AUDIO_EXT,
    BROWSER_AUDIO,
    BROWSER_VIDEO,
    IMAGE_EXT,
    MIME,
    VIDEO_EXT,
    _shell_thumb,
)

DOC_EXT = {
    "doc", "docx", "xls", "xlsx", "ppt", "pptx", "pdf", "txt", "md", "log",
    "csv", "json", "xml", "html", "htm", "rtf", "epub", "mobi", "azw3",
    "psd", "ai", "cdr", "sketch", "fig", "xd", "dwg", "dxf",
}
CODE_EXT = {
    "py", "js", "ts", "jsx", "tsx", "c", "h", "cpp", "hpp", "cs", "java", "go",
    "rs", "rb", "php", "lua", "sh", "ps1", "bat", "cmd", "sql", "yml", "yaml",
    "toml", "ini", "cfg", "conf", "css", "scss", "vue", "swift", "kt",
}
ARCHIVE_EXT = {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "cab", "tgz"}
EXE_EXT = {"exe", "msi", "lnk", "bat", "cmd", "com", "appx", "msix"}

# 页面能直接解码的图片：Edge 内核支持这些（HEIC/TIFF 一般不支持，会退回系统打开）
BROWSER_IMAGE = {"jpg", "jpeg", "jpe", "jfif", "png", "gif", "bmp", "webp", "avif", "ico", "svg"}

MAX_RAW = 24 * 1024 * 1024 * 1024  # 单个文件上限 24G，防止误点巨大文件把内存打满
MAX_LIST = 4000

# 系统自己占的条目，资源管理器默认也不给看，列出来只会是"打不开"
_HIDDEN_NAMES = {"system volume information", "desktop.ini", "$recycle.bin", "thumbs.db"}


def _cache_dir() -> str:
    d = os.path.join(paths.data_dir(), "cache", "fs")
    os.makedirs(d, exist_ok=True)
    return d


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower().lstrip(".")


def kind_of(path: str) -> str:
    e = _ext(path)
    if e in IMAGE_EXT:
        return "image"
    if e in VIDEO_EXT:
        return "video"
    if e in AUDIO_EXT:
        return "audio"
    if e in DOC_EXT:
        return "doc"
    if e in CODE_EXT:
        return "code"
    if e in ARCHIVE_EXT:
        return "archive"
    if e in EXE_EXT:
        return "exe"
    return "file"


def playable(path: str) -> bool:
    """页面内核能不能直接播/看这个文件。"""
    e = _ext(path)
    if e in IMAGE_EXT:
        return e in BROWSER_IMAGE
    if e in VIDEO_EXT:
        return e in BROWSER_VIDEO
    if e in AUDIO_EXT:
        return e in BROWSER_AUDIO
    return False


def mime_of(path: str) -> str:
    e = _ext(path)
    if e in MIME:
        return MIME[e]
    if e in ("txt", "md", "log", "csv", "json", "xml"):
        return "text/plain; charset=utf-8"
    if e == "pdf":
        return "application/pdf"
    return "application/octet-stream"


def _clean(path: str) -> str:
    """只接受本机绝对路径；UNC / 设备路径一律拒绝。"""
    p = (path or "").strip().strip('"')
    if not p:
        return ""
    if p.startswith("\\\\") or p.startswith("\\?\\") or p.startswith("//"):
        return ""
    # "H:" 是盘符相对路径（os.path.isabs 认作 False），统一补成盘根再往下走
    if len(p) == 2 and p[1] == ":":
        p = p + os.sep
    p = os.path.normpath(p)
    if not os.path.isabs(p):
        return ""
    return p


def _drive_ok(path: str) -> bool:
    drive, _ = os.path.splitdrive(path)
    return bool(drive) and os.path.exists(drive + os.sep)


def listing(path: str) -> dict:
    p = _clean(path)
    # "H:" 这种盘符相对路径在别处打不开，一律补成盘根 "H:\\"
    if len(p) == 2 and p[1] == ":":
        p = p + os.sep
    if not p or not _drive_ok(p) or not os.path.isdir(p):
        return {"ok": False, "error": "目录不存在或不可访问", "path": path}
    # 盘根的上一级是「此电脑」，不是 "H:"
    _drive, _tail = os.path.splitdrive(p.rstrip("\\/"))
    if _tail:
        parent = os.path.dirname(p.rstrip("\\/")) or ""
        if parent and not os.path.isdir(parent):
            parent = ""
    else:
        parent = ""
    dirs = []
    files = []
    err = ""
    try:
        with os.scandir(p) as it:
            for entry in it:
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                name = entry.name
                if name.startswith("$") or name in (".", ".."):
                    continue
                if name.lower() in _HIDDEN_NAMES:
                    continue
                if is_dir:
                    try:
                        dst = entry.stat(follow_symlinks=False)
                        dmt = int(dst.st_mtime)
                    except OSError:
                        dmt = 0
                    dirs.append({"name": name, "path": os.path.join(p, name), "kind": "dir", "mtime": dmt})
                else:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if st.st_size <= 0 and _ext(name) not in ("txt", "md", "ini"):
                        # 0 字节文件也列出来，但大小标注清楚
                        pass
                    files.append(
                        {
                            "name": name,
                            "path": os.path.join(p, name),
                            "size": int(st.st_size),
                            "mtime": int(st.st_mtime),
                            "ext": _ext(name),
                            "kind": kind_of(name),
                            "play": playable(name),
                        }
                    )
                    if len(files) >= MAX_LIST:
                        err = "文件太多，只显示前 %d 个" % MAX_LIST
                        break
    except PermissionError:
        err = "没有访问权限"
    except OSError as exc:
        err = str(exc)
    dirs.sort(key=lambda d: d["name"].lower())
    files.sort(key=lambda f: f["name"].lower())
    total = 0
    try:
        import shutil

        total, _used, free = shutil.disk_usage(p)
    except Exception:  # noqa: BLE001
        total, free = 0, 0
    return {
        "ok": True,
        "path": p,
        "name": os.path.basename(p.rstrip("\\/")) or p,
        "parent": parent,
        "dirs": dirs,
        "files": files,
        "error": err,
        "disk": {"total": total, "free": free},
    }


def drives() -> list[dict]:
    """所有就绪的盘符，给面包屑的根层级用。"""
    out = []
    try:
        import ctypes

        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if not (mask >> i) & 1:
                continue
            letter = chr(65 + i)
            root = letter + ":\\"
            try:
                import shutil

                total, used, free = shutil.disk_usage(root)
            except Exception:  # noqa: BLE001
                continue
            if not total:
                continue
            label = "%s:" % letter
            try:
                buf = ctypes.create_unicode_buffer(261)
                if ctypes.windll.kernel32.GetVolumeInformationW(
                    ctypes.c_wchar_p(root), buf, 261, None, None, None, None, 0
                ):
                    if buf.value.strip():
                        label = "%s: %s" % (letter, buf.value.strip())
            except Exception:  # noqa: BLE001
                pass
            out.append({"name": label, "path": root, "total": total, "free": free})
    except Exception:  # noqa: BLE001
        pass
    return out


_KNOWN_FOLDERS = [
    ("桌面", "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"),
    ("下载", "374DE290-123F-4565-9164-39C4925E467B"),
    ("文档", "FDD39AD0-238F-46AF-ADB4-6C85480369C7"),
    ("图片", "33E28130-4E1E-4676-835A-98395C3BC3BB"),
    ("音乐", "4BD8D571-6D19-48D3-BE97-422220080E43"),
    ("视频", "18989B1D-99B5-455B-841C-AB7C74E4DDFC"),
]


def _known_folder(guid: str) -> str:
    """按已知文件夹 GUID 向系统要真实路径：桌面、文档可能已被用户搬到别的盘。"""
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        g = GUID()
        ctypes.memmove(ctypes.byref(g), uuid.UUID(guid).bytes_le, ctypes.sizeof(g))
        ptr = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(ptr))
        if hr != 0 or not ptr.value:
            return ""
        out = ptr.value
        ctypes.windll.ole32.CoTaskMemFree(ptr)
        return out
    except Exception:  # noqa: BLE001
        return ""


def places() -> list[dict]:
    """此电脑顶部的常用位置：桌面、下载、文档、图片、音乐、视频，存在才列。"""
    out = []
    seen = set()
    for name, guid in _KNOWN_FOLDERS:
        p = _known_folder(guid)
        if not p and name == "桌面":
            p = os.path.join(os.path.expanduser("~"), "Desktop")
        if not p:
            continue
        p = os.path.normpath(p)
        key = p.lower()
        if key in seen or not os.path.isdir(p):
            continue
        seen.add(key)
        out.append({"name": name, "path": p, "kind": "place"})
    return out


def info(path: str) -> dict:
    p = _clean(path)
    if not p or not os.path.isfile(p):
        return {}
    try:
        st = os.stat(p)
    except OSError:
        return {}
    if st.st_size > MAX_RAW:
        return {"error": "文件太大"}
    return {
        "path": p,
        "name": os.path.basename(p),
        "size": int(st.st_size),
        "mtime": int(st.st_mtime),
        "mime": mime_of(p),
        "kind": kind_of(p),
        "play": playable(p),
    }


def _thumb_file(p: str, size: int) -> str:
    try:
        st = os.stat(p)
    except OSError:
        return ""
    key = hashlib.sha1((p + "|" + str(int(st.st_mtime)) + "|" + str(st.st_size)).encode("utf-8")).hexdigest()
    return os.path.join(_cache_dir(), "%s_%d.jpg" % (key[:24], size))


def thumb(p: str, size: int = 320) -> str:
    """图片按原图解压后缩略；视频拿系统首帧；其余没有缩略图。"""
    p = _clean(p)
    if not p or not os.path.isfile(p):
        return ""
    size = max(64, min(1024, int(size or 320)))
    out = _thumb_file(p, size)
    if out and os.path.isfile(out):
        return out
    im = None
    kind = kind_of(p)
    try:
        from PIL import Image

        if kind == "image":
            try:
                im = Image.open(p)
                try:
                    im.draft("RGB", (size * 2, size * 2))
                except Exception:  # noqa: BLE001
                    pass
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
            except Exception:  # noqa: BLE001
                im = None
        if im is None and kind == "video":
            im = _shell_thumb(p, size)
        if im is None and kind == "exe":
            from . import win32 as w

            im = w.extract_icon(p, size=size)
    except Exception:  # noqa: BLE001
        im = None
    if im is None:
        return ""
    try:
        if im.mode != "RGB":
            im = im.convert("RGB")
        if im.width < 8 or im.height < 8:
            return ""
        im.thumbnail((size, size))
        im.save(out, "JPEG", quality=86, optimize=True)
        return out
    except Exception:  # noqa: BLE001
        return ""


def clear_cache(max_age_days: int = 21) -> int:
    """缩略图缓存太肥时清一次旧的。"""
    d = _cache_dir()
    removed = 0
    now = time.time()
    try:
        for name in os.listdir(d):
            f = os.path.join(d, name)
            try:
                if now - os.path.getmtime(f) > max_age_days * 86400:
                    os.remove(f)
                    removed += 1
            except OSError:
                pass
    except OSError:
        pass
    return removed
