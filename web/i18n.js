/* ============================================================ 界面双语
   界面文案一律以中文写在源码里，这里在渲染完成后按对照表译成英文；
   切回中文时把原文按节点还原。好处是 app.js 不用改一行，坏处是新增文案
   要在这里补一条对照——所以常见句子另配了规则，带数字的也能译。 */
(function () {
  const KEY = "nova.lang";
  let lang = "zh";
  try {
    const v = localStorage.getItem(KEY);
    if (v === "en" || v === "zh") lang = v;
  } catch (e) { /* 存不住也不影响本次切换 */ }

  /* 词条：左边原样出现在源码里，右边是英文 */
  const D = {
    /* —— 顶栏与通用 —— */
    "Nova 启动器": "Nova Launcher",
    "启动器": "Launcher",
    "软件": "Apps",
    "文档": "Documents",
    "图片": "Images",
    "视频": "Videos",
    "音频": "Audio",
    "文件": "Files",
    "存储": "Storage",
    "设置": "Settings",
    "扫描软件": "Rescan apps",
    "扫描": "Scan",
    "自动同步中": "Auto-sync on",
    "正在读取本机软件…": "Reading installed apps…",
    "正在扫描本机软件…": "Scanning installed apps…",
    "搜索应用、发布者或路径": "Search apps, publishers or paths",
    "搜索应用（磁盘文件请使用空间页顶部的检索框）": "Search apps (use the storage search box for disk files)",
    "搜索应用、我的条目、文件、页面…（输入 > 执行命令）": "Search apps, entries, files, pages… (type > for commands)",
    "搜索软件、我的条目、文件、页面…（输入 > 执行命令）": "Search apps, entries, files, pages… (type > for commands)",
    "清除": "Clear",
    "添加": "Add",
    "全部": "All",
    "全部应用": "All apps",
    "全部文档": "All documents",
    "全部图片": "All images",
    "全部视频": "All videos",
    "全部音频": "All audio",
    "库": "Library",
    "最近": "Recent",
    "最近使用": "Recent",
    "常用": "Frequent",
    "已固定": "Pinned",
    "卸载项": "Uninstallers",
    "卸载与维护": "Uninstall & maintain",
    "平铺": "Tiles",
    "分类": "Categories",
    "密度": "Density",
    "宽松": "Roomy",
    "标准": "Standard",
    "紧凑": "Compact",
    "网格": "Grid",
    "列表": "List",
    "大图标": "Large icons",
    "详细信息": "Details",
    "查看方式": "View",
    "分组": "Group",
    "智能排序": "Smart order",
    "名称": "Name",
    "版本": "Version",
    "次数": "Launches",
    "分类名称，回车确定": "Category name, press Enter",
    "默认「我的」": "Defaults to “Mine”",
    "输入 PowerShell 命令，回车执行": "Type a PowerShell command, press Enter",
    "PowerShell 命令": "PowerShell command",
    "PowerShell 输出": "PowerShell output",
    "命令栏": "Command bar",
    "打开 PowerShell 命令": "Open PowerShell command",
    "窗口": "Window",
    "最小化": "Minimise",
    "最大化": "Maximise",
    "关闭": "Close",
    "空间与清理": "Storage & clean-up",
    "扫描当前界面": "Scan the current page",
    "刷新": "Refresh",
    "上一级": "Up one level",
    "在此处打开终端": "Open a terminal here",
    "鼠标态": "Pointer",

    /* —— 软件页 —— */
    "游戏": "Games",
    "设计": "Design",
    "开发": "Development",
    "办公": "Office",
    "影音": "Media",
    "网络": "Network",
    "系统": "System",
    "其他": "Other",
    "我的": "Mine",
    "我的分类": "My categories",
    "自动分类": "Auto-categorise",
    "按名称与发布者判定，可能不准确": "Judged by name and publisher, may be off",
    "自动分类开关": "Auto-categorise toggle",
    "自动分类开关：按名称与发布者判定，可能不准确": "Auto-categorise: judged by name and publisher, may be off",
    "未找到匹配的应用": "No matching apps",
    "请更换关键词，或在设置中开启「显示工具与组件」。": "Try another keyword, or enable “Show tools and components” in Settings.",
    "搜索结果": "Search results",
    "此分类暂无内容": "Nothing in this category",
    "请更换关键词，或检查设置中是否隐藏了低优先级条目。": "Try another keyword, or check whether low-priority entries are hidden in Settings.",
    "可切换左侧其他分类，或重新执行扫描。": "Pick another category on the left, or run a scan again.",
    "启动": "Launch",
    "管理员启动": "Launch as admin",
    "以管理员身份启动": "Launch as administrator",
    "其它版本": "Other versions",
    "路径变更记录": "Path change history",
    "从列表中隐藏": "Hide from list",
    "发布者": "Publisher",
    "类别": "Category",
    "安装位置": "Install location",
    "启动目标": "Launch target",
    "应用标识": "App ID",
    "Windows 商店应用": "Windows Store app",
    "商店应用": "Store app",
    "启动次数": "Launch count",
    "索引来源": "Index source",
    "位置": "Location",
    "我的世界": "Minecraft",
    "打开": "Open",
    "打开所在位置": "Open file location",
    "打开位置": "Open location",
    "更多": "More",
    "固定": "Pin",
    "固定到顶部": "Pin to top",
    "取消固定": "Unpin",
    "复制": "Copy",
    "复制启动路径": "Copy launch path",
    "地址": "Address",
    "启动路径": "Launch path",
    "设置标签…": "Set tags…",
    "加入场景…": "Add to scene…",
    "编辑条目…": "Edit entry…",
    "删除条目": "Delete entry",
    "卸载该软件…": "Uninstall this app…",
    "重新提取图标": "Re-extract icon",
    "＋新建分类并归入…": "+ New category and assign…",
    "取消": "Cancel",
    "保存": "Save",
    "选择": "Choose",
    "呼出": "Summon",
    "添加条目": "Add entry",
    "网页": "Web page",
    "文件夹": "Folder",
    "命令": "Command",
    "场景": "Scene",
    "参数": "Arguments",
    "备注": "Note",
    "包含": "Contains",
    "已存在的标签：": "Existing tags:",
    "松手添加": "Drop to add",
    "网址丢进来就是网页应用，文件夹丢进来就是入口": "Drop a URL for a web app, or a folder as an entry",
    "添加网页 / 文件夹 / 命令 / 场景": "Add web page / folder / command / scene",
    "用空格或逗号分隔，最多 8 个": "Separate with spaces or commas, up to 8",
    "留空自动取": "Leave blank to auto-fill",
    "可选": "Optional",
    "分类管理": "Category manager",
    "新建分区": "New section",
    "新建分类": "New category",
    "新分区名称，如「工作」「游戏」": "New section name, e.g. Work or Games",
    "默认输出设备": "Default output device",
    "默认「我的」": "Defaults to “Mine”",

    /* —— 文档 / 文件 —— */
    "Word 文档": "Word document",
    "Excel 表格": "Excel sheet",
    "PPT 演示文稿": "PowerPoint deck",
    "PDF 文档": "PDF document",
    "文本文档": "Text document",
    "压缩文件": "Archive",
    "压缩包": "Archive",
    "快捷方式": "Shortcut",
    "网页文件": "Web page file",
    "此电脑": "This PC",
    "应用程序": "Application",
    "程序": "Program",
    "安装包": "Installer",
    "代码": "Code",
    "批处理文件": "Batch file",
    "命令脚本": "Command script",
    "光盘映像": "Disc image",
    "Markdown 文档": "Markdown document",
    "日志文件": "Log file",
    "写字板文档": "WordPad document",
    "JSON 文件": "JSON file",
    "XML 文件": "XML file",
    "Python 源文件": "Python source",
    "JavaScript 文件": "JavaScript file",
    "TypeScript 文件": "TypeScript file",
    "样式表": "Stylesheet",
    "文档类型": "Document types",
    "表格": "Sheets",
    "文本": "Text",
    "文件类型": "File types",
    "全选": "Select all",
    "文档搜索": "Search documents",
    "搜索文档名、目录或扩展名": "Search by document name, folder or extension",
    "搜索图片文件名": "Search image file names",
    "搜索视频文件名": "Search video file names",
    "搜索音频文件名": "Search audio file names",
    "在当前文件夹中搜索": "Search in this folder",
    "在该分类下暂无文件": "No files in this category",
    "该分类下暂无文件": "No files in this category",
    "尚未建立文档索引": "No document index yet",
    "首次进入文档库时，将在后台扫描桌面、文档、下载等目录，通常需要数秒。": "The first visit indexes Desktop, Documents and Downloads in the background; it usually takes a few seconds.",
    "可点击右上角扫描按钮重新整理，或将文件放入桌面 / 文档 / 下载目录。": "Click Scan at the top right to re-index, or put files in Desktop / Documents / Downloads.",
    "正在整理文档…": "Organising documents…",
    "正在整理": "Organising",
    "还没有索引到": "Nothing indexed yet",
    "首次进入时会在后台扫描": "The first visit scans in the background",
    "常用目录，一般几秒钟。": "common folders only, a few seconds.",
    "把": "Put",
    "放进桌面 / 下载 /": "into Desktop / Downloads /",
    "目录，或点右上角重新扫描。": "folders, or click Rescan at the top right.",
    "正在读取目录…": "Reading folder…",
    "此文件夹为空": "This folder is empty",
    "可以返回上一级，或换一个位置。": "Go up one level, or pick another location.",
    "无法读取该位置": "Cannot read this location",
    "无法读取该文件夹": "Cannot read this folder",
    "正在读取…": "Reading…",
    "读取中…": "Reading…",
    "常用位置": "Common places",
    "自动化": "Automation",
    "新建文件夹": "New folder",
    "新建文件夹失败": "Could not create the folder",
    "删除": "Delete",
    "删除失败": "Delete failed",
    "归类失败": "Could not assign",
    "文件夹名，回车确认": "Folder name, press Enter",
    "再次右键即可删除该文件夹": "Right-click again to delete this folder",
    "归到文件夹": "Move to folder",
    "归到文件夹": "Move to folder",
    "该分类下暂无文件": "No files here",
    "全部移到系统回收站，随时可以还原": "All of them go to the Recycle Bin and can be restored",
    "只统计 .lnk；桌面上的文件、文件夹和网页链接都不动": "Counts .lnk only; desktop files, folders and web links stay untouched",

    /* —— 媒体 —— */
    "截图": "Screenshots",
    "游戏截图": "Game captures",
    "照片": "Photos",
    "素材": "Assets",
    "游戏录像": "Game recordings",
    "桌面录屏": "Screen recordings",
    "影视": "Films",
    "专辑": "Albums",
    "音乐": "Music",
    "录音": "Recordings",
    "正在设置…": "Applying…",
    "上一张（←）": "Previous (←)",
    "下一张（→）": "Next (→)",
    "放大": "Zoom in",
    "缩小": "Zoom out",
    "适应": "Fit",
    "适应窗口（0）": "Fit to window (0)",
    "按原图 1:1 显示（1）": "Actual pixels 1:1 (1)",
    "关闭（Esc）": "Close (Esc)",
    "正在解码原图…": "Decoding the original…",
    "该格式无法解码": "This format cannot be decoded",
    "浏览器内核不支持该格式（HEIC / TIFF 等）": "The rendering core cannot decode this format (HEIC / TIFF …)",
    "解码中…": "Decoding…",
    "上一首": "Previous track",
    "下一首": "Next track",
    "播放": "Play",
    "暂停": "Pause",
    "播放 / 暂停（空格）": "Play / pause (Space)",
    "静音": "Mute",
    "音量": "Volume",
    "音量（独占直推时调的是系统输出音量）": "Volume (system level while exclusive)",
    "播放模式": "Play mode",
    "播放模式：列表循环": "Play mode: repeat list",
    "循环": "Repeat",
    "循环播放": "Repeat",
    "列表循环": "Repeat list",
    "单曲循环": "Repeat one",
    "播完就停": "Stop after this",
    "单个视频循环播放": "Loop this video",
    "循环已关": "Loop off",
    "关闭播放器": "Close player",
    "关闭视频": "Close video",
    "高保真独占": "Exclusive output",
    "高保真独占：开（WASAPI 直推原样位流）": "Exclusive: on (WASAPI bit-perfect)",
    "高保真独占：关 · 全部走系统混音": "Exclusive: off · everything goes through the system mixer",
    "这条是无损音频": "This is a lossless track",
    "要不要走独占直推？独占时别的软件会没声音": "Route it exclusively? Other apps will lose sound meanwhile.",
    "独占直推": "Exclusive",
    "普通播放": "Normal playback",
    "记住": "Remember",
    "记住本次选择，不再询问": "Remember this choice, stop asking",
    "单声道": "Mono",
    "立体声": "Stereo",
    "声道": "Channels",
    "整张塞进舞台": "Fit on stage",
    "外部播放": "External player",
    "· 外部播放": "· external player",

    /* —— 存储 —— */
    "可清理": "Safe",
    "谨慎": "Careful",
    "勿删": "Keep",
    "清理建议": "Clean-up advice",
    "地图": "Map",
    "进入": "Open",
    "打开文件夹": "Open folder",
    "在当前磁盘中检索文件或文件夹": "Search files or folders on this drive",
    "统计中…": "Measuring…",
    "正在统计该文件夹…": "Measuring this folder…",
    "该文件夹为空，或当前账号无访问权限。": "This folder is empty, or the account cannot read it.",
    "正在检索…": "Searching…",
    "该盘中没有名称包含「": "Nothing on this drive matches “",
    "用": "",
    "项": "items",
    "个文件": "files",
    "文件夹": "Folder",
    "单个文件": "Single file",
    "属于": "Belongs to",
    "归属": "Belongs to",
    "其余为占用较小的项目，合计占比有限，可在列表视图中逐项查看。": "The rest are small items; switch to the list view to inspect them one by one.",
    "暂无说明，删除前请先确认目录内容。": "No description yet — check the folder before deleting anything.",
    "再次点击，删除至回收站": "Click again to delete to the Recycle Bin",
    "内置资料里没有这一条。判断不了就先别删。": "Not in the built-in notes. If unsure, leave it.",
    "本地说明": "Local notes",
    "确认删除「": "Delete “",
    "」？再次点击将移入回收站，可在回收站还原。": "”? Click again to move it to the Recycle Bin; it can be restored.",
    "正在删除…": "Deleting…",
    "数据已更新": "Data updated",
    "删除未完成": "Delete did not finish",
    "清理建议": "Clean-up advice",
    "可腾出": "Can free",
    "正在统计…": "Measuring…",
    "正在逐项统计，请稍候…": "Measuring item by item, one moment…",
    "需要管理员权限的目录": "Needs administrator rights",
    "正在清理，请勿关闭窗口…": "Cleaning, please keep the window open…",
    "清理完成": "Clean-up finished",
    "再次点击，确认清理": "Click again to confirm",
    "清理操作不可撤销，确认后开始执行。": "Clean-up cannot be undone; confirming runs it.",
    "尚未勾选任何项目": "Nothing selected yet",
    "无法读取该磁盘的目录表": "Cannot read this drive's folder table",
    "扫描磁盘": "Scan the drive",
    "扫描完成，占用数据已更新。": "Scan finished, usage updated.",
    "正在重新读取": "Re-reading",
    "的目录表…": " folder table…",
    "的目录表并刷新占用数据": " folder table and refresh usage",
    "请先在左侧选择磁盘": "Pick a drive on the left first",
    "请先在左侧选择需要扫描的磁盘。": "Pick the drive to scan on the left first.",
    "此电脑": "This PC",
    "盘": "drive",
    "可用": "free",
    "剩余": "free",
    "已用": "used",
    "空间与清理": "Storage & clean-up",

    /* —— 设置页 —— */
    "外观": "Appearance",
    "主题": "Theme",
    "六套静面材质，同一浅底、深字，只换材质与主色": "Six flat materials; same light base and dark ink, only material and accent change",
    "墨鎏金": "Molten gold",
    "霜烫金": "Frosted gold",
    "曜钻白": "Diamond white",
    "玉髓青": "Jade",
    "英伦表": "Pocket watch",
    "月相盘": "Moon phase",
    "侧栏分类的判定方式": "How the rail categorises apps",
    "管理分类": "Manage categories",
    "按名称与发布者推断归类，判定可能不准确；关闭后侧栏改用你在侧栏新建的分类": "Categories are inferred from name and publisher and may be off; when off, the rail uses the sections you create",
    "数据与退出": "Data and quit",
    "配置、缓存与图标均保存在本机": "Settings, caches and icons all stay on this machine",
    "数据目录": "Data folder",
    "数据目录 —": "Data folder —",
    "退出 Nova": "Quit Nova",
    "退出": "Quit",
    "关闭启动器与后台扫描": "Close the launcher and its background scanning",
    "声音": "Sound",
    "播放走的是系统默认输出设备；WAV 可走高保真独占直推": "Playback uses the default output device; WAV can go exclusive",
    "输出设备": "Output device",
    "播放没声音": "Playback is silent",
    "把\"正在出声却被静音或音量 0\"的会话恢复过来": "Restore sessions that are playing but muted or at volume 0",
    "修复声音": "Fix sound",
    "播放器上的波形开关：WAV 原样位流直推声卡，绕开系统混音器——独占期间音量合成器里不会有 Nova 这一条，音量用播放器上的推子": "The waveform switch on the player pushes WAV straight to the sound card, bypassing the system mixer; while exclusive, Nova disappears from the volume mixer, so use the player's fader",
    "音量合成器": "Volume mixer",
    "视频和界面里的声音那条会显示成“Nova 启动器”，可以单独拖它的滑块": "Video and in-app sound show up as “Nova Launcher” in the mixer and can be adjusted on their own",
    "关于与更新": "About & updates",
    "版本信息与离线更新包": "Version info and offline update packages",
    "当前版本": "Current version",
    "构建时间 —": "Built —",
    "构建时间": "Built",
    "程序目录": "Program folder",
    "更新": "Update",
    "选择他人发来的 Nova 更新包（.zip），确认后程序将自动替换文件并重启": "Pick a Nova update package (.zip); after confirmation the files are replaced and the app restarts",
    "选择更新包": "Choose package",
    "安装并重启": "Install and restart",
    "未选择更新包": "No package chosen",
    "更新包由版本发布者提供，安装前会校验包内版本与完整性。": "Packages come from the release publisher; version and integrity are verified before installing.",
    "在线更新": "Online update",
    "直接问发布页有没有新版本，有新版本就下载安装，不必再手动找压缩包": "Ask the release page for a newer build and install it here, no manual zip needed",
    "检查更新": "Check for updates",
    "下载并安装": "Download & install",
    "尚未检查": "Not checked yet",
    "检查需要联网；取不到就当作没有新版本，不影响本地使用。": "Checking needs a network connection; if it fails, nothing local changes.",
    "更新日志": "Changelog",
    "这个版本改了什么": "What changed in this version",
    "检查中…": "Checking…",
    "正在连接发布页…": "Contacting the release page…",
    "没有检查成功": "Check failed",
    "下载中…": "Downloading…",
    "正在下载安装包，完成后程序会自动重启，期间请不要关闭它。": "Downloading the package; the app restarts when it finishes, so leave it open",
    "找到多个": "Found several",
    "首选": "Suggested",
    "取消": "Cancel",
    "何时重新扫描本机软件": "When to rescan installed apps",
    "立即扫描": "Scan now",
    "自动扫描": "Auto scan",
    "按设定间隔在后台检测新安装或更新后的软件": "Checks for newly installed or updated apps in the background",
    "扫描间隔": "Scan interval",
    "1 分钟": "1 minute",
    "5 分钟": "5 minutes",
    "15 分钟": "15 minutes",
    "30 分钟": "30 minutes",
    "1 小时": "1 hour",
    "6 小时": "6 hours",
    "每天": "Daily",
    "上次扫描 —": "Last scan —",
    "桌面整理": "Desktop tidy-up",
    "将桌面快捷方式统一收纳至本页": "Gather desktop shortcuts on this page",
    "重新统计": "Recount",
    "桌面快捷方式": "Desktop shortcuts",
    "看清单": "Show list",
    "一键清理": "Clean up",
    "侧栏顺序": "Rail order",
    "左侧各版块的上下排列": "Top-to-bottom order of the left rail",
    "恢复默认": "Restore defaults",
    "内容与图标": "Content and icons",
    "条目的显示范围与图标提取": "Which entries show, and how icons are extracted",
    "紧凑视图": "Compact view",
    "同屏显示更多应用": "Fit more apps on screen",
    "显示工具与组件": "Show tools and components",
    "运行库、驱动、更新器等低优先级条目": "Low-priority entries such as runtimes, drivers and updaters",
    "图标全部正常": "All icons are fine",
    "重新提取约需 1 分钟，期间可继续使用": "Re-extraction takes about a minute; keep using the app meanwhile",
    "修复": "Fix",
    "重新提取": "Re-extract",
    "已索引 —": "Indexed —",
    "尚未扫描": "Not scanned yet",
    "浏览": "Browse",
    "标签": "Tags",
    "场景": "Scenes",

    /* —— 提示语 —— */
    "路径已复制": "Path copied",
    "复制失败": "Copy failed",
    "数据目录暂不可用": "Data folder unavailable",
    "读取失败": "Read failed",
    "没有需要修复的图标": "No icons need fixing",
    "分类创建失败": "Could not create the category",
    "上移": "Move up",
    "下移": "Move down",
    "桌面暂无快捷方式": "No desktop shortcuts",
    "尚未扫描": "Not scanned yet",
    "从未": "Never",
    "刚刚": "just now",
    "无法打开该文件": "Cannot open this file",
    "无法打开浏览器": "Cannot open the browser",
    "找不到该位置": "Location not found",
    "未命名": "Untitled",
    "设置": "Settings",
    "完成": "Done",
    "退出码": "Exit code",
    "启动失败": "Launch failed",
    "已固定到顶部": "Pinned to top",
    "已取消固定": "Unpinned",
    "已从列表隐藏（设置中可恢复）": "Hidden from the list (restore in Settings)",
    "已恢复显示": "Shown again",
    "已开启自动分类": "Auto-categorising on",
    "已关闭自动分类，侧栏改用自建分类": "Auto-categorising off; the rail uses your own sections",
    "侧栏顺序已恢复默认": "Rail order restored",
    "正在启动": "Launching",
    "正在以管理员身份启动": "Launching as administrator",
    "已自动修正启动路径：": "Launch path corrected: ",
    "正在重新整理文档…": "Re-indexing documents…",
    "正在重新扫描本机软件…": "Rescanning installed apps…",
    "扫描中": "Scanning",
    "扫描中…": "Scanning…",
    "扫描文档": "Scan documents",
    "重新整理本机文档索引": "Re-index all documents",
    "重新扫描本机已安装的软件": "Rescan installed apps",
    "分区": "Sections",
    "其他 ": "Other ",
    " 项": " items",
    "未找到「": "Nothing matches “",
    "」": "”",

    /* —— 状态栏与计数（拼在一条句子里的碎词） —— */
    "已索引": "Indexed",
    "个应用": "apps",
    "可见": "visible",
    "卸载器": "uninstallers",
    "上次扫描": "Last scan",
    "上次": "Last",
    "耗时": "took",
    "桌面": "Desktop",
    "下载": "Downloads",
    "最近": "Recent",

    /* —— 列表表头、驱动器与零碎按钮 —— */
    "类型": "Type",
    "大小": "Size",
    "修改日期": "Modified",
    "名称": "Name",
    "＋ 新建": "+ New",
    "＋新建": "+ New",
    "修复图标": "Fix icons",
    "系统盘": "System",
    "本地磁盘": "Local Disk",
    "新加卷": "New Volume",
    "数据盘": "Data",
    "可移动磁盘": "Removable",
    "个图标是字母兜底": "icons fell back to letters",
    "个图标待修": "icons to fix",
    "路径": "Path",
    "占比": "Share",
    "内容说明": "What it is",
    "建议": "Advice",
    "有损": "lossy",
    "无损": "lossless",
    "联网查询用途": "Look it up",
    "查看说明": "read the notes",
    "NVIDIA 显卡": "NVIDIA graphics",
    "AMD 显卡": "AMD graphics",
    "Intel 显卡": "Intel graphics",
    "微软": "Microsoft",
    "显卡": "graphics",
    "微星": "MSI",
    "华硕": "ASUS",
    "技嘉": "GIGABYTE",
    "七彩虹": "Colorful",
    "影驰": "Galax",
    "联想": "Lenovo",
    "戴尔": "Dell",
    "惠普": "HP",
    "三星": "Samsung",
    "英特尔": "Intel",
    "未确认": "Unconfirmed",

    /* —— 播放器上会随状态改写的那几句 —— */
    "高保真独占：一直开 · 无损 WAV 直接 WASAPI 直推（点一下改成每次询问）": "Exclusive: always on · lossless WAV pushed straight to WASAPI (click to ask each time)",
    "高保真独占：每次询问 · 无损文件开播前问你一句（点一下改成一直开）": "Exclusive: ask each time · lossless files prompt before playing (click to keep it on)",
    "高保真独占：关 · 全部走系统混音（点一下改成每次询问）": "Exclusive: off · everything through the system mixer (click to ask each time)",
    "高保真独占：一直开 · 无损 WAV 直接直推声卡": "Exclusive: always on · lossless WAV straight to the sound card",
    "高保真独占：每次询问 · 无损开播前问你一句": "Exclusive: ask each time · prompts before lossless playback",
    "高保真独占：关 · 全部走系统混音": "Exclusive: off · everything through the system mixer",
    "关闭播放器（Esc）": "Close player (Esc)",
    "关闭（Esc）": "Close (Esc)",
    "这张是缩略图": "Thumbnail placeholder"
  };

  /* 存储页那张「这个文件夹是干什么的」说明表由后端给出，字符串是固定的，
     这里按原文逐条对上英文；后端没改，界面上就还是双语一套。 */
  const SN = {
    "Windows 组件仓库": ["Component store", "系统组件的历史版本仓库，由 Windows 自行维护。删除会导致组件缺失或系统更新失败。", "Archive of previous versions of system components, maintained by Windows. Deleting it breaks components and updates."],
    "软件安装缓存": ["Installer cache", "软件安装与修复所需的安装包缓存，卸载、修复和升级均依赖此目录。请勿删除。", "Package cache required for installing and repairing software. Uninstall, repair and upgrade all depend on it."],
    "Windows 更新缓存": ["Windows Update cache", "系统更新的下载缓存，安装完成后可安全清理，需要时系统会重新下载。", "Download cache for system updates. Safe to clear once installed; Windows downloads again when needed."],
    "系统临时文件 / 日志": ["System temp and logs", "系统运行产生的临时文件与日志，可安全清理，系统会在需要时重新生成。", "Temporary files and logs produced by the system. Safe to clear; regenerated as needed."],
    "Windows 系统文件": ["Windows system files", "操作系统的核心文件，缺失将导致系统无法启动。请勿删除。", "Core operating system files. Missing files prevent Windows from starting."],
    "Windows 系统": ["Windows", "操作系统本体，含组件仓库、驱动与字体。请勿删除。", "The operating system itself, including the component store, drivers and fonts."],
    "系统交换 / 休眠文件": ["Swap and hibernation files", "与内存配合使用的系统文件，容量由系统管理。如需关闭休眠，请在系统设置中操作，不建议手动删除。", "System files used alongside memory; sizing is managed by Windows. Turn hibernation off in Settings rather than deleting them."],
    "回收站": ["Recycle Bin", "已删除文件的暂存区。清空即彻底删除，无法恢复。", "Holding area for deleted files. Emptying it deletes them for good."],
    "系统还原点": ["System restore points", "系统还原点的数据。如需释放空间，请在系统设置中限制还原点占用。", "Data for restore points. Limit their size in Settings to free space."],
    "安装包缓存": ["Package cache", "Visual Studio、VC 运行库等组件的安装缓存，卸载与修复时需要调用。请勿删除。", "Install cache for Visual Studio, VC runtimes and similar; needed for uninstall and repair."],
    "当前用户的临时文件": ["Your temporary files", "软件解压、安装与运行时产生的临时文件，可安全清理；正在运行的程序可能重新生成少量文件。", "Temp files from unpacking, installing and running apps. Safe to clear; running apps may recreate a few."],
    "微软商店应用的数据": ["Store app data", "微软商店应用的存档与缓存。整体删除会丢失应用数据，建议仅清理其中的缓存子目录。", "Saved data and caches for Store apps. Deleting the whole folder loses app data; clear only cache subfolders."],
    "微信聊天文件": ["WeChat chat files", "微信的聊天记录、图片、视频与接收文件。删除后聊天内容无法恢复。", "Chat history, images, videos and received files from WeChat. Deleted chats cannot be recovered."],
    "QQ / 微信的账号数据": ["QQ / WeChat account data", "聊天记录、表情与登录信息。删除后需重新登录，且可能丢失聊天记录。", "Chat history, stickers and sign-in details. You will have to sign in again and may lose chats."],
    "Edge 浏览器缓存": ["Edge cache", "网页临时资源缓存。清除不影响收藏、密码与登录状态，仅首次打开网页略慢。", "Temporary web resources. Clearing keeps favourites, passwords and sign-ins; pages load slower once."],
    "Chrome 浏览器缓存": ["Chrome cache", "网页缓存，清除不影响收藏与密码。", "Web cache. Clearing keeps favourites and passwords."],
    "下载文件夹": ["Downloads", "浏览器与软件下载的文件存放位置，请确认内容后再清理。", "Where browsers and apps save downloads. Check the contents before clearing."],
    "个人文件夹": ["Personal folders", "个人文件目录，删除后无法恢复，请谨慎操作。", "Your own files. Deleted items cannot be recovered."],
    "免安装软件的安装目录": ["Portable apps", "安装在用户目录下的软件，无需管理员权限。删除等同于卸载，建议使用软件自带的卸载程序。", "Apps installed under your user folder without administrator rights. Deleting equals uninstalling; prefer the app's own uninstaller."],
    "用户数据总目录": ["User data root", "当前账号下所有软件的配置与缓存，分为 Local / Roaming / LocalLow 三层，可进入查看具体项目。", "Settings and caches of every app for this account, split into Local / Roaming / LocalLow."],
    "所有用户的个人文件夹": ["All users' folders", "每个 Windows 账号对应一个文件夹，包含桌面、文档、下载与软件配置。", "One folder per Windows account, each holding Desktop, Documents, Downloads and app settings."],
    "用户文件夹": ["User folder", "当前账号的桌面、文档、下载与软件数据均位于此目录。", "Desktop, Documents, Downloads and app data for the current account all live here."],
    "NVIDIA 显卡驱动": ["NVIDIA drivers", "显卡驱动及其组件。请使用官方卸载程序，勿手动删除。", "Graphics drivers and their components. Use the official uninstaller."],
    "显卡着色器缓存": ["Shader cache", "图形着色器缓存，删除后会自动重建，首次加载可能略有延迟。", "Graphics shader cache; rebuilt automatically, with a slightly slower first load."],
    "Steam 游戏本体": ["Steam game files", "游戏本体文件。如需删除，请在 Steam 客户端中卸载。", "The game itself. Uninstall through the Steam client instead of deleting."],
    "Steam 游戏库": ["Steam library", "Steam 已下载的游戏与清单文件。", "Downloaded games and manifest files."],
    "前端项目的依赖包": ["Project dependencies", "开发项目使用的第三方依赖，删除后可通过 npm install 重新安装。", "Third-party packages for a development project; reinstall with npm install."],
    "开发工具缓存": ["Build tool cache", "构建工具下载的依赖缓存，删除后下次构建会重新下载。", "Dependency cache downloaded by build tools; fetched again on the next build."],
    "缓存 / 日志目录": ["Cache and logs", "软件自身的缓存或日志目录，删除后通常可由软件自动重建。", "An app's own cache or log folder; usually recreated automatically."],
    "软件安装目录": ["Program Files", "64 / 32 位软件的默认安装位置。直接删除文件夹等同于强制卸载，建议使用卸载程序。", "Default install location for 64 / 32-bit software. Deleting a folder equals a forced uninstall."],
    "所有用户的公共数据": ["Shared program data", "供整台电脑共享的软件数据，包含配置、缓存与安装包。", "Program data shared by the whole machine: settings, caches and installers."]
  };
  const SD = {};   /* 说明句：中文原文 → 英文，单独一张表 */
  Object.keys(SN).forEach((k) => {
    D[k] = SN[k][0];
    SD[SN[k][1]] = SN[k][2];
  });

  /* 带数字的句子：按模板译，避免为每种组合写一条 */
  const R = [
    [/^(\d+) 个盘 · 共 (.+) · 剩 (.+)$/, (m) => `${m[1]} drives · ${m[2]} total · ${m[3]} free`],
    [/^共 (\d+) 项 · 占用最大的 3 项合计 (\d+)%( · 极速模式)?$/, (m) => `${m[1]} items · top 3 = ${m[2]}%${m[3] ? " · turbo mode" : ""}`],
    [/^共 (\d+) 项( · 其他 (\d+) 项)?$/, (m) => `${m[1]} items`],
    [/^(\d+) 个文件$/, (m) => `${m[1]} files`],
    [/^(\d+) 张$/, (m) => `${m[1]} files`],
    [/^(\d+) 个应用$/, (m) => `${m[1]} apps`],
    [/^已索引 (\d+) 个应用$/, (m) => `${m[1]} apps indexed`],
    [/^(\d+) 次$/, (m) => `${m[1]} launches`],
    [/^(\d+) 个快捷方式$/, (m) => `${m[1]} shortcuts`],
    [/^(\d+) 分钟前$/, (m) => `${m[1]} min ago`],
    [/^(\d+) 小时前$/, (m) => `${m[1]} h ago`],
    [/^(\d+) 天前$/, (m) => `${m[1]} d ago`],
    [/^上次 (.+) · (\d+)s$/, (m) => `Last ${m[1]} · ${m[2]}s`],
    [/^每 (.+)$/, (m) => `Every ${m[1].toLowerCase()}`],
    [/^· 每 (.+)$/, (m) => `· every ${m[1].toLowerCase()}`],
    [/^· 自动扫描已关$/, () => "· auto scan off"],
    [/^共 (\d+) 份$/, (m) => `${m[1]} files`],
    [/^(\d+) 项$/, (m) => `${m[1]} items`],
    [/^(\d+)% 可用$/, (m) => `${m[1]}% free`],
    [/^(\d+) 个$/, (m) => `${m[1]}`],
    [/^已用 (\d+)% 剩余 (.+)$/, (m) => `used ${m[1]}% · ${m[2]} free`],
    [/^共 (\d+) 份 · 占用最大的 3 项合计 (\d+)%$/, (m) => `${m[1]} files · top 3 = ${m[2]}%`],
    [/^(\d+) 个盘$/, (m) => `${m[1]} drives`],
    [/^已索引 (\d+) 个应用 · 可见 (\d+) · 卸载器 (\d+)$/, (m) => `Indexed ${m[1]} apps · ${m[2]} visible · ${m[3]} uninstallers`],
    [/^已索引 (\d+) 个应用$/, (m) => `${m[1]} apps indexed`],
    [/^上次扫描 (.+?) · 耗时 ([\d.]+)s$/, (m) => `Last scan ${tr(m[1]) || m[1]} · ${m[2]}s`],
    [/^上次 (.+?) · 耗时 ([\d.]+)s$/, (m) => `Last ${tr(m[1]) || m[1]} · ${m[2]}s`],
    [/^上次 (.+?) · (\d+)s$/, (m) => `Last ${tr(m[1]) || m[1]} · ${m[2]}s`],
    [/^共 (\d+) 个应用$/, (m) => `${m[1]} apps in total`],
    [/^扫描 ([A-Z]) 盘$/, (m) => `Scan drive ${m[1]}`],
    [/^(\d+) 个图标是字母兜底$/, (m) => `${m[1]} icons fell back to letters`],
    [/^(\d+) 个图标待修$/, (m) => `${m[1]} icons to fix`],
    [/^([A-Z]): (.+)　已用 (\d+)%　剩余 (.+)$/, (m) => `${m[1]}: ${tr(m[2]) || m[2]} · ${m[3]}% used · ${m[4]} free`],
    [/^([A-Z]): (系统盘|本地磁盘|新加卷|数据盘|可移动磁盘)$/, (m) => `${m[1]}: ${tr(m[2]) || m[2]}`],
    [/^(\d+) 个图标正常$/, (m) => `${m[1]} icons are fine`],
    [/^共 (\d+) 项 · 占用最大的 3 项合计 (\d+)%/, (m) => `${m[1]} items · top 3 = ${m[2]}%`],
    [/^(\d+) 个应用 · (.+) 更新$/, (m) => `${m[1]} apps · updated ${m[2]}`],
    [/^(.+?) 启动路径已自动更新 → (.+)$/, (m) => `${m[1]} launch path updated → ${m[2]}`],
    [/^(.+?) 启动路径已修正 → (.+)$/, (m) => `${m[1]} launch path corrected → ${m[2]}`],
    [/^(.+?) 个应用$/, (m) => `${m[1]} apps`],
    /* —— 存储页 —— */
    [/^([A-Z]): (.+?) · 已用 (.+) \/ (.+) · 可用 (.+)$/, (m) => `${m[1]}: ${tr(m[2]) || m[2]} · ${m[3]} used of ${m[4]} · ${m[5]} free`],
    [/^(\d+) 个文件 · 属于 (.+)$/, (m) => `${m[1]} files · belongs to ${m[2]}`],
    [/^主要包含：(.+)$/, (m) => `Contains: ${m[1]}`],
    [/^通用数据(.+?)，由某个软件自行创建。用途不明时请勿删除，可点击「联网查询用途」查看说明。$/, (m) => `Generic ${tr(m[1]) || m[1]} created by an app. Leave it if you are unsure; use “Look it up” to read more.`],
    [/^(\d+) 项 · 占用最大的 3 项合计 (\d+)%( · 极速模式)?$/, (m) => `${m[1]} items · top 3 = ${m[2]}%${m[3] ? " · turbo" : ""}`],
    [/^目录表已就绪 · (\d+) 项( · 点「(.+?)」可重新读取)?$/, (m) => `Folder table ready · ${m[1]} items${m[2] ? ` · click [${tr(m[3]) || m[3]}] to reload` : ""}`],
    [/^(.+?) · 文件夹$/, (m) => `${m[1]} · folder`],
    [/^(.+?) · 文件$/, (m) => `${m[1]} · file`],
    [/^「(.+?)」的数据(文件夹|文件)（本机已安装该软件），(.+)$/, (m) => `Data ${m[2] === "文件夹" ? "folder" : "file"} for “${m[1]}” (installed here) with its settings, cache and saves.${m[3].length > 6 ? " Uninstall inside the app to remove it fully." : ""}`],
    [/^「(.+?)」的数据(文件夹|文件)，(.+)$/, (m) => `Data ${m[2] === "文件夹" ? "folder" : "file"} for “${m[1]}”, usually its settings, cache and saves.${m[3].length > 6 ? " Uninstall inside the app to remove it fully." : ""}`],
    [/^单个文件 · 属于 (.+)$/, (m) => `Single file · belongs to ${tr(m[1]) || m[1]}`],
    [/^名称显示为(.+?)，通常可安全清理；清理前请确认其中不含个人文件。$/, (m) => `Named like ${tr(m[1]) || m[1]}; usually safe to clear — check it holds no personal files first.`],
    [/^「(.+?)」软件创建的数据(文件夹|文件)，通常存放其设置、缓存或存档；删除后该软件将恢复初始状态。$/, (m) => `Data ${m[2] === "文件夹" ? "folder" : "file"} created by “${m[1]}”: settings, cache and saves. Deleting it resets that app.`],
    [/^([A-Z]): 盘$/, (m) => `${m[1]}: drive`],
    [/^上次 (.+?) · (\d+)s · 自动扫描已关$/, (m) => `Last ${tr(m[1]) || m[1]} · ${m[2]}s · auto scan off`],
    [/^自动扫描已(开|关|开启|关闭) · 自动分类已(开|关|开启|关闭)$/, (m) => `Auto scan ${/^开/.test(m[1]) ? "on" : "off"} · auto-categorise ${/^开/.test(m[2]) ? "on" : "off"}`],
    [/^设置 · 改动立即生效，仅保存在本机$/, () => "Settings · changes apply at once and stay on this machine"],
    [/^已用 (.+?) \/ (.+?) · 可用 (.+)$/, (m) => `${m[1]} used of ${m[2]} · ${m[3]} free`],
    [/^(.+?) · 已用 (\d+)% · 可用 (.+)$/, (m) => `${tr(m[1]) || m[1]} · ${m[2]}% used · ${m[3]} free`]
  ];

  const ATTRS = ["title", "placeholder", "aria-label"];
  const skipTag = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1 };

  function tr(s) {
    const key = s.trim();
    if (!key) return null;
    if (D[key] !== undefined) return D[key];
    if (SD[key] !== undefined) return SD[key];
    for (let i = 0; i < R.length; i++) {
      const m = R[i][0].exec(key);
      if (m) return R[i][1](m);
    }
    return null;
  }

  /* 长句里夹着已知短语时，做一次替换（例如「… · 极速模式」）。
     两道闸：替换后不能还剩汉字（剩了说明没认全，宁可整条留中文），
     也不碰软件名/文件名所在的节点（那里混译会把「网易云音乐」变成「网易云Music」）。 */
  function trFuzzy(s) {
    let out = s;
    let hit = false;
    Object.keys(D).forEach((k) => {
      if (k.length < 2) return;
      if (out.indexOf(k) >= 0) {
        out = out.split(k).join(D[k]);
        hit = true;
      }
    });
    if (!hit) return null;
    if (/[\u4e00-\u9fff]/.test(out)) return null;
    return out;
  }

  /* 这些节点里放的是软件名、文件名、路径，一律不译 */
  const KEEP_SEL = ".tile-name,.mtile-name,.doc-title,.fsrow .fs-name,.dl-item b,.drawer-name,#dName,#pvTitle,#pvSub,#ivName,#ivInfo,.tile .tile-sub";
  function isNameNode(el) {
    let p = el;
    for (let i = 0; i < 6 && p; i++) {
      if (p.classList && (p.classList.contains("tile-name") || p.classList.contains("mtile-name") ||
          p.classList.contains("doc-title") || p.id === "dName" || p.id === "pvTitle" ||
          p.classList.contains("fs-name"))) return true;
      p = p.parentElement;
    }
    return false;
  }

  const orig = new WeakMap();   // 文本节点/属性 → 中文原文
  let busy = false;

  function walkText(root) {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        const p = n.parentNode;
        if (!p || skipTag[p.nodeName]) return NodeFilter.FILTER_REJECT;
        if (!n.nodeValue || !/[\u4e00-\u9fff]/.test(n.nodeValue)) return NodeFilter.FILTER_REJECT;
        if (isNameNode(p.nodeType === 1 ? p : p.parentElement)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    const list = [];
    let n;
    while ((n = w.nextNode())) list.push(n);
    list.forEach((node) => {
      const raw = node.nodeValue;
      if (!orig.has(node)) orig.set(node, raw);
      const pad = raw.match(/^(\s*)[\s\S]*?(\s*)$/);
      const head = pad ? pad[1] : "";
      const tail = pad ? pad[2] : "";
      let out = tr(raw);
      if (out === null) out = trFuzzy(raw.trim());
      if (out === null) return;
      node.nodeValue = head + out + tail;
    });
  }

  function walkAttrs(root) {
    if (!root.querySelectorAll) return;
    const els = root.querySelectorAll("[title],[placeholder],[aria-label]");
    els.forEach((el) => {
      ATTRS.forEach((a) => {
        const v = el.getAttribute(a);
        if (!v || !/[\u4e00-\u9fff]/.test(v)) return;
        const k = "z:" + a;
        if (!el[k]) el[k] = v;
        let out = tr(v);
        if (out === null) out = trFuzzy(v.trim());
        if (out !== null) el.setAttribute(a, out);
      });
    });
  }

  function toEn(root) {
    if (busy) return;
    busy = true;
    try {
      walkText(root || document.body);
      walkAttrs(root || document.body);
    } finally {
      busy = false;
    }
  }

  function toZh() {
    if (busy) return;
    busy = true;
    try {
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
      const list = [];
      let n;
      while ((n = w.nextNode())) if (orig.has(n)) list.push(n);
      list.forEach((node) => {
        const v = orig.get(node);
        if (typeof v === "string") node.nodeValue = v;
      });
      document.querySelectorAll("[title],[placeholder],[aria-label]").forEach((el) => {
        ATTRS.forEach((a) => {
          if (el["z:" + a]) el.setAttribute(a, el["z:" + a]);
        });
      });
    } finally {
      busy = false;
    }
  }

  /* 页面在不停地重画，英文态下每次插入新节点都要补译一遍 */
  let timer = 0;
  const mo = new MutationObserver(() => {
    if (lang !== "en" || busy) return;
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (lang === "en") toEn(document.body);
    }, 90);
  });

  /* 横栏上有两处文案是从别处 DOM 里抄过去的（分类滑轨的 chip、
     文档类型 chip），切语言后必须让它们照着当前语言重铺一遍。 */
  function refreshMirrors() {
    try {
      if (typeof window.syncCatRail === "function") window.syncCatRail();
    } catch (e) { /* 页面还没铺好时忽略 */ }
    try {
      if (typeof window.syncAdvBar === "function") window.syncAdvBar();
    } catch (e) { /* 同上 */ }
  }

  function applyLang() {
    document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
    document.body.classList.toggle("lang-en", lang === "en");
    const btn = document.getElementById("langBtn");
    if (btn) {
      btn.querySelectorAll(".lang-opt").forEach((b) => {
        b.classList.toggle("on", b.dataset.lang === lang);
        b.setAttribute("aria-pressed", b.dataset.lang === lang ? "true" : "false");
      });
      btn.setAttribute("title", lang === "en" ? "界面语言：英文 / English" : "界面语言：中文 / Chinese");
    }
    if (lang === "en") {
      refreshMirrors();     /* 先按中文重建，再由 walk 统一译成英文 */
      toEn(document.body);
    } else {
      toZh();
      refreshMirrors();     /* 中文态下 chip 直接从侧栏抄回来的就是中文 */
    }
  }

  function setLang(next) {
    lang = next === "en" ? "en" : "zh";
    try {
      localStorage.setItem(KEY, lang);
    } catch (e) { /* 记不住也不影响本次 */ }
    applyLang();
  }

  window.NOVA_LANG = { get: () => lang, set: setLang, toggle: () => setLang(lang === "en" ? "zh" : "en"), tr: tr };

  function boot() {
    const btn = document.getElementById("langBtn");
    if (btn) {
      btn.addEventListener("click", (e) => {
        const opt = e.target.closest(".lang-opt");
        e.stopPropagation();
        /* 点哪一侧就是哪一侧，重复点当前语言不做无谓重排 */
        if (opt && opt.dataset.lang && opt.dataset.lang !== lang) setLang(opt.dataset.lang);
      });
    }
    applyLang();
    mo.observe(document.body, { childList: true, subtree: true, characterData: true });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
