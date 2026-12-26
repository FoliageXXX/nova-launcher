"""空间（磁盘占用）扫描 + 清理建议。

目标：把"这堆英文文件夹到底装了啥、能不能删"翻译成普通人看得懂的话。

设计上的取舍（都很重要）：
- 只在用户点开某个盘/某个文件夹时才算它的直接子项，算完缓存 10 分钟，
  绝不启动时全盘扫描——慢磁盘、机械盘上也只会有一次可接受的等待。
- 每个子项各自递归统计，边算边把结果吐出来（后台线程），前端轮询着画，
  不会出现"点了没反应 30 秒"。
- 统计有预算（默认 15 秒/层），超时的子项标 partial，前端显示"还没算完"，
  而不是假装 0。
- 跳过 junction / 符号链接（否则 AppData 里一堆循环会把扫描拖死）。
- 清理只允许动白名单里的缓存目录，删的是里面的内容、不动目录本身；
  回收站走系统 API。用户点按钮之前，前端必须把"删什么、影响什么"写清楚。
"""
from __future__ import annotations

import ctypes
import gc
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

from . import mft, paths, store

_CACHE: dict[str, dict] = {}
_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()
CACHE_TTL = 600.0
SAT = 1 << 11  # FILE_ATTRIBUTE_REPARSE_POINT

# --------------------------------------------------------------- 人话词典
# (小写路径正则, 名字, 说明, 安全级别)  safety: safe / care / keep
_RULES: list[tuple[re.Pattern, str, str, str]] = [
    (re.compile(r"\\windows\\winsxs$"), "Windows 组件仓库",
     "系统组件的历史版本仓库，由 Windows 自行维护。删除会导致组件缺失或系统更新失败。", "keep"),
    (re.compile(r"\\windows\\installer$"), "软件安装缓存",
     "软件安装与修复所需的安装包缓存，卸载、修复和升级均依赖此目录。请勿删除。", "keep"),
    (re.compile(r"\\windows\\softwaredistribution(\\download)?$"), "Windows 更新缓存",
     "系统更新的下载缓存，安装完成后可安全清理，需要时系统会重新下载。", "safe"),
    (re.compile(r"\\windows\\(temp|logs|prefetch|panther)$"), "系统临时文件 / 日志",
     "系统运行产生的临时文件与日志，可安全清理，系统会在需要时重新生成。", "safe"),
    (re.compile(r"\\windows(\\system32|\\syswow64)?$"), "Windows 系统文件",
     "操作系统的核心文件，缺失将导致系统无法启动。请勿删除。", "keep"),
    (re.compile(r"\\windows$"), "Windows 系统",
     "操作系统本体，含组件仓库、驱动与字体。请勿删除。", "keep"),
    (re.compile(r"\\(pagefile|hiberfil|swapfile)\.sys$"), "系统交换 / 休眠文件",
     "与内存配合使用的系统文件，容量由系统管理。如需关闭休眠，请在系统设置中操作，不建议手动删除。", "keep"),
    (re.compile(r"\$recycle\.bin$"), "回收站",
     "已删除文件的暂存区。清空即彻底删除，无法恢复。", "safe"),
    (re.compile(r"\\system volume information$"), "系统还原点",
     "系统还原点的数据。如需释放空间，请在系统设置中限制还原点占用。", "keep"),
    (re.compile(r"\\programdata\\package cache$"), "安装包缓存",
     "Visual Studio、VC 运行库等组件的安装缓存，卸载与修复时需要调用。请勿删除。", "keep"),
    (re.compile(r"\\users\\[^\\]+\\appdata\\local\\temp$"), "当前用户的临时文件",
     "软件解压、安装与运行时产生的临时文件，可安全清理；正在运行的程序可能重新生成少量文件。", "safe"),
    (re.compile(r"\\users\\[^\\]+\\appdata\\local\\packages$"), "微软商店应用的数据",
     "微软商店应用的存档与缓存。整体删除会丢失应用数据，建议仅清理其中的缓存子目录。", "care"),
    (re.compile(r"\\users\\[^\\]+\\(documents|xwechat_files)\\"), "微信聊天文件",
     "微信的聊天记录、图片、视频与接收文件。删除后聊天内容无法恢复。", "keep"),
    (re.compile(r"\\users\\[^\\]+\\appdata\\roaming\\tencent$"), "QQ / 微信的账号数据",
     "聊天记录、表情与登录信息。删除后需重新登录，且可能丢失聊天记录。", "keep"),
    (re.compile(r"\\users\\[^\\]+\\appdata\\(local|roaming)\\microsoft\\edge\\user data.*cache"), "Edge 浏览器缓存",
     "网页临时资源缓存。清除不影响收藏、密码与登录状态，仅首次打开网页略慢。", "safe"),
    (re.compile(r"\\users\\[^\\]+\\.*google\\chrome\\user data.*cache"), "Chrome 浏览器缓存",
     "网页缓存，清除不影响收藏与密码。", "safe"),
    (re.compile(r"\\users\\[^\\]+\\downloads$"), "下载文件夹",
     "浏览器与软件下载的文件存放位置，请确认内容后再清理。", "care"),
    (re.compile(r"\\users\\[^\\]+\\(desktop|documents|pictures|videos|music)$"), "个人文件夹",
     "个人文件目录，删除后无法恢复，请谨慎操作。", "care"),
    (re.compile(r"\\users\\[^\\]+\\appdata\\local\\programs$"), "免安装软件的安装目录",
     "安装在用户目录下的软件，无需管理员权限。删除等同于卸载，建议使用软件自带的卸载程序。", "care"),
    (re.compile(r"\\users\\[^\\]+\\appdata$"), "用户数据总目录",
     "当前账号下所有软件的配置与缓存，分为 Local / Roaming / LocalLow 三层，可进入查看具体项目。", "care"),
    (re.compile(r"\\users$"), "所有用户的个人文件夹",
     "每个 Windows 账号对应一个文件夹，包含桌面、文档、下载与软件配置。", "care"),
    (re.compile(r"\\users\\[^\\]+$"), "用户文件夹",
     "当前账号的桌面、文档、下载与软件数据均位于此目录。", "care"),
    (re.compile(r"\\nvidia( corporation)?$"), "NVIDIA 显卡驱动",
     "显卡驱动及其组件。请使用官方卸载程序，勿手动删除。", "keep"),
    (re.compile(r"\\nvidia\\(dxcache|glcache)$|\\d3dscache$"), "显卡着色器缓存",
     "图形着色器缓存，删除后会自动重建，首次加载可能略有延迟。", "safe"),
    (re.compile(r"\\steamapps\\common$"), "Steam 游戏本体",
     "游戏本体文件。如需删除，请在 Steam 客户端中卸载。", "keep"),
    (re.compile(r"\\steamapps$"), "Steam 游戏库",
     "Steam 已下载的游戏与清单文件。", "care"),
    (re.compile(r"\\node_modules$"), "前端项目的依赖包",
     "开发项目使用的第三方依赖，删除后可通过 npm install 重新安装。", "safe"),
    (re.compile(r"\\\.gradle$|\\\.m2$|\\pip\\cache$|\\npm-cache$|\\yarn\\cache$"), "开发工具缓存",
     "构建工具下载的依赖缓存，删除后下次构建会重新下载。", "safe"),
    (re.compile(r"\\(cache|caches|cache2|code cache|gpucache|shadercache|crashpad|logs?)$"),
     "缓存 / 日志目录",
     "软件自身的缓存或日志目录，删除后通常可由软件自动重建。", "safe"),
    (re.compile(r"\\program files( \(x86\))?$"), "软件安装目录",
     "64 / 32 位软件的默认安装位置。直接删除文件夹等同于强制卸载，建议使用卸载程序。", "care"),
    (re.compile(r"\\programdata$"), "所有用户的公共数据",
     "供整台电脑共享的软件数据，包含配置、缓存与安装包。", "care"),
    (re.compile(r"^[a-z]:\\$"), "磁盘根目录", "", "care"),
]

