"""Shared data model and UI helpers for the two QQTang editors.

The two user-facing programs are ``map_editor.py`` and
``technique_editor.py``.  This module only contains code shared by them:

* map/technique data structures and JSON persistence;
* the maximum-damage-multiplier algorithm;
* technique statistics, the left-hand search language, and thumbnails;
* a lazily rendered, zoomable, chunk-based map canvas.

Only the Python standard library (including tkinter) is required.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk


# ---------------------------------------------------------------------------
# Paths and constants
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
MAPS_DIR = BASE_DIR / "maps"
TECHNIQUES_DIR = BASE_DIR / "techniques"

DEFAULT_COLOR = "FFFFFF"
CHUNK_CELLS = 16
THUMBNAIL_MAX = 64
GRID_COLOR = "#6B7280"

# 0..7: red, orange, yellow, green, cyan, blue, purple, pink.
BUBBLE_COLORS = (
    "#D32F2F",
    "#EF6C00",
    "#B38F00",
    "#2E7D32",
    "#00838F",
    "#1565C0",
    "#6A1B9A",
    "#C2185B",
)

_HEX6_RE = re.compile(r"^[0-9A-Fa-f]{6}$")


def ensure_data_dirs() -> None:
    MAPS_DIR.mkdir(parents=True, exist_ok=True)
    TECHNIQUES_DIR.mkdir(parents=True, exist_ok=True)


def enable_windows_dpi_awareness() -> None:
    """Ask Windows for crisp Tk rendering.  Safe to call on any platform."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def ui_font(root: tk.Misc, size: int = 10, weight: str = "normal") -> tuple[str, int, str]:
    """Return a concrete font tuple matching the configured default family."""
    try:
        family = tkfont.nametofont("TkDefaultFont", root=root).actual("family")
    except Exception:
        family = "TkDefaultFont"
    return (family, size, weight)


def configure_tk_styles(root: tk.Misc) -> None:
    """Use a readable CJK UI font and a few small ttk styles."""
    family = "Microsoft YaHei UI" if sys.platform == "win32" else "Noto Sans CJK SC"
    available = set(tkfont.families(root))
    if family not in available:
        family = "Microsoft YaHei" if "Microsoft YaHei" in available else None

    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            f = tkfont.nametofont(name, root=root)
            if family:
                f.configure(family=family)
            f.configure(size=max(9, int(f.cget("size"))))
        except Exception:
            pass

    style = ttk.Style(root)
    # The native themes look best, but ttk's default is fine if unavailable.
    for preferred in ("vista", "winnative", "clam"):
        if preferred in style.theme_names():
            try:
                style.theme_use(preferred)
                break
            except tk.TclError:
                pass

    try:
        style.configure("Section.TLabelframe.Label", font=(family or "TkDefaultFont", 10, "bold"))
        style.configure("Status.TLabel", foreground="#4B5563")
        style.configure("Hint.TLabel", foreground="#6B7280")
    except tk.TclError:
        pass


def normalize_color(value: Any) -> str:
    """Return an uppercase RRGGBB string, accepting an optional leading '#'."""
    if not isinstance(value, str):
        raise ValueError("颜色必须是 6 位十六进制文本")
    text = value.strip()
    if text.startswith("#"):
        text = text[1:]
    if not _HEX6_RE.fullmatch(text):
        raise ValueError("颜色必须是 RRGGBB 格式的 6 位十六进制文本")
    return text.upper()


def color_hex(color: str) -> str:
    return "#" + color


def bubble_color(after: int) -> str:
    return BUBBLE_COLORS[after % 8]


def sanitize_default_filename(name: str, fallback: str) -> str:
    text = (name or "").strip()
    if not text:
        text = fallback
    text = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", text)
    text = text.rstrip(" .")
    return text[:120] or fallback


def with_json_suffix(path: Path) -> Path:
    path = Path(path)
    if path.suffix.lower() != ".json":
        if not path.suffix:
            path = path.with_suffix(".json")
        else:
            path = Path(str(path) + ".json")
    return path


