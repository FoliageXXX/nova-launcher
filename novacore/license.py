"""离线授权：高级版授权码由作者签发，程序本地校验，不联网。

码形如 NOVA-PRO-<base32(授权名)>-<8 位签名>，签名是授权名的 HMAC-SHA256 前 8 位。
作者侧用 tools/gen_code.py（或 license.make_code）生成，用户侧只做校验。
"""
from __future__ import annotations

import base64
import hashlib
import hmac

_SECRET = b"Nova-Launcher-2026-pro-7f3c1d9a"
_PREFIX = "NOVA-PRO"


def _sign(raw: bytes) -> str:
    return hmac.new(_SECRET, raw, hashlib.sha256).hexdigest()[:8].upper()


def make_code(name: str) -> str:
    """作者侧：按授权名签发一枚授权码。"""
    raw = (name or "").strip().encode("utf-8")
    body = base64.b32encode(raw).decode("ascii").rstrip("=")
    return "%s-%s-%s" % (_PREFIX, body, _sign(raw))


def parse(code: str):
    """校验授权码，返回 (是否有效, 授权名, 失败原因)。"""
    text = (code or "").strip().replace(" ", "")
    if not text:
        return False, "", "请输入授权码"
    upper = text.upper()
    if not upper.startswith(_PREFIX + "-"):
        return False, "", "授权码应以 NOVA-PRO- 开头"
    rest = upper[len(_PREFIX) + 1:]
    if "-" not in rest:
        return False, "", "授权码不完整"
    body, sig = rest.rsplit("-", 1)
    pad = "=" * (-len(body) % 8)
    try:
        raw = base64.b32decode(body + pad, casefold=True)
    except Exception:  # noqa: BLE001
        return False, "", "授权码无法解析"
    if _sign(raw) != sig.strip():
        return False, "", "授权码无效"
    try:
        name = raw.decode("utf-8")
    except Exception:  # noqa: BLE001
        return False, "", "授权码无效"
    return True, name, ""
