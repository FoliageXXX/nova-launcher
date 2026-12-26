"""图片 / 视频索引：把本机的图片与视频收进 Nova，缩略图落盘缓存。

和 docs 一个取向：纯 scandir 只读目录项，不解析文件内容；
缩略图第一次被请求时才生成，之后直接读缓存文件。
"""
from __future__ import annotations

import hashlib
import os
import threading
import time

from . import paths, store

IMAGE_EXT = {
    "jpg", "jpeg", "jpe", "jfif", "png", "gif", "bmp", "webp", "heic", "heif",
    "tif", "tiff", "avif", "ico",
}
VIDEO_EXT = {
    "mp4", "mkv", "mov", "avi", "wmv", "flv", "webm", "m4v", "mpg", "mpeg",
    "ts", "3gp", "rmvb", "rm", "asf", "f4v", "ogv", "m2ts", "vob", "divx",
}
# 音频：索引不收窄，本机能找到的都收进来
AUDIO_EXT = {
    "mp3", "flac", "wav", "m4a", "aac", "ogg", "oga", "opus", "wma", "ape",
    "aiff", "aif", "amr", "mka", "m4b", "mid", "midi", "wv", "tta", "dsf",
    "dff", "ac3", "dts", "spx", "caf", "m3u", "m3u8", "cue", "aac",
}
# 内核能直接解码的（其余格式仍会列出来，点开会交给系统播放器）
BROWSER_AUDIO = {"mp3", "flac", "wav", "m4a", "aac", "ogg", "oga", "opus", "m4b", "spx"}
BROWSER_VIDEO = {"mp4", "m4v", "webm", "ogv"}

MIME = {
    "mp3": "audio/mpeg", "flac": "audio/flac", "wav": "audio/wav", "m4a": "audio/mp4",
    "m4b": "audio/mp4", "aac": "audio/aac", "ogg": "audio/ogg", "oga": "audio/ogg",
    "opus": "audio/ogg", "spx": "audio/ogg", "wma": "audio/x-ms-wma", "ape": "audio/x-ape",
    "aiff": "audio/aiff", "aif": "audio/aiff", "amr": "audio/amr", "mid": "audio/midi",
    "midi": "audio/midi", "wv": "audio/x-wavpack", "tta": "audio/x-tta", "mka": "audio/x-matroska",
    "dsf": "audio/x-dsf", "dff": "audio/x-dff", "ac3": "audio/ac3", "dts": "audio/vnd.dts",
    "caf": "audio/x-caf",
    "mp4": "video/mp4", "m4v": "video/mp4", "webm": "video/webm", "ogv": "video/ogg",
    "mkv": "video/x-matroska", "mov": "video/quicktime", "avi": "video/x-msvideo",
    "wmv": "video/x-ms-wmv", "flv": "video/x-flv", "mpg": "video/mpeg", "mpeg": "video/mpeg",
    "ts": "video/mp2t", "m2ts": "video/mp2t", "3gp": "video/3gpp", "rmvb": "video/vnd.rn-realvideo",
    "rm": "video/vnd.rn-realvideo", "asf": "video/x-ms-asf", "f4v": "video/x-f4v",
    "vob": "video/mpeg", "divx": "video/divx",
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif",
    "bmp": "image/bmp", "webp": "image/webp", "avif": "image/avif", "ico": "image/x-icon",
    "tif": "image/tiff", "tiff": "image/tiff", "heic": "image/heic", "heif": "image/heif",
}

SKIP_DIRS = {
    "appdata", "node_modules", ".git", ".svn", ".hg", "__pycache__",
    "$recycle.bin", "system volume information", "windows", "program files",
    "program files (x86)", "programdata", "temp", "tmp", "cache", "caches",
    "bin", "obj", "debug", "release", "packages", ".thumbnails", "icons",
}

MAX_FILES = 4000
MAX_DEPTH = 5
MAX_SECONDS = 12.0

KIND_LABEL = {"image": "图片", "video": "视频", "audio": "音频"}
KINDS = ("image", "video", "audio")
EXT_OF = {"image": IMAGE_EXT, "video": VIDEO_EXT, "audio": AUDIO_EXT}