def _set_windows_creation_time(path: Path, timestamp: float) -> None:
    """Restore creation time after os.replace so library ordering stays stable."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        class FileTime(ctypes.Structure):
            _fields_ = [
                ("dwLowDateTime", ctypes.c_uint32),
                ("dwHighDateTime", ctypes.c_uint32),
            ]

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateFileW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        kernel32.CreateFileW.restype = ctypes.c_void_p
        handle = kernel32.CreateFileW(
            str(path), 0x0100, 0x00000007, None, 3, 0x00000080, None
        )
        invalid = ctypes.c_void_p(-1).value
        if handle in (None, 0, invalid):
            return
        try:
            ticks = int((timestamp + 11644473600.0) * 10_000_000)
            creation = FileTime(ticks & 0xFFFFFFFF, ticks >> 32)
            kernel32.SetFileTime.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(FileTime),
                ctypes.POINTER(FileTime),
                ctypes.POINTER(FileTime),
            ]
            kernel32.SetFileTime(
                ctypes.c_void_p(handle), ctypes.byref(creation), None, None
            )
        finally:
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        pass


def atomic_write_json(path: Path, payload: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    created: float | None = None
    if sys.platform == "win32":
        try:
            created = path.stat().st_ctime
        except OSError:
            pass
    temp_path = path.with_name(path.name + ".tmp")
    try:
        with open(temp_path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp_path, path)
        if created is not None:
            _set_windows_creation_time(path, created)
    finally:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass


def read_json_file(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------
# Map model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    color: str = DEFAULT_COLOR
    obstacle: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "color", normalize_color(self.color))
        if not isinstance(self.obstacle, bool):
            raise ValueError("obstacle 必须是布尔值")

    def to_dict(self, x: int, y: int) -> dict[str, Any]:
        return {"x": x, "y": y, "color": self.color, "obstacle": self.obstacle}


DEFAULT_CELL = Cell()


def _require_int(value: Any, label: str, minimum: Optional[int] = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} 必须是整数")
    if minimum is not None and value < minimum:
        raise ValueError(f"{label} 不能小于 {minimum}")
    return value


@dataclass
class MapData:
    name: str = "新地图"
    width: int = 20
    height: int = 15
    cells: dict[tuple[int, int], Cell] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise ValueError("地图 name 必须是文本")
        self.width = _require_int(self.width, "地图宽度", 1)
        self.height = _require_int(self.height, "地图高度", 1)
        normalized: dict[tuple[int, int], Cell] = {}
        for (x, y), cell in self.cells.items():
            if not (isinstance(x, int) and isinstance(y, int)):
                raise ValueError("单元格坐标必须是整数")
            if 0 <= x < self.width and 0 <= y < self.height and cell != DEFAULT_CELL:
                normalized[(x, y)] = cell
        self.cells = normalized

    def cell_at(self, x: int, y: int) -> Cell:
        return self.cells.get((x, y), DEFAULT_CELL)

    def color_at(self, x: int, y: int) -> str:
        return self.cells.get((x, y), DEFAULT_CELL).color

    def set_cell(self, x: int, y: int, cell: Cell) -> bool:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return False
        old = self.cell_at(x, y)
        if old == cell:
            return False
        if cell == DEFAULT_CELL:
            self.cells.pop((x, y), None)
        else:
            self.cells[(x, y)] = cell
        return True

    def resize(self, width: int, height: int) -> None:
        width = _require_int(width, "地图宽度", 1)
        height = _require_int(height, "地图高度", 1)
        self.cells = {
            (x, y): cell
            for (x, y), cell in self.cells.items()
            if x < width and y < height
        }
        self.width = width
        self.height = height

    def obstacles(self) -> list[dict[str, int]]:
        return [
            {"x": x, "y": y}
            for (x, y), cell in self.cells.items()
            if cell.obstacle
        ]

    def clone(self) -> "MapData":
        return MapData(self.name, self.width, self.height, dict(self.cells))

    def to_payload(self) -> dict[str, Any]:
        grouped: dict[tuple[str, bool], list[tuple[int, int]]] = {}
        for (x, y), cell in self.cells.items():
            if cell == DEFAULT_CELL:
                continue
            grouped.setdefault((cell.color, cell.obstacle), []).append((x, y))

        cells = []
        for (color, obstacle), positions in sorted(
            grouped.items(), key=lambda item: (item[0][0], item[0][1])
        ):
            cells.append(
                {
                    "color": color,
                    "obstacle": obstacle,
                    "positions": [
                        {"x": px, "y": py}
                        for px, py in sorted(
                            positions, key=lambda pos: (pos[1], pos[0])
                        )
                    ],
                }
            )
        return {
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "cells": cells,
        }

    @classmethod
    def from_payload(cls, payload: Any) -> "MapData":
        if not isinstance(payload, dict):
            raise ValueError("地图文件的根节点必须是对象")
        name = payload.get("name", "")
        if not isinstance(name, str):
            raise ValueError("地图 name 必须是文本")
        width = _require_int(payload.get("width"), "地图宽度", 1)
        height = _require_int(payload.get("height"), "地图高度", 1)
        raw_cells = payload.get("cells", [])
        if not isinstance(raw_cells, list):
            raise ValueError("地图 cells 必须是数组")

        cells: dict[tuple[int, int], Cell] = {}
        seen_positions: set[tuple[int, int]] = set()

        def store_position(x: int, y: int, cell: Cell, label: str) -> None:
            if x >= width or y >= height:
                raise ValueError(f"{label} ({x}, {y}) 超出地图范围")
            key = (x, y)
            if key in seen_positions:
                raise ValueError(f"单元格 ({x}, {y}) 在 cells 中重复出现")
            seen_positions.add(key)
            if cell != DEFAULT_CELL:
                cells[key] = cell

        for index, raw in enumerate(raw_cells):
            if not isinstance(raw, dict):
                raise ValueError(
                    f"第 {index + 1} 个单元格或格子分组必须是对象"
                )
            if "positions" in raw:
                color = normalize_color(raw.get("color", DEFAULT_COLOR))
                obstacle = raw.get("obstacle", False)
                if not isinstance(obstacle, bool):
                    raise ValueError(
                        f"第 {index + 1} 个格子分组的 obstacle 必须是布尔值"
                    )
                raw_positions = raw.get("positions")
                if not isinstance(raw_positions, list):
                    raise ValueError(
                        f"第 {index + 1} 个格子分组的 positions 必须是数组"
                    )
                cell = Cell(color, obstacle)
                for position_index, position in enumerate(raw_positions):
                    if not isinstance(position, dict):
                        raise ValueError(
                            f"第 {index + 1} 个格子分组的第 "
                            f"{position_index + 1} 个位置必须是对象"
                        )
                    x = _require_int(position.get("x"), "单元格 x", 0)
                    y = _require_int(position.get("y"), "单元格 y", 0)
                    store_position(x, y, cell, "单元格")
                continue

            # Legacy format: one object per cell with x/y/color/obstacle.
            x = _require_int(raw.get("x"), "单元格 x", 0)
            y = _require_int(raw.get("y"), "单元格 y", 0)
            color = normalize_color(raw.get("color", DEFAULT_COLOR))
            obstacle = raw.get("obstacle", False)
            if not isinstance(obstacle, bool):
                raise ValueError(f"单元格 ({x}, {y}) 的 obstacle 必须是布尔值")
            store_position(x, y, Cell(color, obstacle), "单元格")
        return cls(name, width, height, cells)

    @classmethod
    def load(cls, path: Path) -> "MapData":
        return cls.from_payload(read_json_file(Path(path)))

    def save(self, path: Path) -> None:
        atomic_write_json(Path(path), self.to_payload())


# ---------------------------------------------------------------------------
# Technique model
# ---------------------------------------------------------------------------


@dataclass
class Bubble:
    id: int
    x: int
    y: int
    after: int

    def to_payload(self) -> dict[str, Any]:
        return {"id": self.id, "pos": {"x": self.x, "y": self.y}, "after": self.after}

    def clone(self) -> "Bubble":
        return Bubble(self.id, self.x, self.y, self.after)


@dataclass
class TechniqueData:
    name: str = ""
    map_filename: str = ""
    difficulty: int = 0
    description: str = ""
    bubbles: list[Bubble] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise ValueError("招式 name 必须是文本")
        if not isinstance(self.description, str):
            raise ValueError("招式 description 必须是文本")
        self.difficulty = _require_int(self.difficulty, "难度", 0)
        if self.difficulty > 10:
            raise ValueError("难度必须在 0~10 之间")
        if not isinstance(self.map_filename, str) or not self.map_filename.strip():
            raise ValueError("招式必须关联一个地图文件")
        self.map_filename = Path(self.map_filename).name
        if not self.map_filename:
            raise ValueError("招式必须关联一个地图文件")

    def clone(self) -> "TechniqueData":
        return TechniqueData(
            self.name,
            self.map_filename,
            self.difficulty,
            self.description,
            [bubble.clone() for bubble in self.bubbles],
        )

    def max_id(self) -> int:
        return max((bubble.id for bubble in self.bubbles), default=0)

    def next_free_id(self) -> int:
        """Return the first unused positive step id, starting from 1."""
        used = {bubble.id for bubble in self.bubbles}
        next_id = 1
        while next_id in used:
            next_id += 1
        return next_id

    def bubble_by_id(self, bubble_id: int) -> Optional[Bubble]:
        for bubble in self.bubbles:
            if bubble.id == bubble_id:
                return bubble
        return None

    def bubbles_at(self, x: int, y: int) -> list[Bubble]:
        return sorted(
            (bubble for bubble in self.bubbles if bubble.x == x and bubble.y == y),
            key=lambda bubble: bubble.id,
        )

    def highest_bubble_at(self, x: int, y: int) -> Optional[Bubble]:
        candidates = [bubble for bubble in self.bubbles if bubble.x == x and bubble.y == y]
        return max(candidates, key=lambda bubble: bubble.id) if candidates else None

    def add_bubble(self, bubble: Bubble) -> None:
        if bubble.id < 1 or bubble.after < 0:
            raise ValueError("步骤 id 必须 >= 1，after 必须 >= 0")
        if self.bubble_by_id(bubble.id) is not None:
            raise ValueError(f"步骤 id {bubble.id} 重复")
        self.bubbles.append(bubble)

    def remove_bubble(self, bubble_id: int) -> Optional[Bubble]:
        for index, bubble in enumerate(self.bubbles):
            if bubble.id == bubble_id:
                return self.bubbles.pop(index)
        return None

    def steps(self) -> int:
        ordered = sorted(self.bubbles, key=lambda bubble: bubble.id)
        if len(ordered) <= 1:
            return 0
        total = 0
        for previous, current in zip(ordered, ordered[1:]):
            total += abs(current.x - previous.x) + abs(current.y - previous.y)
        return total

    def to_payload(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "map": self.map_filename,
            "difficulty": self.difficulty,
            "description": self.description,
            "bubbles": [
                bubble.to_payload()
                for bubble in sorted(self.bubbles, key=lambda item: item.id)
            ],
        }

    @classmethod
    def from_payload(
        cls,
        payload: Any,
        map_width: Optional[int] = None,
        map_height: Optional[int] = None,
    ) -> "TechniqueData":
        if not isinstance(payload, dict):
            raise ValueError("招式文件的根节点必须是对象")
        name = payload.get("name", "")
        if not isinstance(name, str):
            raise ValueError("招式 name 必须是文本")
        description = payload.get("description", "")
        if not isinstance(description, str):
            raise ValueError("招式 description 必须是文本")
        map_filename = payload.get("map")
        if not isinstance(map_filename, str) or not map_filename.strip():
            raise ValueError("招式 map 必须是非空的地图文件名")
        difficulty = _require_int(payload.get("difficulty", 0), "难度", 0)
        if difficulty > 10:
            raise ValueError("难度必须在 0~10 之间")

        raw_bubbles = payload.get("bubbles", [])
        if not isinstance(raw_bubbles, list):
            raise ValueError("招式 bubbles 必须是数组")
        bubbles: list[Bubble] = []
        seen_ids: set[int] = set()
        for index, raw in enumerate(raw_bubbles):
            if not isinstance(raw, dict):
                raise ValueError(f"第 {index + 1} 个步骤必须是对象")
            bubble_id = _require_int(raw.get("id"), "步骤 id", 1)
            after = _require_int(raw.get("after"), "步骤 after", 0)
            pos = raw.get("pos")
            if not isinstance(pos, dict):
                raise ValueError(f"步骤 {bubble_id} 的 pos 必须是对象")
            x = _require_int(pos.get("x"), "步骤 x", 0)
            y = _require_int(pos.get("y"), "步骤 y", 0)
            if map_width is not None and x >= map_width:
                raise ValueError(f"步骤 {bubble_id} 超出地图范围")
            if map_height is not None and y >= map_height:
                raise ValueError(f"步骤 {bubble_id} 超出地图范围")
            if bubble_id in seen_ids:
                raise ValueError(f"步骤 id {bubble_id} 重复")
            seen_ids.add(bubble_id)
            bubbles.append(Bubble(bubble_id, x, y, after))

        data = cls(name, map_filename, difficulty, description, bubbles)
        data.bubbles.sort(key=lambda item: item.id)
        return data

    @classmethod
    def load(
        cls,
        path: Path,
        map_width: Optional[int] = None,
        map_height: Optional[int] = None,
    ) -> "TechniqueData":
        return cls.from_payload(read_json_file(Path(path)), map_width, map_height)

    def save(self, path: Path) -> None:
        atomic_write_json(Path(path), self.to_payload())


# ---------------------------------------------------------------------------
# Maximum damage multiplier (adapted verbatim from the supplied example,
# without its demo code at the bottom)
# ---------------------------------------------------------------------------


def max_damage_multiplier(
    width: int,
    height: int,
    bubbles: list[dict[str, Any]],
    obstacles: list[dict[str, int]],
) -> dict[str, Any]:
    """计算整个招法过程中出现的最大单次伤害倍率。"""

    EXPLODE_RANGE = 3
    directions = [(0, -1), (0, 1), (-1, 0), (1, 0)]

    obstacle_set = {(obs["x"], obs["y"]) for obs in obstacles}

    bubble_data: dict[int, tuple[int, int]] = {}
    after_groups: dict[int, list[int]] = defaultdict(list)
    after_map: dict[int, int] = {}

    for bubble in bubbles:
        bid = bubble["id"]
        pos = bubble["pos"]
        x, y = pos["x"], pos["y"]
        after = bubble["after"]

        if bid in bubble_data:
            raise ValueError(f"重复的泡泡 ID: {bid}")
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"泡泡 {bid} 超出地图范围")
        if (x, y) in obstacle_set:
            raise ValueError(f"泡泡 {bid} 位于障碍物上")
        if not isinstance(after, int) or isinstance(after, bool) or after < 0:
            raise ValueError(f"泡泡 {bid} 的 after 参数无效")

        bubble_data[bid] = (x, y)
        after_map[bid] = after
        after_groups[after].append(bid)

    for bid, after in after_map.items():
        if after == 0:
            continue
        if after == bid:
            raise ValueError(f"泡泡 {bid} 的 after 不能指向自身")
        if after not in bubble_data:
            raise ValueError(f"泡泡 {bid} 的 after={after} 引用了不存在的泡泡")

    placed = set(after_groups[0])
    exploded: set[int] = set()
    active_position: dict[tuple[int, int], int] = {}

    for bid in placed:
        x, y = bubble_data[bid]
        if (x, y) in active_position:
            raise ValueError(
                f"初始放置时，泡泡 {bid} 与泡泡 {active_position[(x, y)]} "
                f"位于同一格且均未爆炸"
            )
        active_position[(x, y)] = bid

    damage_map: dict[tuple[int, int], int] = defaultdict(int)
    max_multiplier = 0
    max_pos = None
    exploded_by: dict[int, set[int]] = {}

    while True:
        available = placed - exploded
        if not available:
            break

        first_id = min(available)
        exploded_before_round = set(exploded)
        # Positions occupied when this round starts continue to block rays for
        # the whole round, even after their bubble has already exploded.
        blocking_positions = set(active_position.keys())
        queue = deque([first_id])
        queued = {first_id}
        round_exploded: set[int] = set()

        while queue:
            bid = queue.popleft()
            if bid in exploded:
                continue

            exploded.add(bid)
            round_exploded.add(bid)
            x, y = bubble_data[bid]

            if active_position.get((x, y)) == bid:
                del active_position[(x, y)]
            else:
                raise ValueError(f"泡泡 {bid} 爆炸时，其位置上的活跃泡泡不是自身")

            damage_map[(x, y)] += 1
            if damage_map[(x, y)] > max_multiplier:
                max_multiplier = damage_map[(x, y)]
                max_pos = (x, y)

            for dx, dy in directions:
                for distance in range(1, EXPLODE_RANGE + 1):
                    nx = x + dx * distance
                    ny = y + dy * distance
                    cell = (nx, ny)

                    if not (0 <= nx < width and 0 <= ny < height):
                        break
                    if cell in obstacle_set:
                        break

                    damage_map[cell] += 1
                    if damage_map[cell] > max_multiplier:
                        max_multiplier = damage_map[cell]
                        max_pos = cell

                    # A bubble that was already active at the start of this
                    # round blocks the ray at this cell, even if it has just
                    # exploded during the current chain reaction.
                    if cell in blocking_positions:
                        target_id = active_position.get(cell)
                        if (
                            target_id is not None
                            and target_id in placed
                            and target_id not in exploded_before_round
                        ):
                            if target_id not in exploded and target_id not in queued:
                                queue.append(target_id)
                                queued.add(target_id)
                        break

        exploded_by[first_id] = round_exploded

        for exploded_id in round_exploded:
            for new_bid in after_groups[exploded_id]:
                nx, ny = bubble_data[new_bid]
                if (nx, ny) in active_position:
                    raise ValueError(
                        f"泡泡 {new_bid} 放置时，同格已有未爆炸泡泡 "
                        f"{active_position[(nx, ny)]}"
                    )
                active_position[(nx, ny)] = new_bid
                placed.add(new_bid)

    if len(exploded) != len(bubble_data):
        missing = set(bubble_data) - exploded
        raise ValueError(f"存在未能引爆的泡泡: {sorted(missing)}")

    return {
        "max_damage_multiplier": max_multiplier,
        "max_damage_pos": max_pos,
        "exploded_by": {
            start: sorted(chain) for start, chain in exploded_by.items()
        },
    }


@dataclass
class TechniqueStats:
    max_multiplier: Optional[int]
    segments: Optional[int]
    steps: int
    bubble_count: int
    error: Optional[str] = None

    @property
    def valid(self) -> bool:
        return self.max_multiplier is not None and self.segments is not None


def compute_technique_stats(
    map_data: Optional[MapData],
    technique: TechniqueData,
) -> TechniqueStats:
    steps = technique.steps()
    bubble_count = len(technique.bubbles)
    if map_data is None:
        return TechniqueStats(None, None, steps, bubble_count, "地图不存在")

    bubbles = [bubble.to_payload() for bubble in technique.bubbles]
    try:
        result = max_damage_multiplier(
            map_data.width,
            map_data.height,
            bubbles,
            map_data.obstacles(),
        )
        max_multiplier = int(result["max_damage_multiplier"])
        segments = len(result["exploded_by"])
        return TechniqueStats(max_multiplier, segments, steps, bubble_count)
    except Exception as exc:  # "数据非法" is intentional and non-fatal.
        return TechniqueStats(None, None, steps, bubble_count, str(exc))


# ---------------------------------------------------------------------------
# Search language
# ---------------------------------------------------------------------------

_SEARCH_CONDITION_RE = re.compile(r"^(.+?)(>=|<=|=|>|<)([+-]?\d+)$")

_FIELD_ALIASES = {
    "difficulty": "difficulty",
    "难度": "difficulty",
    "max_damage_multiplier": "max_damage_multiplier",
    "最高倍数": "max_damage_multiplier",
    "最高倍": "max_damage_multiplier",
    "倍数": "max_damage_multiplier",
    "max": "max_damage_multiplier",
    "multiplier": "max_damage_multiplier",
    "multi": "max_damage_multiplier",
    "segments": "segments",
    "segment": "segments",
    "段数": "segments",
    "steps": "steps",
    "step": "steps",
    "步数": "steps",
    "bubbles": "bubbles",
    "bubble": "bubbles",
    "泡泡数量": "bubbles",
    "泡泡": "bubbles",
}

@dataclass(frozen=True)
class SearchToken:
    raw: str
    field: Optional[str] = None
    op: Optional[str] = None
    value: Optional[int] = None

    @property
    def is_condition(self) -> bool:
        return self.field is not None


def parse_search_tokens(text: str) -> list[SearchToken]:
    tokens: list[SearchToken] = []
    for raw in text.split():
        match = _SEARCH_CONDITION_RE.fullmatch(raw)
        if match:
            field_text = match.group(1).strip()
            alias_key = field_text.casefold() if field_text.isascii() else field_text
            canonical = _FIELD_ALIASES.get(alias_key)
            if canonical is not None:
                try:
                    value = int(match.group(3))
                except ValueError:
                    canonical = None
                else:
                    tokens.append(
                        SearchToken(raw, canonical, match.group(2), value)
                    )
                    continue
        tokens.append(SearchToken(raw))
    return tokens


def _compare(actual: int, op: str, expected: int) -> bool:
    if op == "=":
        return actual == expected
    if op == ">":
        return actual > expected
    if op == "<":
        return actual < expected
    if op == ">=":
        return actual >= expected
    if op == "<=":
        return actual <= expected
    return False


def matches_search(
    name: str,
    difficulty: int,
    max_multiplier: Optional[int],
    segments: Optional[int],
    steps: int,
    bubble_count: int,
    tokens: Iterable[SearchToken],
) -> bool:
    values = {
        "difficulty": difficulty,
        "max_damage_multiplier": max_multiplier,
        "segments": segments,
        "steps": steps,
        "bubbles": bubble_count,
    }
    for token in tokens:
        if not token.is_condition:
            if token.raw not in name:
                return False
            continue
        actual = values.get(token.field or "")
        if actual is None:
            # Invalid max multiplier / segment count never satisfies a
            # condition on those fields.
            return False
        if token.op is None or token.value is None:
            return False
        if not _compare(actual, token.op, token.value):
            return False
    return True


# ---------------------------------------------------------------------------
# Thumbnail rendering
# ---------------------------------------------------------------------------


def build_thumbnail(
    map_data: Optional[MapData],
    bubbles: list[Bubble],
    master: Optional[tk.Misc] = None,
) -> Optional[tk.PhotoImage]:
    """Render the cropped map + one circle per occupied cell, max 64 px.

    No image is produced when there are no bubbles.
    """
    if map_data is None or not bubbles:
        return None

    valid = [
        bubble
        for bubble in bubbles
        if 0 <= bubble.x < map_data.width and 0 <= bubble.y < map_data.height
    ]
    if not valid:
        return None

    min_x = max(0, min(bubble.x for bubble in valid) - 1)
    max_x = min(map_data.width - 1, max(bubble.x for bubble in valid) + 1)
    min_y = max(0, min(bubble.y for bubble in valid) - 1)
    max_y = min(map_data.height - 1, max(bubble.y for bubble in valid) + 1)
    crop_w = max_x - min_x + 1
    crop_h = max_y - min_y + 1

    if crop_w >= crop_h:
        out_w = THUMBNAIL_MAX
        out_h = max(1, round(crop_h * THUMBNAIL_MAX / crop_w))
    else:
        out_h = THUMBNAIL_MAX
        out_w = max(1, round(crop_w * THUMBNAIL_MAX / crop_h))

    rows: list[list[str]] = []
    for py in range(out_h):
        sy = min_y + min(crop_h - 1, int(py * crop_h / out_h))
        row: list[str] = []
        for px in range(out_w):
            sx = min_x + min(crop_w - 1, int(px * crop_w / out_w))
            row.append(color_hex(map_data.color_at(sx, sy)))
        rows.append(row)

    # On a cell with overlapping bubbles only the highest id is drawn.
    top_by_cell: dict[tuple[int, int], Bubble] = {}
    for bubble in valid:
        key = (bubble.x, bubble.y)
        previous = top_by_cell.get(key)
        if previous is None or bubble.id > previous.id:
            top_by_cell[key] = bubble

    cell_w = out_w / crop_w
    cell_h = out_h / crop_h
    for (bx, by), bubble in top_by_cell.items():
        cx = (bx - min_x + 0.5) * cell_w
        cy = (by - min_y + 0.5) * cell_h
        rx = cell_w / 2.0
        ry = cell_h / 2.0
        if rx <= 0 or ry <= 0:
            continue
        color = bubble_color(bubble.after)
        left = max(0, int(math.floor(cx - rx)))
        right = min(out_w - 1, int(math.ceil(cx + rx)))
        top = max(0, int(math.floor(cy - ry)))
        bottom = min(out_h - 1, int(math.ceil(cy + ry)))
        # A ring roughly one output pixel thick.
        tolerance = max(0.08, 0.9 / max(rx, ry))
        painted = False
        for py in range(top, bottom + 1):
            for px in range(left, right + 1):
                nx = (px + 0.5 - cx) / rx
                ny = (py + 0.5 - cy) / ry
                distance = math.hypot(nx, ny)
                if abs(distance - 1.0) <= tolerance:
                    rows[py][px] = color
                    painted = True
        if not painted and left <= right and top <= bottom:
            # Extremely small thumbnails still get a visible dot.
            rows[max(0, min(out_h - 1, round(cy)))][
                max(0, min(out_w - 1, round(cx)))
            ] = color

    image = tk.PhotoImage(master=master, width=out_w, height=out_h)
    for py, row in enumerate(rows):
        image.put("{" + " ".join(row) + "}", to=(0, py))
    return image


# ---------------------------------------------------------------------------
# Lazy chunked map canvas
# ---------------------------------------------------------------------------


class ChunkCanvas(ttk.Frame):
    """A scrollable map canvas that only renders visible/dirty chunks.

    Background cells are split into 16x16 chunks.  Edits can call
    :meth:`invalidate_cell`; the containing chunk, and only that chunk, is
    repainted.  Chunks outside the viewport are discarded and recreated when
    scrolled back into view, so very large maps remain practical.
    """

    MIN_CELL = 6
    MAX_CELL = 96

    def __init__(
        self,
        master: tk.Misc,
        *,
        background: str = "#4B5563",
        on_view_change: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(
            self,
            background=background,
            highlightthickness=0,
            borderwidth=0,
            cursor="crosshair",
        )
        self.xbar = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.ybar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=self._xscroll_set, yscrollcommand=self._yscroll_set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.ybar.grid(row=0, column=1, sticky="ns")
        self.xbar.grid(row=1, column=0, sticky="ew")

        self.cell_size = 28
        self.margin = 20
        self.map_width = 0
        self.map_height = 0
        self._rendered_chunks: set[tuple[int, int]] = set()
        self._dirty_chunks: set[tuple[int, int]] = set()
        self._render_job: Optional[str] = None
        self._on_view_change = on_view_change

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Shift-MouseWheel>", self._on_shift_mousewheel)
        self.canvas.bind("<Control-MouseWheel>", self._on_ctrl_mousewheel)
        self.canvas.bind("<Button-4>", self._on_linux_wheel)
        self.canvas.bind("<Button-5>", self._on_linux_wheel)

    # -- public map API ---------------------------------------------------

    def cancel_pending(self) -> None:
        """Cancel the queued render before the owning window is destroyed."""
        if self._render_job is not None:
            try:
                self.after_cancel(self._render_job)
            except tk.TclError:
                pass
            self._render_job = None

    def set_map(self, width: int, height: int) -> None:
        self.map_width = max(0, int(width))
        self.map_height = max(0, int(height))
        self.canvas.delete("all")
        self._rendered_chunks.clear()
        self._dirty_chunks.clear()
        self._update_scrollregion()
        self.on_map_changed()
        self._schedule_render()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self._notify_view_change()

    def invalidate_cell(self, x: int, y: int) -> None:
        if not (0 <= x < self.map_width and 0 <= y < self.map_height):
            return
        chunk = (x // CHUNK_CELLS, y // CHUNK_CELLS)
        if chunk in self._rendered_chunks:
            self._dirty_chunks.add(chunk)
            self._schedule_render()

    def invalidate_chunks(self, chunks: Iterable[tuple[int, int]]) -> None:
        for chunk in chunks:
            if chunk in self._rendered_chunks:
                self._dirty_chunks.add(chunk)
        self._schedule_render()

    def redraw_all(self) -> None:
        self.canvas.delete("map_bg")
        self._rendered_chunks.clear()
        self._dirty_chunks.clear()
        self._schedule_render()

    def flush(self) -> None:
        if self._render_job is not None:
            try:
                self.after_cancel(self._render_job)
            except tk.TclError:
                pass
            self._render_job = None
        self._render_visible()

    def zoom(self, direction: int, event: Optional[tk.Event] = None) -> None:
        if self.map_width <= 0 or self.map_height <= 0:
            return
        old = self.cell_size
        step = max(1, round(old * 0.18))
        new = max(self.MIN_CELL, min(self.MAX_CELL, old + step * direction))
        if new == old:
            return

        if event is None:
            px = self.canvas.winfo_width() / 2.0
            py = self.canvas.winfo_height() / 2.0
        else:
            px = float(event.x)
            py = float(event.y)

        anchor_x = (self.canvas.canvasx(px) - self.margin) / old
        anchor_y = (self.canvas.canvasy(py) - self.margin) / old

        self.cell_size = new
        self.canvas.delete("all")
        self._rendered_chunks.clear()
        self._dirty_chunks.clear()
        self._update_scrollregion()
        self.on_zoom()
        self._schedule_render()

        self.canvas.update_idletasks()
        total_w = self._content_width()
        total_h = self._content_height()
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())
        desired_left = self.margin + anchor_x * new - px
        desired_top = self.margin + anchor_y * new - py
        max_left = max(0.0, total_w - view_w)
        max_top = max(0.0, total_h - view_h)
        left = max(0.0, min(max_left, desired_left))
        top = max(0.0, min(max_top, desired_top))
        if total_w > 0:
            self.canvas.xview_moveto(left / total_w)
        if total_h > 0:
            self.canvas.yview_moveto(top / total_h)
        self._notify_view_change()

    def cell_at_event(self, event: tk.Event) -> Optional[tuple[int, int]]:
        if self.map_width <= 0 or self.map_height <= 0:
            return None
        px = self.canvas.canvasx(float(event.x)) - self.margin
        py = self.canvas.canvasy(float(event.y)) - self.margin
        if px < 0 or py < 0:
            return None
        x = int(px // self.cell_size)
        y = int(py // self.cell_size)
        if 0 <= x < self.map_width and 0 <= y < self.map_height:
            return x, y
        return None

    # -- to be supplied by subclasses ------------------------------------

    def draw_chunk(self, chunk_x: int, chunk_y: int, tag: str) -> None:
        raise NotImplementedError

    def on_map_changed(self) -> None:
        pass

    def on_zoom(self) -> None:
        pass

    def _notify_view_change(self) -> None:
        if self._on_view_change is not None:
            self._on_view_change()

    # -- chunk drawing ----------------------------------------------------

    def draw_chunk_background(
        self,
        chunk_x: int,
        chunk_y: int,
        tag: str,
        color_at: Callable[[int, int], str],
    ) -> None:
        x0 = chunk_x * CHUNK_CELLS
        y0 = chunk_y * CHUNK_CELLS
        x1 = min(self.map_width, x0 + CHUNK_CELLS)
        y1 = min(self.map_height, y0 + CHUNK_CELLS)
        size = self.cell_size
        margin = self.margin
        tags = (tag, "map_bg")

        if x0 >= x1 or y0 >= y1:
            return

        # Merge equal-colour neighbours within each row.  This dramatically
        # reduces canvas-item counts on large, mostly uniform maps while
        # keeping exact cell colours.
        for y in range(y0, y1):
            run_start = x0
            run_color = color_at(x0, y)
            for x in range(x0 + 1, x1 + 1):
                if x == x1 or color_at(x, y) != run_color:
                    self.canvas.create_rectangle(
                        margin + run_start * size,
                        margin + y * size,
                        margin + x * size,
                        margin + (y + 1) * size,
                        fill=color_hex(run_color),
                        outline="",
                        tags=tags,
                    )
                    if x < x1:
                        run_start = x
                        run_color = color_at(x, y)

        # Draw cell boundaries above the fills but keep them in the map_bg
        # layer so bubble overlays remain on top.
        grid_tags = (tag, "map_bg", "map_grid")
        left = margin + x0 * size
        right = margin + x1 * size
        top = margin + y0 * size
        bottom = margin + y1 * size
        for x in range(x0, x1 + 1):
            px = margin + x * size
            self.canvas.create_line(
                px,
                top,
                px,
                bottom,
                fill=GRID_COLOR,
                width=1,
                tags=grid_tags,
            )
        for y in range(y0, y1 + 1):
            py = margin + y * size
            self.canvas.create_line(
                left,
                py,
                right,
                py,
                fill=GRID_COLOR,
                width=1,
                tags=grid_tags,
            )

    # -- internal rendering ----------------------------------------------

    def _content_width(self) -> int:
        return self.margin * 2 + self.map_width * self.cell_size

    def _content_height(self) -> int:
        return self.margin * 2 + self.map_height * self.cell_size

    def _update_scrollregion(self) -> None:
        width = max(1, self._content_width())
        height = max(1, self._content_height())
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def _xscroll_set(self, first: str, last: str) -> None:
        self.xbar.set(first, last)
        self._schedule_render()

    def _yscroll_set(self, first: str, last: str) -> None:
        self.ybar.set(first, last)
        self._schedule_render()

    def _on_canvas_configure(self, _event: tk.Event) -> None:
        self._update_scrollregion()
        self._schedule_render()

    def _visible_chunk_bounds(self) -> tuple[int, int, int, int]:
        if self.map_width <= 0 or self.map_height <= 0:
            return (0, -1, 0, -1)
        size = self.cell_size
        left = max(0.0, self.canvas.canvasx(0) - self.margin)
        top = max(0.0, self.canvas.canvasy(0) - self.margin)
        right = max(0.0, self.canvas.canvasx(max(1, self.canvas.winfo_width())) - self.margin)
        bottom = max(0.0, self.canvas.canvasy(max(1, self.canvas.winfo_height())) - self.margin)
        columns = (self.map_width + CHUNK_CELLS - 1) // CHUNK_CELLS
        rows = (self.map_height + CHUNK_CELLS - 1) // CHUNK_CELLS
        # One chunk of look-ahead on every side avoids frequent thrashing while
        # scrolling, while still keeping the number of live items bounded.
        cx0 = max(0, int(left // (size * CHUNK_CELLS)) - 1)
        cy0 = max(0, int(top // (size * CHUNK_CELLS)) - 1)
        cx1 = min(columns - 1, int(right // (size * CHUNK_CELLS)) + 1)
        cy1 = min(rows - 1, int(bottom // (size * CHUNK_CELLS)) + 1)
        return cx0, cy0, cx1, cy1

    def _schedule_render(self) -> None:
        if self._render_job is None:
            self._render_job = self.after_idle(self._render_visible)

    def _render_visible(self) -> None:
        self._render_job = None
        if self.map_width <= 0 or self.map_height <= 0:
            return
        cx0, cy0, cx1, cy1 = self._visible_chunk_bounds()
        visible = {
            (cx, cy)
            for cy in range(cy0, cy1 + 1)
            for cx in range(cx0, cx1 + 1)
        }

        for chunk in list(self._rendered_chunks):
            if chunk not in visible:
                self.canvas.delete(self._chunk_tag(*chunk))
                self._rendered_chunks.discard(chunk)

        for chunk in visible:
            if chunk not in self._rendered_chunks or chunk in self._dirty_chunks:
                tag = self._chunk_tag(*chunk)
                self.canvas.delete(tag)
                self.draw_chunk(chunk[0], chunk[1], tag)
                self._rendered_chunks.add(chunk)
                self._dirty_chunks.discard(chunk)

        try:
            self.canvas.tag_lower("map_bg")
        except tk.TclError:
            pass
        self._notify_view_change()

    @staticmethod
    def _chunk_tag(chunk_x: int, chunk_y: int) -> str:
        return f"chunk_{chunk_x}_{chunk_y}"

    # -- wheel / zoom -----------------------------------------------------

    @staticmethod
    def _ctrl_pressed(event: tk.Event) -> bool:
        return bool(event.state & 0x0004)

    def _on_mousewheel(self, event: tk.Event) -> str:
        if self._ctrl_pressed(event):
            return self._zoom_wheel(event)
        units = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(units, "units")
        return "break"

    def _on_shift_mousewheel(self, event: tk.Event) -> str:
        units = -1 if event.delta > 0 else 1
        self.canvas.xview_scroll(units, "units")
        return "break"

    def _on_ctrl_mousewheel(self, event: tk.Event) -> str:
        return self._zoom_wheel(event)

    def _zoom_wheel(self, event: tk.Event) -> str:
        self.zoom(1 if event.delta > 0 else -1, event)
        return "break"

    def _on_linux_wheel(self, event: tk.Event) -> str:
        direction = 1 if event.num == 4 else -1
        if self._ctrl_pressed(event):
            self.zoom(direction, event)
        else:
            self.canvas.yview_scroll(-direction, "units")
        return "break"
