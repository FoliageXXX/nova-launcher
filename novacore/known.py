"""认识软件：先认人，认不出来才靠关键词猜。

关键词表靠名字里的字面片段匹配，容易被巧合坑到——抖音那条的发布者写着
“Microlive Vision Technology”，而 “vision” 里正好含 “visio”，于是被当成
装了 Visio 的办公软件扔进办公。所以常用软件在这里逐条登记：名字或 exe 名
对上就直接定分类，命不中再交给 model._CATS 去猜。

写法：一行一条，第一列分类，后面用 | 分隔别名；别名里有空格算一个整名
（如 `android studio` 不会被拆成 android 和 studio）。匹配规则：
  中文别名 —— 子串命中即可；
  英文别名 —— 至少 3 个字符，且左右不能紧贴字母数字（`word` 不会命中
              Password，`access` 不会命中 VoiceAccess）；
  1~2 个字符 —— 只认完全相等（`QQ`、`EA` 这种短名不至于把 readme 拖下水）。
命中最长的那个别名，长名优先，所以「QQ」抢不走「QQ音乐」。
"""

import os
import re

_ROWS = [
    ("游戏",
     "steam|steamapps|epic games|epicgames|battle.net|battlenet|暴雪|ubisoft|uplay|ea app|ea desktop"
     "|origin|riot client|riot games|wegame|英雄联盟|league of legends|valorant|无畏契约|原神|genshin"
     "|崩坏|星穹铁道|三角洲|delta force|counter-strike|cs2|dota|魔兽|warcraft|星际争霸|starcraft"
     "|战地|battlefield|极限竞速|forza|solitaire|纸牌|poly bridge|bridge constructor|cheat engine"
     "|wallpaper engine|lossless scaling|小黑盒|火山的女儿|ok-ww|wemod|电竞|技能提示|xbox game bar"
     "|game bar|game plugins|gog galaxy|curseforge|paradox launcher|minecraft|我的世界"
     "|destiny item manager|网易大神|北通游戏厅|betop|手游助手|手游模拟器|迅游|奇游|雷神加速器"
     "|神界原罪|赛博朋克|gta|荒野大镖客|艾尔登|黑暗之魂|steam++|小游戏|网游"),
    ("设计",
     "photoshop|illustrator|indesign|premiere|after effects|lightroom|audition|acrobat|adobe|figma"
     "|sketch|blender|3ds max|maya|cinema 4d|c4d|coreldraw|affinity|krita|gimp|canva|axure|pixso"
     "|mastergo|剪映|capcut|美图|procreate|zbrush|keyshot|substance|rhino|autocad|solidworks|catia"
     "|revit|sketchup|fusion 360|medibang|画图|mockingbot|墨刀|modao|hitpaw|maxon|抠图|滤镜|修图"
     "|建模|渲染|图片查看|看图"),
    ("开发",
     "visual studio|vscode|vs code|jetbrains|intellij|pycharm|webstorm|clion|rider|goland|datagrip"
     "|android studio|docker|postman|apifox|navicat|dbeaver|xshell|finalshell|putty|winscp|filezilla"
     "|sublime|notepad++|powershell|命令提示符|ida pro|x64dbg|fiddler|wireshark|unity|unreal"
     "|mobaxterm|termius|github|gitkraken|sourcetree|hxd|dev-c++|anaconda|jupyter|conda|redis|mysql"
     "|sql server|oracle|vagrant|virtualbox|vmware|hyper-v|arduino|lm studio|ollama|comfyui"
     "|stable diffusion|cmake|swagger|jenkins|kubernetes|watt toolkit|javaws|commandline|vscodium"
     "|cursor|trae|windsurf|claude code|python|node.js|nodejs|sqlite3|iterm|接口调试|代码"),
    ("办公",
     "word|wordpad|excel|powerpoint|outlook|onenote|microsoft 365|office|wps|钉钉|飞书|feishu|lark"
     "|企业微信|wecom|slack|zoom|teams|notion|obsidian|typora|印象笔记|evernote|有道云笔记|有道翻译"
     "|网易有道翻译|石墨|腾讯会议|xmind|processon|calibre|foxit|pdf x|pdf-x|pdf24|xodo|draw.io"
     "|diagrams|visio|project|microsoft to do|to do|todo|power automate|豆包|doubao|chatgpt|deepseek"
     "|kimi|通义|文心|claude|gemini|perplexity|翻译|笔记|元宝|腾讯元宝|词典|必应|考试|等考宝典"
     "|问卷|access|print management|邮件|mail|记账"),
    ("影音",
     "抖音|douyin|快手|kuaishou|小红书|xiaohongshu|西瓜视频|火山小视频|哔哩哔哩|bilibili|bili-space"
     "|哔哩直播姬|爱奇艺|iqiyi|腾讯视频|优酷|youku|芒果tv|咪咕|网易云音乐|cloudmusic|netease"
     "|qq音乐|qqmusic|酷狗|kugou|酷我|kuwo|spotify|foobar2000|foobar|aimp|musicbee|itunes|千千静听"
     "|mineradio|musicfree|听歌识曲|potplayer|vlc|mpc-hc|kmplayer|mpv|迅雷影音|电影和电视"
     "|媒体播放器|windows media player|全民k歌|黑盒语音|kook|录屏大师|obs studio|obs64|obs"
     "|nvidia broadcast|screen recorder|videocaptioner|audacity|handbrake|格式工厂|tageditor"
     "|audioconverter|clipchamp|照片|音乐|播放器|视频|音频|字幕|听歌|影视|电影|剧集|电台"),
    ("网络",
     "chrome|edge|firefox|brave|opera|360浏览器|qq浏览器|搜狗浏览器|thunderbird|telegram|discord"
     "|wechat|微信|weixin|qq|whatsapp|skype|clash|v2ray|v2rayn|nekoray|idm|internet download|迅雷"
     "|百度网盘|baidunetdisk|阿里云盘|123云盘|115网盘|中国移动云盘|天翼云盘|城通网盘|onedrive"
     "|dropbox|坚果云|vpn|proxy|bitcomet|bittorrent|speedtest|网盘|云盘|浏览器|sakurafrp|frp"
     "|远程|todesk|向日葵|teamviewer|anydesk|radmin|夸克|quark|kbot|youtube|twitter|加速器"
     "|uu加速器|watt加速器|网络电话|ftp|ssh"),
    ("系统",
     "控制面板|设置|settings|ccleaner|优化|驱动|driver|nvidia|geforce|amd|intel|asus|armoury|aida64"
     "|cpu-z|cpuz|gpu-z|hwinfo|rufus|7-zip|winrar|bandizip|everything|powertoys|autoruns"
     "|process explorer|磁盘|分区|备份|backup|defender|安全中心|火绒|电脑管家|task manager"
     "|任务管理器|系统|registry|regedit|磁盘清理|设备管理器|mem reduct|translucenttb"
     "|msi afterburner|afterburner|rivatuner|帧数|frameview|hecate|g-menu|flydigi|melgeek"
     "|battery hub|pawnio|argus|astral|octans|hexgears|fhdr|framegen|uninstaller|hibit|windows"
     "|fan|bios|synaptics|logitech|razer|corsair|hyperx|雷蛇|罗技|realtek|dolby access|dolby"
     "|audio console|wiztree|wintoys|privazer|卡巴斯基|kaspersky|数据恢复|连点器|鼠大侠|电量"
     "|winget|图吧工具箱|清理|overlay|workbuddy|内存|microsoft store|微软商店|地图|天气|日历|时钟"
     "|相机|录音机|计算器|记事本|便笺|入门|截图工具|snippingtool|tabtip|反馈中心|steps recorder"
     "|快速助手|手机连接|资讯|单击以执行|dokan|voiceaccess|无线设备电量|ai suite|core isolation"
     "|资源监视器|性能监视器|事件查看器|计算机管理|本地安全策略|组件服务|odbc|字符映射表"
     "|远程桌面连接|恢复驱动器|runtime|directx|vc++|visual c++|.net framework|.net runtime"
     "|windows desktop runtime|杀毒|卸载程序|更新程序|安装程序|显示器|屏幕|键鼠|手柄驱动"
     "|pc manager|网络修复|内存诊断|放大镜|讲述人|屏幕键盘|windows 工具|windows 安全|windows 备份"
     "|iexplore|internet explorer|thx|thx spatial|store|windows store|app recovery|dokan|ax206"
     "|vocore|screen driver|ceregreset|isensicpl|iscsicpl"),
    # —— 第二轮扩表：常见 3A / 网游 / 独立游戏，以及会出现在发行商栏里的厂商名 ——
    ("游戏",
     "soulframe|warframe|elden ring|艾尔登法环|dark souls|黑暗之魂|sekiro|只狼|baldur's gate|博德之门"
     "|cyberpunk|赛博朋克|the witcher|巫师|red dead|荒野大镖客|rdr2|gta|grand theft auto|侠盗猎车"
     "|hogwarts|霍格沃茨|starfield|星空|fallout|辐射|skyrim|上古卷轴|mass effect|质量效应|dragon age|龙腾世纪"
     "|halo|光环|gears of war|战争机器|diablo|暗黑破坏神|path of exile|流放之路|final fantasy|最终幻想"
     "|persona|女神异闻录|monster hunter|怪物猎人|resident evil|生化危机|devil may cry|鬼泣|tekken|铁拳"
     "|street fighter|街头霸王|mortal kombat|真人快打|apex legends|pubg|绝地求生|rust|腐蚀"
     "|terraria|泰拉瑞亚|stardew valley|星露谷|hollow knight|空洞骑士|hades|哈迪斯|dead cells|死亡细胞"
     "|it takes two|双人成行|overcooked|胡闹厨房|phasmophobia|恐鬼症|lethal company|致命公司"
     "|helldivers|地狱潜者|palworld|幻兽帕鲁|black myth|黑神话|wukong|悟空|zenless|绝区零"
     "|wuthering waves|鸣潮|arknights|明日方舟|azur lane|碧蓝航线|naraka|永劫无间|逆水寒"
     "|honor of kings|王者荣耀|和平精英|crossfire|穿越火线|dungeon fighter|地下城与勇士|梦幻西游"
     "|剑网3|剑网三|天涯明月刀|古剑奇谭|仙剑|三国志|total war|全面战争|civilization|文明"
     "|age of empires|帝国时代|world of warcraft|魔兽世界|hearthstone|炉石传说|overwatch|守望先锋"
     "|rainbow six|彩虹六号|the division|全境封锁|ghost of tsushima|对马岛|god of war|战神"
     "|the last of us|最后生还者|death stranding|死亡搁浅|metal gear|合金装备|nier|尼尔"
     "|kingdom come|天国拯救|mount and blade|骑马与砍杀|rimworld|环世界|factorio|异星工厂"
     "|satisfactory|幸福工厂|valheim|英灵神殿|subnautica|深海迷航|no man's sky|无人深空"
     "|star citizen|星际公民|eve online|星战前夜|cities skylines|城市天际线|planet coaster|过山车之星"
     "|the sims|模拟人生|euro truck|欧洲卡车|american truck|美国卡车|assetto corsa|神力科莎"
     "|beamng|dirt rally|nba 2k|fifa|ea sports fc|efootball|football manager|足球经理|anno|纪元"
     "|tropico|海岛大亨|frostpunk|冰汽时代|this war of mine|这是我的战争|darkest dungeon|暗黑地牢"
     "|slay the spire|杀戮尖塔|vampire survivors|吸血鬼幸存者|cuphead|茶杯头|celeste|蔚蓝"
     "|undertale|传说之下|among us|太空狼人杀|fall guys|糖豆人|rocket league|火箭联盟"
     "|watch dogs|看门狗|assassin's creed|刺客信条|far cry|孤岛惊魂|tom clancy|细胞分裂|波斯王子"
     "|hitman|杀手|payday|收获日|left 4 dead|求生之路|dying light|消逝的光芒|dead island|死亡岛"
     "|silent hill|寂静岭|outlast|逃生|green hell|绿色地狱|dayz|scum"
     "|7 days to die|七日杀|project zomboid|僵尸毁灭工程|borderlands|无主之地|bioshock|生化奇兵"
     "|doom|毁灭战士|wolfenstein|德军总部|quake|雷神之锤|titanfall|泰坦陨落|call of duty|使命召唤"
     "|medal of honor|荣誉勋章|arma|武装突袭|squad|战术小队|escape from tarkov|逃离塔科夫"
     "|hunt showdown|猎杀对决|deep rock|深岩银河|grounded|禁闭求生|raft|木筏求生|astroneer|异星探险家"
     "|space engineers|太空工程师|kerbal|坎巴拉|oxygen not included|缺氧|don't starve|饥荒"
     "|prison architect|监狱建筑师|two point|双点医院|rollercoaster tycoon|过山车大亨|大富翁"
     "|斗地主|麻将|五子棋|中国象棋|gtav|虎拉|hula|anticheatexpert|ea|ea desktop|ea app|electronic arts"
     "|ealauncher|大神|hoyoplay|虎牙直播游戏|网易大神"),
    # —— 第二轮补漏：本机实测踩到过的边角条目 ——
    ("办公", "publisher|mspub|olk|outlook for windows|msoasb|sdxhelper|msoxml|msoadfsb|licensemanagershellext"),
    ("开发", "windows terminal|wt|commandline|javacpl|plugin sdk|plugin sdk (vs 2015)"),
    ("网络", "internet explorer|iexplore|iediagcmd|skypeserver|hula|天翼云u盘|ecloudumountdisk"),
    ("影音", "thx spatial audio|screen recorder|tageditor|audioconverter"),
    ("系统", "xboxpcappadminserver|xboxpcappce|app recovery|iscsi initiator|iscsicpl|asustek"),
]

