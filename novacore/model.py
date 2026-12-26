"""Build the unified app index from raw Windows sources."""
from __future__ import annotations

import hashlib
import os
import re
import time

from . import known

# ----------------------------------------------------------------------------- noise
_DOC_EXT = {".chm", ".txt", ".pdf", ".htm", ".html", ".hlp", ".rtf", ".url", ".msi", ".log"}
_NOISE = re.compile(
    r"(uninstall|uninst|卸载|remove|修复|^repair|readme|read me|说明|help|帮助|文档|documentation"
    r"|manual|手册|website|网站|官网|网页|homepage|主页|release notes|发布说明|更新说明|license|许可"
    r"|changelog|更新日志|faqs?|frequently asked|samples?|tutorial|example|^about|details"
    r"|redistributable|redist|runtime|运行库|\.net runtime|\.net framework|desktop runtime|vc\+\+"
    r"|directx|安全更新|hotfix|补丁|^update|updater|error reporter|crash|app recovery|gethelp"
    r"|skin format|localization|reference|^mso|^olk$|licensemanagershellext|plugin sdk|uxp webview"
    r"|driver|驱动|sdk|系统软件|physx|hdaudio|management engine|serial io|dokan|java \d+ update"
    r"|版本信息|使用问题反馈|入门|^samples$|^history$|^license$|^website$|反馈中心"
    r"|^publisher$|^wab$|^wabmig$|^tabtip$|^steps recorder$|^iexplore$|^iediagcmd$|^sdxhelper$"
    r"|^unload kernel module$|^runtime modifier|^lua documentation$|^plugin ?sdk|更新程序"
    r"|^store$|^wt$|^olk$|^mso.*|^uninstall.*|^卸载|^readme$|^检查更新|^检查升级|^更新到新版本)",
    re.I,
)
_JUNK_DIR = {"新建文件夹", "new folder", "桌面", "desktop", "download", "downloads", "temp", "tmp"}
# entries that are really a help page / readme / website stub, not a program
_HELPISH = re.compile(
    r"^(关于|关于此|访问|阅读|read\s?me|about|whats\s?new|what's\s?new|history|release notes"
    r"|帮助|help|说明|使用说明|更新说明|许可|license|官网|主页|网站|website|homepage)",
    re.I,
)
_BAD_EXE = re.compile(
    r"(unins|uninstall|setup|installer|install|update|updater|crash|report|helper|service|svc$"
    r"|repair|remove|elevat|admin|register|diagnost|diag$|vc_?redist|dxsetup)",
    re.I,
)

# 卸载器：不混进主列表，单独一个分区
_UNINST_NAME = re.compile(
    r"^\s*(卸载|移除|uninstall|uninstaller|unins\d*|remove\b)|"
    r"(卸载|uninstall|unins\d*|uninstaller|卸载程序)\s*$",
    re.I,
)
_UNINST_EXE = re.compile(
    r"[\\/](unins\d*|uninst|uninst\d*|uninstall|uninstaller|wsuninstaller|uninstsetup|"
    r"卸载[^\\/]*)\.exe$",
    re.I,
)


def is_uninstaller(name: str, exe: str = "") -> bool:
    n = (name or "").strip()
    if not n:
        return False
    if _UNINST_NAME.search(n):
        # "HiBit Uninstaller" 这类本身是卸载工具的程序仍然算卸载器分区
        return True
    return bool(exe and _UNINST_EXE.search(exe))


_BRACKETS = re.compile(r"[\(\)\[\]（）【】「」『』<>《》]")
_NON_WORD = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")
_EDITION = re.compile(
    r"\b(x64|x86|64-bit|64bit|32-bit|32bit|64位|32位|beta|alpha|preview|insider|release candidate|rc|"
    r"portable|绿色版|官方版|正式版|最新版|stable|lts)\b",
    re.I,
)
_VER_SUFFIX = re.compile(r"\s*[-–—]?\s*(版本|version|ver\.?|v)\s*\d+(?:[.\d]*)\s*$", re.I)
_TRAILING_VER = re.compile(r"\s*[-–—]?\s*(?:v|ver\.?|version)?\s*\d+(?:[.\d]*)\s*$", re.I)