_VENDORS = [
    (r"tencent|wechat|weixin|qq", "腾讯（微信 / QQ）"),
    (r"nvidia", "NVIDIA 显卡"),
    (r"amd|radeon", "AMD 显卡"),
    (r"intel", "Intel"),
    (r"adobe", "Adobe"),
    (r"microsoft|windows", "微软"),
    (r"kingsoft|wps", "WPS Office"),
    (r"baidu", "百度"),
    (r"alibaba|taobao|aliyun", "阿里"),
    (r"bytedance|doubao|feishu|lark", "字节跳动（豆包 / 飞书）"),
    (r"steam|valve", "Steam"),
    (r"epic", "Epic 游戏商城"),
    (r"google", "Google"),
    (r"jetbrains", "JetBrains 开发工具"),
    (r"python", "Python"),
    (r"node", "Node.js"),
    (r"java|jdk|jre", "Java"),
    (r"unity", "Unity"),
    (r"maxon|cinema", "Maxon Cinema 4D"),
    (r"autodesk", "Autodesk"),
    (r"realtek", "Realtek 声卡"),
    (r"asus|armoury", "华硕"),
    (r"msi", "微星"),
    (r"logitech", "罗技"),
    (r"razer", "雷蛇"),
]


def _human(n: float) -> str:
    for unit, base in (("TB", 1 << 40), ("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= base:
            return f"{n / base:.1f} {unit}"
    return f"{int(n)} B"


def _norm(path: str) -> str:
    p = os.path.normpath(path or "")
    if len(p) == 2 and p[1] == ":":
        p += "\\"
    return p


def _describe(path: str, name: str) -> dict:
    low = _norm(path).lower().rstrip("\\") or path.lower()
    if len(low) == 2:
        low += "\\"
    title, note, safety = "", "", "care"
    unknown = False
    # C:\Users 下面直接一层是具体账户，得点名道姓，不然一排全叫「用户文件夹」
    m = re.match(r"^[a-z]:\\users\\([^\\]+)$", low)
    if m:
        me = (os.environ.get("USERNAME") or "").lower()
        key = m.group(1)
        if key == "public":
            title, note, safety = "公共文件夹", "所有账号均可访问的目录，包含公共桌面与公共下载。清理前请确认文件归属。", "care"
        elif key == "default":
            title, note, safety = "新账户模板", "新建 Windows 账号时使用的模板，删除会影响新账号的创建。", "keep"
        elif key == me:
            title = "当前账号（%s）" % name
            note = "当前账号的私人文件与软件配置，包含桌面、下载、文档与图片。清理时主要关注此目录。"
            safety = "care"
        else:
            title = "%s 的文件夹" % name
            note = "其他 Windows 账号的私人文件，非本人数据请勿删除。"
            safety = "care"
        return {"title": title, "note": note, "safety": safety, "owner": "", "unknown": False}
    for rx, t, n, s in _RULES:
        if rx.search(low):
            title, note, safety = t, n, s
            break
    if not title:
        # 没命中规则：按目录名给个中性说法，标题仍用原名（不然一堆「普通文件夹」分不清）
        if re.search(r"cache|temp|log|crash|dump", name, re.I):
            title, note, safety = name, "名称显示为缓存或日志目录，通常可安全清理；清理前请确认其中不含个人文件。", "safe"
        else:
            title = name
            owner_hint = ""
            for rx, label in _VENDORS:
                if re.search(rx, path, re.I):
                    owner_hint = label
                    break
            par_raw = os.path.basename(os.path.dirname(path.rstrip("\\"))) if "\\" in path[3:] else ""
            known = _known_software(name) or _known_software(par_raw)
            isdir = os.path.isdir(path)
            what = "文件夹" if isdir else "文件"
            if known:
                # 对上了这台电脑里装的软件：直接点名，不用再上网查
                note = "「%s」的数据%s（本机已安装该软件），用于存放其设置、缓存或存档。如需彻底清理，请在软件内卸载。" % (known, what)
                unknown = False
            elif owner_hint:
                note = "「%s」的数据%s，通常存放该软件的设置、缓存或存档。如需彻底清理，请在软件内卸载。" % (owner_hint, what)
                unknown = False
            elif par_raw and par_raw.lower() not in _GENERIC_PARENTS:
                unknown = True
                note = "「%s」软件创建的数据%s，通常存放其设置、缓存或存档；删除后该软件将恢复初始状态。" % (par_raw, what)
            else:
                unknown = True
                note = "通用数据%s，由某个软件自行创建。用途不明时请勿删除，可点击「联网查询用途」查看说明。" % what
    owner = ""
    for rx, label in _VENDORS:
        if re.search(rx, path, re.I):
            owner = label
            break
    return {"title": title, "note": note, "safety": safety, "owner": owner, "unknown": unknown}


def _ugly(name: str) -> bool:
    """回收站、系统还原点这类地方的内容全是乱码名字，列出来只会让用户更糊涂。"""
    low = name.lower()
    return low.startswith("$") or "system volume" in low


_PEEK_NOISE = {"desktop.ini", "thumbs.db", ".ds_store", "all users", "default user", "default"}
_LIST_NOISE = {"desktop.ini", "thumbs.db", ".ds_store", "all users", "default user"}
# 这些父目录没有"品牌"含义，别拿它当软件名去解释
_GENERIC_PARENTS = {
    "roaming", "local", "locallow", "appdata", "programdata", "temp", "tmp", "cache", "caches",
    "users", "windows", "program files", "program files (x86)", "documents", "desktop", "downloads",
    "packages", "software", "common files", "microsoft", "system32", "data",
}

# 从"这台电脑装了什么软件"里现学一份名单：认文件夹时先拿它碰一遍，比固定词典准得多
_LEX: dict = {"ts": 0.0, "items": []}


def _flat(s: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", (s or "").lower())


def _lexicon() -> list[tuple[str, str]]:
    now = time.time()
    if _LEX["items"] and now - _LEX["ts"] < 900:
        return _LEX["items"]
    out: list[tuple[str, str]] = []
    try:
        raw = store.read_json(os.path.join(paths.data_dir(), "apps.json"), {})
        apps = raw.get("apps") if isinstance(raw, dict) else raw
        for a in apps or []:
            if not isinstance(a, dict):
                continue
            label = (a.get("name") or "").strip()
            exe = a.get("exe") or a.get("path") or a.get("launch") or ""
            stem = os.path.splitext(os.path.basename(str(exe)))[0]
            for key in (label, stem):
                k = _flat(key)
                if len(k) >= 4 and k not in ("microsoft", "windows", "update", "setup", "install"):
                    out.append((k, label or stem))
    except Exception:
        pass
    _LEX["items"], _LEX["ts"] = out, now
    return out


def _known_software(name: str) -> str:
    """名字能对上这台电脑里装过的软件，就返回软件名。"""
    key = _flat(name)
    if len(key) < 4:
        return ""
    for k, label in _lexicon():
        if key == k or (len(k) >= 6 and (key.startswith(k) or k.startswith(key))):
            return label
    return ""


def _peek(path: str, limit: int = 3) -> list[str]:
    """瞄一眼文件夹里最显眼的几样东西，用名字告诉用户里面装的是什么。一次 scandir，不做递归。"""
    names: list[tuple[int, str]] = []
    try:
        with os.scandir(path) as it:
            for e in it:
                if len(names) >= 40:
                    break
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if st.st_file_attributes & SAT:
                    continue
                tag = 0 if e.is_dir(follow_symlinks=False) else 1
                if e.name.lower() in _PEEK_NOISE:
                    continue  # desktop.ini 这类东西列出来只会占地方
                names.append((tag * 1_000_000_000 + st.st_size, e.name))
    except OSError:
        return []
    names.sort(reverse=True)
    return [n for _s, n in names[:limit]]


# ------------------------------------------------------------------ 磁盘信息
def drives() -> list[dict]:
    out: list[dict] = []
    try:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
    except Exception:
        mask = 0
    for i in range(26):
        if not (mask >> i) & 1:
            continue
        letter = chr(65 + i)
        root = letter + ":\\"
        try:
            free, total = _disk_usage(root)
        except Exception:
            continue
        if not total:
            continue
        out.append({
            "letter": letter,
            "path": root,
            "total": total,
            "free": free,
            "used": max(0, total - free),
            "label": _volume_label(root) or ("系统盘" if letter == "C" else "本地磁盘"),
        })
    return out


def _disk_usage(root: str) -> tuple[int, int]:
    free = ctypes.c_ulonglong(0)
    total = ctypes.c_ulonglong(0)
    ok = ctypes.windll.kernel32.GetDiskFreeSpaceExW(
        ctypes.c_wchar_p(root), ctypes.byref(free), ctypes.byref(total), None
    )
    if not ok:
        raise OSError("usage")
    return int(free.value), int(total.value)


def _volume_label(root: str) -> str:
    buf = ctypes.create_unicode_buffer(64)
    try:
        ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root), buf, 64, None, None, None, None, 0
        )
    except Exception:
        return ""
    return buf.value.strip()


# ------------------------------------------------------------------ 目录统计
def _walk_size(path: str, deadline: float) -> tuple[int, int, bool]:
    """返回 (字节, 文件数, 是否算完)。到点就停，宁可标 partial 也不卡。"""
    total = 0
    files = 0
    stack = [path]
    while stack:
        if time.time() > deadline:
            return total, files, False
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                    if st.st_file_attributes & SAT:
                        continue  # junction / 符号链接：不跟，防止绕圈
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    else:
                        total += st.st_size
                        files += 1
                except OSError:
                    continue
    return total, files, True


def list_dir(path: str, budget: float = 15.0, force: bool = False) -> dict:
    """列出 path 的直接子项。整盘目录表已就绪时是毫秒级，否则后台线程慢算、前端轮询 /state。"""
    p = _norm(path)
    if not os.path.isdir(p):
        return {"ok": False, "error": "not a directory", "path": p}
    letter = _drive_letter(p)
    if letter and not force:
        fast = volume_items(letter, p)
        if fast is not None:
            return fast
    now = time.time()
    with _LOCK:
        job = _JOBS.get(p)
        if job and job["running"]:
            return _job_payload(p, job)
        cached = _CACHE.get(p)
        if cached and not force and now - cached["ts"] < CACHE_TTL:
            return cached["data"]
        job = {
            "running": True, "started": now, "items": [], "total": 0,
            "partial": False, "done": 0, "path": p, "ts": now,
        }
        _JOBS[p] = job
    threading.Thread(target=_scan_job, args=(p, job, budget), daemon=True).start()
    return _job_payload(p, job)


def _job_payload(p: str, job: dict) -> dict:
    items = list(job["items"])
    items.sort(key=lambda x: x["size"], reverse=True)
    return {
        "ok": True, "path": p, "items": items, "total": job["total"],
        "running": job["running"], "partial": job["partial"],
        "elapsed": round(time.time() - job["started"], 1),
    }


def _scan_job(p: str, job: dict, budget: float) -> None:
    deadline = job["started"] + budget
    total = 0
    try:
        entries = []
        with os.scandir(p) as it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if st.st_file_attributes & SAT:
                    continue
                entries.append((e.name, e.path, e.is_dir(follow_symlinks=False), st.st_size))
        # 先大文件夹、后文件：用户最关心占地方的大头
        entries.sort(key=lambda x: (0 if x[2] else 1, -x[3]))
        pending = list(entries)
        for idx, (name, full, is_dir, size) in enumerate(entries):
            if time.time() > deadline:
                # 时间到：剩下的照样列出来（标"没算完"），不然用户会以为盘里没这个文件夹
                for name2, full2, is_dir2, _s in entries[idx:]:
                    info = _describe(full2, name2)
                    job["items"].append({
                        "name": name2, "path": full2, "dir": bool(is_dir2), "size": 0,
                        "files": 0, "partial": True, **info,
                        "ext": "" if is_dir2 else os.path.splitext(name2)[1].lower(),
                        "sample": [],
                    })
                job["partial"] = True
                break
            files = 0
            ok = True
            if is_dir:
                size, files, ok = _walk_size(full, min(deadline, time.time() + 8.0))
                if not ok:
                    job["partial"] = True
            info = _describe(full, name)
            item = {
                "name": name, "path": full, "dir": bool(is_dir), "size": int(size),
                "files": files, "partial": not ok, **info,
                "ext": "" if is_dir else os.path.splitext(name)[1].lower(),
                "sample": _peek(full, 3) if (is_dir and size > 1 << 20 and not _ugly(name)) else [],
            }
            job["items"].append(item)
            total += size
            job["total"] = total
            job["done"] = len(job["items"])
    finally:
        job["running"] = False
        job["total"] = total
        data = _job_payload(p, job)
        data["running"] = False
        with _LOCK:
            _CACHE[p] = {"ts": time.time(), "data": data}


def state(path: str) -> dict:
    p = _norm(path)
    with _LOCK:
        job = _JOBS.get(p)
        if job:
            return _job_payload(p, job)
        cached = _CACHE.get(p)
    if cached:
        return cached["data"]
    return {"ok": True, "path": p, "items": [], "total": 0, "running": False, "partial": False, "empty": True}


def invalidate(path: str) -> None:
    with _LOCK:
        _CACHE.pop(_norm(path), None)


# --------------------------------------------------------------- 极速扫描（直读 MFT）
# 一次把整盘的目录树读进内存，之后点任何一层都是毫秒级；
# 没有管理员权限/不是 NTFS 就退回上面那套逐目录统计，不影响使用。
_VOLS: dict[str, dict] = {}
_VOL_LOCK = threading.RLock()
_ITEM_CAP = 400  # 一层最多返回这么多行，剩下的收进“其他”
ITEM_CAP = _ITEM_CAP
IDLE_RELEASE = 480  # 空闲这么久就把整棵树从内存里放掉（磁盘缓存还在，再开只要 0.2 秒）


def _touch(st: dict) -> None:
    if st:
        st["used"] = time.time()


def _janitor() -> None:
    while True:
        time.sleep(60)
        now = time.time()
        freed = []
        with _VOL_LOCK:
            for letter, st in list(_VOLS.items()):
                if st["state"] == "ready" and now - st.get("used", now) > IDLE_RELEASE:
                    st["vol"] = None
                    st["state"] = "idle"
                    st["files"] = 0
                    st["folders"] = 0
                    st["total"] = 0
                    freed.append(letter)
        if freed:
            gc.collect()


def _drive_letter(path: str) -> str:
    p = _norm(path)
    if len(p) >= 2 and p[1] == ":" and p[0].isalpha():
        return p[0].upper()
    return ""


def volume_status(letter: str) -> dict:
    letter = (letter or "").upper().rstrip(":")
    with _VOL_LOCK:
        st = _VOLS.get(letter)
        if st and st["state"] == "ready":
            _touch(st)
    if not st:
        return {"ok": True, "drive": letter, "state": "idle", "pct": 0, "secs": 0,
                "files": 0, "folders": 0, "total": 0, "error": "", "admin": mft.available()}
    out = {k: st[k] for k in ("state", "pct", "secs", "files", "folders", "total", "error")}
    out.update({"ok": True, "drive": letter, "admin": mft.available()})
    return out


def volume_scan(letter: str, force: bool = False) -> dict:
    """开始（或复用）整盘极速扫描。立刻返回，前端轮询 volume_status。"""
    letter = (letter or "").upper().rstrip(":")
    if not letter:
        return {"ok": False, "error": "缺少盘符"}
    with _VOL_LOCK:
        st = _VOLS.get(letter)
        if st and st["state"] == "scanning":
            return volume_status(letter)
        if st and st["state"] == "ready" and not force:
            return volume_status(letter)
        _VOLS[letter] = {
            "state": "scanning", "pct": 0, "secs": 0.0, "files": 0, "folders": 0,
            "total": 0, "error": "", "vol": None, "started": time.time(),
        }
    threading.Thread(target=_volume_worker, args=(letter, force), daemon=True).start()
    _start_janitor()
    return volume_status(letter)


_JAN = {"on": False}


def _start_janitor() -> None:
    if _JAN["on"]:
        return
    _JAN["on"] = True
    threading.Thread(target=_janitor, daemon=True).start()


def _volume_worker(letter: str, force: bool) -> None:
    t0 = time.time()
    vol = None if force else mft.load(paths.data_dir(), letter)
    try:
        if vol is None:
            def prog(done: int, total: int) -> None:
                with _VOL_LOCK:
                    st = _VOLS.get(letter)
                    if st and st["state"] == "scanning":
                        st["pct"] = min(99, int(done * 100 / max(1, total)))
                        st["secs"] = round(time.time() - t0, 1)
            vol = mft.scan(letter, prog)
            if vol is not None:
                mft.save(vol, paths.data_dir())
    except Exception as exc:  # 扫描失败也要给前端一个说法
        with _VOL_LOCK:
            st = _VOLS.get(letter)
            if st:
                st["state"] = "error"
                st["error"] = str(exc) or "扫描失败"
        return
    with _VOL_LOCK:
        st = _VOLS.get(letter)
        if not st:
            return
        if vol is None:
            st["state"] = "error"
            st["error"] = "读不到这张盘的目录表（需要以管理员身份运行，且磁盘为 NTFS）"
        else:
            st["state"] = "ready"
            st["pct"] = 100
            st["vol"] = vol
            st["used"] = time.time()
            st["files"] = vol.files
            st["folders"] = vol.folders
            st["total"] = vol.total
            st["secs"] = round(time.time() - t0, 1)


def _volume_ready(letter: str):
    with _VOL_LOCK:
        st = _VOLS.get(letter)
        if st and st["state"] == "ready":
            _touch(st)
            return st.get("vol")
    return None


def _sample_from_vol(vol, idx: int, limit: int = 3) -> list[str]:
    """从内存里的树直接取“里面最显眼的几样东西”，不用碰磁盘。"""
    rows = []
    for nm, sz, is_dir in vol.each_child(vol.dir_node[idx]):
        if not nm or nm.lower() in _PEEK_NOISE:
            continue
        rows.append((sz + (1 << 60 if is_dir else 0), nm))
    rows.sort(reverse=True)
    return [n for _s, n in rows[:limit]]


def volume_items(letter: str, path: str, cap: int = ITEM_CAP) -> dict | None:
    """用内存里的目录树直接拼出一层的明细，O(子项数)，没有磁盘 IO。"""
    vol = _volume_ready(letter)
    if vol is None:
        return None
    p = _norm(path)
    rows = vol.listing(p)
    if rows is None:
        return None
    total = 0
    idx = vol.lookup(p)
    if idx is not None:
        total = vol.dir_size[idx]
    items = []
    kept = []
    for name, size, is_dir, files in rows:
        # 这些是系统留的兼容性占位（junction / desktop.ini），列出来只会让人犯迷糊
        if name.lower() in _LIST_NOISE and size < (1 << 20):
            continue
        kept.append((name, size, is_dir, files))
    kept = kept[:cap]
    for name, size, is_dir, files in kept:
        full = os.path.join(p, name) if p.rstrip("\\") else p + name
        info = _describe(full, name)
        sub = vol.lookup(full)
        sample = _sample_from_vol(vol, sub) if (is_dir and sub is not None and size > 1 << 20) else []
        items.append({
            "name": name, "path": full, "dir": bool(is_dir), "size": int(max(0, size)),
            "files": int(files), "partial": False, **info,
            "ext": "" if is_dir else os.path.splitext(name)[1].lower(),
            "sample": sample,
        })
    return {
        "ok": True, "path": p, "items": items, "total": int(total),
        "running": False, "partial": False, "fast": True,
        "elapsed": 0.0, "drive": letter,
        "others": max(0, len(rows) - len(kept)),
        "others_size": int(sum(r[1] for r in rows[len(kept):])),
        "scan_secs": round(vol.seconds, 2),
    }

def drop_volume(letter: str) -> None:
    """清理完或换了盘之后，让下一次打开重新读一遍目录表。"""
    letter = (letter or "").upper().rstrip(":")
    with _VOL_LOCK:
        _VOLS.pop(letter, None)
    try:
        p = mft.cache_path(paths.data_dir(), letter)
        if os.path.exists(p):
            os.remove(p)
    except OSError:
        pass


def refresh_volume(letter: str) -> None:
    """删完东西别让旧数字挂在那儿：后台重读一遍目录表（几秒），界面照旧看进度。"""
    letter = (letter or "").upper().rstrip(":")
    if not letter:
        return
    try:
        volume_scan(letter, True)
    except Exception:
        pass


# ------------------------------------------------------------------ 整盘检索
FIND_CAP = 200


def find_items(letter: str, query: str, cap: int = FIND_CAP) -> dict:
    """在这张盘里按名字找（目录表已经在内存里，几十万条也是毫秒级）。"""
    letter = (letter or "").upper().rstrip(":")
    vol = _volume_ready(letter)
    if vol is None:
        # 目录表被空闲回收了：有缓存就直接读回来（零点几秒），别让用户等我
        try:
            volume_scan(letter)
            vol = _volume_ready(letter)
        except Exception:
            vol = None
    if vol is None:
        return {"ok": False, "error": "lazy", "state": "scanning", "query": query}
    q = (query or "").strip().lower()
    if len(q) < 2:
        return {"ok": True, "query": q, "items": [], "total": 0, "hint": "至少输两个字"}
    hits = []
    names = vol.names
    for nid in range(len(names)):
        nm = names[nid]
        if not nm or q not in nm.lower():
            continue
        if nm.startswith("$"):
            continue
        path = vol.path_of(nid)
        if not path:
            continue
        hits.append((vol.size_of(nid), nid, path))
    hits.sort(key=lambda x: -x[0])
    total = len(hits)
    items = []
    for size, nid, path in hits[:cap]:
        name = names[nid]
        is_dir = vol.nsub[nid] >= 0
        info = _describe(path, name)
        items.append({
            "name": name, "path": path, "dir": is_dir, "size": int(max(0, size)),
            "files": int(vol.dir_files[vol.nsub[nid]]) if is_dir else 0,
            "partial": False, **info,
            "ext": "" if is_dir else os.path.splitext(name)[1].lower(),
            "sample": [],
        })
    return {
        "ok": True, "query": q, "items": items, "total": total,
        "fast": True, "drive": letter, "others": max(0, total - len(items)),
    }


# ------------------------------------------------------------------ 删除（送回收站）
FO_DELETE = 3
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400

# 这些东西删了就出事，直接不许点
_PROTECTED = {
    "windows", "program files", "program files (x86)", "programdata", "users", "system volume information",
    "$recycle.bin", "recovery", "boot", "efi", "perflogs", "windows.old",
}
_PROTECTED_DEPTH1 = {"$recycle.bin", "system volume information", "windows", "program files",
                     "program files (x86)", "programdata", "users", "recovery", "boot"}
# 这几棵子树连同下面所有后代一律不许删
_PROTECTED_TREES = {"windows", "$recycle.bin", "system volume information", "recovery", "boot", "efi",
                    "windows.old", "$windows.~bt", "$windows.~ws", "perflogs"}


class _SHFILEOP(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def _to_recycle(path: str) -> bool:
    """走系统回收站删除：删错了还能右键还原，这比直接抹掉安全得多。"""
    try:
        op = _SHFILEOP()
        op.wFunc = FO_DELETE
        op.pFrom = path + "\0\0"
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        op.fAnyOperationsAborted = 0
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0 and not op.fAnyOperationsAborted
    except Exception:
        return False


def _delete_guard(path: str) -> str:
    """返回拒绝理由，空串表示允许。"""
    p = _norm(path)
    if not p or len(p) < 4 or not re.match(r"^[A-Za-z]:\\", p):
        return "路径无效"
    parts = [x for x in p.split("\\") if x]
    if len(parts) < 2:
        return "不允许删除整个磁盘"
    top = parts[1].lower()
    if len(parts) == 2 and top in _PROTECTED_DEPTH1:
        return "系统目录，禁止删除"
    # Windows 自身的目录树，任意层级均不允许删除
    if top in _PROTECTED_TREES:
        return "系统目录，禁止删除"
    if top in ("$recycle.bin", "system volume information"):
        return "系统目录，禁止删除"
    low = p.lower()
    if low in ("c:\\pagefile.sys", "c:\\hiberfil.sys", "c:\\swapfile.sys"):
        return "系统正在使用的文件，无法删除"
    if os.path.basename(low) in ("desktop.ini", "ntuser.dat", "ntuser.ini"):
        return "系统文件，禁止删除"
    if _describe(p, os.path.basename(p)).get("safety") == "keep":
        return "此类项目删除后会影响系统，操作已被阻止"
    if not os.path.exists(p):
        return "文件已不存在"
    return ""


def delete_paths(items: list[str]) -> dict:
    """把选中的文件/文件夹送进回收站。"""
    done, failed = [], []
    letters = set()
    for raw in (items or [])[:40]:
        p = _norm(raw or "")
        why = _delete_guard(p)
        if not why:
            try:
                size = _quick_size(p)
            except OSError:
                size = 0
            if _to_recycle(p):
                done.append({"path": p, "size": size})
                letters.add(_drive_letter(p))
                continue
            why = "删除请求被系统拒绝，文件可能正在被占用"
        failed.append({"path": p, "error": why})
    # 删完数字就过期了：让后台重读这张盘的目录表
    for letter in letters:
        refresh_volume(letter)
    return {"ok": True, "done": done, "failed": failed,
            "freed": sum(d["size"] for d in done), "refresh": sorted(letters)}


def _quick_size(path: str) -> int:
    try:
        if os.path.isfile(path):
            return os.path.getsize(path)
    except OSError:
        return 0
    total = 0
    for dirpath, dirnames, filenames in os.walk(path):
        for fn in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, fn))
            except OSError:
                pass
    return total


