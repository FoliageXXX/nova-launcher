"""更新日志：每个版本的改动写在这里，设置页与 GitHub 的发布说明共用同一份。

只记录确实发生过的改动，不追补历史版本；更早的版本请在发布页查阅。
"""
from __future__ import annotations

RELEASES = [
    {
        "version": "1.3.0",
        "date": "2026-12-28",
        "items": [
            "文档库的检索范围由桌面、文档、下载三个目录扩展至全部固定磁盘：纳入 OneDrive、D 至 G 盘内的"
            "文档与资料目录，以及各磁盘根目录；系统目录、程序目录与缓存目录一律跳过；单次收录上限为 20000 条。",
            "文档页列表改为逐帧分批呈现，扫描期间不再阻塞页面；后台扫描期间，统计数字每数秒刷新一次。",
            "路径自愈遇到多个同名可执行文件时，列出全部候选路径供用户选择；选定后写入记录，"
            "不再默认采用首条结果。",
            "首次启动出现空白内核窗口的问题已修复：内核配置改为双重校验并重试，接管主窗口前隐藏多余的内核窗口；"
            "若十二秒内仍无法接管，则自动重启内核进程。",
            "设置页新增「检查更新」与「更新日志」：可直接从发布页获取新版本安装包并完成安装，"
            "无需手动下载压缩包。",
            "顶栏品牌标识仅保留 NOVA，副标题已移除。",
        ],
        "items_en": [
            "The document index now covers every fixed drive: OneDrive, the document and reference folders on "
            "drives D to G, and the root of each disk are included, while system, program and cache directories "
            "are skipped; a single pass is capped at 20,000 entries.",
            "The document list now renders in batches, frame by frame, and no longer blocks the page during a "
            "scan; the counts refresh every few seconds while the scan runs in the background.",
            "When path healing encounters several executables sharing one name, all candidate paths are listed "
            "for the user to choose from; the selected path is written to the record instead of the first match.",
            "The blank renderer window on first launch has been fixed: the renderer profile is validated twice "
            "with a retry, surplus renderer windows are hidden before the main window is adopted, and the "
            "renderer is restarted automatically if adoption fails within twelve seconds.",
            "Settings now provides Check for updates and Changelog: a new build can be retrieved from the "
            "release page and installed directly, without downloading an archive by hand.",
            "The top bar shows NOVA only; the subtitle has been removed.",
        ],
    },
]