def clean_name(name: str) -> str:
    s = (name or "").strip()
    s = re.sub(r"\s*[-–—]\s*(快捷方式|shortcut)\s*$", "", s, flags=re.I)
    s = re.sub(r"\.(lnk|url|exe)$", "", s, flags=re.I)
    return s.strip()


def family_key(name: str) -> str:
    """Stable identity across renames, version bumps and new install paths."""
    n = (name or "").lower()
    n = _BRACKETS.sub(" ", n)
    n = _VER_SUFFIX.sub(" ", n)
    n = _EDITION.sub(" ", n)
    n = _YEAR.sub(" ", n)
    n = re.sub(r"\b(v|ver|version|版本)\s*\d+(\.\d+)*\b", " ", n)
    n = _TRAILING_VER.sub(" ", n)
    n = _NON_WORD.sub("", n)
    return n or _NON_WORD.sub("", (name or "").lower()) or "unknown"


def name_version(name: str) -> tuple:
    nums = re.findall(r"\d{2,4}(?:\.\d+)?", name or "")
    out = []
    for n in nums:
        try:
            out.append(float(n) if "." in n else int(n))
        except ValueError:
            pass
    return tuple(out)


def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


def initials(name: str) -> str:
    parts = re.findall(r"[A-Za-z0-9]+", name or "")
    return "".join(p[0].lower() for p in parts) if len(parts) > 1 else ""


# ----------------------------------------------------------------------------- categories
_BUILTIN = {
    "计算器", "记事本", "画图", "截图工具", "终端", "设置", "控制面板", "任务管理器", "事件查看器",
    "资源监视器", "性能监视器", "计算机管理", "任务计划程序", "远程桌面连接", "运行", "文件资源管理器",
    "时钟", "日历", "邮件", "地图", "天气", "录音机", "相机", "媒体播放器", "便笺", "入门", "获取帮助",
    "快速助手", "字符映射表", "放大镜", "讲述人", "屏幕键盘", "Windows 工具", "Windows 安全中心",
    "Windows 备份", "单击以执行", "命令面板", "服务", "系统信息", "注册表编辑器", "磁盘管理",
    "内存诊断", "实时字幕", "手机连接", "资讯", "Microsoft Defender", "旧版 Windows Media Player",
    "Administrative Tools", "Character Map", "Event Viewer", "Task Manager", "Control Panel",
    "Task Scheduler", "Resource Monitor", "Performance Monitor", "Computer Management",
    "Remote Desktop Connection", "File Explorer", "Notepad", "Paint", "Snipping Tool",
    "Terminal", "Settings", "Windows Tools", "Windows Security", "Windows Backup",
    "SnippingTool", "On-Screen Keyboard", "Magnify", "Narrator", "LiveCaptions", "Memory Diagnostics Tool",
    "GetHelp", "Quick Assist", "Run",
}

