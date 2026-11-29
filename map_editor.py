"""QQ 堂地图编辑器。

运行：
    python map_editor.py

地图文件默认保存在本程序旁边的 maps/ 目录。地图名称与 JSON 文件名互相独立。
仅使用 Python 标准库（tkinter）。
"""

from __future__ import annotations

from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk
import tkinter as tk

import qqtang_common as q


class MapCanvas(q.ChunkCanvas):
    def __init__(self, master: tk.Misc, app: "MapEditorApp") -> None:
        self.app = app
        super().__init__(master, background="#374151", on_view_change=app.on_view_change)

    def draw_chunk(self, chunk_x: int, chunk_y: int, tag: str) -> None:
        self.draw_chunk_background(chunk_x, chunk_y, tag, self.app.model.color_at)


class MapEditorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.model = q.MapData()
        self.current_path: Path | None = None
        self.dirty = False
        self._syncing = False

        self.name_var = tk.StringVar(root, value=self.model.name)
        self.width_var = tk.StringVar(root, value=str(self.model.width))
        self.height_var = tk.StringVar(root, value=str(self.model.height))
        self.color_var = tk.StringVar(root, value=q.DEFAULT_COLOR)
        self.obstacle_var = tk.BooleanVar(root, value=False)
        self.tool_var = tk.StringVar(root, value="brush")
        self.status_var = tk.StringVar(root, value="就绪")
        self.cursor_var = tk.StringVar(root, value="坐标：—")
        self.zoom_var = tk.StringVar(root, value="缩放：28 像素/格")

        self._build_ui()
        self._bind_events()
        self.name_var.trace_add("write", self._on_name_changed)
        self.color_var.trace_add("write", self._update_color_swatch)

        self.view.set_map(self.model.width, self.model.height)
        self._sync_size_vars()
        self._update_color_swatch()
        self._update_title()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._update_zoom_label()
        self.view.canvas.focus_set()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.root.rowconfigure(2, weight=1)
        self.root.columnconfigure(0, weight=1)

        toolbar = ttk.Frame(self.root, padding=(10, 8, 10, 4))
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.columnconfigure(20, weight=1)

        ttk.Button(toolbar, text="新建", command=self.new_map).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(toolbar, text="打开", command=self.open_map).grid(row=0, column=1, padx=4)
        ttk.Button(toolbar, text="保存", command=self.save_current).grid(row=0, column=2, padx=4)
        ttk.Button(toolbar, text="另存为", command=self.save_as).grid(row=0, column=3, padx=(4, 10))
        ttk.Separator(toolbar, orient=tk.VERTICAL).grid(row=0, column=4, sticky="ns", padx=6)

        ttk.Label(toolbar, text="名称").grid(row=0, column=5, padx=(2, 4))
        ttk.Entry(toolbar, textvariable=self.name_var, width=26).grid(
            row=0, column=6, padx=(0, 10)
        )

        ttk.Label(toolbar, text="宽").grid(row=0, column=7, padx=(2, 3))
        ttk.Spinbox(
            toolbar, from_=1, to=99999, width=6, textvariable=self.width_var
        ).grid(row=0, column=8)
        ttk.Label(toolbar, text="高").grid(row=0, column=9, padx=(8, 3))
        ttk.Spinbox(
            toolbar, from_=1, to=99999, width=6, textvariable=self.height_var
        ).grid(row=0, column=10)
        ttk.Button(toolbar, text="应用尺寸", command=self.apply_size).grid(
            row=0, column=11, padx=(6, 10)
        )

        second = ttk.Frame(self.root, padding=(10, 4, 10, 8))
        second.grid(row=1, column=0, sticky="ew")
        second.columnconfigure(20, weight=1)

        ttk.Separator(second, orient=tk.HORIZONTAL).grid(
            row=0, column=0, columnspan=21, sticky="ew", pady=(0, 6)
        )
        ttk.Label(second, text="颜色").grid(row=1, column=0, padx=(2, 4))
        self.color_entry = ttk.Entry(second, textvariable=self.color_var, width=9)
        self.color_entry.grid(row=1, column=1)
        self.color_entry.bind("<FocusOut>", self._normalize_color_entry)
        self.color_swatch = tk.Label(
            second, width=3, height=1, relief=tk.SOLID, borderwidth=1, bg="#FFFFFF"
        )
        self.color_swatch.grid(row=1, column=2, padx=(4, 4))
        ttk.Button(second, text="选择…", command=self.pick_color_dialog).grid(
            row=1, column=3, padx=(0, 8)
        )
        ttk.Checkbutton(second, text="障碍物", variable=self.obstacle_var).grid(
            row=1, column=4
        )
        ttk.Separator(second, orient=tk.VERTICAL).grid(
            row=1, column=5, sticky="ns", padx=10
        )
        ttk.Label(second, text="工具").grid(row=1, column=6, padx=(2, 6))
        for column, (value, text) in enumerate(
            (("brush", "画笔"), ("fill", "填充"), ("picker", "取色")), start=7
        ):
            ttk.Radiobutton(
                second,
                text=text,
                value=value,
                variable=self.tool_var,
                command=self._on_tool_changed,
            ).grid(row=1, column=column, padx=(0, 10))
        ttk.Label(
            second,
            text="画笔/填充：左键顶栏属性、右键默认；取色：左键；Ctrl+滚轮缩放。",
            style="Hint.TLabel",
        ).grid(row=1, column=20, sticky="e", padx=(10, 2))

        self.view = MapCanvas(self.root, self)
        self.view.grid(row=2, column=0, sticky="nsew", padx=10)

        status = ttk.Frame(self.root, padding=(10, 4, 10, 7))
        status.grid(row=3, column=0, sticky="ew")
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

    def _bind_events(self) -> None:
        canvas = self.view.canvas
        canvas.bind("<Button-1>", lambda event: self._on_mouse_down(event, 1))
        canvas.bind("<B1-Motion>", lambda event: self._on_mouse_drag(event, 1))
        canvas.bind("<ButtonRelease-1>", lambda event: self._on_mouse_up(event, 1))
        canvas.bind("<Button-3>", lambda event: self._on_mouse_down(event, 3))
        canvas.bind("<B3-Motion>", lambda event: self._on_mouse_drag(event, 3))
        canvas.bind("<ButtonRelease-3>", lambda event: self._on_mouse_up(event, 3))
        canvas.bind("<Motion>", self._on_pointer_motion, add="+")
        canvas.bind("<Leave>", self._on_pointer_leave, add="+")

        self.root.bind_all("<Control-n>", self._shortcut_new)
        self.root.bind_all("<Control-N>", self._shortcut_new)
        self.root.bind_all("<Control-o>", self._shortcut_open)
        self.root.bind_all("<Control-O>", self._shortcut_open)
        self.root.bind_all("<Control-s>", self._shortcut_save)
        self.root.bind_all("<Control-S>", self._shortcut_save)

    # ------------------------------------------------------------------
    # General state
    # ------------------------------------------------------------------

    def on_view_change(self) -> None:
        self._update_zoom_label()

    def _update_zoom_label(self) -> None:
        if hasattr(self, "zoom_var"):
            self.zoom_var.set(f"缩放：{self.view.cell_size} 像素/格")

    def _on_tool_changed(self) -> None:
        labels = {"brush": "画笔", "fill": "填充", "picker": "取色"}
        self.status_var.set(f"当前工具：{labels.get(self.tool_var.get(), '画笔')}")

    def _update_title(self) -> None:
        filename = self.current_path.name if self.current_path else "未保存"
        name = self.model.name.strip() or "未命名地图"
        star = " *" if self.dirty else ""
        self.root.title(f"地图编辑器 - {name}{star} - {filename}")

    def _mark_dirty(self) -> None:
        if not self.dirty:
            self.dirty = True
            self._update_title()

    def _sync_size_vars(self) -> None:
        self._syncing = True
        try:
            self.width_var.set(str(self.model.width))
            self.height_var.set(str(self.model.height))
        finally:
            self._syncing = False

    def _on_name_changed(self, *_args: object) -> None:
        if self._syncing:
            return
        value = self.name_var.get()
        if value != self.model.name:
            self.model.name = value
            self._mark_dirty()
            self._update_title()

    def _normalize_color_entry(self, _event: tk.Event | None = None) -> None:
        try:
            self.color_var.set(q.normalize_color(self.color_var.get()))
        except ValueError:
            pass

    def _update_color_swatch(self, *_args: object) -> None:
        if not hasattr(self, "color_swatch"):
            return
        try:
            color = q.normalize_color(self.color_var.get())
        except ValueError:
            self.color_swatch.configure(bg="#EF4444", text="?", fg="white")
        else:
            self.color_swatch.configure(bg=q.color_hex(color), text="")

    def _current_cell(self) -> q.Cell | None:
        try:
            color = q.normalize_color(self.color_var.get())
        except ValueError as exc:
            messagebox.showerror("颜色格式错误", str(exc), parent=self.root)
            return None
        self.color_var.set(color)
        return q.Cell(color, bool(self.obstacle_var.get()))

    # ------------------------------------------------------------------
    # File operations
    # ------------------------------------------------------------------

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel(
            "未保存的地图",
            "当前地图有未保存的修改。是否保存？",
            parent=self.root,
        )
        if answer is None:
            return False
        if answer:
            return self.save_current()
        return True

    def new_map(self) -> None:
        if not self._confirm_discard():
            return
        self._syncing = True
        try:
            self.model = q.MapData("新地图", 20, 15)
            self.current_path = None
            self.dirty = False
            self.name_var.set(self.model.name)
            self.color_var.set(q.DEFAULT_COLOR)
            self.obstacle_var.set(False)
            self.tool_var.set("brush")
        finally:
            self._syncing = False
        self.view.set_map(self.model.width, self.model.height)
        self._sync_size_vars()
        self._update_title()
        self.status_var.set("已新建地图")
        self._update_zoom_label()

    def open_map(self) -> None:
        if not self._confirm_discard():
            return
        q.ensure_data_dirs()
        path = filedialog.askopenfilename(
            parent=self.root,
            title="打开地图",
            initialdir=str(q.MAPS_DIR),
            filetypes=[("地图 JSON", "*.json"), ("所有文件", "*.*")],
        )
        if not path:
            return
        self._load_map(Path(path))

    def _load_map(self, path: Path) -> bool:
        try:
            data = q.MapData.load(path)
        except Exception as exc:
            messagebox.showerror("无法打开地图", f"{path.name}\n\n{exc}", parent=self.root)
            return False

        self._syncing = True
        try:
            self.model = data
            self.current_path = Path(path)
            self.dirty = False
            self.name_var.set(data.name)
            self.color_var.set(q.DEFAULT_COLOR)
            self.obstacle_var.set(False)
            self.tool_var.set("brush")
        finally:
            self._syncing = False
        self.view.set_map(data.width, data.height)
        self._sync_size_vars()
        self._update_title()
        self.status_var.set(f"已打开：{Path(path).name}")
        return True

    def save_current(self) -> bool:
        if self.current_path is None:
            return self.save_as()
        if not self._write_to(self.current_path):
            return False
        self.dirty = False
        self._update_title()
        self.status_var.set(f"已保存：{self.current_path.name}")
        return True

    def save_as(self) -> bool:
        q.ensure_data_dirs()
        suggested = (
            self.current_path.name
            if self.current_path is not None
            else q.sanitize_default_filename(self.name_var.get(), "map") + ".json"
        )
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="地图另存为",
            initialdir=str(q.MAPS_DIR),
            initialfile=suggested,
            defaultextension=".json",
            filetypes=[("地图 JSON", "*.json"), ("所有文件", "*.*")],
        )
        if not path:
            return False
        path = q.with_json_suffix(Path(path))
        if not self._write_to(path):
            return False
        self.current_path = path
        self.dirty = False
        self._update_title()
        self.status_var.set(f"已保存：{path.name}")
        return True

    def _write_to(self, path: Path) -> bool:
        self.model.name = self.name_var.get()
        try:
            self.model.save(path)
        except Exception as exc:
            messagebox.showerror("保存失败", f"{path}\n\n{exc}", parent=self.root)
            return False
        return True

    # ------------------------------------------------------------------
    # Dimensions
    # ------------------------------------------------------------------

    def apply_size(self) -> None:
        try:
            width = int(self.width_var.get().strip())
            height = int(self.height_var.get().strip())
        except ValueError:
            messagebox.showerror("尺寸错误", "宽和高必须是整数。", parent=self.root)
            return
        if width < 1 or height < 1:
            messagebox.showerror("尺寸错误", "宽和高必须大于等于 1。", parent=self.root)
            return
        if width == self.model.width and height == self.model.height:
            self._sync_size_vars()
            return
        shrinking = width < self.model.width or height < self.model.height
        if shrinking:
            ok = messagebox.askyesno(
                "确认修改尺寸",
                "缩小时会裁剪右侧和下方的单元格，且无法撤销。是否继续？",
                parent=self.root,
            )
            if not ok:
                self._sync_size_vars()
                return

        self.model.resize(width, height)
        self.dirty = True
        self.view.set_map(width, height)
        self._syncing = True
        try:
            self.name_var.set(self.model.name)
            self.width_var.set(str(width))
            self.height_var.set(str(height))
        finally:
            self._syncing = False
        self._update_title()
        self.status_var.set(f"地图尺寸已改为 {width} × {height}")
        self._update_zoom_label()

    # ------------------------------------------------------------------
    # Colour attribute
    # ------------------------------------------------------------------

    def pick_color_dialog(self) -> None:
        try:
            initial = "#" + q.normalize_color(self.color_var.get())
        except ValueError:
            initial = "#FFFFFF"
        _rgb, hex_color = colorchooser.askcolor(
            color=initial, parent=self.root, title="选择单元格颜色"
        )
        if hex_color:
            self.color_var.set(hex_color.lstrip("#").upper())

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def _on_mouse_down(self, event: tk.Event, button: int) -> str:
        self.view.canvas.focus_set()
        cell = self.view.cell_at_event(event)
        if cell is None:
            return "break"
        x, y = cell
        tool = self.tool_var.get()

        if tool == "picker":
            if button == 1:
                attributes = self.model.cell_at(x, y)
                self._syncing = True
                try:
                    self.color_var.set(attributes.color)
                    self.obstacle_var.set(attributes.obstacle)
                finally:
                    self._syncing = False
                self.status_var.set(
                    f"已取色 ({x}, {y})：#{attributes.color}，"
                    f"障碍物={'是' if attributes.obstacle else '否'}"
                )
            return "break"

        if tool == "fill":
            target = q.DEFAULT_CELL if button == 3 else self._current_cell()
            if target is not None:
                self._flood_fill(x, y, target)
            return "break"

        # Brush: clicks and drags.  Right button always paints the default
        # attributes; motion is deliberately not interpolated.
        target = q.DEFAULT_CELL if button == 3 else self._current_cell()
        if target is not None:
            self._paint_cell(x, y, target)
        return "break"

    def _on_mouse_drag(self, event: tk.Event, button: int) -> str:
        if self.tool_var.get() != "brush":
            return "break"
        cell = self.view.cell_at_event(event)
        if cell is None:
            return "break"
        target = q.DEFAULT_CELL if button == 3 else self._current_cell()
        if target is not None:
            self._paint_cell(cell[0], cell[1], target)
        return "break"

    def _on_mouse_up(self, _event: tk.Event, _button: int) -> str:
        return "break"

    def _paint_cell(self, x: int, y: int, target: q.Cell) -> None:
        if not self.model.set_cell(x, y, target):
            return
        self.view.invalidate_cell(x, y)
        self._mark_dirty()
        self.status_var.set(f"已绘制 ({x}, {y})")

    def _flood_fill(self, start_x: int, start_y: int, target: q.Cell) -> None:
        source = self.model.cell_at(start_x, start_y)
        if source == target:
            return

        width = self.model.width
        height = self.model.height
        stack = [(start_x, start_y)]
        seen = {(start_x, start_y)}
        cells: list[tuple[int, int]] = []
        while stack:
            x, y = stack.pop()
            if self.model.cell_at(x, y) != source:
                continue
            cells.append((x, y))
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in seen:
                    seen.add((nx, ny))
                    if self.model.cell_at(nx, ny) == source:
                        stack.append((nx, ny))

        if not cells:
            return
        chunks: set[tuple[int, int]] = set()
        for x, y in cells:
            if target == q.DEFAULT_CELL:
                self.model.cells.pop((x, y), None)
            else:
                self.model.cells[(x, y)] = target
            chunks.add((x // q.CHUNK_CELLS, y // q.CHUNK_CELLS))
        self.view.invalidate_chunks(chunks)
        self._mark_dirty()
        self.status_var.set(f"已填充 {len(cells)} 个单元格")

    # ------------------------------------------------------------------
    # Pointer status and shortcuts
    # ------------------------------------------------------------------

    def _on_pointer_motion(self, event: tk.Event) -> None:
        cell = self.view.cell_at_event(event)
        if cell is None:
            self.cursor_var.set("坐标：—")
        else:
            self.cursor_var.set(f"坐标：({cell[0]}, {cell[1]})")

    def _on_pointer_leave(self, _event: tk.Event) -> None:
        self.cursor_var.set("坐标：—")

    def _shortcut_new(self, _event: tk.Event) -> str:
        self.new_map()
        return "break"

    def _shortcut_open(self, _event: tk.Event) -> str:
        self.open_map()
        return "break"

    def _shortcut_save(self, _event: tk.Event) -> str:
        self.save_current()
        return "break"

    def _destroy_window(self) -> None:
        self.view.cancel_pending()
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
    window_w = max(940, min(1200, screen_w - 80))
    window_h = max(560, min(800, screen_h - 100))
    root.geometry(f"{window_w}x{window_h}")
    root.minsize(940, 560)
    MapEditorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
