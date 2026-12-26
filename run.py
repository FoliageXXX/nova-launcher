"""Nova 启动器 — 启动入口。

开发：`python run.py`
发行：双击 `Nova.exe`（由 PyInstaller 打包）
"""
import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
else:
    sys.path.insert(0, getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))

# 窗口由本进程自建：必须按「每显示器 DPI 感知」跑，否则 Windows 会把坐标按 96dpi 虚拟化，
# 页面和宿主窗口的尺寸对不上（高分屏下会糊、也会算错对齐）。
if os.name == "nt":
    import ctypes as _ct  # noqa: PLC0415

    try:
        _ct.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:  # noqa: BLE001
        try:
            _ct.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass

from novacore.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