_CATS = [
    ("游戏", r"(steam|steamapps|epic games|epicgames|battle\.net|battlenet|ubisoft|uplay|ea app|ea desktop"
             r"|^ea$|origin|riot client|wegame|minecraft|我的世界|xbox|game bar|game plugins|playnite"
             r"|gog galaxy|curseforge|paradox launcher|游戏|英雄联盟|league of legends|原神|崩坏"
             r"|三角洲|delta force|valorant|counter-strike|cs2|dota|warcraft|starcraft|育碧|steam"
             r"|战地|battlefield|极限竞速|forza|solitaire|纸牌|poly bridge|bridge constructor"
             r"|cheat engine|wallpaper engine|lossless scaling|volcano|火山的女儿|betop|手柄"
             r"|小黑盒|simhub|r2modman|wemod|we mod|电竞|技能提示|ok-ww|网游|小游戏|游戏)"),
    ("设计", r"(photoshop|illustrator|indesign|premiere|after effects|lightroom|audition|acrobat"
             r"|adobe|figma|sketch|blender|3ds max|maya|cinema 4d|c4d|coreldraw|affinity|krita|gimp"
             r"|canva|axure|pixso|mastergo|剪映|capcut|美图|procreate|zbrush|keyshot|substance|rhino"
             r"|autocad|solidworks|catia|revit|sketchup|fusion 360|mediBang|paint|画图|mockingbot"
             r"|hitpaw|watermark|图片|图像|壁纸|wallpaper|墨刀|modao|figma|canva)"),
    ("开发", r"(visual studio|vscode|vs code|git|python|node\.?js|jetbrains|intellij|idea|pycharm"
             r"|webstorm|clion|rider|goland|datagrip|android studio|docker|postman|apifox|navicat"
             r"|dbeaver|xshell|finalshell|putty|winscp|filezilla|sublime|notepad\+\+|terminal"
             r"|powershell|command prompt|命令提示符|ida |x64dbg|fiddler|wireshark|unity|unreal|adb"
             r"|mobaxterm|termius|github|gitkraken|sourcetree|hxd|dev-?c\+\+|anaconda|jupyter|conda"
             r"|studio 3t|redis|mysql|sql server|oracle|vagrant|virtualbox|vmware|hyper-?v|arduino"
             r"|lm studio|ollama|comfyui|stable diffusion|接口|调试|代码|terminal|iterm|cmake"
             r"|swagger|jenkins|kubernetes|watt toolkit|javaws|java)"),
    ("办公", r"(\bword\b|excel|powerpoint|outlook|onenote|office|wps|钉钉|飞书|feishu|lark|企业微信"
             r"|wecom|slack|zoom|teams|notion|obsidian|typora|印象笔记|evernote|有道|石墨|腾讯会议"
             r"|xmind|processon|calibre|foxit|pdf|xodo|draw\.io|diagrams|visio|project|扫描|scanner"
             r"|打印机|printer|to do|clipchamp|power automate|doubao|豆包|chatgpt|deepseek|kimi"
             r"|通义|文心|claude|gemini|perplexity|copilot|翻译|translate|笔记|文档|表格"
             r"|\baccess\b|onenote|邮件|\bmail\b|actual budget|记账|元宝|词典|dictionary|考试|exam"
             r"|问卷|notes|必应)"),
    ("影音", r"(potplayer|vlc|mpc-?hc|foobar|aimp|spotify|netease|cloudmusic|网易云|qq音乐|bilibili"
             r"|哔哩|哔哩哔哩|iqiyi|爱奇艺|腾讯视频|youku|obs studio|audacity|handbrake|格式工厂"
             r"|kmplayer|musicbee|itunes|酷狗|酷我|千千|mpv|迅雷影音|dolby|realtek|nvidia broadcast"
             r"|bili|douyin|抖音|kook|musicfree|mineradio|music|音乐|player|播放器|录屏|screen recorder"
             r"|video|视频|captioner|字幕|photo|照片|电影和电视|媒体播放器|听歌识曲|vlc"
             r"|全民k歌|k歌|黑盒语音|语音|音频|收听|网易云音乐)"),
    ("网络", r"(chrome|edge|firefox|brave|opera|360浏览器|qq浏览器|搜狗|thunderbird|telegram|discord"
             r"|wechat|微信|weixin|^qq$|whatsapp|line|skype|clash|v2ray|v2rayn|nekoray|idm|internet download"
             r"|迅雷|百度网盘|baidunetdisk|阿里云盘|onedrive|dropbox|坚果云|vpn|proxy|fiddler"
             r"|bitcomet|bittorrent|speedtest|hula|网盘|云盘|123pan|123云盘|browser|浏览器"
             r"|mail|sakura|frp|远程|ssh|ftp|download|加速器|todesk|radmin|夸克|quark|kbot"
             r"|anydesk|向日葵|teamviewer|youtube|twitter|telegram)"),
    ("系统", r"(control panel|控制面板|设置|settings|ccleaner|优化|driver|驱动|nvidia|geforce|amd"
             r"|intel|asus|asustek|armoury|aida64|cpuz|cpu-z|gpu-z|hwinfo|rufus|7-zip|winrar|bandizip"
             r"|everything|powertoys|autoruns|process explorer|磁盘|分区|备份|backup|defender|安全"
             r"|火绒|电脑管家|task manager|任务管理器|系统|registry|regedit|磁盘清理|disk|设备管理器"
             r"|mem reduct|translucenttb|msi afterburner|rivatuner|afterburner|帧数|frameview"
             r"|hecate|g-menu|flydigi|melgeek|battery hub|pawnio|argus|astral|octans|hexgears|fhdr"
             r"|framegen|wallpaper|壁纸|uninstaller|hibit|watt toolkit|windows|armoury|fan|bios"
             r"|synaptics|logitech|razer|corsair|sharkoon|hyperx|雷蛇|罗技|realtek|audio console"
             r"|wiztree|wintoys|privazer|卡巴斯基|kaspersky|数据恢复|连点器|鼠大侠|电量|winget"
             r"|system information|图吧工具箱|电脑管家|清理|overlay|workbuddy|内存)"),
]


