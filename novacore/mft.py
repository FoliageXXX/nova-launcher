"""直接读 NTFS 主文件表（MFT）把整盘算完，速度接近 WizTree。

原理：NTFS 把每个文件/文件夹的信息都记在 $MFT 里（名字、父目录、大小），
顺着 $MFT 从头读到尾就能一次拿到整盘结构，不用一个个目录去遍历。
需要管理员权限（读裸卷 \\\\.\\X:）；没有权限或不是 NTFS 时返回 None，调用方回退到老的逐目录扫描。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import pickle
import queue
import struct
import threading
import time

from array import array

GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x1
FILE_SHARE_WRITE = 0x2
OPEN_EXISTING = 3
ROOT_FRN = 5
MAX_MFT_BYTES = 6 * 1024 ** 3  # 6GB 上限，防呆


class _Handle:
    def __init__(self, letter: str):
        k = ctypes.windll.kernel32
        self.k = k
        self.h = k.CreateFileW(
            "\\\\.\\%s:" % letter, GENERIC_READ,
            FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None,
        )
        if self.h in (-1, 0xFFFFFFFFFFFFFFFF):
            raise OSError(ctypes.get_last_error() or 5, "无法打开卷 %s:" % letter)

    def read(self, offset: int, size: int) -> bytes:
        k = self.k
        high = wt.DWORD((offset >> 32) & 0x7FFFFFFF)
        low = k.SetFilePointer(self.h, offset & 0xFFFFFFFF, ctypes.byref(high), 0)
        if low == 0xFFFFFFFF:
            raise OSError(ctypes.get_last_error() or 1, "定位失败")
        buf = ctypes.create_string_buffer(size)
        got = wt.DWORD(0)
        if not k.ReadFile(self.h, buf, size, ctypes.byref(got), None):
            raise OSError(ctypes.get_last_error() or 1, "读取失败")
        return buf.raw[: got.value]

    def close(self):
        try:
            self.k.CloseHandle(self.h)
        except Exception:
            pass


def available() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _boot(h: _Handle):
    b = h.read(0, 512)
    if b[3:11] != b"NTFS    ":
        raise OSError(1, "不是 NTFS 卷")
    bps = struct.unpack_from("<H", b, 0x0B)[0]
    spc = b[0x0D]
    cluster = bps * spc
    mft_lcn = struct.unpack_from("<Q", b, 0x30)[0]
    cl = struct.unpack_from("<b", b, 0x40)[0]
    rec = (1 << abs(cl)) if cl < 0 else cl * cluster
    return bps, cluster, mft_lcn, rec


def _fixup(raw: bytes, bps: int) -> bytes:
    u_off = struct.unpack_from("<H", raw, 4)[0]
    u_cnt = struct.unpack_from("<H", raw, 6)[0]
    if not u_off or u_cnt < 2 or u_off + u_cnt * 2 > len(raw):
        return raw
    buf = bytearray(raw)
    for i in range(1, u_cnt):
        end = i * bps
        if end > len(buf):
            break
        buf[end - 2: end] = buf[u_off + i * 2: u_off + i * 2 + 2]
    return bytes(buf)


def _runs(rec: bytes, bps: int):
    """从 $MFT 自己的记录里拿到数据运行表 [(lcn, clusters)]，以及 MFT 总字节数。"""
    rec = _fixup(rec, bps)
    off = struct.unpack_from("<H", rec, 0x14)[0]
    out, real = None, 0
    while off + 8 <= len(rec):
        atype = struct.unpack_from("<I", rec, off)[0]
        if atype == 0xFFFFFFFF:
            break
        alen = struct.unpack_from("<I", rec, off + 4)[0]
        if alen < 16 or off + alen > len(rec):
            break
        if atype == 0x80 and rec[off + 8]:
            run_off = struct.unpack_from("<H", rec, off + 0x20)[0]
            real = struct.unpack_from("<Q", rec, off + 0x30)[0]
            buf = rec[off + run_off: off + alen]
            out = []
            pos = 0
            lcn = 0
            while pos < len(buf):
                head = buf[pos]
                if head == 0:
                    break
                ln, on = head & 0x0F, head >> 4
                pos += 1
                length = int.from_bytes(buf[pos: pos + ln], "little")
                pos += ln
                delta = int.from_bytes(buf[pos: pos + on], "little", signed=True)
                pos += on
                lcn += delta
                out.append((lcn, length))
        off += alen
    return out or [], real


class Volume:
    """一盘的全部文件夹大小。生成一次，之后任何一层都能秒出。

    为了省内存（一个 C 盘就 100 万+ 个条目），不用对象列表，改成几条平行数组：
    目录、文件混在同一套下标里，靠 ndir / nsub 区分。
    """

    def __init__(self, letter: str):
        self.letter = letter.upper()
        self.version = 2
        self.dirs: dict[str, int] = {}       # 小写路径 -> 目录下标
        self.dir_size = array("q")           # 目录下标 -> 占用字节
        self.dir_files = array("i")          # 目录下标 -> 文件数
        self.dir_node = array("i")           # 目录下标 -> 节点下标
        self.names: list[str] = []           # 节点下标 -> 名字
        self.nsize = array("q")              # 节点下标 -> 文件占用（目录不用）
        self.nsub = array("i")               # 节点下标 -> 目录下标（文件为 -1）
        self.nparent = array("i")            # 节点下标 -> 父节点下标（根指向自己）
        self.ndir = bytearray()              # 节点下标 -> 是不是目录
        self.children: dict[int, array] = {} # 节点下标 -> 子节点下标
        self.total = 0
        self.files = 0
        self.folders = 0
        self.at = 0.0
        self.seconds = 0.0

    # ---------------------------------------------------------------- 查询
    def path_of(self, nid: int) -> str:
        """顺着父节点往上走，拼出完整路径；接不到根上的孤儿返回空串。"""
        if nid < 0 or nid >= len(self.names):
            return ""
        parts = []
        cur = nid
        for _ in range(256):
            p = self.nparent[cur]
            if p < 0:
                return ""
            if p == cur:
                break
            parts.append(self.names[cur])
            cur = p
        else:
            return ""
        if not parts:
            return self.letter + ":\\"
        return self.letter + ":\\" + "\\".join(reversed(parts))

    def size_of(self, nid: int) -> int:
        sub = self.nsub[nid]
        return int(self.dir_size[sub]) if sub >= 0 else int(self.nsize[nid])
    def lookup(self, path: str):
        key = path.rstrip("\\").lower()
        if len(key) == 1:
            key += ":"
        return self.dirs.get(key)

    def rows_of(self, idx: int):
        """某个目录的直接子项：[(name, size, is_dir, files)]，未排序。"""
        out = []
        for nid in self.children.get(self.dir_node[idx], ()):
            sub = self.nsub[nid]
            if sub >= 0:
                out.append((self.names[nid], self.dir_size[sub], 1, self.dir_files[sub]))
            else:
                out.append((self.names[nid], self.nsize[nid], 0, 0))
        return out

    def each_child(self, node: int):
        """某个节点下的 (name, size, is_dir)，给“里面主要有”用。"""
        for nid in self.children.get(node, ()):
            sub = self.nsub[nid]
            yield self.names[nid], (self.dir_size[sub] if sub >= 0 else self.nsize[nid]), sub >= 0

    def listing(self, path: str):
        """返回某个目录的直接子项：[(name, size, is_dir, files)]，已按大小降序。"""
        idx = self.lookup(path)
        if idx is None:
            return None
        rows = self.rows_of(idx)
        rows.sort(key=lambda x: x[1], reverse=True)
        return rows


def _record_at(buf: bytearray, base: int, rec_size: int, bps: int, unpack):
    """解析 buf 里从 base 开始的一条记录（就地做扇区修补，解析完还原）。

    返回 (父记录号, 名字, 占用字节, 名字里的逻辑大小)，坏记录返回 None。
    """
    usa_off = unpack("<H", buf, base + 4)[0]
    usa_cnt = unpack("<H", buf, base + 6)[0]
    saved = None
    if usa_off and usa_cnt >= 2:
        saved = []
        for j in range(1, usa_cnt):
            p = base + j * bps - 2
            if p + 2 > base + rec_size:
                break
            saved.append((p, buf[p: p + 2]))
            buf[p: p + 2] = buf[base + usa_off + 2 * j: base + usa_off + 2 * j + 2]
    try:
        return _attrs_at(buf, base, rec_size, unpack)
    finally:
        if saved:
            for p, v in saved:
                buf[p: p + 2] = v


def _attrs_at(buf, base: int, rec_size: int, unpack):
    end = base + rec_size
    off = base + unpack("<H", buf, base + 0x14)[0]
    p_frn = -1
    nm = ""
    size = -1
    fsize = -1
    while off + 8 <= end:
        atype = unpack("<I", buf, off)[0]
        if atype == 0xFFFFFFFF:
            break
        alen = unpack("<I", buf, off + 4)[0]
        if alen < 16 or off + alen > end:
            return None
        if atype == 0x30 and not nm:
            if not buf[off + 8]:
                content = off + unpack("<H", buf, off + 0x14)[0]
                if content + 0x44 <= off + alen:
                    nspace = buf[content + 0x41]
                    nlen = buf[content + 0x40]
                    if nspace != 2 and content + 0x42 + nlen * 2 <= off + alen:  # 跳过 DOS 8.3 短名
                        p_frn = unpack("<Q", buf, content)[0] & 0xFFFFFFFFFFFF
                        fsize = unpack("<q", buf, content + 0x30)[0]
                        nm = buf[content + 0x42: content + 0x42 + nlen * 2].decode("utf-16-le", "replace")
        elif atype == 0x80 and buf[off + 8]:
            alloc = unpack("<q", buf, off + 0x28)[0]
            if alloc > size:
                size = alloc  # 用真正占盘的分配大小，稀疏文件才算得准
        off += alen
    return p_frn, nm, size, fsize


CHUNK = 8 * 1024 * 1024
FILE_SIG = 0x454C4946  # "FILE"


def scan(letter: str, progress=None) -> Volume | None:
    """扫一整盘。progress(done, total) 用来给界面报进度。"""
    t0 = time.time()
    try:
        h = _Handle(letter)
    except OSError:
        return None
    names: list[str] = []
    parents: list[int] = []
    sizes: list[int] = []
    isdir = bytearray()
    frn_idx = array("i", [-1]) * 1
    extra: dict[int, int] = {}
    unpack = struct.unpack_from
    try:
        bps, cluster, mft_lcn, rec_size = _boot(h)
        rec0 = h.read(mft_lcn * cluster, rec_size)
        runs, real = _runs(rec0, bps)
        if not runs or real <= 0 or real > MAX_MFT_BYTES:
            return None
        total_recs = max(1, real // rec_size)
        frn_idx = array("i", [-1]) * total_recs
        # 读盘在线程里跑、解析在主线程里跑，两边重叠，省掉一半等待
        pending: "queue.Queue" = queue.Queue(maxsize=4)

        def _reader() -> None:
            try:
                for lcn, cnt in runs:
                    off = lcn * cluster
                    left = cnt * cluster
                    while left > 0:
                        take = min(left, CHUNK)
                        pending.put(h.read(off, take))
                        off += take
                        left -= take
            except Exception:
                pass
            finally:
                pending.put(None)

        threading.Thread(target=_reader, daemon=True).start()
        buf = bytearray()
        done = 0
        rec_no = 0
        while True:
            chunk = pending.get()
            if chunk is None:
                break
            buf += chunk
            done += len(chunk)
            n = len(buf) // rec_size
            for i in range(n):
                base = i * rec_size
                if unpack("<I", buf, base)[0] != FILE_SIG:
                    continue
                flags = buf[base + 0x16]
                if not flags & 1:
                    continue
                base_ref = unpack("<Q", buf, base + 0x20)[0]
                if base_ref:
                    # 属性列表的扩展记录：它带的也是整份文件的总大小，取最大值，别累加
                    got = _record_at(buf, base, rec_size, bps, unpack)
                    if got and got[2] > 0:
                        frn = base_ref & 0xFFFFFFFFFFFF
                        if got[2] > extra.get(frn, 0):
                            extra[frn] = got[2]
                    continue
                got = _record_at(buf, base, rec_size, bps, unpack)
                if got is None:
                    continue
                p_frn, nm, size, fsize = got
                frn_idx[rec_no + i] = len(names)
                names.append(nm)
                parents.append(p_frn)
                sizes.append(size if size >= 0 else max(0, fsize))
                isdir.append(1 if flags & 2 else 0)
            if n:
                del buf[: n * rec_size]
                rec_no += n
            if progress:
                progress(min(done, real), real)
    except OSError:
        return None
    finally:
        h.close()

    vol = Volume(letter)
    n_keep = len(names)
    dir_path: list[str] = [""] * n_keep

    # 扩展记录里补上的数据量（只补更大的值）
    total_recs = len(frn_idx)
    for frn, add in extra.items():
        idx = frn_idx[frn] if 0 <= frn < total_recs else -1
        if idx >= 0 and add > sizes[idx]:
            sizes[idx] = add

    # 目录编号：每个目录一个连续编号，路径和大小都挂在它上面
    dir_index_of: dict[int, int] = {}
    for k in range(n_keep):
        if isdir[k]:
            dir_index_of[k] = len(dir_index_of)

    # 父子关系：parents 里存的是记录号，用 frn_idx 换成下标
    parent_idx: list[int] = [0] * n_keep
    for k in range(n_keep):
        p = parents[k]
        parent_idx[k] = frn_idx[p] if 0 <= p < total_recs else -1
    root_k = frn_idx[ROOT_FRN] if ROOT_FRN < total_recs else -1
    kids: dict[int, list[int]] = {}
    skip = bytearray(n_keep)
    for k in range(n_keep):
        p = parent_idx[k]
        if p == k:
            continue  # 根目录记录指向自己，跳过
        if p == root_k and k != root_k and names[k].startswith("$") and names[k] not in ("$Recycle.Bin",):
            skip[k] = 1  # 根目录下的 $MFT/$Extend 等系统内部结构：对普通用户没意义
            continue
        kids.setdefault(p, []).append(k)
    order = []
    seen = bytearray(n_keep)
    frontier = [root_k] if root_k >= 0 else []
    while frontier:
        cur = frontier.pop()
        if seen[cur]:
            continue  # 防自引用/环
        seen[cur] = 1
        order.append(cur)
        for c in kids.get(cur, ()):
            if isdir[c] and not seen[c]:
                frontier.append(c)

    def join(prefix: str, name: str) -> str:
        if prefix.endswith("\\"):
            return prefix + name
        return prefix + "\\" + name

    stack = [(root_k, letter.upper() + ":\\")] if root_k >= 0 else []
    walked = bytearray(n_keep)
    while stack:
        cur, prefix = stack.pop()
        if walked[cur]:
            continue
        walked[cur] = 1
        dir_path[cur] = prefix
        for c in kids.get(cur, ()):
            if isdir[c] and not walked[c]:
                stack.append((c, join(prefix, names[c])))

    # 累计大小：先把文件算进父目录，再从深到浅往上滚
    dsize = [0] * n_keep
    dfiles = [0] * n_keep
    for k in range(n_keep):
        if not isdir[k]:
            if skip[k]:
                continue
            p = parent_idx[k]
            if p >= 0:
                dsize[p] += sizes[k]
                dfiles[p] += 1
    for k in reversed(order):
        p = parent_idx[k]
        if p >= 0 and p != k:
            dsize[p] += dsize[k]
            dfiles[p] += dfiles[k]

    # 组装成紧凑结构；没连到根上的“孤儿”目录只占位、不登记路径
    vol.names = names
    vol.nsize = array("q", sizes)
    vol.ndir = isdir
    sub_of = array("i", [-1]) * n_keep
    vol.dir_size = array("q", [0]) * len(dir_index_of)
    vol.dir_files = array("i", [0]) * len(dir_index_of)
    vol.dir_node = array("i", [-1]) * len(dir_index_of)
    for k in range(n_keep):
        if isdir[k]:
            sub = dir_index_of[k]
            sub_of[k] = sub
            vol.dir_size[sub] = dsize[k]
            vol.dir_files[sub] = dfiles[k]
            vol.dir_node[sub] = k
            path = dir_path[k]
            if path:
                vol.dirs[path.rstrip("\\").lower()] = sub
    vol.nsub = sub_of
    vol.nparent = array("i", parent_idx)
    # 子项列表也用 int 数组存，比 Python list 省一半内存
    vol.children = {k: array("i", v) for k, v in kids.items()}

    if root_k >= 0:
        vol.total = dsize[root_k]
        vol.files = dfiles[root_k]
    vol.folders = len(dir_index_of)

    vol.at = time.time()
    vol.seconds = round(time.time() - t0, 2)
    return vol


CACHE_DIR = "mft"


def cache_path(data_dir: str, letter: str) -> str:
    return os.path.join(data_dir, CACHE_DIR, "%s.pkl" % letter.upper())


def save(vol: Volume, data_dir: str) -> None:
    try:
        d = os.path.join(data_dir, CACHE_DIR)
        os.makedirs(d, exist_ok=True)
        with open(cache_path(data_dir, vol.letter), "wb") as f:
            pickle.dump(vol, f, pickle.HIGHEST_PROTOCOL)
    except Exception:
        pass


def load(data_dir: str, letter: str, max_age: float = 1800) -> Volume | None:
    p = cache_path(data_dir, letter)
    try:
        if time.time() - os.path.getmtime(p) > max_age:
            return None
        with open(p, "rb") as f:
            vol = pickle.load(f)
        if isinstance(vol, Volume) and getattr(vol, "version", 0) == 2:
            return vol
    except Exception:
        return None
    return None
