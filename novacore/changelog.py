"""更新日志：每个版本的改动写在这里，设置页与 GitHub 的发布说明共用同一份。

只记录确实发生过的事，不补写历史。看不到的旧版本请到发布页翻。
"""
from __future__ import annotations

RELEASES = [
    {
        "version": "1.3.0",
        "date": "2026-12-28",
        "items": [
            "文档库不再只扫桌面、文档、下载：所有固定磁盘都会扫，系统目录、程序目录、缓存目录一律跳过，"
            "总上限提到 2 万条，扫描途中就把结果交给界面。",
            "文档页列表改成按帧分批铺，扫描期间不会再整页卡住；后台扫描时每几秒自动补一次计数。",
            "路径自愈遇到多个同名程序（正式版、便携版经常同名）时，把完整路径列出来让你选，"
            "选完才写回记录，不再替你挑第一个。",
            "首次启动那个带两条提示条的空白窗口：内核配置预热改为双重校验并重试，收编前隐藏多余的内核窗口，"
            "十几秒还收不进来自动把内核重开一次。",
            "设置页新增「检查更新」和「更新日志」：能从发布页直接取新版本的安装包并安装，不必再手动拖压缩包。",
            "顶栏品牌只留 NOVA，去掉了副标。",
        ],
        "items_en": [
            "The document index no longer stops at Desktop, Documents and Downloads: every fixed drive is "
            "scanned, system, program and cache folders are skipped, the cap is 20,000 entries, and results "
            "reach the page while the scan is still running.",
            "The document list fills frame by frame, so the page no longer locks up during a scan; the count "
            "catches up every few seconds in the background.",
            "When path self-healing meets several exes with the same name (installer and portable copies often "
            "share one), it lists the full paths and waits for your pick instead of taking the first match.",
            "The blank window with two bars on first run: the renderer profile is verified twice and retried, "
            "stray renderer windows are hidden before adoption, and the renderer is restarted if it cannot be "
            "adopted within twelve seconds.",
            "Settings gained \"Check for updates\" and \"Changelog\": a new build can be fetched from the "
            "release page and installed directly, no more dragging zip files around.",
            "The top bar carries NOVA only; the sub-label is gone.",
        ],
    },
]