def _bounded(pattern: str) -> str:
    """把关键词表里每个字面别名两端加上「不紧贴英文字母」的护栏。

    原来这些表是裸的子串正则，`git` 于是命中了 Digital Extremes 里的 "di**git**al"，
    把一个游戏判成了开发工具；`idea`、`java`、`fan` 这类短词同理。显式写了正则片段
    （`dev-?c\\+\\+`、`\\bword\\b`、`^ea$`）的别名原样保留，不吃护栏。
    """
    out = []
    for tok in pattern.strip("()").split("|"):
        t = tok.strip()
        if not t:
            continue
        if "\\" in t or "?" in t or "[" in t or "^" in t or "$" in t:
            out.append(t)
            continue
        left = r"(?<![a-z])" if (t[0].isascii() and t[0].isalnum()) else ""
        right = r"(?![a-z])" if (t[-1].isascii() and t[-1].isalnum()) else ""
        out.append(left + t + right)
    return "(" + "|".join(out) + ")"


# 关键词兜底表的编译版：只编译一次，护栏规则见 _bounded
_CATS_RX = [(cat, re.compile(_bounded(p), re.I)) for cat, p in _CATS]
# exe 名用：长词允许粘连（pythonw、mspaint、ecloudumountdisk），三个字母以内的短词仍要卡边，
# 否则 legit.exe 里的 git 又会把工具拖进开发
_CATS_STEM = [
    (cat, re.compile("(" + "|".join(
        (r"(?<![a-z])" + t.strip() + r"(?![a-z])")
        if (t.strip().isascii() and t.strip().isalnum() and len(t.strip()) < 4)
        else t.strip()
        for t in p.strip("()").split("|") if t.strip()
    ) + ")", re.I))
    for cat, p in _CATS
]

# 装在这些地方的多半就是游戏本体（Steam / Epic / GOG / 育碧 / EA / 暴雪的库）
_GAME_DIR = re.compile(
    r"(\\steamapps\\common\\|\\steamlibrary\\|\\epic games\\|\\gog games\\|\\gog galaxy\\games\\"
    r"|\\ubisoft game launcher\\games\\|\\ea games\\|\\origin games\\|\\battle\.net\\|\\wegameapps\\"
    r"|\\riot games\\|\\xboxgames\\|\\games\\)",
    re.I,
)
# 目录里躺着这些文件 = 接进了 Steam / 带了反作弊，基本只可能是游戏
_GAME_SIGNS = {"steam_api64.dll", "steam_api.dll", "steam_appid.txt", "easyanticheat", "battleye"}
_DIR_CACHE: dict = {}


def _dir_names(d: str) -> set:
    key = os.path.normcase(d or "")
    got = _DIR_CACHE.get(key)
    if got is None:
        try:
            got = {n.lower() for n in os.listdir(d)}
        except OSError:
            got = set()
        _DIR_CACHE[key] = got
    return got


def _is_game_place(exe: str, install_dir: str = "") -> bool:
    """看「装在哪」和「旁边有什么」——比看名字可靠得多。"""
    for p in (exe or "", install_dir or ""):
        if p and _GAME_DIR.search(p.replace("/", "\\")):
            return True
    base = os.path.basename((exe or "").replace("/", "\\")).lower()
    if base.endswith("-win64-shipping.exe") or base.endswith("-win32-shipping.exe"):
        return True  # UE 打包后的出货名
    d = install_dir or (os.path.dirname(exe) if exe else "")
    if not d or not os.path.isdir(d):
        return False
    names = _dir_names(d)
    if not names:
        return False
    if names & _GAME_SIGNS:
        return True
    # UE 打包痕迹要认到子目录，光有 Content / Binaries 太常见（Adobe、Office 都有）
    if os.path.isdir(os.path.join(d, "Content", "Paks")):
        return True
    for w in ("Win64", "Win32"):
        if os.path.isdir(os.path.join(d, "Binaries", w)):
            return True
    for n in names:
        if n.endswith("_data") and os.path.isfile(os.path.join(d, n, "globalgamemanagers")):
            return True
    return False