def _roots(kind: str) -> list[tuple[str, str]]:
    home = os.path.expanduser("~")
    out: list[tuple[str, str]] = []
    if kind == "image":
        cands = [
            ("图片", "Pictures"), ("图片", "图片"),
            ("桌面", "Desktop"), ("下载", "Downloads"),
            ("OneDrive 图片", os.path.join("OneDrive", "Pictures")),
            ("OneDrive 桌面", os.path.join("OneDrive", "Desktop")),
            ("截图", os.path.join("Pictures", "Screenshots")),
            ("截图", os.path.join("Pictures", "屏幕截图")),
        ]
    elif kind == "audio":
        cands = [
            ("音乐", "Music"), ("音乐", "音乐"),
            ("下载", "Downloads"), ("桌面", "Desktop"),
            ("OneDrive 音乐", os.path.join("OneDrive", "Music")),
            ("音乐", os.path.join("Music", "Music")),
            ("音乐", os.path.join("Music", "音乐")),
        ]
    else:
        cands = [
            ("视频", "Videos"), ("视频", "视频"),
            ("桌面", "Desktop"), ("下载", "Downloads"),
            ("OneDrive 视频", os.path.join("OneDrive", "Videos")),
        ]
    for label, rel in cands:
        p = os.path.join(home, rel)
        if os.path.isdir(p):
            out.append((label, p))
    drive_rels = {
        "image": ("图片", "Pictures", "Photos"),
        "video": ("视频", "Videos", "Movies"),
        "audio": ("音乐", "Music", "Audio", "音频"),
    }[kind]
    for drive in ("D:", "E:", "F:", "G:", "H:"):
        for rel in drive_rels:
            p = os.path.join(drive + os.sep, rel)
            if os.path.isdir(p):
                out.append((drive + " " + rel, p))
    seen, uniq = set(), []
    for label, p in out:
        key = os.path.normcase(os.path.abspath(p))
        if key in seen:
            continue
        seen.add(key)
        uniq.append((label, p))
    return uniq


def _item_id(path: str) -> str:
    return hashlib.sha1(os.path.normcase(path).encode("utf-8", "ignore")).hexdigest()[:14]


def _iter_dir(root: str, deadline: float, deeper: int = 0):
    stack = [(root, deeper)]
    while stack:
        if time.time() > deadline:
            return
        cur, depth = stack.pop()
        try:
            it = os.scandir(cur)
        except OSError:
            continue
        with it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if depth + 1 > MAX_DEPTH:
                            continue
                        name = entry.name
                        if name.startswith(".") or name.lower() in SKIP_DIRS:
                            continue
                        stack.append((entry.path, depth + 1))
                    elif entry.is_file(follow_symlinks=False):
                        yield entry
                except OSError:
                    continue


def scan(kind: str, limit: int = MAX_FILES) -> dict:
    started = time.time()
    deadline = started + MAX_SECONDS
    exts = EXT_OF.get(kind, IMAGE_EXT)
    playable = BROWSER_AUDIO if kind == "audio" else BROWSER_VIDEO if kind == "video" else IMAGE_EXT
    seen: dict[str, dict] = {}
    for label, root in _roots(kind):
        for entry in _iter_dir(root, deadline):
            if len(seen) >= limit or time.time() > deadline:
                break
            name = entry.name
            dot = name.rfind(".")
            if dot <= 0:
                continue
            ext = name[dot + 1:].lower()
            if ext not in exts:
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_size <= 0:
                continue
            item = {
                "id": _item_id(entry.path),
                "name": name[:dot],
                "ext": ext,
                "kind": kind,
                "path": entry.path,
                "dir": os.path.dirname(entry.path),
                "size": int(st.st_size),
                "mtime": int(st.st_mtime),
                "root": label,
                "play": ext in playable,
            }
            seen[item["id"]] = item
    items = sorted(seen.values(), key=lambda d: d["mtime"], reverse=True)
    return {
        "items": items,
        "scanned_at": int(time.time()),
        "seconds": round(time.time() - started, 2),
        "roots": [{"label": lb, "path": p} for lb, p in _roots(kind)],
        "count": len(items),
    }


def _shell_thumb(path: str, size: int):
    """走 Windows 缩略图接口取真实首帧（THUMBNAILONLY，绝不回退成通用图标）。"""
    import ctypes

    from . import win32 as w

    try:
        w._ole32.CoInitializeEx(None, 0x2)  # noqa: SLF001
        p = ctypes.c_void_p()
        iid = w._guid(w.IID_IShellItemImageFactory)  # noqa: SLF001
        hr = w._shell32.SHCreateItemFromParsingName(  # noqa: SLF001
            ctypes.c_wchar_p(path), None, ctypes.byref(iid), ctypes.byref(p)
        )
        if hr != 0 or not p:
            return None
        hbm = w.wt.HBITMAP()  # noqa: SLF001
        try:
            get_image = w._com_method(p, 3, w._PROTO_GETIMAGE)  # noqa: SLF001
            flags = 0x1 | 0x8  # BIGGERSIZEOK | THUMBNAILONLY
            hr = get_image(p, w.SIZE(size, size), flags, ctypes.byref(hbm))  # noqa: SLF001
            if hr != 0 or not hbm:
                return None
            return w._hbitmap_to_image(hbm.value)  # noqa: SLF001
        finally:
            if hbm:
                w._gdi32.DeleteObject(hbm.value or hbm)  # noqa: SLF001
            w._com_method(p, 2, w._PROTO_RELEASE)(p)  # noqa: SLF001
    except Exception:  # noqa: BLE001
        return None


