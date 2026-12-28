# Nova Launcher

One window for everything you can open: apps, documents, images, videos, audio, folders and disk usage.
Pick a rail on the left, click into a folder, double-click to launch.

> **Up front:** the code, interface and docs here were written by AI; the requirements, review and decisions were mine.
> It works, but it is still being polished — try it on a spare machine first, and don't point it at a folder you care about.
> If something breaks, open an issue; if you want to support the project, see the end of this file.

![Nova Launcher](docs/宣传图.png)

Runs offline, sends nothing out, and carries its own Chromium build so it starts on a machine with no browser installed.

The language switch sits in the title bar: one "中｜EN" control, click either side and the whole interface follows,
remembered on that machine (`nova.lang`). App names, file names and paths stay as they are. See [Interface](#interface).

![English interface](docs/images/en.png)

---

## Contents

- [Introduction](#introduction)
- [Interface](#interface)
- [Features](#features)
- [Themes](#themes)
- [Keyboard](#keyboard)
- [Compatibility](#compatibility)
- [Performance](#performance)
- [Run from source](#run-from-source)
- [Build and release](#build-and-release)
- [Data and privacy](#data-and-privacy)
- [Known trade-offs](#known-trade-offs)
- [Feedback and support](#feedback-and-support)
- [License](#license)

## Introduction

On Windows, opening something means going somewhere different every time. Apps sit in the Start menu and on the desktop,
documents in Explorer, media in their own folders, and free space is buried in Settings.

Nova puts them in one window with a rail on the left: apps, documents, images, videos, audio, files, storage.
Apps are grouped, media sorts itself, files browse the way *This PC* does, and the storage page lists what each folder
takes up and whether it can go.

I built it for a boring reason: a few hundred installs in, my Start menu stopped being usable and I was digging through
folders all day. I wanted one hotkey and everything in it.

The program is portable — one exe plus a bundled rendering core, unzip and run, no registry writes, no services.
Once it is running, `Ctrl + Alt + Space` brings it up from any window. The interface switches between Chinese and English,
and there are six themes.

It does not go online, does not upload anything, and does not touch system settings. It is not meant to replace
Explorer — just to put the entry points in one place.

## Interface

All apps, grouped by category; statistics and layout switch on top, auto-categorisation on the right:

![Apps](docs/images/apps.png)

Search hits Chinese names, English names, publishers and paths:

![Search](docs/images/search.png)

The file page behaves like Explorer — one row per item, four aligned columns (name / modified / type / size):

![Files](docs/images/files.png)

Documents use the same row layout; a single click opens with the default program, a corner toggle switches to large icons:

![Documents](docs/images/docs.png)

Images: thumbnails plus auto categories (screenshots / game captures / photos / assets); the built-in viewer decodes the original file:

![Images](docs/images/images.png)

The player sits at the bottom: seek, volume, previous/next, three play modes; WAV can go exclusive to the sound card:

![Player](docs/images/player.png)

Storage: one row per drive, folders sorted by size, with "safe / careful / keep" advice and a short note on what each folder is:

![Storage](docs/images/space.png)

Settings: themes, scanning, desktop tidy-up, updates and quit. Changes apply immediately and persist locally:

![Settings](docs/images/settings.png)

## Features

| Capability | How it works |
| --- | --- |
| Four collection sources | Start-menu shortcuts, `shell:AppsFolder` (incl. Store apps), uninstall registry, `App Paths` — merged and de-duplicated |
| Path self-healing | Before launch the target is verified; if missing, re-parse the `.lnk`, query `App Paths`, then time-boxed search for the same exe name, rewrite the record and tell you. Several same-named exes are listed in full so you pick one |
| Document index | Desktop, Documents, Downloads, OneDrive plus the usual document folders and roots of every fixed drive, walked eight ways in parallel; system and cache folders skipped, results appear while scanning |
| Auto-update | "Check for updates" in Settings asks the release page for the latest version, downloads and installs it, then restarts; offline packages still work |
| Auto-categorisation | Name, publisher and path keywords plus a built-in software library; one switch turns it off in favour of your own categories |
| Icon extraction | `PrivateExtractIcons` / `IShellItemImageFactory` / `ExtractIcon` raced, scored by visible pixel size, background removed, resampled |
| Background guard | Periodic rescans; Start-menu and uninstall-table fingerprints trigger a quick rescan (can be disabled entirely) |
| Media index | Images, videos and audio by modified time, thumbnails fed in batches, stopped the moment you leave the page |
| Built-in viewer | Zoom, fit, 1:1, previous/next, full keyboard control |
| Built-in player | Seek, volume, play modes, cover art; WAV via WASAPI exclusive mode (asks first, can remember the answer) |
| File browser | "This PC" drill-down, common places, up, refresh, two layouts, search within the current folder |
| Storage check-up | Folder size breakdown, file counts, three-level advice, folder purpose, clean-up preview |
| Desktop tidy-up | Counts desktop `.lnk` files and moves them to the Recycle Bin on request (restorable); files and web links untouched |
| Command palette | `Ctrl + K` — search apps, jump to pages, run commands |

## Themes

Same layout, different material and accent. Selection boxes keep a 1 px outline only, never a coloured card background.

![Themes](docs/images/themes.png)

Molten gold / Frosted gold / Diamond white / Jade / British pocket watch / Moon phase.

## Keyboard

| Keys | Action |
| --- | --- |
| `Ctrl + Alt + Space` | Summon Nova from any window |
| `Ctrl + K` | Command palette |
| `/` | Focus the search box |
| `↑ ↓ ← →` | Move the selection in the grid |
| `Enter` | Open the selected item |
| `Space` | Play / pause |
| `Esc` | Close an overlay; go back from Settings |
| `← →` `0` `1` `+` `-` | Viewer: page, fit, 1:1, zoom |

## Compatibility

| Item | Status |
| --- | --- |
| Tested on | Windows 11 Pro for Workstations 26200 (x64) |
| Target | Windows 10 1809+ and Windows 11 |
| Window layer | Own host window with a self-drawn title bar; caption colours via `DWMWA_*`, old builds fall back to earlier attribute ids |
| Rendering core | `renderer\chrome.exe` (bundled Chromium) preferred, falls back to system Edge / Chrome |
| Architecture | x64; source needs Python 3.10+, the packaged build needs nothing |

The Windows 10 branches (caption attributes, square corners, no system border) are implemented with fallbacks,
but this release was fully tested on Windows 11 only.

## Performance

Same machine (2560×1440, bundled Chromium), sampled in-page with `performance.now()`:

| Scenario | Result |
| --- | --- |
| Full repaint of 275 app cards | 17–18 ms |
| Rail switch (apps / docs / images / videos / audio / files) | 5–35 ms |
| `C:\Windows\System32` (4,180 rows), first list layout | 192 ms → **41 ms** |
| Same folder, large icons | 248 ms → **39 ms** |
| Image page scrolling | 122 fps |

The large-folder gain comes from one rule: off-screen rows and cards use `content-visibility: auto`
with a reserved placeholder height, so only what you scroll to gets measured (end of `web/mode.css`).

## Run from source

```powershell
python run.py
```

Requirements: Python 3.10+, Pillow. All Win32 calls are done through `ctypes`, no extra packages.

```
run.py                 entry point (source and packaged build)
novacore\app.py        single instance, host window, global hotkey, lifecycle
novacore\engine.py     scanning, diffing, launching, path healing, background guard
novacore\model.py      source merging, product clustering, categorisation
novacore\known.py      built-in software library (names, publishers, default category)
novacore\win32.py      ShellExecute, icon extraction, .lnk parsing, window layer, file search
novacore\server.py     local HTTP service and /api/*
novacore\fsview.py     file browsing (drives, folders, common places)
novacore\media.py      image / video / audio index and thumbnails
novacore\storage.py    disk usage analysis and clean-up advice
novacore\docs.py       document index
novacore\hifi.py       WASAPI exclusive output
novacore\desk.py       desktop shortcut counting and tidy-up
web\                   UI (plain HTML / CSS / JS, no build step, no CDN)
renderer\              bundled Chromium (not shipped in this repo, see below)
assets\                icons and source art
tools\                 icon generator, perf probe, self-check scripts
```

## Build and release

```powershell
python -m PyInstaller Nova.spec --noconfirm --distpath dist_new --workpath build_new
```

Output lands in `dist_new\Nova\`. Sync the latest `web\` into `dist_new\Nova\_internal\web\`, then copy the whole
`renderer\` folder in — that is the build you ship.

The repository carries source only: no `renderer\` (about 386 MB of Chromium) and no build output. To make your own,
fetch a matching build from [Chrome for Testing](https://googlechromelabs.github.io/chrome-for-testing/) into `renderer\`.
If you would rather not, download `Nova-1.3.0-full-win64.zip` from the Release — unzip, run `Nova.exe`, the core is inside.

## Data and privacy

Everything stays in `%LOCALAPPDATA%\NovaLauncher\`:

| Path | Content |
| --- | --- |
| `apps.json` | App index (name, version, path, category, source) |
| `state.json` | Pins, hidden items, launch counts, path-change history, settings |
| `library.json` | Media and document index |
| `icons\` | Icon cache (256 px PNG) |
| `media\` | Thumbnail cache |
| `nova.log` | Run log (scan timings, self-healing records) |

No account, no cloud, no telemetry. Delete that folder to reset to factory state.

## Known trade-offs

- No system title bar; with the frame cropped the window cannot be resized by dragging its edges (it is a fixed-size launcher that can maximise).
- The UI avoids `backdrop-filter`, gradient stacks and shadows — visual structure comes from 1 px lines and flat blocks, which is what keeps scrolling near the refresh ceiling.
- Media indexing covers common folders (Desktop, Downloads, Pictures, Videos, Music) rather than whole drives; use the file page for anything else.
- Video decoding depends on the bundled Chromium codecs; unsupported containers are handed to the system player with a message.

## Feedback and support

Bugs, errors, or something that feels awkward to use — open an issue; pull requests with a concrete change are welcome too.
Three things make a report much easier to act on: your Windows version (the number in `winver`), the steps to reproduce
with a screenshot, and the last twenty lines of `%LOCALAPPDATA%\NovaLauncher\nova.log`.

If Nova saves you some time: [foliage on Afdian](https://ifdian.net/a/foliage)

## License

[MIT](LICENSE)
