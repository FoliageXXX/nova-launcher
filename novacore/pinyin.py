"""拼音首字母：一张内置表，不依赖第三方包。

以前用 pypinyin，打包后包目录里只剩 .pyi 和词典数据、没有 __init__，
冻结环境里 import 直接失败，搜索“wx”就搜不到微信。现在改成把
U+4E00–U+9FA5 每个汉字的声母摊平成一张定长字符串，打包进本模块，
冷启动解压一次即可，任何环境下行为一致。
"""

from __future__ import annotations

import base64
import zlib

LO, HI = 0x4E00, 0x9FA5
_SPAN = HI - LO + 1

# 每个汉字一个字符（声母）；“?”表示这个码位没有读音（生僻/空缺）
_DATA = (
    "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"
)

_TABLE: str | None = None


def _table() -> str:
    global _TABLE
    if _TABLE is None:
        try:
            _TABLE = zlib.decompress(base64.b64decode(_DATA)).decode("utf-8")
        except Exception:  # noqa: BLE001
            _TABLE = "?" * _SPAN
    return _TABLE


def has_cjk(text: str) -> bool:
    return any(LO <= ord(c) <= HI for c in (text or ""))


def initials(name: str) -> str:
    """「微信」→ wx；认不出的字符跳过，拉丁字母原样小写保留。"""
    out = []
    table = _table()
    for ch in (name or ""):
        o = ord(ch)
        if LO <= o <= HI:
            letter = table[o - LO]
            if letter != "?":
                out.append(letter)
        elif ch.isascii() and ch.isalnum():
            out.append(ch.lower())
    return "".join(out)


def full(name: str) -> str:
    """全拼不再单列：检索只用首字母，这里保留接口给旧调用。"""
    return ""