def guess_category(name: str, exe: str, publisher: str, desc: str = "", install_dir: str = "") -> str:
    # 认识的软件先认人：名字或 exe 名对得上已知软件表，直接定分类。
    # 关键词那套只做兜底，它靠字面片段匹配，容易被 “vision 里含 visio” 这类巧合坑到。
    hit = known.category_of(name, exe)
    if hit:
        return hit
    if name in _BUILTIN:
        return "系统"
    # 装进游戏库、或身边带 steam_api / 反作弊 / 引擎出货文件 —— 先认游戏
    if _is_game_place(exe, install_dir):
        return "游戏"
    # 发行商直接是游戏公司（Soulframe 的 Digital Extremes 就是这样认回来的）
    if known.is_game_publisher(publisher):
        return "游戏"
    # 名字和 exe 名允许粘连（MyDouyin、mspaint、GameSDK）；发行商/描述那栏必须严格分词，
    # 否则 “Microlive Vision” 里的 visio、“Digital Extremes” 里的 git 会把软件带沟里。
    stem = os.path.basename((exe or "").replace("/", "\\")).lower()
    if stem.endswith(".exe"):
        stem = stem[:-4]
    if re.search(r"\\(steamapps|games?|epic games|riot games|wegame)\\|\bgame\b", (exe or "").lower()):
        return "游戏"
    text_pub = " ".join([publisher or "", desc or ""]).lower()
    for cat, rx in _CATS_STEM:
        if rx.search((name or "").lower()):
            return cat
    for cat, rx in _CATS_RX:
        if text_pub.strip() and rx.search(text_pub):
            return cat
    for cat, rx in _CATS_STEM:
        if rx.search(stem):
            return cat
    return "其他"


# ----------------------------------------------------------------------------- helpers
def _icon_path_of(spec: str) -> str:
    if not spec:
        return ""
    m = re.match(r"^(.*?),\s*-?\d+\s*$", spec.strip())
    p = (m.group(1) if m else spec).strip().strip('"')
    return p


def _lnk_icon_ok(spec: str) -> bool:
    p = _icon_path_of(spec)
    return bool(p) and os.path.isfile(p)


_PF_BASES = [
    os.environ.get("ProgramFiles", r"C:\Program Files"),
    os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    os.environ.get("ProgramW6432", r"C:\Program Files"),
    r"D:\Program Files",
    r"E:\Program Files",
]


def guess_install_dir(name: str, hint: str = "") -> list[str]:
    """Candidate folders for an app whose registry install path is useless."""
    out: list[str] = []
    if hint and os.path.isdir(hint) and os.path.basename(hint.rstrip("\\")).lower() not in _JUNK_DIR:
        out.append(hint)
    nk = _NON_WORD.sub("", (name or "").lower())
    if len(nk) < 3:
        return out
    seen = set()
    for base in _PF_BASES:
        if not base or not os.path.isdir(base) or base in seen:
            continue
        seen.add(base)
        try:
            entries = os.listdir(base)
        except OSError:
            continue
        for entry in entries:
            p = os.path.join(base, entry)
            if not os.path.isdir(p):
                continue
            ek = _NON_WORD.sub("", entry.lower())
            if len(ek) < 3:
                continue
            if ek in nk or (len(ek) >= 5 and (nk.startswith(ek) or ek.startswith(nk[:6]))):
                out.append(p)
            # vendor folder: C:\Program Files\Adobe\* , ...\Microsoft Office\*
            try:
                subs = os.listdir(p)
            except OSError:
                continue
            for sub in subs:
                sp = os.path.join(p, sub)
                if not os.path.isdir(sp):
                    continue
                sk = _NON_WORD.sub("", sub.lower())
                if not sk:
                    continue
                if sk in nk or (len(sk) >= 6 and nk.startswith(sk[:10])) or (len(nk) >= 6 and sk.startswith(nk[:8])):
                    out.append(sp)
    return out[:6]


