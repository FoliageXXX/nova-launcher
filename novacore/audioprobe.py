"""音频规格探测：只读文件头，判断是不是真无损、多少位深/采样率。

播放链路本身是"原文件字节直出、不做任何转码"，所以音质取决于两件事：
文件本身是不是无损、以及系统混音有没有把采样率改掉（后者在共享模式下
由 Windows 统一到设备采样率，浏览器内核改不了）。这里负责把文件的真实
规格读出来，让界面能标「无损 / 24bit / 96kHz」这种信息。
"""
import os
import struct

LOSSLESS = {"wav", "flac", "aiff", "aif", "ape", "wv", "alac", "dsf", "dff", "aifc"}
_LOSSLESS_CODEC = {"wav": "PCM", "flac": "FLAC", "aiff": "PCM", "aif": "PCM",
                   "ape": "APE", "wv": "WavPack", "dsf": "DSD", "dff": "DSD"}


def _fmt_kbps(bits, rate, ch):
    if not (bits and rate and ch):
        return ""
    return "%d kbps" % round(bits * rate * ch / 1000.0)


def _read_wav(f, size):
    f.seek(0)
    head = f.read(12)
    if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    bits = rate = ch = fmt = 0
    data_size = 0
    dur = 0.0
    pos = 12
    while pos + 8 <= size:
        f.seek(pos)
        ck = f.read(8)
        if len(ck) < 8:
            break
        cid, csz = ck[:4], struct.unpack("<I", ck[4:])[0]
        if cid == b"fmt " and csz >= 16:
            body = f.read(min(csz, 40))
            fmt, ch, rate = struct.unpack("<HHI", body[:8])
            bits = struct.unpack("<H", body[14:16])[0]
            if fmt == 0xFFFE and len(body) >= 26:
                bits = struct.unpack("<H", body[18:20])[0] or bits
        elif cid == b"data":
            data_size = csz or (size - pos - 8)
            if rate and ch and bits:
                dur = data_size / float(rate * ch * max(1, bits // 8))
            break
        pos += 8 + csz + (csz & 1)
    if not rate:
        return None
    return {
        "container": "WAV", "codec": "PCM", "sample_rate": rate, "bits": bits,
        "channels": ch, "duration": round(dur, 1),
        "kbps": _fmt_kbps(bits, rate, ch), "lossless": True,
    }


def _read_flac(f, size):
    f.seek(0)
    if f.read(4) != b"fLaC":
        return None
    hdr = f.read(4)
    if len(hdr) < 4:
        return None
    body = f.read(34)
    if len(body) < 34:
        return None
    packed = int.from_bytes(body[10:18], "big")
    rate = (packed >> 44) & 0xFFFFF
    ch = ((packed >> 41) & 0x7) + 1
    bits = ((packed >> 36) & 0x1F) + 1
    total = packed & 0xFFFFFFFFF
    dur = (total / float(rate)) if rate else 0.0
    return {
        "container": "FLAC", "codec": "FLAC", "sample_rate": rate, "bits": bits,
        "channels": ch, "duration": round(dur, 1), "kbps": "压缩无损",
        "lossless": True,
    }


_MP3_BR = {
    (1, 1): [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
    (1, 2): [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
    (1, 3): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    (2, 1): [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
    (2, 2): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_MP3_SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def _read_mp3(f, size):
    f.seek(0)
    start = 0
    for _ in range(2):
        tag = f.read(10)
        if len(tag) >= 10 and tag[:3] == b"ID3":
            sz = ((tag[6] & 0x7F) << 21) | ((tag[7] & 0x7F) << 14) | ((tag[8] & 0x7F) << 7) | (tag[9] & 0x7F)
            start = 10 + sz
            f.seek(start)
        else:
            break
    f.seek(start)
    buf = f.read(64 * 1024)
    i = 0
    while i + 4 < len(buf):
        if buf[i] == 0xFF and (buf[i + 1] & 0xE0) == 0xE0:
            h = buf[i:i + 4]
            ver = (h[1] >> 3) & 0x3          # 3=MPEG1, 2=MPEG2, 0=MPEG2.5
            layer = (h[1] >> 1) & 0x3        # 1=III, 2=II, 3=I
            br_i = (h[2] >> 4) & 0xF
            sr_i = (h[2] >> 2) & 0x3
            if ver == 1 or layer == 0 or br_i in (0, 15) or sr_i == 3:
                i += 1
                continue
            table_ver = 1 if ver == 3 else 2
            table_layer = {1: 3, 2: 2, 3: 1}.get(layer, 3)
            br = _MP3_BR.get((table_ver, table_layer), [0] * 15)
            kbps = br[br_i] if br_i < len(br) else 0
            rate = _MP3_SR.get(ver, [44100])[sr_i]
            ch = 1 if ((h[3] >> 6) & 0x3) == 3 else 2
            dur = (size - start) / float(kbps * 125) if kbps else 0
            return {
                "container": "MP3", "codec": "MP3", "sample_rate": rate, "bits": 0,
                "channels": ch, "duration": round(dur, 1), "kbps": "%d kbps" % kbps,
                "lossless": False,
            }
        i += 1
    return None


def _read_ape(f, size):
    f.seek(0)
    magic = f.read(4)
    if magic != b"MAC ":
        return None
    hdr = f.read(72)
    if len(hdr) < 72:
        return None
    ver = struct.unpack("<H", hdr[4:6])[0]
    if ver < 3980:
        return {"container": "APE", "codec": "APE", "lossless": True}
    bits = struct.unpack("<H", hdr[16:18])[0]
    ch = struct.unpack("<H", hdr[18:20])[0]
    rate = struct.unpack("<I", hdr[20:24])[0]
    return {
        "container": "APE", "codec": "APE", "sample_rate": rate, "bits": bits,
        "channels": ch, "duration": 0, "kbps": _fmt_kbps(bits, rate, ch), "lossless": True,
    }


def probe(path):
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    try:
        with open(path, "rb") as f:
            if ext in ("wav", "wave"):
                info = _read_wav(f, size)
            elif ext == "flac":
                info = _read_flac(f, size)
            elif ext in ("mp3", "mp2"):
                info = _read_mp3(f, size)
            elif ext == "ape":
                info = _read_ape(f, size)
            else:
                info = None
    except Exception:  # noqa: BLE001
        info = None
    if not info:
        info = {"container": (ext or "?").upper(), "codec": _LOSSLESS_CODEC.get(ext, (ext or "?").upper()),
                "lossless": ext in LOSSLESS}
    info["ext"] = ext
    info["size"] = size
    info["playable"] = ext in {"mp3", "flac", "wav", "m4a", "aac", "ogg", "oga", "opus", "m4b", "spx"}
    info["spec"] = _spec_text(info)
    return info


def _spec_text(info):
    parts = []
    if info.get("codec"):
        parts.append(str(info["codec"]))
    bits = info.get("bits")
    rate = info.get("sample_rate")
    if bits and rate:
        parts.append("%dbit / %.1f kHz" % (bits, rate / 1000.0) if rate % 1000 else "%dbit / %d kHz" % (bits, rate // 1000))
    elif rate:
        parts.append("%.1f kHz" % (rate / 1000.0))
    if info.get("channels"):
        parts.append({1: "单声道", 2: "立体声"}.get(info["channels"], "%d 声道" % info["channels"]))
    if info.get("kbps"):
        parts.append(str(info["kbps"]))
    parts.append("无损" if info.get("lossless") else "有损")
    return " · ".join(parts)