# ------------------------------------------------- 这是什么东西（纯本地，不联网）
# 以前这里会去 Bing 现搜一遍。整个软件按"断网也能用"来做，所以改成：常见目录查
# 内置表，认得出来的软件目录查本机软件词库，实在判断不了就明说判断不了、先别删。
_LOCAL_HINTS: list[tuple[tuple[str, ...], str, str]] = [
    (("temp", "tmp"), "临时文件",
     "程序和安装包运行时的中间文件都写在这里，用完就不需要了。可以清，正被占用的会自动跳过。"),
    (("codecache", "gpucache", "shadercache", "cache", "caches"), "缓存",
     "程序为了下次打开更快存下来的半成品数据。删掉只会让下一次慢一点，程序自己会重建。"),
    (("crashpad", "crashreport", "dumps", "minidump"), "崩溃转储",
     "程序崩溃时留下的现场文件，只有开发者会看。占空间且可以清。"),
    (("logs", "logging", "logfiles"), "日志",
     "程序运行记录。出问题才需要翻，平时只占空间，可以清。"),
    (("node_modules",), "前端项目的依赖包",
     "npm 下载的第三方库，一个项目动辄几百兆。项目不用了可以整个删，npm install 会重新装。"),
    (("git",), "代码仓库的版本记录",
     "Git 的本地历史。删了项目文件还在，但提交记录和分支就没了，除非确认不要否则别动。"),
    (("venv", "sitepackages", "pycache", "virtualenv"), "Python 环境与字节码",
     "虚拟环境或编译缓存。可以重建，但虚拟环境重建要重新装依赖。"),
    (("backup", "backups"), "备份",
     "某个程序或你自己留的旧副本。确认新版能用了再清。"),
    (("downloads", "download"), "下载目录",
     "浏览器和下载工具默认往这扔文件。清之前先看一眼有没有还要用的。"),
    (("installers", "installer", "setup", "updates", "update"), "安装包与更新残留",
     "装完就没用的安装程序和更新包。留最新一个以防要修复安装，其余可清。"),
    (("recyclebin", "recycle"), "回收站",
     "删除的文件暂存在这，清空之后才真正释放空间。"),
    (("nvidia", "drivers", "driver", "intel"), "驱动与显卡组件",
     "硬件驱动或显卡运行库。删了对应硬件或游戏就不能用。"),
    (("cef", "electron", "chromium", "webview2", "webview"), "内嵌浏览器内核",
     "用网页技术做的软件自带的内核目录。跟着那个软件走，别单独删。"),
    (("squirrel", "packages"), "软件版本目录",
     "软件安装或自动更新留下的版本目录。保留最新的，旧的可以清。"),
    (("appdata", "roaming", "localappdata"), "用户程序数据根目录",
     "所有软件存配置和数据的总仓库。里面每个子目录一般对应一个软件，别整个删。"),
    (("documents", "文档", "desktop", "桌面"), "用户资料目录",
     "你自己放文件的地方。删之前一定确认里面没有要留的东西。"),
]