# 发行商栏经常直接写着游戏公司名，字号小但极稳：只认整词，别让 "EA" 之类拆开乱吃。
_GAME_PUB = (
    "digital extremes|valve|ubisoft|electronic arts|ea dice|blizzard|activision|bethesda|zenimax"
    "|rockstar|take-two|take two|2k games|cd projekt|bandai namco|square enix|capcom|sega|konami"
    "|koei|fromsoftware|mihoyo|米哈游|hoyoverse|cognosphere|netease games|网易游戏|tencent games"
    "|腾讯游戏|perfect world|完美世界|kingsoft seasun|西山居|warner bros|thq|focus entertainment"
    "|deep silver|paradox interactive|devolver|team17|annapurna|kojima|sony interactive|playstation"
    "|xbox game studios|riot games|epic games|krafton|grinding gear|hypergryph|鹰角|kuro games|库洛"
    "|papergames|叠纸|lilith|莉莉丝|games workshop|nexon|ncsoft|smilegate|garena|funcom"
)
_GAME_PUB_RX = [
    re.compile(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])") for a in _GAME_PUB.split("|") if a
]


def is_game_publisher(pub: str) -> bool:
    p = (pub or "").lower()
    if not p:
        return False
    return any(r.search(p) for r in _GAME_PUB_RX)

