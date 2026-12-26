# GitHub 发布清单

把仓库推上去之前，照这张表逐项填一遍即可。仓库里的文件已经齐了，这里只列「GitHub 页面上要填的东西」和顺序。

## 一、建仓库

- 仓库名：`nova-launcher`
- 可见性：Public
- 初始化选项：**全都不勾**（不要 README、不要 .gitignore、不要 License，本地已有）

## 二、About 一栏（仓库首页右上角齿轮）

描述（英文，建议用这句）：

```
One window for everything you can open on Windows: apps, documents, images, videos, audio, files and disk usage. Offline, no telemetry.
```

描述（中文备选，若主要面向中文用户）：

```
Windows 上的聚合启动器：软件、文档、图片、视频、音频、文件、磁盘占用，一个窗口全在。
```

官网一栏：留空或填仓库 Pages 地址。

## 三、Topics（标签，最多 20 个）

```
windows  launcher  app-launcher  desktop  python  pyinstaller  chromium  file-manager  media-player  portable  offline  win32  ctypes  no-telemetry  wpf-alternative  ui  themes  screenshot-manager  disk-usage  chinese
```

## 四、推送

```powershell
& "F:\Git\cmd\git.exe" -C "C:\Users\Administrator\Doubao\chats\2026-12-23\new-chat-1\Nova" remote add origin https://github.com/<用户名>/nova-launcher.git
& "F:\Git\cmd\git.exe" -C "C:\Users\Administrator\Doubao\chats\2026-12-23\new-chat-1\Nova" push -u origin main
```

## 五、Release（v1.2.4）

- Tag：`v1.2.4`，目标分支 `main`
- 标题：`Nova 1.2.4 — 首个公开版本 / first public release`
- 附件：`Nova-1.2.4-便携版（不含内核）.zip`（27.7 MB，解压后把 `renderer` 放进去即可运行）
- 若想让人下载即用，再加一个完整包（约 455 MB，含 Chromium 内核），上传会慢一些

Release 说明（中英并列，直接粘贴）：

```markdown
### 中文

首个公开版本。软件、文档、图片、视频、音频、文件、存储七类入口收进一个窗口。

- 六套静面材质主题：墨鎏金、霜烫金、曜钻白、玉髓青、英伦表、月相盘
- 文件页按「此电脑」逐级浏览；文档页一列一行，单击即开
- 内置图片查看器与播放器，WAV 可走高保真独占直推
- 长列表按视口惰性布局：4180 行的目录首次布局 192 ms → 41 ms
- 纯本地运行，自带渲染内核，无账号、无遥测

便携包不含渲染内核（约 500 MB 的 Chromium），解压后把 `renderer` 目录放进去即可运行，
内核版本见 README「打包与发布」。

### English

First public release. Apps, documents, images, videos, audio, files and disk usage in one window.

- Six flat-material themes
- Explorer-style file browser, one-row document list with single-click open
- Built-in image viewer and media player; WAV can go exclusive (WASAPI)
- Off-screen lazy layout: a 4,180-row folder lays out in 41 ms instead of 192 ms
- Fully offline, bundled rendering core, no account, no telemetry

The portable archive excludes the ~500 MB Chromium core; drop a `renderer` folder next to
`Nova.exe` (see "Build and release" in the README).
```

## 六、推完检查五项

1. 首页能正常显示 `README.md`，顶部「中文 | English」能跳到 `README.en.md`；
2. `docs/宣传图.png` 与 `docs/images/` 十一张图都能打开（图片走的是相对路径，仓库内可见）；
3. About 描述、Topics 已填；
4. Release 附件能下载，解压后有 `Nova.exe`、`_internal`、`使用说明.txt`；
5. `LICENSE` 里的署名改成你想要的（现在是 `Nova Launcher Authors`），改完提交一次。