COVER_STEMS = {"cover", "folder", "front", "album", "albumart", "artwork", "封面", "专辑封面"}


def _nearby_cover(path: str):
    """音乐目录里常见的 cover.jpg / folder.png，当专辑封面用。"""
    d = os.path.dirname(path)
    try:
        names = os.listdir(d)
    except OSError:
        return None
    for n in names:
        stem, ext = os.path.splitext(n)
        if ext.lower().lstrip(".") not in IMAGE_EXT:
            continue
        if stem.lower() in COVER_STEMS:
            return os.path.join(d, n)
    return None


def _placeholder_cover(item: dict, size: int):
    """没有封面时给一张按文件名定色的渐变卡 + 音符，不留白块。"""
    try:
        from PIL import Image, ImageDraw
    except Exception:  # noqa: BLE001
        return None
    seed = int(hashlib.sha1(item.get("name", "").encode("utf-8", "ignore")).hexdigest()[:6], 16)
    hue = seed % 360
    import colorsys

    r1, g1, b1 = colorsys.hls_to_rgb(hue / 360.0, 0.52, 0.42)
    r2, g2, b2 = colorsys.hls_to_rgb(((hue + 34) % 360) / 360.0, 0.30, 0.55)
    c1 = (int(r1 * 255), int(g1 * 255), int(b1 * 255))
    c2 = (int(r2 * 255), int(g2 * 255), int(b2 * 255))
    im = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(im)
    for y in range(size):
        t = y / float(max(1, size - 1))
        d.line(
            [(0, y), (size, y)],
            fill=(
                int(c1[0] + (c2[0] - c1[0]) * t),
                int(c1[1] + (c2[1] - c1[1]) * t),
                int(c1[2] + (c2[2] - c1[2]) * t),
            ),
        )
    # 一个音符：符头椭圆 + 符干 + 符尾
    w = size
    ink = (255, 255, 255)
    head_r = w * 0.115
    cx, cy = w * 0.42, w * 0.66
    d.ellipse([cx - head_r, cy - head_r * 0.78, cx + head_r, cy + head_r * 0.78], fill=ink)
    d.rectangle([cx + head_r * 0.72, w * 0.24, cx + head_r * 1.02, cy], fill=ink)
    d.polygon(
        [
            (cx + head_r * 0.72, w * 0.24),
            (cx + head_r * 3.4, w * 0.30),
            (cx + head_r * 3.4, w * 0.40),
            (cx + head_r * 1.02, w * 0.35),
        ],
        fill=ink,
    )
    return im


def _load_pil(item: dict, size: int):
    """图片直接解码；视频/音频交给 Windows 缩略图（音频拿的是内嵌专辑封面）。"""
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        return None
    if item.get("kind") == "image":
        try:
            im = Image.open(item["path"])
            try:
                im.draft("RGB", (size * 2, size * 2))
            except Exception:  # noqa: BLE001
                pass
            im = im.convert("RGB")
            im.thumbnail((size, size))
            return im
        except Exception:  # noqa: BLE001
            pass
    im = _shell_thumb(item["path"], size)
    if im is None and item.get("kind") == "audio":
        cov = _nearby_cover(item["path"])
        if cov:
            try:
                im = Image.open(cov)
                im = im.convert("RGB")
            except Exception:  # noqa: BLE001
                im = None
    if im is None and item.get("kind") == "audio":
        im = _placeholder_cover(item, size)
    if im is None:
        return None
    if im.mode != "RGB":
        im = im.convert("RGB")
    if im.width < 8 or im.height < 8:
        return None
    im.thumbnail((size, size))
    return im


def thumb_path(item: dict, size: int = 320) -> str:
    d = os.path.join(paths.data_dir(), "media")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "%s_%d.jpg" % (item["id"], size))
    try:
        if os.path.isfile(f) and os.path.getmtime(f) >= item["mtime"]:
            return f
    except OSError:
        pass
    im = _load_pil(item, size)
    if im is None:
        return ""
    try:
        im.save(f, "JPEG", quality=84, optimize=True)
        return f
    except Exception:  # noqa: BLE001
        return ""