# 长的别名先匹配：否则「QQ」会把「QQ音乐」抢走，「access」会把「Dolby Access」抢走
_ALIAS: list[tuple[str, str]] = []
for _cat, _words in _ROWS:
    for _w in _words.split("|"):
        _w = _w.strip().lower()
        if _w:
            _ALIAS.append((_w, _cat))
_ALIAS.sort(key=lambda x: -len(x[0]))

_RX: dict = {}


def _has_cjk(s: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in s)


def _rx(alias: str):
    r = _RX.get(alias)
    if r is None:
        r = re.compile(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])")
        _RX[alias] = r
    return r


def _hit(alias: str, text: str) -> bool:
    if not text:
        return False
    if _has_cjk(alias):
        return alias in text
    if len(alias) < 3:
        return text == alias
    return _rx(alias).search(text) is not None


def _stem(exe: str) -> str:
    base = os.path.basename((exe or "").replace("/", "\\")).lower()
    return base[:-4] if base.endswith(".exe") else base


def category_of(name: str = "", exe: str = "") -> str:
    """认识就返回分类，不认识返回空串（交回关键词去猜）。

    只拿名字和 exe 名认人，不看 publisher / 描述——那两栏正是误判的来源。
    名字优先：Windows「照片」的入口 exe 被 OneDrive 接管，只看 exe 会把它判成网盘。
    """
    n = (name or "").strip().lower()
    s = _stem(exe)
    for text in (n, s):
        if not text:
            continue
        best_cat = ""
        best_len = 0
        for alias, cat in _ALIAS:
            if best_len >= len(alias):
                continue
            if _hit(alias, text):
                best_cat = cat
                best_len = len(alias)
        if best_cat:
            return best_cat
    return ""