def discover_exe(install_dir: str, app_name: str) -> str:
    """Find the likely main executable inside an install folder."""
    if not install_dir or not os.path.isdir(install_dir):
        return ""
    if os.path.basename(install_dir.rstrip("\\")).lower() in _JUNK_DIR:
        return ""
    target = _NON_WORD.sub("", (app_name or "").lower())
    best_name = ("", -1.0)
    best_big = ("", 0)
    for root, dirs, files in os.walk(install_dir):
        depth = root[len(install_dir):].count(os.sep)
        if depth >= 4:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d.lower() not in
                   {"uninstall", "install", "setup", "redist", "redistributable", "support", "docs",
                    "doc", "help", "locales", "resources", "plugins", "cache", "logs", "unins000"}]
        for fn in files:
            if not fn.lower().endswith(".exe"):
                continue
            stem = os.path.splitext(fn)[0]
            if _BAD_EXE.search(stem):
                continue
            full = os.path.join(root, fn)
            try:
                size = os.path.getsize(full)
            except OSError:
                size = 0
            s = _NON_WORD.sub("", stem.lower())
            score = -1.0
            if target and s == target:
                score = 100 - depth * 4
            elif target and len(s) > 3 and (s in target or target in s):
                score = 60 - depth * 4
            elif target and len(target) > 3 and target in s:
                score = 40 - depth * 4
            if score > best_name[1]:
                best_name = (full, score)
            if depth <= 2 and size > best_big[1]:
                best_big = (full, size)
    if best_name[1] > 0:
        return best_name[0]
    if best_big[1] >= 8 * 1024 * 1024:
        return best_big[0]
    return ""