def _local_hint(name: str) -> tuple[str, str]:
    """按目录名给一句人话说明，返回 (角色, 说明)。最长关键词优先，避免被短词抢先。"""
    flat = _flat(name)
    if len(flat) < 2:
        return "", ""
    best: tuple[int, str, str] | None = None
    for words, role, note in _LOCAL_HINTS:
        for w in words:
            wf = _flat(w)
            if len(wf) < 2 or wf not in flat:
                continue
            if best is None or len(wf) > best[0]:
                best = (len(wf), role, note)
    return (best[1], best[2]) if best else ("", "")


def know(name: str, extra: str = "") -> dict:
    """解释某个文件夹或软件名是什么。只查本机：内置表 + 本机软件词库，不联网。"""
    raw = (name or "").strip()
    if not raw:
        return {"ok": False, "local": True, "error": "缺少名称"}
    sw = _known_software(raw)
    role, note = _local_hint(raw)
    if sw:
        return {"ok": True, "local": True, "kind": "软件数据", "owner": sw,
                "note": "看着是「%s」留下的目录。" % sw
                        + (note or "跟着这个软件的安装位置走，一般不用单独清。")}
    if role:
        return {"ok": True, "local": True, "kind": role, "owner": "", "note": note}
    # 兜底：从上级目录名反推这是谁的
    if extra:
        up = os.path.basename(os.path.dirname(extra.rstrip("\\/")))
        owner = _known_software(up) if up else ""
        if owner:
            return {"ok": True, "local": True, "kind": "软件数据", "owner": owner,
                    "note": "挂在「%s」目录下面，应该属于它。" % owner}
    return {"ok": False, "local": True,
            "error": "内置资料里没有这一条。判断不了就先别删，进目录看看里面装的是什么。"}



