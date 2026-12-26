"""内建 PowerShell 控制台：执行一条命令并把输出带回来。"""
from __future__ import annotations

import os
import subprocess
import time

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
MAX_OUTPUT = 200 * 1024


def _shell() -> str:
    win = os.environ.get("SystemRoot", r"C:\Windows")
    exe = os.path.join(win, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return exe if os.path.isfile(exe) else "powershell.exe"


def _env() -> dict:
    """补齐系统目录：某些启动方式下 PATH 里缺 System32，whoami 这类命令会找不到。"""
    env = dict(os.environ)
    win = env.get("SystemRoot", r"C:\Windows")
    need = [
        os.path.join(win, "System32"),
        win,
        os.path.join(win, "System32", "Wbem"),
        os.path.join(win, "System32", "WindowsPowerShell", "v1.0"),
        os.path.join(win, "System32", "OpenSSH"),
    ]
    have = [p for p in (env.get("PATH") or "").split(os.pathsep) if p]
    lower = {p.rstrip("\\").lower() for p in have}
    for p in need:
        if p.rstrip("\\").lower() not in lower:
            have.append(p)
    env["PATH"] = os.pathsep.join(have)
    return env


def run(cmd: str, cwd: str = "", timeout: int = 60) -> dict:
    """执行一条 PowerShell 命令。输出统一转 UTF-8 再回来，避免中文乱码。"""
    cmd = (cmd or "").strip()
    if not cmd:
        return {"ok": False, "error": "请输入命令"}
    timeout = max(5, min(int(timeout or 60), 600))
    work = cwd if cwd and os.path.isdir(cwd) else os.path.expanduser("~")
    wrapped = (
        "$ProgressPreference='SilentlyContinue';"
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
        "$OutputEncoding=[System.Text.Encoding]::UTF8;"
        + cmd
    )
    started = time.time()
    try:
        proc = subprocess.run(
            [_shell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", wrapped],
            cwd=work,
            env=_env(),
            capture_output=True,
            timeout=timeout,
            # 只要 CREATE_NO_WINDOW 就够隐藏窗口；再加 DETACHED_PROCESS 会让子进程没有标准句柄，stdout 全丢
            creationflags=CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "命令超时（%d 秒）" % timeout, "ms": int((time.time() - started) * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "无法执行：%s" % exc}

    def decode(raw: bytes) -> str:
        for enc in ("utf-8", "gbk", "cp936"):
            try:
                return raw.decode(enc, "replace")
            except Exception:  # noqa: BLE001
                continue
        return raw.decode("utf-8", "replace")

    out = decode(proc.stdout or b"")
    err = decode(proc.stderr or b"")
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT] + "\n…（输出过长，已截断）"
    if len(err) > MAX_OUTPUT:
        err = err[:MAX_OUTPUT] + "\n…（输出过长，已截断）"
    return {
        "ok": proc.returncode == 0,
        "rc": proc.returncode,
        "out": out,
        "err": err,
        "cwd": work,
        "ms": int((time.time() - started) * 1000),
    }
