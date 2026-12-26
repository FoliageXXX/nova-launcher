"""Tiny atomic JSON store."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid


def read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


class Store:
    """User state: pins, hidden entries, usage stats, settings, repair log."""

    DEFAULT = {
        "pins": [],
        "hidden": [],
        "launches": {},
        "history": {},
        "events": [],
        # 用户自己的分区 / 分类：sections（分区）→ cats（分区内的分类）→ links（应用归到哪些分类）
        "custom": {"sections": [], "cats": [], "links": {}},
        # 手动归类覆盖：{应用 id: 分类名}，空字符串表示恢复自动判定
        "cat_override": {},
        "settings": {
            "show_low_value": False,
            "sort": "smart",
            # 网格密度：comfy 宽松 / normal 标准 / dense 紧凑
            "density": "comfy",
            # 高级模式：网格是否按分类分组显示
            "group_by_cat": False,
            "theme": "dawn",
            "launch_on_single_match": False,
            "auto_scan": True,
            "scan_interval": 900,
            # 自动分类：按名称与发布者推断归类，判定可能不准确，可关闭
            "auto_cat": True,
            # 侧栏版块顺序：sw 软件 / custom 我的分区 / doc 文档 / space 空间 / maint 维护
            "rail_order": ["sw", "custom", "doc", "space", "maint"],
            # 界面模式：极简 / 普通已从产品移除，只剩 advanced（老配置读进来也一律归到它）
            "ui_mode": "advanced",
            # 极简模式色调：light 白 / black 黑
            "minimal_tone": "light",
            # 主题：高级模式十二套材质（前六静面、后六流光），见下方校验列表
            "std_theme": "goldwhite",
            # 自定义背景：none 无 / solid 纯色 / gradient 渐变 / image 本地图片
            "bg_kind": "none",
            "bg_color": "#dfe5ee",
            "bg_grad": "aurora",
            "bg_image": "",
            # 背景遮罩：0-80，越大面板越稳、背景越淡
            "bg_dim": 34,
            # 高级版授权：作者签发的离线授权码，激活后记下授权名
            "license_code": "",
            "license_name": "",
            # 上次看过的更新包版本（只在界面提示用，不影响安装）
            "update_seen": "",
        },
    }

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self.data = read_json(path, {})
        for k, v in self.DEFAULT.items():
            if k not in self.data:
                self.data[k] = json.loads(json.dumps(v))
        if not isinstance(self.data.get("settings"), dict):
            self.data["settings"] = json.loads(json.dumps(self.DEFAULT["settings"]))
        for k, v in self.DEFAULT["settings"].items():
            self.data["settings"].setdefault(k, v)
        # 极简 / 普通模式已删掉：旧配置里残留的 ui_mode 一律归到 advanced
        self.data["settings"]["ui_mode"] = "advanced"
        # 九套通用配色也随模式一起删掉：旧主题一律归到白烫金
        # 主题：只保留第一排六套静面材质 golddark/goldwhite/diamond/jade/watch/moon
        if self.data["settings"].get("std_theme") not in (
            "golddark", "goldwhite", "diamond", "jade", "watch", "moon",
        ):
            self.data["settings"]["std_theme"] = "goldwhite"
        custom = self.data.get("custom")
        if not isinstance(custom, dict):
            custom = {}
            self.data["custom"] = custom
        for key, value in self.DEFAULT["custom"].items():
            if not isinstance(custom.get(key), type(value)):
                custom[key] = json.loads(json.dumps(value))

    def save(self) -> None:
        with self._lock:
            write_json(self.path, self.data)

    # -- usage -------------------------------------------------------------
    def record_launch(self, app_id: str, name: str) -> None:
        with self._lock:
            rec = self.data["launches"].setdefault(app_id, {"count": 0, "last": 0, "name": name})
            rec["count"] = int(rec.get("count", 0)) + 1
            rec["last"] = int(__import__("time").time())
            rec["name"] = name
            self.save()

    def launches(self) -> dict:
        return self.data.get("launches") or {}

    # -- pins / hidden -----------------------------------------------------
    def toggle_pin(self, app_id: str) -> bool:
        with self._lock:
            pins = self.data.setdefault("pins", [])
            if app_id in pins:
                pins.remove(app_id)
                state = False
            else:
                pins.append(app_id)
                state = True
            self.save()
            return state

    def toggle_hidden(self, app_id: str) -> bool:
        with self._lock:
            hidden = self.data.setdefault("hidden", [])
            if app_id in hidden:
                hidden.remove(app_id)
                state = False
            else:
                hidden.append(app_id)
                state = True
            self.save()
            return state

    def update_settings(self, patch: dict) -> dict:
        with self._lock:
            for k, v in (patch or {}).items():
                if k in self.DEFAULT["settings"]:
                    self.data["settings"][k] = v
            self.save()
            return self.data["settings"]

    # -- repair events -----------------------------------------------------
    def add_event(self, kind: str, app_id: str, name: str, old: str = "", new: str = "") -> None:
        with self._lock:
            events = self.data.setdefault("events", [])
            events.insert(
                0,
                {
                    "kind": kind,
                    "id": app_id,
                    "name": name,
                    "old": old,
                    "new": new,
                    "ts": int(__import__("time").time()),
                },
            )
            del events[60:]
            self.save()

    def record_path(self, app_id: str, path: str) -> None:
        with self._lock:
            hist = self.data.setdefault("history", {}).setdefault(app_id, [])
            if path and (not hist or hist[-1] != path):
                hist.append(path)
                del hist[:-12]
                self.save()

    # -- 自定义分区 / 分类 ---------------------------------------------------
    def custom(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self.data.get("custom") or self.DEFAULT["custom"]))

    def root_section(self, kind: str) -> str:
        """媒体 / 文档的文件夹是平铺的，不分组，这里保证有一个承载它们的默认分区。"""
        with self._lock:
            custom = self._custom_of(kind)
            for s in custom["sections"]:
                if s.get("name") == "文件夹":
                    return s["id"]
            sid = self._new_id("s")
            custom["sections"].append({"id": sid, "name": "文件夹"})
            self.save()
            return sid

    @staticmethod
    def _new_id(prefix: str) -> str:
        # 必须静态 import uuid：PyInstaller 的静态分析看不见 __import__("uuid")，
        # 打包后会缺这个模块，分类接口会直接 500。
        return prefix + uuid.uuid4().hex[:8]

    def section_add(self, name: str, kind: str = "app") -> str:
        name = (name or "").strip()[:20] or "新分区"
        with self._lock:
            custom = self._custom_of(kind)
            sid = self._new_id("s")
            custom["sections"].append({"id": sid, "name": name})
            self.save()
            return sid

    def section_update(self, sid: str, name: str | None = None, delete: bool = False, kind: str = "app") -> bool:
        with self._lock:
            custom = self._custom_of(kind)
            sec = next((s for s in custom["sections"] if s.get("id") == sid), None)
            if not sec:
                return False
            if delete:
                custom["sections"] = [s for s in custom["sections"] if s.get("id") != sid]
                gone = {c["id"] for c in custom["cats"] if c.get("sid") == sid}
                custom["cats"] = [c for c in custom["cats"] if c.get("sid") != sid]
                for app_id, cats in list(custom["links"].items()):
                    rest = [c for c in cats if c not in gone]
                    if rest:
                        custom["links"][app_id] = rest
                    else:
                        custom["links"].pop(app_id, None)
            elif name is not None:
                sec["name"] = (name or "").strip()[:20] or sec.get("name") or "分区"
            self.save()
            return True

    def cat_add(self, sid: str, name: str, kind: str = "app") -> str:
        name = (name or "").strip()[:20] or "新分类"
        with self._lock:
            custom = self._custom_of(kind)
            if not any(s.get("id") == sid for s in custom["sections"]):
                return ""
            cid = self._new_id("c")
            custom["cats"].append({"id": cid, "sid": sid, "name": name})
            self.save()
            return cid

    def cat_update(self, cid: str, name: str | None = None, delete: bool = False, kind: str = "app") -> bool:
        with self._lock:
            custom = self._custom_of(kind)
            cat = next((c for c in custom["cats"] if c.get("id") == cid), None)
            if not cat:
                return False
            if delete:
                custom["cats"] = [c for c in custom["cats"] if c.get("id") != cid]
                for app_id, cats in list(custom["links"].items()):
                    rest = [c for c in cats if c != cid]
                    if rest:
                        custom["links"][app_id] = rest
                    else:
                        custom["links"].pop(app_id, None)
            elif name is not None:
                cat["name"] = (name or "").strip()[:20] or cat.get("name") or "分类"
            self.save()
            return True

    def set_app_cat(self, app_id: str, cat: str) -> dict:
        """手动改某个应用的分类（拖拽归类）。空字符串 = 恢复自动判定的结果。"""
        if not app_id:
            return self.data.get("cat_override") or {}
        with self._lock:
            over = self.data.setdefault("cat_override", {})
            cat = (cat or "").strip()[:20]
            if cat:
                over[app_id] = cat
            else:
                over.pop(app_id, None)
            self.save()
            return dict(over)

    def set_app_cats(self, app_id: str, cats: list[str], kind: str = "app") -> None:
        """把某个条目归到一组自定义分类（空列表 = 移出所有分类）。

        kind 决定写进哪一份：app 用顶层的 custom，media / doc 各用 custom.kinds 里的一份，
        这样软件的分类 id 和音乐的文件夹 id 不会串。
        """
        if not app_id:
            return
        with self._lock:
            custom = self._custom_of(kind)
            valid = {c["id"] for c in custom["cats"]}
            keep = [c for c in (cats or []) if c in valid]
            if keep:
                custom["links"][app_id] = keep
            else:
                custom["links"].pop(app_id, None)
            self.save()

    def _custom_of(self, kind: str) -> dict:
        """取某个库的自定义分类容器；媒体/文档各自独立一份。"""
        if kind in ("", None, "app", "apps"):
            return self.data["custom"]
        holder = self.data["custom"].setdefault("kinds", {})
        if not isinstance(holder, dict):
            holder = {}
            self.data["custom"]["kinds"] = holder
        slot = holder.get(kind)
        if not isinstance(slot, dict):
            slot = {"sections": [], "cats": [], "links": {}}
            holder[kind] = slot
        for key, blank in (("sections", []), ("cats", []), ("links", {})):
            if not isinstance(slot.get(key), type(blank)):
                slot[key] = json.loads(json.dumps(blank))
        return slot