def fast_available() -> bool:
    return bool(mft.available())


# --------------------------------------------------------------- 清理建议表
def _env(*names: str) -> str:
    for n in names:
        v = os.environ.get(n)
        if v:
            return v
    return ""


def _suggestions() -> list[dict]:
    local = _env("LOCALAPPDATA")
    roaming = _env("APPDATA")
    win = _env("SystemRoot", "WINDIR") or r"C:\Windows"
    out = [
        {
            "id": "temp", "name": "临时文件",
            "why": "软件安装、解压与运行时产生的中间文件，使用完毕后不再需要。清理不会影响任何设置。",
            "paths": [_env("TEMP"), os.path.join(win, "Temp")],
            "safety": "safe",
        },
        {
            "id": "browser_cache", "name": "浏览器缓存",
            "why": "Edge / Chrome 缓存的网页图片与脚本。收藏、密码与登录状态均不受影响，仅首次打开网页略慢。",
            "paths": [
                os.path.join(local, r"Microsoft\Edge\User Data\Default\Cache"),
                os.path.join(local, r"Microsoft\Edge\User Data\Default\Code Cache"),
                os.path.join(local, r"Google\Chrome\User Data\Default\Cache"),
                os.path.join(local, r"Google\Chrome\User Data\Default\Code Cache"),
            ],
            "safety": "safe",
        },
        {
            "id": "win_update", "name": "Windows 更新安装包",
            "why": "系统更新下载的安装包，安装完成后不再需要。系统升级过程中请勿清理。",
            "paths": [os.path.join(win, r"SoftwareDistribution\Download")],
            "safety": "safe", "admin": True,
        },
        {
            "id": "thumbnails", "name": "缩略图缓存",
            "why": "资源管理器用于显示图片预览的缩略图缓存，删除后会自动重建。",
            "paths": [os.path.join(local, r"Microsoft\Windows\Explorer")],
            "safety": "safe", "filter": ("thumbcache", "iconcache"),
        },
        {
            "id": "crash", "name": "崩溃转储与日志",
            "why": "软件崩溃时生成的诊断文件，主要用于开发分析，日常使用无需保留。",
            "paths": [
                os.path.join(local, "CrashDumps"),
                os.path.join(local, r"Microsoft\Windows\WER"),
                os.path.join(_env("ProgramData"), r"Microsoft\Windows\WER"),
            ],
            "safety": "safe",
        },
        {
            "id": "gpu_cache", "name": "显卡着色器缓存",
            "why": "显卡为游戏预编译的着色器缓存。删除后会自动重建，首次进入游戏可能略有延迟。",
            "paths": [
                os.path.join(local, "D3DSCache"),
                os.path.join(local, r"NVIDIA\DXCache"),
                os.path.join(local, r"NVIDIA\GLCache"),
                os.path.join(local, r"AMD\DxCache"),
            ],
            "safety": "safe",
        },
        {
            "id": "wechat", "name": "微信缓存（图片/视频/文件）",
            "why": "微信浏览过的图片、视频与文件缓存。清理不会丢失文字聊天记录，但这些媒体需要重新下载。",
            "paths": [
                os.path.join(_env("USERPROFILE"), r"Documents\WeChat Files"),
                os.path.join(_env("USERPROFILE"), "xwechat_files"),
            ],
            "safety": "care", "filter": ("cache", "video", "file"),
        },
        {
            "id": "recycle", "name": "回收站",
            "why": "已删除的文件暂存于此处占用空间，清空后无法恢复。",
            "paths": [], "safety": "safe", "special": "recycle",
        },
    ]
    return out