class MediaIndex:
    """三种媒体各一份索引，共用一份 media.json 缓存。"""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.kinds: dict[str, dict] = {
            k: {"items": [], "by_id": {}, "scanned_at": 0, "seconds": 0.0, "roots": [], "scanning": False, "error": ""}
            for k in KINDS
        }
        self._load()

    def _path(self) -> str:
        return os.path.join(paths.data_dir(), "media.json")

    def _load(self) -> None:
        data = store.read_json(self._path(), {}) or {}
        for kind in KINDS:
            got = data.get(kind) or {}
            items = got.get("items") or []
            if not items:
                continue
            box = self.kinds[kind]
            box["items"] = items
            box["by_id"] = {d["id"]: d for d in items}
            box["scanned_at"] = int(got.get("scanned_at") or 0)
            box["seconds"] = float(got.get("seconds") or 0)
            box["roots"] = got.get("roots") or []

    def _save(self) -> None:
        with self.lock:
            payload = {}
            for kind, box in self.kinds.items():
                payload[kind] = {
                    "items": box["items"],
                    "scanned_at": box["scanned_at"],
                    "seconds": box["seconds"],
                    "roots": box["roots"],
                }
        store.write_json(self._path(), payload)

    def rescan(self, kind: str) -> dict:
        if kind not in self.kinds:
            return {"ok": False, "error": "unknown kind"}
        box = self.kinds[kind]
        with self.lock:
            if box["scanning"]:
                return {"ok": False, "reason": "already-scanning"}
            box["scanning"] = True
        try:
            res = scan(kind)
            with self.lock:
                box["items"] = res["items"]
                box["by_id"] = {d["id"]: d for d in res["items"]}
                box["scanned_at"] = res["scanned_at"]
                box["seconds"] = res["seconds"]
                box["roots"] = res["roots"]
                box["error"] = ""
                count = len(box["items"])
            self._save()
            return {"ok": True, "count": count, "seconds": res["seconds"]}
        except Exception as exc:  # noqa: BLE001
            with self.lock:
                box["error"] = str(exc)
            return {"ok": False, "error": str(exc)}
        finally:
            with self.lock:
                box["scanning"] = False

    def rescan_async(self, kind: str) -> None:
        with self.lock:
            if self.kinds.get(kind, {}).get("scanning"):
                return
        threading.Thread(target=self.rescan, args=(kind,), daemon=True).start()

    def snapshot(self, kind: str) -> dict:
        box = self.kinds.get(kind)
        if not box:
            return {"items": [], "meta": {"count": 0}}
        with self.lock:
            items = list(box["items"])
            meta = {
                "count": len(items),
                "scannedAt": box["scanned_at"],
                "seconds": box["seconds"],
                "scanning": box["scanning"],
                "error": box["error"],
                "roots": list(box["roots"]),
                "stale": bool(box["scanned_at"] and time.time() - box["scanned_at"] > 1800),
            }
        return {"items": items, "meta": meta}

    def get(self, kind: str, item_id: str):
        box = self.kinds.get(kind)
        if not box:
            return None
        with self.lock:
            return box["by_id"].get(item_id)

    def open(self, kind: str, item_id: str) -> dict:
        item = self.get(kind, item_id)
        if not item:
            return {"ok": False, "error": "文件不在索引里，请重新扫描"}
        path = item["path"]
        if not os.path.isfile(path):
            with self.lock:
                box = self.kinds[kind]
                box["by_id"].pop(item_id, None)
                box["items"] = [d for d in box["items"] if d["id"] != item_id]
            self._save()
            return {"ok": False, "error": "文件已被移动或删除，已从索引移除"}
        try:
            os.startfile(path)  # noqa: S606 - 用户点击才执行
            return {"ok": True, "path": path}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def reveal(self, kind: str, item_id: str) -> dict:
        item = self.get(kind, item_id)
        if not item:
            return {"ok": False, "error": "文件不在索引里"}
        from . import win32

        ok = win32.open_containing_folder(item["path"])
        return {"ok": bool(ok), "dir": item.get("dir") or ""}

    def stream_info(self, kind: str, item_id: str):
        """给播放器用：返回可流式读取的真实路径、MIME、大小。"""
        item = self.get(kind, item_id)
        if not item:
            return None
        p = item["path"]
        try:
            total = os.path.getsize(p)
        except OSError:
            return None
        if total <= 0:
            return None
        return {
            "path": p,
            "mime": MIME.get(str(item.get("ext") or "").lower(), "application/octet-stream"),
            "size": int(total),
            "item": item,
        }
