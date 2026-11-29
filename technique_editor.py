"""QQ 堂招式编辑器。

运行：
    python technique_editor.py

招式文件默认保存在本程序旁边的 techniques/ 目录，关联地图从 maps/ 读取。
仅使用 Python 标准库（tkinter）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import re
import tkinter as tk

import qqtang_common as q


def natural_key(s: str) -> list[int | str]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


VIEW_ORIGINAL = "original"
VIEW_MIRROR_H = "mirror_h"
VIEW_MIRROR_V = "mirror_v"
VIEW_ROTATE_CCW = "rotate_ccw"
VIEW_ROTATE_180 = "rotate_180"
VIEW_ROTATE_CW = "rotate_cw"
VIEW_MIRROR_MAIN = "mirror_main"
VIEW_MIRROR_ANTI = "mirror_anti"

VIEW_OPTIONS = (
    (VIEW_ORIGINAL, "原视图"),
    (VIEW_MIRROR_H, "左右镜像"),
    (VIEW_MIRROR_V, "上下镜像"),
    (VIEW_ROTATE_CCW, "逆旋90°"),
    (VIEW_ROTATE_180, "旋转180°"),
    (VIEW_ROTATE_CW, "顺旋90°"),
    (VIEW_MIRROR_MAIN, "沿主对角线镜像"),
    (VIEW_MIRROR_ANTI, "沿副对角线镜像"),
)
VIEW_MODE_VALUES = {value for value, _label in VIEW_OPTIONS}
VIEW_SIZE_SWAPPED = {
    VIEW_ROTATE_CCW,
    VIEW_ROTATE_CW,
    VIEW_MIRROR_MAIN,
    VIEW_MIRROR_ANTI,
}


@dataclass
class EntryView:
    name: str
    difficulty: int
    max_multiplier: int | None
    segments: int | None
    steps: int
    bubble_count: int
    thumbnail: tk.PhotoImage | None


@dataclass
class TechniqueEntry:
    path: Path
    data: q.TechniqueData
    created: float
    name: str
    difficulty: int
    max_multiplier: int | None
    segments: int | None
    steps: int
    bubble_count: int
    thumbnail: tk.PhotoImage | None
    file_mtime_ns: int = 0
    file_size: int = 0
    map_mtime_ns: int = 0
    warning: str | None = None
    saved: EntryView | None = None


@dataclass
class TechniqueCard:
    key: str
    frame: tk.Frame
    body: tk.Frame
    info: tk.Frame
    thumb_label: tk.Label | None
    delete_label: tk.Label
    name_label: tk.Label
    row1: tk.Label
    row2: tk.Label
    row3: tk.Label
    thumbnail: tk.PhotoImage | None
    entry: TechniqueEntry
    current: bool
    visible: bool = False


class TechniqueCanvas(q.ChunkCanvas):
    def __init__(self, master: tk.Misc, app: "TechniqueEditorApp") -> None:
        self.app = app
        self.map_data: q.MapData | None = None
        self.technique: q.TechniqueData | None = None
        self.view_mode = VIEW_ORIGINAL
        super().__init__(master, background="#374151", on_view_change=app.on_view_change)

    # -- content ---------------------------------------------------------

    def set_content(
        self,
        map_data: q.MapData | None,
        technique: q.TechniqueData | None,
    ) -> None:
        self.map_data = map_data
        self.technique = technique
        width, height = self._view_dimensions()
        self.set_map(width, height)

    def reset_view_mode(self) -> None:
        """Reset the view-only transform before a different technique is shown."""
        self.view_mode = VIEW_ORIGINAL

    def set_view_mode(self, mode: str) -> None:
        """Apply a view-only transform without changing technique data."""
        if mode not in VIEW_MODE_VALUES:
            mode = VIEW_ORIGINAL
        if mode == self.view_mode:
            return
        self.view_mode = mode
        width, height = self._view_dimensions()
        self.set_map(width, height)

    def _view_dimensions(self) -> tuple[int, int]:
        if self.map_data is None:
            return 0, 0
        if self.view_mode in VIEW_SIZE_SWAPPED:
            return self.map_data.height, self.map_data.width
        return self.map_data.width, self.map_data.height

    def _data_to_view(self, x: int, y: int) -> tuple[int, int]:
        """Map a data cell to its displayed cell; data is never mutated."""
        assert self.map_data is not None
        width = self.map_data.width
        height = self.map_data.height
        mode = self.view_mode
        if mode == VIEW_MIRROR_H:
            return width - 1 - x, y
        if mode == VIEW_MIRROR_V:
            return x, height - 1 - y
        if mode == VIEW_ROTATE_180:
            return width - 1 - x, height - 1 - y
        if mode == VIEW_ROTATE_CCW:
            return y, width - 1 - x
        if mode == VIEW_ROTATE_CW:
            return height - 1 - y, x
        if mode == VIEW_MIRROR_MAIN:
            return y, x
        if mode == VIEW_MIRROR_ANTI:
            return height - 1 - y, width - 1 - x
        return x, y

    def _view_to_data(self, x: int, y: int) -> tuple[int, int]:
        """Map a displayed cell back to data for clicks and background colors."""
        assert self.map_data is not None
        width = self.map_data.width
        height = self.map_data.height
        mode = self.view_mode
        if mode == VIEW_MIRROR_H:
            return width - 1 - x, y
        if mode == VIEW_MIRROR_V:
            return x, height - 1 - y
        if mode == VIEW_ROTATE_180:
            return width - 1 - x, height - 1 - y
        if mode == VIEW_ROTATE_CCW:
            return width - 1 - y, x
        if mode == VIEW_ROTATE_CW:
            return y, height - 1 - x
        if mode == VIEW_MIRROR_MAIN:
            return y, x
        if mode == VIEW_MIRROR_ANTI:
            return width - 1 - y, height - 1 - x
        return x, y

    def _display_color_at(self, x: int, y: int) -> str:
        if self.map_data is None:
            return q.DEFAULT_COLOR
        data_x, data_y = self._view_to_data(x, y)
        return self.map_data.color_at(data_x, data_y)

    def cell_at_event(self, event: tk.Event) -> tuple[int, int] | None:
        cell = super().cell_at_event(event)
        if cell is None or self.map_data is None:
            return None
        return self._view_to_data(*cell)

    def draw_chunk(self, chunk_x: int, chunk_y: int, tag: str) -> None:
        if self.map_data is None:
            return
        self.draw_chunk_background(chunk_x, chunk_y, tag, self._display_color_at)

    def on_map_changed(self) -> None:
        self.redraw_all_bubbles()

    def on_zoom(self) -> None:
        self.redraw_all_bubbles()

    # -- bubble overlays -------------------------------------------------

    @staticmethod
    def _cell_tag(x: int, y: int) -> str:
        return f"bubble_cell_{x}_{y}"

    def redraw_all_bubbles(self) -> None:
        self.canvas.delete("bubble_overlay")
        if self.technique is None or self.map_data is None:
            return
        cells = sorted({(bubble.x, bubble.y) for bubble in self.technique.bubbles})
        for x, y in cells:
            self._draw_bubble_cell(x, y)
        self._lower_background()

    def refresh_bubble_cells(self, cells: set[tuple[int, int]]) -> None:
        for x, y in cells:
            self.redraw_bubble_cell(x, y)
        self._lower_background()

    def redraw_bubble_cell(self, x: int, y: int) -> None:
        self.canvas.delete(self._cell_tag(x, y))
        self._draw_bubble_cell(x, y)
        self._lower_background()

    def _draw_bubble_cell(self, x: int, y: int) -> None:
        if self.technique is None or self.map_data is None:
            return
        bubbles = self.technique.bubbles_at(x, y)
        if not bubbles:
            return
        size = self.cell_size
        cell_tag = self._cell_tag(x, y)
        selected_id = self.app.selected_id
        normal_width = 2 if size >= 12 else 1

        display_x, display_y = self._data_to_view(x, y)
        cell_left = self.margin + display_x * size
        cell_top = self.margin + display_y * size

        count = len(bubbles)
        diameter = max(1.0, size * (1.0 - 0.10 * count))
        radius = diameter / 2.0
        base_x = size / 2.0
        base_y = size / 2.0
        layer_step = 0.0
        if count > 1:
            # Lowest layer: left/top aligned.  Highest layer: right/bottom
            # aligned.  Any middle layers divide that span evenly.
            layer_step = max(0.0, size - diameter) / (count - 1)
            base_x = radius
            base_y = radius

        for index, bubble in enumerate(bubbles):
            offset = index * layer_step
            local_x = base_x + offset
            local_y = base_y + offset
            # Cell contents stay upright: steps always stack from the
            # top-left toward the bottom-right, regardless of view mode.
            center_x = cell_left + local_x
            center_y = cell_top + local_y
            color = q.bubble_color(bubble.after)
            selected = bubble.id == selected_id
            outline_width = normal_width + (2 if selected else 0)
            self.canvas.create_oval(
                center_x - radius,
                center_y - radius,
                center_x + radius,
                center_y + radius,
                outline=color,
                width=outline_width,
                tags=("bubble_overlay", cell_tag),
            )

            text = str(bubble.id)
            font_size = max(6, int(diameter * 0.40))
            if len(text) > 1:
                font_size = max(
                    6, min(font_size, int(diameter * 0.90 / len(text)))
                )
            self.canvas.create_text(
                center_x,
                center_y,
                text=text,
                fill=color,
                font=("Segoe UI", font_size, "bold"),
                tags=("bubble_overlay", cell_tag),
            )

    def _lower_background(self) -> None:
        try:
            self.canvas.tag_lower("map_bg")
        except tk.TclError:
            pass


class TechniqueEditorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.technique: q.TechniqueData | None = None
        self.map_data: q.MapData | None = None
        self.current_path: Path | None = None
        self.current_path_key: str | None = None
        self.current_stats: q.TechniqueStats | None = None
        self.selected_id: int | None = None
        self.dirty = False

        self.entries: list[TechniqueEntry] = []
        self.entries_by_path: dict[str, TechniqueEntry] = {}
        self.load_warnings: list[str] = []

        self._syncing = False
        self._search_query = ""
        self._cards: dict[str, TechniqueCard] = {}
        self._empty_label: tk.Label | None = None

        self.name_var = tk.StringVar(root)
        self.map_name_var = tk.StringVar(root, value="—")
        self.map_file_var = tk.StringVar(root, value="")
        self.difficulty_var = tk.StringVar(root, value="0")
        self.max_var = tk.StringVar(root, value="—")
        self.segments_var = tk.StringVar(root, value="—")
        self.steps_var = tk.StringVar(root, value="—")
        self.bubble_count_var = tk.StringVar(root, value="—")
        self.selected_title_var = tk.StringVar(root, value="未选中步骤")
        self.id_var = tk.StringVar(root)
        self.after_var = tk.StringVar(root)
        self.search_var = tk.StringVar(root)
        self.count_var = tk.StringVar(root, value="共 0 个招式")
        self.status_var = tk.StringVar(root, value="就绪")
        self.cursor_var = tk.StringVar(root, value="坐标：—")
        self.zoom_var = tk.StringVar(root, value="缩放：28 像素/格")
        self.view_mode_var = tk.StringVar(root, value=VIEW_ORIGINAL)

        self._build_ui()
        self._bind_events()

        self.name_var.trace_add("write", self._on_name_changed)
        self.desc_text.bind("<<Modified>>", self._on_description_modified)

        self.reload_library()
        self.show_empty("从左侧打开招式，或点击“新建”开始。")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._sash_job: str | None = self.root.after_idle(self._set_initial_sashes)
        self._update_zoom_label()

    # ==================================================================
    # UI construction
    # ==================================================================

    def _build_ui(self) -> None:
        self.root.rowconfigure(1, weight=1)
        self.root.columnconfigure(0, weight=1)

        toolbar = ttk.Frame(self.root, padding=(10, 8, 10, 6))
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.columnconfigure(10, weight=1)
        ttk.Button(toolbar, text="新建", command=self.new_technique).grid(
            row=0, column=0, padx=(0, 4)
        )
        ttk.Button(toolbar, text="打开", command=self.open_technique_file).grid(
            row=0, column=1, padx=4
        )
        ttk.Button(toolbar, text="保存", command=self.save_current).grid(
            row=0, column=2, padx=4
        )
        ttk.Button(toolbar, text="另存为", command=self.save_as).grid(
            row=0, column=3, padx=(4, 12)
        )
        ttk.Separator(toolbar, orient=tk.VERTICAL).grid(row=0, column=4, sticky="ns", padx=4)
        ttk.Label(
            toolbar,
            text="左键：放置/选中　右键：删除　Ctrl+左键：重叠/追加　Ctrl+滚轮：缩放",
            style="Hint.TLabel",
        ).grid(row=0, column=10, sticky="e")

        self.paned = ttk.Panedwindow(self.root, orient=tk.HORIZONTAL)
        self.paned.grid(row=1, column=0, sticky="nsew", padx=10)
        self._build_left_panel()
        self._build_center_panel()
        self._build_right_panel()

        status = ttk.Frame(self.root, padding=(10, 4, 10, 7))
        status.grid(row=2, column=0, sticky="ew")
        status.columnconfigure(1, weight=1)
        ttk.Label(status, textvariable=self.cursor_var, style="Status.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(status, textvariable=self.status_var, style="Status.TLabel").grid(
            row=0, column=1, sticky="w", padx=16
        )
        ttk.Label(status, textvariable=self.zoom_var, style="Status.TLabel").grid(
            row=0, column=2, sticky="e"
        )

    def _build_left_panel(self) -> None:
        self.left_panel = ttk.Frame(self.paned, padding=(10, 10, 4, 8))
        self.left_panel.columnconfigure(0, weight=1)
        self.left_panel.rowconfigure(3, weight=1)
        self.paned.add(self.left_panel, weight=0)

        header = ttk.Frame(self.left_panel)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="招式一览", font=q.ui_font(self.root, 12, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(header, textvariable=self.count_var, style="Status.TLabel").grid(
            row=0, column=1, sticky="e"
        )

        search_label = ttk.Frame(self.left_panel)
        search_label.grid(row=1, column=0, sticky="ew")
        search_label.columnconfigure(0, weight=1)
        ttk.Label(search_label, text="筛选（空格分隔，例如 难度>3 最高倍数>=4）", style="Hint.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        search_row = ttk.Frame(self.left_panel)
        search_row.grid(row=2, column=0, sticky="ew", pady=(3, 6))
        search_row.columnconfigure(0, weight=1)
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_var)
        self.search_entry.grid(row=0, column=0, sticky="ew")
        self.search_entry.bind("<Return>", self._apply_search)
        self.search_entry.bind("<KP_Enter>", self._apply_search)
        ttk.Button(search_row, text="清除", width=5, command=self._clear_filter).grid(
            row=0, column=1, padx=(5, 0)
        )

        list_frame = ttk.Frame(self.left_panel)
        list_frame.grid(row=3, column=0, sticky="nsew")
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
        self.list_canvas = tk.Canvas(
            list_frame,
            background="#EEF2F7",
            highlightthickness=0,
            borderwidth=0,
        )
        self.list_scrollbar = ttk.Scrollbar(
            list_frame, orient=tk.VERTICAL, command=self.list_canvas.yview
        )
        self.list_canvas.configure(yscrollcommand=self.list_scrollbar.set)
        self.list_canvas.grid(row=0, column=0, sticky="nsew")
        self.list_scrollbar.grid(row=0, column=1, sticky="ns")
        self.list_inner = tk.Frame(self.list_canvas, background="#EEF2F7")
        self._list_window = self.list_canvas.create_window(
            (0, 0), window=self.list_inner, anchor="nw"
        )
        self.list_inner.bind("<Configure>", self._on_list_inner_configure)
        self.list_canvas.bind("<Configure>", self._on_list_canvas_configure)
        self.list_canvas.bind("<MouseWheel>", self._on_list_mousewheel)
        self.list_canvas.bind("<Button-4>", self._on_list_mousewheel_linux)
        self.list_canvas.bind("<Button-5>", self._on_list_mousewheel_linux)
        self.list_inner.bind("<MouseWheel>", self._on_list_mousewheel, add="+")
        self.list_inner.bind("<Button-4>", self._on_list_mousewheel_linux, add="+")
        self.list_inner.bind("<Button-5>", self._on_list_mousewheel_linux, add="+")

    def _build_center_panel(self) -> None:
        self.center_panel = ttk.Frame(self.paned, padding=(4, 10, 4, 8))
        self.center_panel.rowconfigure(0, weight=1)
        self.center_panel.columnconfigure(0, weight=1)
        self.paned.add(self.center_panel, weight=1)

        self.view = TechniqueCanvas(self.center_panel, self)
        self.view.grid(row=0, column=0, sticky="nsew")

        self.center_hint = tk.Label(
            self.center_panel,
            text="",
            background="#1F2937",
            foreground="#E5E7EB",
            padx=22,
            pady=14,
            justify=tk.CENTER,
            font=q.ui_font(self.root, 11),
        )
        # The hint is placed over the canvas when no technique is open.

    def _build_right_panel(self) -> None:
        self.right_panel = ttk.Frame(self.paned, padding=(4, 10, 10, 8))
        self.right_panel.columnconfigure(0, weight=1)
        self.right_panel.rowconfigure(0, weight=1)
        self.paned.add(self.right_panel, weight=0)

        background = (
            ttk.Style(self.root).lookup("TFrame", "background")
            or self.root.cget("background")
        )
        self.right_canvas = tk.Canvas(
            self.right_panel,
            background=background,
            highlightthickness=0,
            borderwidth=0,
            width=335,
        )
        self.right_canvas.grid(row=0, column=0, sticky="nsew")
        self.right_scrollbar = ttk.Scrollbar(
            self.right_panel, orient=tk.VERTICAL, command=self.right_canvas.yview
        )
        self.right_scrollbar.grid(row=0, column=1, sticky="ns")
        self.right_canvas.configure(yscrollcommand=self.right_scrollbar.set)
        self.right_inner = ttk.Frame(self.right_canvas)
        self.right_inner.columnconfigure(0, weight=1)
        self._right_window = self.right_canvas.create_window(
            (0, 0), window=self.right_inner, anchor="nw"
        )
        self.right_inner.bind("<Configure>", self._on_right_inner_configure)
        self.right_canvas.bind("<Configure>", self._on_right_canvas_configure)

        technique_frame = ttk.LabelFrame(
            self.right_inner, text="招式属性", style="Section.TLabelframe", padding=9
        )
        technique_frame.grid(row=0, column=0, sticky="ew")
        technique_frame.columnconfigure(1, weight=1)

        ttk.Label(technique_frame, text="名称").grid(row=0, column=0, sticky="w", pady=3)
        self.name_entry = ttk.Entry(technique_frame, textvariable=self.name_var)
        self.name_entry.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=3)

        ttk.Label(technique_frame, text="地图").grid(row=1, column=0, sticky="nw", pady=3)
        self.map_entry = ttk.Entry(
            technique_frame, textvariable=self.map_name_var, state="readonly"
        )
        self.map_entry.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)
        ttk.Label(
            technique_frame,
            textvariable=self.map_file_var,
            style="Hint.TLabel",
        ).grid(row=2, column=1, sticky="w", padx=(8, 0))

        ttk.Label(technique_frame, text="难度").grid(row=3, column=0, sticky="w", pady=3)
        self.difficulty_spin = ttk.Spinbox(
            technique_frame,
            from_=0,
            to=10,
            width=6,
            textvariable=self.difficulty_var,
            command=self._commit_difficulty,
        )
        self.difficulty_spin.grid(row=3, column=1, sticky="w", padx=(8, 0), pady=3)
        self.difficulty_spin.bind("<FocusOut>", lambda _e: self._commit_difficulty())
        self.difficulty_spin.bind("<Return>", lambda _e: self._commit_difficulty())

        ttk.Label(technique_frame, text="简介").grid(
            row=4, column=0, sticky="nw", pady=(6, 3)
        )
        self.desc_text = tk.Text(
            technique_frame,
            height=4,
            width=24,
            wrap=tk.WORD,
            relief=tk.SOLID,
            borderwidth=1,
            highlightthickness=0,
        )
        self.desc_text.grid(row=4, column=1, sticky="ew", padx=(8, 0), pady=(6, 3))

        stats_frame = ttk.LabelFrame(
            self.right_inner, text="统计", style="Section.TLabelframe", padding=9
        )
        stats_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        stats_frame.columnconfigure(1, weight=1)
        stat_rows = (
            ("最高倍数", self.max_var),
            ("段数", self.segments_var),
            ("步数", self.steps_var),
            ("泡泡数量", self.bubble_count_var),
        )
        for row, (label, variable) in enumerate(stat_rows):
            ttk.Label(stats_frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Label(stats_frame, textvariable=variable).grid(
                row=row, column=1, sticky="e", pady=2
            )

        step_frame = ttk.LabelFrame(
            self.right_inner, text="选中步骤", style="Section.TLabelframe", padding=9
        )
        step_frame.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        step_frame.columnconfigure(1, weight=1)
        ttk.Label(step_frame, textvariable=self.selected_title_var, style="Hint.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6)
        )
        ttk.Label(step_frame, text="id").grid(row=1, column=0, sticky="w", pady=3)
        self.id_spin = ttk.Spinbox(
            step_frame,
            from_=1,
            to=2_000_000_000,
            width=10,
            textvariable=self.id_var,
            command=self._apply_step_properties,
        )
        self.id_spin.grid(row=1, column=1, sticky="w", padx=(8, 0), pady=3)
        self.id_spin.bind("<FocusOut>", lambda _e: self._apply_step_properties())
        self.id_spin.bind("<Return>", lambda _e: self._apply_step_properties())

        ttk.Label(step_frame, text="after").grid(row=2, column=0, sticky="w", pady=3)
        self.after_spin = ttk.Spinbox(
            step_frame,
            from_=0,
            to=2_000_000_000,
            width=10,
            textvariable=self.after_var,
            command=self._apply_step_properties,
        )
        self.after_spin.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=3)
        self.after_spin.bind("<FocusOut>", lambda _e: self._apply_step_properties())
        self.after_spin.bind("<Return>", lambda _e: self._apply_step_properties())

        ttk.Label(
            step_frame,
            text="id 决定步骤顺序；after 表示在 id 为多少的泡泡爆炸后加入。\n"
            "若新 id 与其它步骤冲突，则两者交换 id。",
            style="Hint.TLabel",
            wraplength=270,
            justify=tk.LEFT,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(7, 0))

        view_frame = ttk.LabelFrame(
            self.right_inner, text="视图", style="Section.TLabelframe", padding=7
        )
        view_frame.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        for column in range(3):
            view_frame.columnconfigure(column, weight=1)
        self.view_mode_buttons: list[ttk.Radiobutton] = []
        for index, (value, label) in enumerate(VIEW_OPTIONS):
            row, column = divmod(index, 3)
            button = ttk.Radiobutton(
                view_frame,
                text=label,
                value=value,
                variable=self.view_mode_var,
                command=self._apply_view_mode,
            )
            button.grid(
                row=row,
                column=column,
                sticky="w",
                pady=(0 if row == 0 else 3, 0),
            )
            self.view_mode_buttons.append(button)

        self._bind_right_mousewheel(self.right_canvas)
        self._bind_right_mousewheel(self.right_inner)
        self._set_right_controls_enabled(False)

    # ==================================================================
    # Bindings and small UI helpers
    # ==================================================================

    def _bind_events(self) -> None:
        canvas = self.view.canvas
        canvas.bind("<Button-1>", self._on_canvas_left)
        canvas.bind("<Button-3>", self._on_canvas_right)
        canvas.bind("<Motion>", self._on_canvas_motion, add="+")
        canvas.bind("<Leave>", self._on_canvas_leave, add="+")

        self.root.bind_all("<Control-n>", self._shortcut_new)
        self.root.bind_all("<Control-N>", self._shortcut_new)
        self.root.bind_all("<Control-o>", self._shortcut_open)
        self.root.bind_all("<Control-O>", self._shortcut_open)
        self.root.bind_all("<Control-s>", self._shortcut_save)
        self.root.bind_all("<Control-S>", self._shortcut_save)

    def _set_initial_sashes(self) -> None:
        self._sash_job = None
        width = self.paned.winfo_width()
        if width <= 1:
            # The after_idle callback can run before the paned window has
            # received its first real geometry; placing sashes now collapses
            # the left and center panes to a few pixels.
            self._sash_job = self.root.after(20, self._set_initial_sashes)
            return
        try:
            self.paned.sashpos(0, min(360, max(280, width // 4)))
            self.paned.sashpos(1, max(width - 365, width // 2))
        except tk.TclError:
            pass

    def _on_right_inner_configure(self, _event: tk.Event | None = None) -> None:
        self._sync_right_scrollregion()

    def _on_right_canvas_configure(self, event: tk.Event) -> None:
        self.right_canvas.itemconfigure(self._right_window, width=event.width)
        self._sync_right_scrollregion()

    def _sync_right_scrollregion(self) -> None:
        height = max(
            self.right_inner.winfo_reqheight(),
            self.right_canvas.winfo_height(),
        )
        self.right_canvas.configure(
            scrollregion=(
                0,
                0,
                self.right_canvas.winfo_width(),
                height,
            )
        )

    def _on_right_mousewheel(self, event: tk.Event) -> str:
        if self.right_inner.winfo_reqheight() <= self.right_canvas.winfo_height():
            return "break"
        step = -3 if event.delta > 0 else 3
        self.right_canvas.yview_scroll(step, "units")
        return "break"

    def _bind_right_mousewheel(self, widget: tk.Misc) -> None:
        if isinstance(widget, (tk.Text, ttk.Spinbox, ttk.Combobox)):
            return
        widget.bind("<MouseWheel>", self._on_right_mousewheel, add="+")
        for child in widget.winfo_children():
            self._bind_right_mousewheel(child)

    def on_view_change(self) -> None:
        self._update_zoom_label()

    def _update_zoom_label(self) -> None:
        if hasattr(self, "zoom_var"):
            self.zoom_var.set(f"缩放：{self.view.cell_size} 像素/格")

    def _apply_view_mode(self) -> None:
        self.view.set_view_mode(self.view_mode_var.get())

    def _reset_view_state(self) -> None:
        self.view_mode_var.set(VIEW_ORIGINAL)
        self.view.reset_view_mode()
        self.right_canvas.yview_moveto(0)

    def _update_title(self) -> None:
        if self.technique is None:
            self.root.title("招式编辑器")
            return
        name = self.technique.name.strip() or "未命名"
        filename = self.current_path.name if self.current_path else "未保存"
        star = " *" if self.dirty else ""
        self.root.title(f"招式编辑器 - {name}{star} - {filename}")

    def _mark_dirty(self) -> None:
        if not self.dirty:
            self.dirty = True
            self._update_title()

    def _set_right_controls_enabled(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        self.name_entry.configure(state=state)
        self.difficulty_spin.configure(state=state)
        self.desc_text.configure(state=state)
        for button in self.view_mode_buttons:
            button.configure(state=state)

    # ==================================================================
    # Left library
    # ==================================================================

    @staticmethod
    def _path_key(path: Path | str) -> str:
        return str(Path(path).resolve(strict=False)).casefold()

    def map_path_for(self, map_filename: str) -> Path:
        return q.MAPS_DIR / Path(map_filename).name

    @staticmethod
    def _file_mtime_ns(path: Path) -> int:
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return 0

    def reload_library(self, select_path: Path | None = None) -> None:
        """Re-read techniques/ from disk, reusing files that did not change."""
        q.ensure_data_dirs()
        entries: list[TechniqueEntry] = []
        warnings: list[str] = []
        paths = sorted(
            (path for path in q.TECHNIQUES_DIR.iterdir() if path.is_file() and path.suffix.lower() == ".json"),
            key=lambda path: path.name.casefold(),
        )
        for path in paths:
            try:
                file_stat = path.stat()
                key = self._path_key(path)
                cached = self.entries_by_path.get(key)
                if (
                    cached is not None
                    and cached.warning is None
                    and cached.file_mtime_ns == file_stat.st_mtime_ns
                    and cached.file_size == file_stat.st_size
                ):
                    cached_map_mtime = self._file_mtime_ns(
                        self.map_path_for(cached.data.map_filename)
                    )
                    if cached.map_mtime_ns == cached_map_mtime:
                        entries.append(cached)
                        continue

                payload = q.read_json_file(path)
                if not isinstance(payload, dict):
                    raise ValueError("根节点不是对象")
                map_field = payload.get("map")
                if not isinstance(map_field, str) or not map_field.strip():
                    raise ValueError("缺少地图文件名")
                map_path = self.map_path_for(map_field)
                map_data: q.MapData | None = None
                map_problem: str | None = None
                if not map_path.exists():
                    map_problem = f"地图不存在：{map_path.name}"
                else:
                    try:
                        map_data = q.MapData.load(map_path)
                    except Exception as exc:
                        map_problem = f"地图读取失败：{exc}"

                if map_data is not None:
                    technique = q.TechniqueData.from_payload(
                        payload, map_data.width, map_data.height
                    )
                    stats = q.compute_technique_stats(map_data, technique)
                else:
                    technique = q.TechniqueData.from_payload(payload)
                    stats = q.TechniqueStats(
                        None, None, technique.steps(), len(technique.bubbles), map_problem
                    )

                thumbnail = q.build_thumbnail(map_data, technique.bubbles, self.root)
                created = float(
                    getattr(file_stat, "st_birthtime", file_stat.st_ctime)
                )
                entry = TechniqueEntry(
                    path=path,
                    data=technique,
                    created=created,
                    name=technique.name,
                    difficulty=technique.difficulty,
                    max_multiplier=stats.max_multiplier,
                    segments=stats.segments,
                    steps=stats.steps,
                    bubble_count=stats.bubble_count,
                    thumbnail=thumbnail,
                    file_mtime_ns=file_stat.st_mtime_ns,
                    file_size=file_stat.st_size,
                    map_mtime_ns=self._file_mtime_ns(map_path),
                    warning=map_problem,
                )
                entry.saved = self._snapshot(entry)
                entries.append(entry)
                if map_problem:
                    warnings.append(f"{path.name}：{map_problem}")
            except Exception as exc:
                warnings.append(f"{path.name}：无法读取（{exc}）")

        entries.sort(key=self._entry_sort_key)
        self.entries = entries
        self.entries_by_path = {self._path_key(entry.path): entry for entry in entries}
        self.load_warnings = warnings
        if select_path is not None:
            self.current_path = Path(select_path)
            self.current_path_key = self._path_key(select_path)
        self._refresh_library_view()

        if warnings:
            self.status_var.set(f"招式列表已读取；{len(warnings)} 个文件或地图有问题")
        else:
            self.status_var.set(f"招式列表已读取，共 {len(entries)} 个招式")

    @staticmethod
    def _entry_sort_key(
        entry: TechniqueEntry,
    ) -> tuple[list[int | str], float, str]:
        return (
            natural_key(entry.name),
            entry.created,
            entry.path.name.casefold(),
        )

    @staticmethod
    def _snapshot(entry: TechniqueEntry) -> EntryView:
        return EntryView(
            entry.name,
            entry.difficulty,
            entry.max_multiplier,
            entry.segments,
            entry.steps,
            entry.bubble_count,
            entry.thumbnail,
        )

    def _current_entry(self) -> TechniqueEntry | None:
        if self.current_path_key is None:
            return None
        return self.entries_by_path.get(self.current_path_key)

    def _restore_current_entry_preview(self) -> None:
        entry = self._current_entry()
        if entry is None or entry.saved is None:
            return
        saved = entry.saved
        entry.name = saved.name
        entry.difficulty = saved.difficulty
        entry.max_multiplier = saved.max_multiplier
        entry.segments = saved.segments
        entry.steps = saved.steps
        entry.bubble_count = saved.bubble_count
        entry.thumbnail = saved.thumbnail
        if hasattr(self, "list_inner"):
            self._update_current_card()

    def _visible_entries(self) -> list[TechniqueEntry]:
        tokens = q.parse_search_tokens(self._search_query)
        return [
            entry
            for entry in self.entries
            if q.matches_search(
                entry.name,
                entry.difficulty,
                entry.max_multiplier,
                entry.segments,
                entry.steps,
                entry.bubble_count,
                tokens,
            )
        ]

    def _update_count(self, visible_count: int) -> None:
        total = len(self.entries)
        if q.parse_search_tokens(self._search_query):
            self.count_var.set(f"{visible_count} / {total} 个招式")
        else:
            self.count_var.set(f"共 {total} 个招式")

    def _clear_empty_label(self) -> None:
        if self._empty_label is not None:
            self._empty_label.destroy()
            self._empty_label = None

    def _show_empty_label(self) -> None:
        message = (
            "没有匹配的招式"
            if self.entries
            else "尚无招式。点击“新建”创建第一个招式。"
        )
        if self._empty_label is None:
            self._empty_label = tk.Label(
                self.list_inner,
                background="#EEF2F7",
                foreground="#6B7280",
                wraplength=280,
                justify=tk.LEFT,
                padx=12,
                pady=18,
            )
        self._empty_label.configure(text=message)
        if not self._empty_label.winfo_manager():
            self._empty_label.pack(fill=tk.X, padx=4, pady=4)

    def _sync_visible_cards(self) -> None:
        visible = self._visible_entries()
        for card in self._cards.values():
            if card.visible:
                card.frame.pack_forget()
                card.visible = False
        if visible:
            self._clear_empty_label()
            for entry in visible:
                card = self._cards.get(self._path_key(entry.path))
                if card is None:
                    continue
                card.frame.pack(fill=tk.X, padx=4, pady=3)
                card.visible = True
        else:
            self._show_empty_label()
        self._update_count(len(visible))

    def _finalize_list_layout(
        self, yview: tuple[float, float] | None = None
    ) -> None:
        self.list_inner.update_idletasks()
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))
        if yview is not None:
            try:
                self.list_canvas.yview_moveto(yview[0])
            except tk.TclError:
                pass

    def _apply_library_filter(self) -> None:
        if not hasattr(self, "list_inner"):
            return
        self.entries.sort(key=self._entry_sort_key)
        yview = self.list_canvas.yview()
        self._sync_visible_cards()
        self._finalize_list_layout(yview)

    def _refresh_library_view(self) -> None:
        if not hasattr(self, "list_inner"):
            return
        self.entries.sort(key=self._entry_sort_key)
        self.entries_by_path = {
            self._path_key(entry.path): entry for entry in self.entries
        }
        entry_keys = set(self.entries_by_path)
        structure_changed = False
        for key in list(self._cards):
            if key not in entry_keys:
                card = self._cards.pop(key)
                card.frame.destroy()
                structure_changed = True

        for entry in self.entries:
            key = self._path_key(entry.path)
            card = self._cards.get(key)
            if card is None:
                card = self._build_card(entry)
                self._cards[key] = card
                structure_changed = True
            elif card.entry is not entry:
                if not self._update_card(entry, card):
                    card.frame.destroy()
                    card = self._build_card(entry)
                    self._cards[key] = card
                    structure_changed = True
        self._update_card_highlights()

        desired_keys = [
            self._path_key(entry.path) for entry in self._visible_entries()
        ]
        yview: tuple[float, float] | None = None
        if structure_changed or self._packed_card_keys() != desired_keys:
            yview = self.list_canvas.yview()
            self._sync_visible_cards()
        else:
            if desired_keys:
                self._clear_empty_label()
            else:
                self._show_empty_label()
            self._update_count(len(desired_keys))
        self._finalize_list_layout(yview)

    def _packed_card_keys(self) -> list[str]:
        frame_keys = {
            id(card.frame): card.key for card in self._cards.values()
        }
        return [
            frame_keys[id(child)]
            for child in self.list_inner.pack_slaves()
            if id(child) in frame_keys
        ]

    @staticmethod
    def _card_colors(key: str, current_key: str | None) -> tuple[str, str]:
        is_current = current_key is not None and key == current_key
        background = "#DBEAFE" if is_current else "#FFFFFF"
        border = "#2563EB" if is_current else "#CBD5E1"
        return background, border

    @staticmethod
    def _card_background_widgets(card: TechniqueCard) -> list[tk.Widget]:
        widgets: list[tk.Widget] = [
            card.frame,
            card.body,
            card.info,
            card.delete_label,
            card.name_label,
            card.row1,
            card.row2,
            card.row3,
        ]
        if card.thumb_label is not None:
            widgets.append(card.thumb_label)
        return widgets

    def _update_card_highlight(self, card: TechniqueCard) -> None:
        is_current = (
            self.current_path_key is not None
            and card.key == self.current_path_key
        )
        if card.current == is_current:
            return
        card.current = is_current
        background, border = self._card_colors(card.key, self.current_path_key)
        card.frame.configure(
            background=background,
            highlightbackground=border,
            highlightcolor=border,
        )
        for widget in self._card_background_widgets(card):
            widget.configure(background=background)

    def _update_card_highlights(self) -> None:
        for card in self._cards.values():
            self._update_card_highlight(card)

    def _update_card(self, entry: TechniqueEntry, card: TechniqueCard) -> bool:
        card.name_label.configure(text=entry.name.strip() or "未命名")
        max_text = (
            "数据非法" if entry.max_multiplier is None else str(entry.max_multiplier)
        )
        segments_text = "数据非法" if entry.segments is None else str(entry.segments)
        card.row1.configure(text=f"难度 {entry.difficulty}    段数 {segments_text}")
        card.row2.configure(text=f"最高倍数 {max_text}    步数 {entry.steps}")
        card.row3.configure(text=f"泡泡数量 {entry.bubble_count}")
        if entry.thumbnail is not card.thumbnail:
            if (entry.thumbnail is None) != (card.thumb_label is None):
                return False
            if card.thumb_label is not None:
                card.thumb_label.configure(image=entry.thumbnail)
            card.thumbnail = entry.thumbnail
        card.entry = entry
        return True

    def _build_card(self, entry: TechniqueEntry) -> TechniqueCard:
        key = self._path_key(entry.path)
        is_current = (
            self.current_path_key is not None and key == self.current_path_key
        )
        bg, border = self._card_colors(key, self.current_path_key)
        frame = tk.Frame(
            self.list_inner,
            background=bg,
            highlightbackground=border,
            highlightcolor=border,
            highlightthickness=1,
        )
        body = tk.Frame(frame, background=bg)
        body.pack(fill=tk.X, padx=7, pady=6)
        body.columnconfigure(1, weight=1)

        info = tk.Frame(body, background=bg)
        thumb_label: tk.Label | None = None
        if entry.thumbnail is not None:
            thumb_label = tk.Label(
                body, image=entry.thumbnail, background=bg, borderwidth=0
            )
            thumb_label.grid(
                row=0, column=0, rowspan=4, sticky="nw", padx=(0, 7)
            )
            clickable: list[tk.Widget] = [frame, body, info, thumb_label]
        else:
            clickable = [frame, body, info]
        info.grid(row=0, column=1, sticky="nsew")

        delete_label = tk.Label(
            body,
            text="删除",
            background=bg,
            foreground="#DC2626",
            cursor="hand2",
            font=q.ui_font(self.root, 9),
        )
        delete_label.grid(row=0, column=2, sticky="ne", padx=(5, 0))
        delete_label.bind(
            "<Button-1>",
            lambda _event, p=entry.path: self._delete_entry(p),
        )

        name_label = tk.Label(
            info,
            text=entry.name.strip() or "未命名",
            background=bg,
            foreground="#111827",
            anchor="w",
            justify=tk.LEFT,
            wraplength=205,
            font=q.ui_font(self.root, 10, "bold"),
        )
        name_label.grid(row=0, column=0, sticky="ew", pady=(0, 2))
        info.columnconfigure(0, weight=1)

        max_text = (
            "数据非法" if entry.max_multiplier is None else str(entry.max_multiplier)
        )
        segments_text = "数据非法" if entry.segments is None else str(entry.segments)
        row1 = tk.Label(
            info,
            text=f"难度 {entry.difficulty}    段数 {segments_text}",
            background=bg,
            foreground="#374151",
            anchor="w",
        )
        row1.grid(row=1, column=0, sticky="ew")
        row2 = tk.Label(
            info,
            text=f"最高倍数 {max_text}    步数 {entry.steps}",
            background=bg,
            foreground="#374151",
            anchor="w",
        )
        row2.grid(row=2, column=0, sticky="ew")
        row3 = tk.Label(
            info,
            text=f"泡泡数量 {entry.bubble_count}",
            background=bg,
            foreground="#374151",
            anchor="w",
        )
        row3.grid(row=3, column=0, sticky="ew")
        clickable.extend([name_label, row1, row2, row3])

        handler = lambda _event, p=entry.path: self._open_entry_by_path(p)
        for widget in clickable:
            try:
                widget.configure(cursor="hand2")
            except tk.TclError:
                pass
            widget.bind("<Button-1>", handler)
        self._bind_wheel_recursive(frame)
        return TechniqueCard(
            key=key,
            frame=frame,
            body=body,
            info=info,
            thumb_label=thumb_label,
            delete_label=delete_label,
            name_label=name_label,
            row1=row1,
            row2=row2,
            row3=row3,
            thumbnail=entry.thumbnail,
            entry=entry,
            current=is_current,
        )

    def _update_current_card(self) -> None:
        entry = self._current_entry()
        if entry is None:
            return
        self.entries.sort(key=self._entry_sort_key)
        key = self._path_key(entry.path)
        card = self._cards.get(key)
        if card is None:
            return
        if not self._update_card(entry, card):
            card.frame.destroy()
            card = self._build_card(entry)
            self._cards[key] = card
        self._update_card_highlight(card)
        self._reposition_card(key)

    def _reposition_card(self, key: str) -> None:
        entry = self.entries_by_path.get(key)
        card = self._cards.get(key)
        if entry is None or card is None:
            return
        visible = self._visible_entries()
        index = next(
            (i for i, item in enumerate(visible) if item is entry), -1
        )
        if index < 0:
            if card.visible:
                card.frame.pack_forget()
                card.visible = False
            if not any(item.visible for item in self._cards.values()):
                self._show_empty_label()
            self._update_count(len(visible))
            self._finalize_list_layout()
            return

        self._clear_empty_label()
        next_card: TechniqueCard | None = None
        for item in visible[index + 1 :]:
            candidate = self._cards.get(self._path_key(item.path))
            if candidate is not None and candidate.visible:
                next_card = candidate
                break
        if card.visible:
            card.frame.pack_forget()
        if next_card is not None:
            card.frame.pack(
                fill=tk.X, padx=4, pady=3, before=next_card.frame
            )
        else:
            card.frame.pack(fill=tk.X, padx=4, pady=3)
        card.visible = True
        self._update_count(len(visible))
        self._finalize_list_layout()

    def _bind_wheel_recursive(self, widget: tk.Misc) -> None:
        widget.bind("<MouseWheel>", self._on_list_mousewheel, add="+")
        widget.bind("<Button-4>", self._on_list_mousewheel_linux, add="+")
        widget.bind("<Button-5>", self._on_list_mousewheel_linux, add="+")
        for child in widget.winfo_children():
            self._bind_wheel_recursive(child)

    def _on_list_inner_configure(self, _event: tk.Event) -> None:
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))

    def _on_list_canvas_configure(self, event: tk.Event) -> None:
        self.list_canvas.itemconfigure(self._list_window, width=max(1, event.width))
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))

    def _on_list_mousewheel(self, event: tk.Event) -> str:
        units = -1 if event.delta > 0 else 1
        self.list_canvas.yview_scroll(units, "units")
        return "break"

    def _on_list_mousewheel_linux(self, event: tk.Event) -> str:
        self.list_canvas.yview_scroll(-1 if event.num == 4 else 1, "units")
        return "break"

    def _apply_search(self, _event: tk.Event | None = None) -> str:
        self._search_query = self.search_var.get()
        self._apply_library_filter()
        return "break"

    def _clear_filter(self) -> None:
        self.search_var.set("")
        self.search_entry.focus_set()

    # ==================================================================
    # Current technique lifecycle
    # ==================================================================

    def show_empty(self, message: str) -> None:
        self.technique = None
        self.map_data = None
        self.current_path = None
        self.current_path_key = None
        self.current_stats = None
        self.selected_id = None
        self.dirty = False
        self._reset_view_state()
        self.view.set_content(None, None)
        self.center_hint.configure(text=message)
        self.center_hint.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        self._sync_right_panel()
        self._update_title()
        self._update_card_highlights()
        self._update_zoom_label()

    def _set_current(
        self,
        technique: q.TechniqueData,
        map_data: q.MapData,
        path: Path | None,
    ) -> None:
        self.technique = technique
        self.map_data = map_data
        self.current_path = Path(path) if path is not None else None
        self.current_path_key = self._path_key(path) if path is not None else None
        self.selected_id = None
        self.dirty = False
        self.current_stats = q.compute_technique_stats(map_data, technique)

        self.center_hint.place_forget()
        self._reset_view_state()
        self.view.set_content(map_data, technique)
        self._sync_right_panel()
        self._update_title()
        self._update_card_highlights()
        self._update_zoom_label()

    def _confirm_discard(self) -> bool:
        # A spinbox may still hold text that has not emitted FocusOut/Return.
        self._commit_all_edits()
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel(
            "未保存的招式",
            "当前招式有未保存的修改。是否保存？",
            parent=self.root,
        )
        if answer is None:
            return False
        if answer:
            return self.save_current()
        return True

    def _choose_map(self) -> tuple[q.MapData, str] | None:
        q.ensure_data_dirs()
        path = filedialog.askopenfilename(
            parent=self.root,
            title="选择招式使用的地图",
            initialdir=str(q.MAPS_DIR),
            filetypes=[("地图 JSON", "*.json"), ("所有文件", "*.*")],
        )
        if not path:
            messagebox.showinfo(
                "未新建招式", "当前没有已打开的招式，必须选择一张地图才能新建。", parent=self.root
            )
            return None
        try:
            map_data = q.MapData.load(Path(path))
        except Exception as exc:
            messagebox.showerror(
                "无法读取地图", f"{Path(path).name}\n\n{exc}", parent=self.root
            )
            return None
        return map_data, Path(path).name

    def new_technique(self) -> None:
        if self.technique is not None and self.map_data is not None:
            map_data = self.map_data
            map_filename = self.technique.map_filename
            if not self._confirm_discard():
                return
        else:
            chosen = self._choose_map()
            if chosen is None:
                return
            map_data, map_filename = chosen
            if not self._confirm_discard():
                return

        self._restore_current_entry_preview()
        data = q.TechniqueData(
            name="",
            map_filename=map_filename,
            difficulty=0,
            description="",
            bubbles=[],
        )
        self._set_current(data, map_data, None)
        self.status_var.set("已新建招式；保存时再决定文件名")
        self._update_title()
        self._update_zoom_label()

    def _open_entry_by_path(self, path: Path) -> None:
        entry = self.entries_by_path.get(self._path_key(path))
        if entry is None:
            return
        if self.current_path_key is not None and self._path_key(path) == self.current_path_key:
            return

        map_path = self.map_path_for(entry.data.map_filename)
        if not map_path.exists():
            messagebox.showerror(
                "无法打开招式",
                f"对应地图不存在：\n{map_path}",
                parent=self.root,
            )
            return
        try:
            map_data = q.MapData.load(map_path)
            technique = q.TechniqueData.from_payload(
                entry.data.to_payload(), map_data.width, map_data.height
            )
        except Exception as exc:
            messagebox.showerror(
                "无法打开招式", f"{entry.path.name}\n\n{exc}", parent=self.root
            )
            return

        if not self._confirm_discard():
            return
        self._restore_current_entry_preview()
        self._set_current(technique, map_data, entry.path)
        self.status_var.set(f"已打开：{entry.path.name}")

    def open_technique_file(self) -> None:
        q.ensure_data_dirs()
        path_text = filedialog.askopenfilename(
            parent=self.root,
            title="打开招式",
            initialdir=str(q.TECHNIQUES_DIR),
            filetypes=[("招式 JSON", "*.json"), ("所有文件", "*.*")],
        )
        if not path_text:
            return
        path = Path(path_text)
        try:
            payload = q.read_json_file(path)
            if not isinstance(payload, dict):
                raise ValueError("根节点不是对象")
            map_field = payload.get("map")
            if not isinstance(map_field, str) or not map_field.strip():
                raise ValueError("缺少地图文件名")
            map_path = self.map_path_for(map_field)
            if not map_path.exists():
                raise FileNotFoundError(f"对应地图不存在：{map_path}")
            map_data = q.MapData.load(map_path)
            technique = q.TechniqueData.from_payload(
                payload, map_data.width, map_data.height
            )
        except Exception as exc:
            messagebox.showerror("无法打开招式", f"{path.name}\n\n{exc}", parent=self.root)
            return

        if not self._confirm_discard():
            return
        self._restore_current_entry_preview()
        self._set_current(technique, map_data, path)
        self.status_var.set(f"已打开：{path.name}")

    # ==================================================================
    # Saving
    # ==================================================================

    def _commit_all_edits(self) -> None:
        if self.technique is None:
            return
        name = self.name_var.get()
        if name != self.technique.name:
            self.technique.name = name
            self._mark_dirty()
        self._commit_difficulty()
        text = self.desc_text.get("1.0", "end-1c")
        if text != self.technique.description:
            self.technique.description = text
            self._mark_dirty()
        self._apply_step_properties()
        self._sync_current_entry_preview()
        self._update_current_card()

    def save_current(self) -> bool:
        if self.technique is None:
            messagebox.showinfo("无法保存", "当前没有打开招式。", parent=self.root)
            return False
        self._commit_all_edits()
        if self.current_path is None:
            return self.save_as()
        return self._write_technique(self.current_path)

    def save_as(self) -> bool:
        if self.technique is None:
            messagebox.showinfo("无法保存", "当前没有打开招式。", parent=self.root)
            return False
        self._commit_all_edits()
        q.ensure_data_dirs()
        suggested = (
            self.current_path.name
            if self.current_path is not None
            else q.sanitize_default_filename(self.technique.name, "technique") + ".json"
        )
        path_text = filedialog.asksaveasfilename(
            parent=self.root,
            title="招式另存为",
            initialdir=str(q.TECHNIQUES_DIR),
            initialfile=suggested,
            defaultextension=".json",
            filetypes=[("招式 JSON", "*.json"), ("所有文件", "*.*")],
        )
        if not path_text:
            return False
        return self._write_technique(q.with_json_suffix(Path(path_text)))

    def _write_technique(self, path: Path) -> bool:
        if self.technique is None:
            return False
        self.technique.map_filename = Path(self.technique.map_filename).name
        try:
            self.technique.save(path)
        except Exception as exc:
            messagebox.showerror("保存失败", f"{path}\n\n{exc}", parent=self.root)
            return False
        old_key = self.current_path_key
        new_key = self._path_key(path)
        if old_key is not None and old_key != new_key:
            # The old file was not written by "save as"; keep its card in sync
            # with that file instead of the unsaved preview.
            self._restore_current_entry_preview()
        self.current_path = Path(path)
        self.current_path_key = new_key
        self.dirty = False
        cached = self.entries_by_path.get(new_key)
        if cached is not None:
            cached.file_mtime_ns = -1
        self.reload_library(select_path=path)
        self._update_title()
        self.status_var.set(f"已保存：{path.name}")
        return True

    # ==================================================================
    # Right-side technique properties
    # ==================================================================

    def _on_name_changed(self, *_args: object) -> None:
        if self._syncing or self.technique is None:
            return
        value = self.name_var.get()
        if value != self.technique.name:
            self.technique.name = value
            self._mark_dirty()
            self._sync_current_entry_preview()
            self._update_current_card()
            self._update_title()

    def _commit_difficulty(self) -> None:
        if self._syncing or self.technique is None:
            return
        try:
            value = int(self.difficulty_var.get().strip())
            if not 0 <= value <= 10:
                raise ValueError
        except (TypeError, ValueError):
            self._syncing = True
            try:
                self.difficulty_var.set(str(self.technique.difficulty))
            finally:
                self._syncing = False
            self.status_var.set("难度必须是 0~10 的整数")
            return
        if value != self.technique.difficulty:
            self.technique.difficulty = value
            self._mark_dirty()
            self._sync_current_entry_preview()
            self._update_current_card()
        self.difficulty_var.set(str(value))

    def _on_description_modified(self, _event: tk.Event) -> None:
        if not self.desc_text.edit_modified():
            return
        self.desc_text.edit_modified(False)
        if self._syncing or self.technique is None:
            return
        value = self.desc_text.get("1.0", "end-1c")
        if value != self.technique.description:
            self.technique.description = value
            self._mark_dirty()

    def _sync_right_panel(self) -> None:
        self._syncing = True
        try:
            if self.technique is None or self.map_data is None:
                self.name_var.set("")
                self.map_name_var.set("—")
                self.map_file_var.set("")
                self.difficulty_var.set("0")
                self.max_var.set("—")
                self.segments_var.set("—")
                self.steps_var.set("—")
                self.bubble_count_var.set("—")
                self.selected_id = None
                self.selected_title_var.set("未选中步骤")
                self.id_var.set("")
                self.after_var.set("")
                self.desc_text.delete("1.0", tk.END)
                self.desc_text.edit_modified(False)
                self._set_right_controls_enabled(False)
            else:
                self.name_var.set(self.technique.name)
                self.map_name_var.set(self.map_data.name)
                self.map_file_var.set(f"文件：{self.technique.map_filename}")
                self.difficulty_var.set(str(self.technique.difficulty))
                self.desc_text.delete("1.0", tk.END)
                if self.technique.description:
                    self.desc_text.insert("1.0", self.technique.description)
                self.desc_text.edit_modified(False)
                self._set_right_controls_enabled(True)
                self._show_stats(self.current_stats)
                self._select_bubble(self.selected_id, redraw=False)
        finally:
            self._syncing = False
        self._sync_selected_controls()

    def _show_stats(self, stats: q.TechniqueStats | None) -> None:
        if stats is None:
            self.max_var.set("—")
            self.segments_var.set("—")
            self.steps_var.set("—")
            self.bubble_count_var.set("—")
            return
        self.max_var.set(
            "数据非法" if stats.max_multiplier is None else str(stats.max_multiplier)
        )
        self.segments_var.set(
            "数据非法" if stats.segments is None else str(stats.segments)
        )
        self.steps_var.set(str(stats.steps))
        self.bubble_count_var.set(str(stats.bubble_count))

    # ==================================================================
    # Bubble selection and editing
    # ==================================================================

    def _sync_selected_controls(self) -> None:
        bubble = (
            self.technique.bubble_by_id(self.selected_id)
            if self.technique is not None and self.selected_id is not None
            else None
        )
        if bubble is None:
            self.selected_id = None
            self.selected_title_var.set("未选中步骤")
            self.id_var.set("")
            self.after_var.set("")
            self.id_spin.configure(state=tk.DISABLED)
            self.after_spin.configure(state=tk.DISABLED)
            return
        self.selected_title_var.set(f"步骤 #{bubble.id}")
        self.id_var.set(str(bubble.id))
        self.after_var.set(str(bubble.after))
        self.id_spin.configure(state=tk.NORMAL)
        self.after_spin.configure(state=tk.NORMAL)

    def _select_bubble(self, bubble_id: int | None, *, redraw: bool = True) -> None:
        if self.technique is None:
            return
        old = self.selected_id
        found = self.technique.bubble_by_id(bubble_id) if bubble_id is not None else None
        self.selected_id = found.id if found is not None else None
        cells: set[tuple[int, int]] = set()
        if redraw and old is not None:
            old_bubble = self.technique.bubble_by_id(old)
            if old_bubble is not None:
                cells.add((old_bubble.x, old_bubble.y))
        if redraw and found is not None:
            cells.add((found.x, found.y))
        if redraw and cells:
            self.view.refresh_bubble_cells(cells)
        self._sync_selected_controls()

    def _apply_step_properties(self) -> None:
        if self._syncing or self.technique is None or self.selected_id is None:
            return
        bubble = self.technique.bubble_by_id(self.selected_id)
        if bubble is None:
            self._sync_selected_controls()
            return
        try:
            new_id = int(self.id_var.get().strip())
            new_after = int(self.after_var.get().strip())
            if new_id < 1 or new_after < 0:
                raise ValueError
        except (TypeError, ValueError):
            self.status_var.set("步骤 id 必须 >=1，after 必须 >=0 的整数")
            self._sync_selected_controls()
            return

        old_id = bubble.id
        changed = False
        affected: set[tuple[int, int]] = set()
        if new_id != old_id:
            affected.add((bubble.x, bubble.y))
            conflict = self.technique.bubble_by_id(new_id)
            if conflict is not None:
                conflict.id = old_id
                affected.add((conflict.x, conflict.y))
            bubble.id = new_id
            self.selected_id = new_id
            changed = True
        if new_after != bubble.after:
            bubble.after = new_after
            affected.add((bubble.x, bubble.y))
            changed = True

        if not changed:
            self._sync_selected_controls()
            return

        self._mark_dirty()
        self._after_bubble_change(affected, thumbnail=True)
        self._sync_selected_controls()

    def _select_new_bubble(self, bubble: q.Bubble) -> set[tuple[int, int]]:
        """Select a newly added step and include the old one in the repaint."""
        assert self.technique is not None
        affected = {(bubble.x, bubble.y)}
        if self.selected_id is not None:
            previous = self.technique.bubble_by_id(self.selected_id)
            if previous is not None:
                affected.add((previous.x, previous.y))
        self.selected_id = bubble.id
        return affected

    def _add_bubble(self, x: int, y: int, after: int) -> bool:
        assert self.technique is not None
        new_id = self.technique.next_free_id()
        bubble = q.Bubble(new_id, x, y, after)
        try:
            self.technique.add_bubble(bubble)
        except ValueError as exc:
            self.status_var.set(str(exc))
            return False
        affected = self._select_new_bubble(bubble)
        self._mark_dirty()
        self._after_bubble_change(affected, thumbnail=True)
        self._sync_selected_controls()
        return True

    def _on_canvas_left(self, event: tk.Event) -> str:
        if self.technique is None or self.map_data is None:
            return "break"
        self._apply_step_properties()
        cell = self.view.cell_at_event(event)
        if cell is None:
            if self.selected_id is not None:
                self._select_bubble(None)
                self.status_var.set("已取消选中步骤")
            return "break"
        x, y = cell
        attributes = self.map_data.cell_at(x, y)
        if attributes.obstacle:
            return "break"

        existing = self.technique.highest_bubble_at(x, y)
        ctrl = bool(event.state & 0x0004)
        if existing is not None:
            if ctrl:
                new_id = self.technique.next_free_id()
                bubble = q.Bubble(new_id, x, y, existing.after + 1)
                try:
                    self.technique.add_bubble(bubble)
                except ValueError as exc:
                    self.status_var.set(str(exc))
                    return "break"
                affected = self._select_new_bubble(bubble)
                self._mark_dirty()
                self._after_bubble_change(affected, thumbnail=True)
                self._sync_selected_controls()
                self.status_var.set(f"已在 ({x}, {y}) 重叠创建步骤 {new_id}")
            else:
                self._select_bubble(existing.id)
                self.status_var.set(f"已选中 ({x}, {y}) 的步骤 {existing.id}")
            return "break"

        if ctrl:
            max_after = max(
                (bubble.after for bubble in self.technique.bubbles),
                default=-1,
            )
            after = max_after + 1
        else:
            max_bubble = (
                self.technique.bubble_by_id(self.technique.max_id())
                if self.technique.bubbles
                else None
            )
            after = max_bubble.after if max_bubble is not None else 0
        if self._add_bubble(x, y, after):
            self.status_var.set(f"已在 ({x}, {y}) 放置新步骤")
        return "break"

    def _on_canvas_right(self, event: tk.Event) -> str:
        if self.technique is None or self.map_data is None:
            return "break"
        self._apply_step_properties()
        cell = self.view.cell_at_event(event)
        if cell is None:
            if self.selected_id is not None:
                self._select_bubble(None)
                self.status_var.set("已取消选中步骤")
            return "break"
        x, y = cell
        target = self.technique.highest_bubble_at(x, y)
        if target is None:
            return "break"
        removed = self.technique.remove_bubble(target.id)
        if removed is None:
            return "break"
        if self.selected_id == removed.id:
            self.selected_id = None
        self._mark_dirty()
        self._after_bubble_change({(x, y)}, thumbnail=True)
        self._sync_selected_controls()
        self.status_var.set(f"已删除步骤 {removed.id}（不重排其它 id）")
        return "break"

    def _after_bubble_change(
        self, affected_cells: set[tuple[int, int]], *, thumbnail: bool
    ) -> None:
        if self.technique is None or self.map_data is None:
            return
        self.current_stats = q.compute_technique_stats(self.map_data, self.technique)
        self._show_stats(self.current_stats)
        self._sync_current_entry_preview(regenerate_thumbnail=thumbnail)
        self._update_current_card()
        self._update_title()
        self.view.refresh_bubble_cells(affected_cells)

    def _sync_current_entry_preview(self, regenerate_thumbnail: bool = False) -> None:
        if self.technique is None or self.map_data is None:
            return
        entry = self._current_entry()
        if entry is None:
            return
        entry.name = self.technique.name
        entry.difficulty = self.technique.difficulty
        if self.current_stats is not None:
            entry.max_multiplier = self.current_stats.max_multiplier
            entry.segments = self.current_stats.segments
            entry.steps = self.current_stats.steps
            entry.bubble_count = self.current_stats.bubble_count
        if regenerate_thumbnail:
            entry.thumbnail = q.build_thumbnail(
                self.map_data, self.technique.bubbles, self.root
            )

    # ==================================================================
    # Pointer, shortcuts, closing, deletion
    # ==================================================================

    def _on_canvas_motion(self, event: tk.Event) -> None:
        cell = self.view.cell_at_event(event)
        if cell is None:
            self.cursor_var.set("坐标：—")
            return
        text = f"坐标：({cell[0]}, {cell[1]})"
        if self.technique is not None:
            count = len(self.technique.bubbles_at(cell[0], cell[1]))
            if count:
                text += f"　步骤数：{count}"
        self.cursor_var.set(text)

    def _on_canvas_leave(self, _event: tk.Event) -> None:
        self.cursor_var.set("坐标：—")

    def _shortcut_new(self, _event: tk.Event) -> str:
        self.new_technique()
        return "break"

    def _shortcut_open(self, _event: tk.Event) -> str:
        self.open_technique_file()
        return "break"

    def _shortcut_save(self, _event: tk.Event) -> str:
        self.save_current()
        return "break"

    def _delete_entry(self, path: Path) -> None:
        entry = self.entries_by_path.get(self._path_key(path))
        if entry is None:
            return
        name = entry.name.strip() or "未命名"
        extra = ""
        if self.current_path_key == self._path_key(path):
            extra = "\n当前正在编辑这个招式，删除后编辑器将关闭它。"
        if not messagebox.askyesno(
            "删除招式",
            f"确定删除招式“{name}”吗？\n{entry.path.name}{extra}\n\n此操作不可撤销。",
            parent=self.root,
        ):
            return
        try:
            if entry.path.exists():
                entry.path.unlink()
        except Exception as exc:
            messagebox.showerror("删除失败", str(exc), parent=self.root)
            return
        key = self._path_key(path)
        self.entries = [
            item for item in self.entries if self._path_key(item.path) != key
        ]
        self.entries_by_path.pop(key, None)
        card = self._cards.pop(key, None)
        if card is not None:
            card.frame.destroy()
        if self.current_path_key == key:
            self.show_empty("招式已删除。请从左侧打开其它招式，或点击“新建”。")
        visible = self._visible_entries()
        if not any(item.visible for item in self._cards.values()):
            self._show_empty_label()
        else:
            self._clear_empty_label()
        self._update_count(len(visible))
        self._finalize_list_layout()
        self.status_var.set(f"已删除：{entry.path.name}")

    def _destroy_window(self) -> None:
        self.view.cancel_pending()
        if self._sash_job is not None:
            try:
                self.root.after_cancel(self._sash_job)
            except tk.TclError:
                pass
        self._sash_job = None
        self.root.destroy()

    def force_quit_for_test(self) -> None:
        """Test-only: discard unsaved changes and close without prompting."""
        self.dirty = False
        self._destroy_window()

    def on_close(self) -> None:
        if self._confirm_discard():
            self._destroy_window()


def main() -> None:
    q.enable_windows_dpi_awareness()
    q.ensure_data_dirs()
    root = tk.Tk()
    q.configure_tk_styles(root)
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    window_w = max(1120, min(1440, screen_w - 80))
    window_h = max(680, min(860, screen_h - 100))
    root.geometry(f"{window_w}x{window_h}")
    root.minsize(1120, 680)
    TechniqueEditorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