def _measure(paths: list[str], pats: tuple[str, ...] | None, deadline: float) -> tuple[int, int]:
    total = 0
    files = 0
    for base in paths:
        if not base or not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            if time.time() > deadline:
                return total, files
            if pats:
                dirnames[:] = [d for d in dirnames if any(p in d.lower() for p in pats)]
            for fn in filenames:
                try:
                    total += os.path.getsize(os.path.join(dirpath, fn))
                    files += 1
                except OSError:
                    continue
    return total, files


_SUGGEST: dict = {"at": 0.0, "data": None}


def suggest(deadline_each: float = 4.0, force: bool = False) -> dict:
    # 打开面板别每次都重新量一遍：两分钟内沿用上次结果，清理之后再重算
    if not force and _SUGGEST["data"] and time.time() - _SUGGEST["at"] < 120:
        return _SUGGEST["data"]
    items = []
    for s in _suggestions():
        if s.get("special") == "recycle":
            size = _recycle_size()
            items.append({**{k: v for k, v in s.items() if k != "paths"}, "size": size, "files": 0})
            continue
        size, files = _measure([p for p in s["paths"] if p], s.get("filter"), time.time() + deadline_each)
        items.append({**{k: v for k, v in s.items() if k != "paths"}, "size": size, "files": files})
    items.sort(key=lambda x: x["size"], reverse=True)
    data = {"ok": True, "items": items, "at": time.time()}
    _SUGGEST["at"] = time.time()
    _SUGGEST["data"] = data
    return data


