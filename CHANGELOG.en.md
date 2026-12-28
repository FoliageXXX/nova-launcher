# Changelog

## 1.3.0

**Documents**

- The index now covers every fixed drive: OneDrive is included, together with the
  "文档 / Documents / 资料 / 文件" folders on drives D to G and the root of each fixed disk
  (depth 6 at drive roots, 8 elsewhere).
- The skip list has been extended to more than sixty folder names; system, program and cache folders are
  never entered, and third-party caches such as `steamapps`, `steamlibrary`, `epicgames`, `nt_qq`,
  `GPUCache` and `Code Cache` are skipped as well.
- Junctions and symbolic links are no longer followed, so no file is indexed twice; plain-text files are
  not collected at drive roots, so that PDFs and spreadsheets are not displaced.
- The per-pass cap has been raised to 20,000 entries within 45 seconds, with eight roots traversed in
  parallel. Measured on the same eight-drive machine: 749 entries in 46 s → **7,817 entries in 25–47 s**
  (PDF 1,396 / spreadsheets 1,071 / Word 5,137 / PowerPoint 199).
- Results are delivered to the page during the scan itself: the list fills frame by frame, the first
  screen appears immediately, and the counts follow the scan progress.

**Path self-healing**

- When several executables share one name (installed and portable editions commonly do), the first match
  is no longer adopted; all candidate paths are listed for the user to choose from, and only the selected
  path is written back. Shortcuts and `App Paths` remain authoritative and heal directly.

**First run**

- Renderer profile warm-up is now validated twice (`Local State` and `Default\Preferences` must both
  exist) and retried up to two times; during warm-up, sync, component updates and external name resolution
  are disabled and only the local port is allowed. An incompletely written profile is rebuilt on the next
  start.
- Surplus renderer windows are hidden before the main window is adopted; if adoption still fails after
  twelve seconds, the renderer process is restarted automatically, which is equivalent to closing and
  reopening it by hand.

**Updates**

- Settings now provides "Check for updates": the latest version is queried from the release page and, when
  one exists, downloaded and installed with an automatic restart; offline update packages remain available
  when the network cannot be reached.
- Settings now provides "Changelog", presenting the current version and recent changes from this file.
- Version 1.2.4 → 1.3.0.

**Interface**

- The top bar shows NOVA only; the subtitle has been removed.

## 1.2.4

**Interface**

- Themes reduced to six flat materials: Molten gold, Frosted gold, Diamond white, Jade, British pocket watch, Moon phase.
- The "background" block in Settings is gone; the base colour follows the theme.
- Toggle knob resized to a 15 px ball with even 2 px insets.
- The mint "lightning" mark removed everywhere.

**Files and documents**

- The file page now drills down like "This PC": drives → folders → files, with common places, up, refresh and four detail columns.
- The document page uses the same row layout, one click opens, a corner toggle switches between list and large icons.
- Rows 34 → 44 px, names 12 → 13 px, meta columns 11 → 12 px, icons 16 → 19 px.
- Fixed: the batched thumbnail feed ignored page switches and appended stale tiles under the file list.
- Fixed: layout state was owned per page and leaked across pages (list stayed single-column, image grid collapsed).
- Fixed: scroll position was inherited from the previous page.
- Fixed: a slow directory read wrote back over a freshly opened document list.
- Fixed: the file rail kept the previous directory (sometimes thousands of rows); it now always returns to "This PC".

**Performance**

- Off-screen rows and cards switched to `content-visibility: auto`: `C:\Windows\System32` (4,180 rows)
  first layout 192 ms → 41 ms for lists, 248 ms → 39 ms for large icons.
- 275 app cards repaint in 17–18 ms; rail switches take 5–35 ms.

**Other**

- `Ctrl + K` now belongs to the command palette; the search box advertises `/` instead (the two used to fight over focus).
- One shared view toggle for media, documents and files.
- Fixed: media pages sometimes painted only three or four tiles on first entry when the list was too short to scroll.
- **Bilingual interface**: the title bar carries a two-sided switch with "中" and "EN" printed side by side — click either side to switch the whole UI to that language; the choice is remembered locally (`nova.lang`).
  Implemented in `web/i18n.js` as a post-render pass over text nodes and `title/placeholder/aria-label`; switching back restores each node's original string.
  App names, file names and paths are never translated. Toggling costs 28–41 ms with 275 app cards on screen.
  Covered: all seven rails, all eight pages, every Settings section and switch caption, the player, the image viewer,
  the command palette, the context menu, storage folder notes and clean-up advice, the status bar and toasts.

## 1.2.0 – 1.2.3

- Built-in image viewer and player (seek, volume, play modes); WAV via WASAPI exclusive output.
- Audio and video appear as "Nova 启动器" in the Windows volume mixer and can be adjusted separately.
- Auto-categorisation, one-click desktop shortcut tidy-up, storage check-up with clean-up advice.
- Rendering switched to a bundled Chromium build, falling back to system Edge / Chrome.