# ----------------------------------------------------------------------------- building
def build_apps(raw: dict, version_cache: dict | None = None, want_version=None) -> tuple[list[dict], dict]:
    version_cache = dict(version_cache or {})
    cands: list[dict] = []

    def add(**kw):
        kw.setdefault("exe", "")
        kw.setdefault("args", "")
        kw.setdefault("cwd", "")
        kw.setdefault("lnk", "")
        kw.setdefault("aumid", "")
        kw.setdefault("icon_spec", "")
        kw.setdefault("desc", "")
        kw.setdefault("publisher", "")
        kw.setdefault("version", "")
        kw.setdefault("install_dir", "")
        kw.setdefault("modified", "")
        kw.setdefault("rank", 1)
        kw.setdefault("sources", set())
        cands.append(kw)

    # 1) Start Menu shortcuts --------------------------------------------------
    for l in raw.get("lnk") or []:
        target = (l.get("target") or "").strip()
        if not target:
            continue
        if os.path.splitext(target)[1].lower() in _DOC_EXT:
            continue
        # a shortcut that merely opens a document in Notepad/WordPad is not software
        if os.path.basename(target).lower() in ("notepad.exe", "wordpad.exe"):
            arg = (l.get("args") or "").strip().strip('"')
            if os.path.splitext(arg)[1].lower() in _DOC_EXT:
                continue
        name = clean_name(os.path.splitext(os.path.basename(l.get("path") or ""))[0])
        if not name:
            continue
        add(
            name=name,
            exe=target,
            args=l.get("args") or "",
            cwd=l.get("workdir") or "",
            lnk=l.get("path") or "",
            icon_spec=l.get("icon") or "",
            desc=l.get("desc") or "",
            modified=l.get("modified") or "",
            rank=3,
            sources={"startmenu"},
        )

    # 2) shell:AppsFolder (classic + UWP) -------------------------------------
    for a in raw.get("shellapps") or []:
        appid = (a.get("appid") or "").strip()
        name = clean_name(a.get("name") or "")
        if not appid or not name:
            continue
        low = appid.lower()
        if low.endswith(".exe"):
            if len(appid) > 2 and appid[1] == ":" and os.path.isfile(appid):
                add(name=name, exe=appid, rank=4, sources={"shellapps"})
            continue
        if appid.startswith("{"):
            tail = appid.split("}", 1)[-1].lstrip("\\")
            if not tail.lower().endswith(".exe"):
                continue
            for base in ("C:\\Program Files", "C:\\Program Files (x86)", "D:\\Program Files", "E:\\Program Files"):
                p = os.path.join(base, tail)
                if os.path.isfile(p):
                    add(name=name, exe=p, rank=4, sources={"shellapps"})
                    break
            continue
        if "!" in appid:
            add(name=name, aumid=appid, rank=4, sources={"shellapps"}, kind="uwp")
        elif appid.startswith("Microsoft.AutoGenerated.") and _HELPISH.search(name):
            continue  # file/help stub such as "About Java" or "ReadMe"
        elif appid.lower().startswith(("http://", "https://", "www.")) or appid.lower().endswith(".url"):
            continue  # a website shortcut, not software
        else:
            add(name=name, aumid=appid, rank=3, sources={"shellapps"}, kind="shell")

    # 3) Installed-program registry (metadata + orphans) ----------------------
    meta_by_family: dict[str, dict] = {}
    for u in raw.get("uninstall") or []:
        nm = clean_name(u.get("name") or "")
        if not nm:
            continue
        fk = family_key(nm)
        meta_by_family.setdefault(fk, u)
        icon_raw = (u.get("icon") or "").strip().strip('"')
        icon_exe = _icon_path_of(icon_raw)
        loc = (u.get("location") or "").strip().strip('"')
        looks_uninstaller = bool(re.search(r"(unins|uninstall|setup|installer)", os.path.basename(icon_exe or ""), re.I))
        if icon_exe and os.path.isfile(icon_exe) and icon_exe.lower().endswith(".exe") and not looks_uninstaller:
            add(
                name=nm,
                exe=icon_exe,
                icon_spec=icon_raw,
                version=(u.get("version") or "").strip(),
                publisher=(u.get("publisher") or "").strip(),
                install_dir=loc or os.path.dirname(icon_exe),
                rank=2,
                sources={"registry"},
            )
        elif loc and os.path.isdir(loc):
            found = discover_exe(loc, nm)
            add(
                name=nm,
                exe=found,
                version=(u.get("version") or "").strip(),
                publisher=(u.get("publisher") or "").strip(),
                install_dir=loc,
                icon_spec=found or icon_raw,
                rank=1,
                sources={"registry"},
            )

    # 4) App Paths ------------------------------------------------------------
    for ap in raw.get("apppaths") or []:
        exe = (ap.get("exe") or "").strip().strip('"')
        if not exe or not exe.lower().endswith(".exe") or not os.path.isfile(exe):
            continue
        nm = clean_name(os.path.splitext(os.path.basename(exe))[0])
        add(name=nm, exe=exe, rank=2, sources={"apppaths"})

    # 5) dedupe by executable path -------------------------------------------
    by_exe: dict[str, list[dict]] = {}
    loose: list[dict] = []
    for c in cands:
        if c["exe"]:
            key = os.path.normcase(os.path.normpath(c["exe"]))
            by_exe.setdefault(key, []).append(c)
        else:
            loose.append(c)

    groups: list[list[dict]] = list(by_exe.values()) + [[c] for c in loose]

    merged: list[dict] = []
    for g in groups:
        g.sort(key=lambda c: (-c["rank"], len(c["name"] or "")))
        base = dict(g[0])
        base["sources"] = set()
        base["variants"] = []
        for c in g:
            base["sources"] |= c["sources"]
            for f in ("version", "publisher", "install_dir", "desc", "args", "cwd"):
                if not base.get(f) and c.get(f):
                    base[f] = c[f]
            if not base.get("lnk") and c.get("lnk"):
                base["lnk"] = c["lnk"]
            if not base.get("aumid") and c.get("aumid"):
                base["aumid"] = c["aumid"]
            spec = c.get("icon_spec") or ""
            if spec and (_lnk_icon_ok(spec) or not _lnk_icon_ok(base.get("icon_spec") or "")):
                if not base.get("icon_spec") or _lnk_icon_ok(spec):
                    base["icon_spec"] = spec
            if c["name"] and c["name"] not in [v["name"] for v in base["variants"]]:
                base["variants"].append({"name": c["name"], "exe": c.get("exe") or "", "version": c.get("version") or ""})
        merged.append(base)

    # 6) merge families (same product, different version folder) --------------
    fams: dict[str, list[dict]] = {}
    for app in merged:
        fams.setdefault(family_key(app["name"]), []).append(app)

    apps: list[dict] = []
    now = time.time()
    for fk, group in fams.items():
        def score(a):
            exists = bool(a["exe"]) and os.path.isfile(a["exe"])
            return (
                1 if exists else 0,
                1 if a["exe"] else 0,
                a["rank"],
                name_version(a["name"]),
                version_tuple(a.get("version") or ""),
            )

        group.sort(key=score, reverse=True)
        best = dict(group[0])
        best["sources"] = set()
        best["variants"] = []
        for a in group:
            best["sources"] |= a["sources"]
            for f in ("version", "publisher", "install_dir", "args", "cwd", "lnk", "aumid", "icon_spec", "desc"):
                if not best.get(f) and a.get(f):
                    best[f] = a[f]
            label = a["name"]
            if label and label not in [v["name"] for v in best["variants"]]:
                best["variants"].append({"name": label, "exe": a.get("exe") or "", "version": a.get("version") or ""})

        # metadata enrichment from the uninstall registry
        meta = meta_by_family.get(fk)
        if meta:
            best["version"] = best.get("version") or (meta.get("version") or "").strip()
            best["publisher"] = best.get("publisher") or (meta.get("publisher") or "").strip()
            pi = (meta.get("location") or "").strip().strip('"')
            if pi and os.path.isdir(pi):
                best["install_dir"] = best.get("install_dir") or pi

        exe = best.get("exe") or ""
        aumid = best.get("aumid") or ""
        # last resort: the registry install path was junk — look for the app around Program Files
        if not exe and not aumid:
            for cand_dir in guess_install_dir(name := best["name"], best.get("install_dir") or ""):
                found = discover_exe(cand_dir, name)
                if found:
                    exe = found
                    best["exe"] = found
                    best["install_dir"] = cand_dir
                    best["icon_spec"] = found
                    break
        if not best.get("install_dir") and exe:
            best["install_dir"] = os.path.dirname(exe)
        if not best.get("icon_spec"):
            best["icon_spec"] = exe or aumid or ""

        # version fallback via the executable itself (cached across scans)
        if not best.get("version") and exe and os.path.isfile(exe) and want_version:
            key = os.path.normcase(exe)
            try:
                stamp = int(os.path.getmtime(exe))
            except OSError:
                stamp = 0
            cached = version_cache.get(key)
            if cached and cached[0] == stamp:
                best["version"] = cached[1]
            else:
                v = want_version(exe) or ""
                version_cache[key] = [stamp, v]
                best["version"] = v

        name = best["name"]
        exists = bool(exe) and os.path.isfile(exe)
        aumid = best.get("aumid") or ""
        if exe:
            kind = "win32"
        elif aumid and "!" in aumid:
            kind = "uwp"
        elif aumid:
            kind = "shell"
        else:
            kind = "folder"
        low_value = bool(_NOISE.search(name)) or (not exe and not aumid)
        uninst = is_uninstaller(name, exe)
        if uninst:
            low_value = False  # 卸载器有自己的分区，不占"工具与组件"开关

        apps.append(
            {
                "id": hashlib.sha1(fk.encode("utf-8")).hexdigest()[:12],
                "family": fk,
                "name": name,
                "section": "uninstall" if uninst else "apps",
                "exe": exe,
                "args": best.get("args") or "",
                "cwd": best.get("cwd") or "",
                "lnk": best.get("lnk") or "",
                "aumid": aumid,
                "kind": kind,
                "icon_spec": best.get("icon_spec") or exe,
                "version": best.get("version") or "",
                "publisher": best.get("publisher") or "",
                "install_dir": best.get("install_dir") or "",
                "category": guess_category(
                    name, exe, best.get("publisher") or "", best.get("desc") or "",
                    best.get("install_dir") or "",
                ),
                "desc": best.get("desc") or "",
                "sources": sorted(best["sources"]),
                "variants": [v for v in best["variants"] if v["name"] != name],
                "exists": exists or bool(aumid),
                "low_value": low_value,
                "added": now,
            }
        )

    apps.sort(key=lambda a: a["name"].lower())
    return apps, version_cache