def _recycle_size() -> int:
    """回收站里到底占多少：用 shell 查不便，直接遍历各盘的 $Recycle.Bin。"""
    total = 0
    for d in drives():
        rb = os.path.join(d["path"], "$Recycle.Bin")
        size, _files, _ok = _walk_size(rb, time.time() + 2.5)
        total += size
    return total


# ------------------------------------------------------------------ 执行清理
def clean(ids: list[str]) -> dict:
    wanted = set(ids or [])
    freed = 0
    removed = 0
    errors = 0
    for s in _suggestions():
        if s["id"] not in wanted:
            continue
        if s.get("special") == "recycle":
            if _empty_recycle():
                freed += 0
                removed += 1
            else:
                errors += 1
            continue
        for base in s["paths"]:
            if not base or not os.path.isdir(base):
                continue
            for dirpath, dirnames, filenames in os.walk(base, topdown=False):
                if s.get("filter") and dirpath == base:
                    # 只清指定子目录（例如只清 WeChat Files\Cache）
                    dirnames[:] = []
                for fn in filenames:
                    full = os.path.join(dirpath, fn)
                    try:
                        sz = os.path.getsize(full)
                    except OSError:
                        sz = 0
                    try:
                        os.remove(full)
                        freed += sz
                        removed += 1
                    except OSError:
                        errors += 1
                if s.get("filter") and dirpath == base:
                    continue
                try:
                    if not os.listdir(dirpath):
                        os.rmdir(dirpath)
                except OSError:
                    pass
        invalidate(s["paths"][0] if s["paths"] else "")
    _SUGGEST["data"] = None  # 清完了要重新量，不能拿旧数字糊弄
    for letter in ("C", "D", "E", "F", "G", "H", "I", "J"):
        with _VOL_LOCK:
            st = _VOLS.get(letter)
        if st and st.get("vol") is not None:
            drop_volume(letter)  # 目录表里的数字也过期了，下次打开重读
    return {"ok": True, "freed": freed, "removed": removed, "errors": errors,
            "text": f"清掉 {_human(freed)}，删除 {removed} 个文件" + (f"，{errors} 个正被占用跳过" if errors else "")}


def _empty_recycle() -> bool:
    try:
        flags = 0x1 | 0x2 | 0x4  # NoConfirmation | NoProgress | NoSound
        res = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags)
        return res in (0, -2147418113)  # 第二个是"已经是空的"
    except Exception:
        return False


def open_folder(path: str) -> bool:
    try:
        os.startfile(_norm(path))  # noqa: S606 - 打开资源管理器是用户明确要求
        return True
    except Exception:
        return False
