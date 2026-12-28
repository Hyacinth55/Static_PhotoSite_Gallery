"""Desktop window for creating a photo site."""
import json
from copy import deepcopy
import os
import queue
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path, PurePosixPath
from tkinter import colorchooser, filedialog, font, messagebox, ttk

from builder import BuildCancelled, build, build_edited, load_settings, open_site, path_sort_key, natural_key

APP_INFO = json.loads(Path(__file__).with_name("version.json").read_text(encoding="utf-8"))

BG = "#eef2f6"
CARD = "#ffffff"
INK = "#20334a"
MUTED = "#506278"
BORDER = "#d5dfe9"
ACCENT = "#254d75"
SOFT = "#e8f0f8"
GREEN = "#3e6249"
ERROR = "#a22a24"
PHASES = {
    "inspect": (1, "Проверяем исходную папку"),
    "photos": (2, "Подготавливаем фотографии"),
    "pages": (3, "Оформляем страницы"),
    "finish": (4, "Сохраняем готовый сайт"),
}


def choose_result(parent, stem, suffix="-site"):
    candidate = parent / (stem + suffix)
    i = 2
    while candidate.exists():
        candidate = parent / f"{stem}{suffix}-{i}"
        i += 1
    return candidate


def preferences_path():
    root = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME")
    return (Path(root) if root else Path.home() / ".config") / "Static_PhotoSite_Gallery" / "preferences.json"



class ModeTabs(ttk.Frame):
    """Two equal-height mode tabs, without a platform-dependent notched frame."""
    def __init__(self, parent):
        super().__init__(parent, style="Backdrop.TFrame")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.bar = ttk.Frame(self, style="Backdrop.TFrame")
        self.bar.grid(row=0, column=0, sticky="w", pady=(0, 7))
        self.pages = []
        self.buttons = []
        self.active = None

    def add(self, page, text):
        index = len(self.pages)
        self.pages.append(page)
        self.bar.columnconfigure(index, weight=1, uniform="modes")
        button = ttk.Button(self.bar, text=text, width=17, style="Mode.Inactive.TButton",
                            command=lambda: self.select(index))
        button.grid(row=0, column=index, sticky="nsew", padx=(0, 6))
        self.buttons.append(button)
        if self.active is None:
            self.select(index)

    def index(self, which):
        return self.active if which == "current" else int(which)

    def select(self, index=None):
        if index is None:
            return self.pages[self.active]
        index = int(index)
        if self.active == index or str(self.buttons[index].cget("state")) == "disabled":
            return
        if self.active is not None:
            self.pages[self.active].grid_remove()
            self.buttons[self.active].configure(style="Mode.Inactive.TButton")
        self.active = index
        self.pages[index].grid(row=1, column=0, sticky="nsew")
        self.buttons[index].configure(style="Mode.Active.TButton")
        self.event_generate("<<NotebookTabChanged>>")

    def tab(self, index, state=None):
        if state is not None:
            self.buttons[index].configure(state=state)


class GalleryWindow:
    def __init__(self, window):
        self.window = window
        self.events = queue.Queue()
        self.stop_requested = threading.Event()
        self.pending = False
        self.last_site = None
        self.last_by_mode = {"create": None, "edit": None}
        self.mode = "create"
        self.editor_site = None
        self.editor_dirty = False
        self.editor_preview_after = None
        self.editor_generation = 0
        self.indeterminate = False
        self.suggested_output = ""
        self.site_settings = load_settings()
        self.preferences = preferences_path()
        try:
            saved = json.loads(self.preferences.read_text(encoding="utf-8")) if self.preferences.is_file() else {}
            choices = saved.get("settings", {})
            # Previous untouched typography defaults were saved like user options.
            # Update only that old default set, never individually customized fonts.
            old_sizes = {"TITLE_FONT_SIZE_PX": 36, "MENU_FONT_SIZE_PX": 24, "SUBMENU_FONT_SIZE_PX": 20}
            typography_unchanged = all(choices.get(key) == value for key, value in old_sizes.items())
            typography_unchanged = typography_unchanged and all(
                choices.get(key, value) == value for key, value in self.site_settings.items()
                if "_FONT_" in key and key not in old_sizes)
            if not saved.get("typography_defaults_updated") and typography_unchanged:
                choices = {key: value for key, value in choices.items() if key not in old_sizes}
            if not saved.get("image_defaults_updated"):
                # Larger defaults for untouched image settings; retain custom sizes/quality.
                for defaults in ({"MAIN_THUMB_SIZE": [400, 300], "MAIN_THUMB_QUALITY": 80},
                                 {"FULL_LONG_SIDE_PX": 800, "FULL_QUALITY": 85}):
                    if all(choices.get(key) == value for key, value in defaults.items()):
                        choices = {key: value for key, value in choices.items() if key not in defaults}
            if (not saved.get("album_thumb_defaults_updated") and choices.get("THUMB_SIZE") == [400, 300]
                    and choices.get("THUMB_QUALITY") == 80):
                choices = {key: value for key, value in choices.items() if key not in {"THUMB_SIZE", "THUMB_QUALITY"}}
            self.site_settings = load_settings(choices)
        except (ValueError, TypeError, AttributeError, OSError):
            saved = {}
        self.palette_names = {key: data["name"] for key, data in self.site_settings["PALETTES"].items()}
        self.saved_description = str(saved.get("description", ""))
        self.source = tk.StringVar()
        self.output = tk.StringVar()
        self.title = tk.StringVar(value=str(saved.get("title", "")))
        self.logo = tk.StringVar()
        self.favicon = tk.StringVar()
        self.palette = tk.StringVar(value=self.palette_names.get(saved.get("theme"), self.palette_names["slate"]))
        self.progress_title = tk.StringVar(value="Сборка не началась")
        self.progress_detail = tk.StringVar(value="Выбери исходную папку и место для результата.")
        self.recent_file = tk.StringVar()
        self.percent = tk.StringVar()

        window.title("Конструктор фотосайтов")
        window.configure(background=BG)
        self.compact = window.winfo_screenheight() < 850
        self.setup_styles()
        py = 6 if self.compact else 9
        card_gap = 7 if self.compact else 10
        outer = ttk.Frame(window, style="Backdrop.TFrame", padding=(24, 10 if self.compact else 16))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)
        ttk.Label(outer, text="Конструктор фотосайтов", style="PageTitle.TLabel").grid(sticky="w")
        ttk.Label(outer, text="Сайт сохраняется на компьютере. Исходники остаются на месте.",
                  style="PageHint.TLabel").grid(sticky="w", pady=(3, 10))

        self.notebook = ModeTabs(outer)
        self.notebook.grid(row=2, sticky="nsew")
        form = ttk.Frame(self.notebook, style="Backdrop.TFrame")
        self.notebook.add(form, text="Создание")
        editor = ttk.Frame(self.notebook, style="Backdrop.TFrame")
        self.notebook.add(editor, text="Редактирование")
        form.columnconfigure(0, weight=1)
        form.rowconfigure(1, weight=1)
        section, source_card = self.card(form, "Исходные файлы", (16, py))
        section.grid(row=0, sticky="ew", pady=(0, card_gap))
        source_card.columnconfigure(0, weight=1)
        self.path_fields = []
        self.path_fields.extend(self.path_row(source_card, 0, self.source, self.choose_source, "Папка с фотографиями"))
        source_card.columnconfigure(1, weight=1, uniform="paths")
        source_card.columnconfigure(0, weight=1, uniform="paths")
        self.path_fields.extend(self.path_row(source_card, 0, self.output,
                                              self.choose_destination, "Папка результата", column=1))

        section, self.new_fields = self.card(form, "Содержание сайта", (16, py))
        section.grid(row=1, sticky="nsew", pady=(0, card_gap))
        self.new_fields.columnconfigure(1, weight=1)
        self.new_fields.rowconfigure(1, weight=1)
        ttk.Label(self.new_fields, text="Название сайта", style="Field.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 14), pady=(0, 7))
        self.title_field = ttk.Entry(self.new_fields, textvariable=self.title, style="Form.TEntry")
        self.title_field.grid(row=0, column=1, columnspan=2, sticky="ew", pady=(0, 7))
        text_label = ttk.Frame(self.new_fields, style="Card.TFrame")
        text_label.grid(row=1, column=0, sticky="nw", padx=(0, 14), pady=4)
        ttk.Label(text_label, text="Текст главной", style="Field.TLabel").pack(anchor="w")
        self.description = tk.Text(self.new_fields, height=5 if self.compact else 7, width=48, wrap="word", borderwidth=0,
                                   highlightthickness=1, highlightbackground=BORDER,
                                   highlightcolor=ACCENT, padx=10, pady=8, undo=True,
                                   font="TkDefaultFont", foreground=INK)
        self.description.grid(row=1, column=1, sticky="nsew")
        self.description.insert("1.0", self.saved_description)
        description_scroll = ttk.Scrollbar(self.new_fields, orient="vertical", command=self.description.yview,
                                           style="Form.Vertical.TScrollbar")
        description_scroll.grid(row=1, column=2, sticky="ns")
        self.description.configure(yscrollcommand=description_scroll.set)
        policy_row = ttk.Frame(self.new_fields, style="Card.TFrame")
        policy_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(9, 0))
        ttk.Label(policy_row, text="Конфиденциальность", style="Hint.TLabel").pack(side="left", padx=(0, 10))
        self.policy_button = ttk.Button(policy_row, text="Политика конфиденциальности…", command=self.show_policy,
                                       style="Secondary.TButton")
        self.policy_button.pack(side="right")
        self.banner_button = ttk.Button(policy_row, text="Текст баннера…", command=self.show_banner,
                                       style="Secondary.TButton")
        self.banner_button.pack(side="right", padx=(0, 8))

        section, appearance = self.card(form, "Оформление", (16, py))
        section.grid(row=2, sticky="ew")
        appearance.columnconfigure(0, weight=1)
        branding = ttk.Frame(appearance, style="Card.TFrame")
        branding.grid(row=0, column=0, sticky="ew")
        branding.columnconfigure((0, 1), weight=1, uniform="branding")
        self.brand_fields = []
        self.brand_fields.extend(self.brand_field(branding, 0, "Логотип сайта", self.logo,
                                                   "*.png *.jpg *.jpeg *.webp"))
        self.brand_fields.extend(self.brand_field(branding, 1, "Значок вкладки (favicon)", self.favicon,
                                                   "*.png *.ico *.jpg *.jpeg"))
        palettes = ttk.Frame(appearance, style="Card.TFrame")
        palettes.grid(row=1, sticky="ew", pady=(10, 0))
        ttk.Label(palettes, text="Цветовая тема", style="Field.TLabel").pack(side="left", padx=(0, 12))
        self.palette_box = ttk.Combobox(palettes, textvariable=self.palette,
                                        values=list(self.palette_names.values()), state="readonly", width=16, style="Form.TCombobox")
        self.palette_box.pack(side="left")
        self.palette_swatch = tk.Frame(palettes, width=30, height=30, highlightbackground=BORDER,
                                      highlightthickness=1, borderwidth=0)
        self.palette_swatch.pack(side="left", padx=8)
        self.palette.trace_add("write", self.refresh_palette)
        self.refresh_palette()
        self.font_button = ttk.Button(palettes, text="Шрифты…", command=self.show_fonts, style="Secondary.TButton")
        self.font_button.pack(side="right")
        self.image_button = ttk.Button(palettes, text="Фото и страницы…", command=self.show_image_settings,
                                      style="Secondary.TButton")
        self.image_button.pack(side="right", padx=(0, 8))

        self.init_editor(editor, py, card_gap)
        section, progress = self.card(outer, "Сборка", (16, py))
        section.grid(row=3, sticky="ew", pady=(card_gap, 0))
        progress.columnconfigure(0, weight=1)
        progress.bind("<Configure>", lambda event: self.progress_message.configure(
            wraplength=max(200, event.width - 34)))
        self.progress_heading = ttk.Label(progress, textvariable=self.progress_title, style="Field.TLabel")
        self.progress_heading.grid(row=0, column=0, sticky="w")
        ttk.Label(progress, textvariable=self.percent, style="Field.TLabel").grid(row=0, column=1, sticky="e")
        self.bar = ttk.Progressbar(progress, maximum=100, style="Build.Horizontal.TProgressbar")
        self.bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 5))
        self.progress_message = ttk.Label(progress, textvariable=self.progress_detail, wraplength=650,
                                          style="Hint.TLabel")
        self.progress_message.grid(row=2, column=0, columnspan=2, sticky="w")
        self.recent_label = ttk.Label(progress, textvariable=self.recent_file, style="Hint.TLabel")
        self.recent_label.grid(row=3, column=0, columnspan=2, sticky="w")
        self.recent_label.grid_remove()
        self.recent_file.trace_add("write", lambda *_: self.recent_label.grid() if self.recent_file.get() else self.recent_label.grid_remove())
        buttons = ttk.Frame(outer, style="Backdrop.TFrame")
        buttons.grid(row=4, sticky="ew", pady=(10, 0))
        self.run_button = ttk.Button(buttons, text="Собрать сайт", command=self.start, style="Action.TButton")
        self.run_button.pack(side="left")
        self.open_button = ttk.Button(buttons, text="Открыть в браузере", command=self.open_result,
                                      style="Secondary.TButton")
        self.open_button.pack(side="left", padx=8)
        self.cancel_button = ttk.Button(buttons, text="Остановить", command=self.cancel, style="Secondary.TButton")
        self.about_button = ttk.Button(buttons, text="О программе", command=self.show_about, style="Secondary.TButton")
        self.about_button.pack(side="right")
        
        for field in (*self.path_fields, *self.brand_fields, self.title_field, self.description):
            if isinstance(field, (ttk.Entry, tk.Text)):
                self.install_text_editing(field)
        
        self.source.trace_add("write", self.suggest_destination)
        self.notebook.bind("<<NotebookTabChanged>>", self.mode_changed)
        self.update_controls()
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.update_idletasks()
        req_width = max(760, outer.winfo_reqwidth())
        req_height = outer.winfo_reqheight()
        screen_w = max(760, window.winfo_screenwidth() - 64)
        screen_h = max(560, window.winfo_screenheight() - 65)
        min_width = min(req_width, screen_w)
        min_height = min(req_height, screen_h)
        window.minsize(min_width, min_height)
        width = min(max(960 if self.compact else 1120, req_width), screen_w)
        height = min(max(780, req_height + 12), screen_h)
        window.geometry(f"{width}x{height}")
        self.poll_token = window.after(50, self.poll)

    def init_editor(self, editor, py, card_gap):
        editor.columnconfigure(0, weight=1)
        editor.rowconfigure(1, weight=1)
        self.edit_source = tk.StringVar()
        self.edit_output = tk.StringVar()
        self.edit_info = tk.StringVar(value="Открой папку сайта, созданного конструктором.")
        self.edit_photo_title = tk.StringVar(value="Выбери раздел слева.")
        self.edit_album_ids = {}
        self.edit_preview_images = {}
        section, source = self.card(editor, "Существующий сайт", (16, py))
        section.grid(row=0, sticky="ew", pady=(0, card_gap))
        source.columnconfigure((0, 1), weight=1, uniform="editpaths")
        self.edit_source_field, self.edit_open_button = self.path_row(
            source, 0, self.edit_source, self.choose_edit_source, "Папка сайта")
        self.edit_open_button.configure(text="Открыть…")
        self.edit_output_field, self.edit_output_button = self.path_row(
            source, 0, self.edit_output, self.choose_edit_output, "Папка результата", column=1)
        self.install_text_editing(self.edit_output_field)
        details = ttk.Frame(source, style="Card.TFrame")
        details.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        info_label = ttk.Label(details, textvariable=self.edit_info, style="Hint.TLabel", wraplength=680)
        info_label.pack(side="left", fill="x", expand=True)
        self.edit_settings_button = ttk.Button(details, text="Настройки сайта…", command=self.show_editor_settings,
                                               style="Secondary.TButton")
        self.edit_settings_button.pack(side="right")
        details.bind("<Configure>", lambda event: info_label.configure(
            wraplength=max(180, event.width-self.edit_settings_button.winfo_reqwidth()-10)))

        workspace = ttk.Frame(editor, style="Backdrop.TFrame")
        workspace.grid(row=1, sticky="nsew")
        workspace.columnconfigure(0, weight=1, minsize=290)
        workspace.columnconfigure(1, weight=2, minsize=360)
        workspace.rowconfigure(0, weight=1)
        section, albums = self.card(workspace, "Разделы и альбомы", (12, py))
        section.grid(row=0, column=0, sticky="nsew", padx=(0, card_gap))
        albums.columnconfigure(0, weight=1)
        albums.rowconfigure(0, weight=1)
        self.edit_tree = ttk.Treeview(albums, show="tree", selectmode="browse", height=5, style="Album.Treeview")
        self.edit_tree.column("#0", width=250, stretch=True)
        self.edit_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(albums, orient="vertical", command=self.edit_tree.yview, style="Form.Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.edit_tree.configure(yscrollcommand=scroll.set)
        self.edit_tree.bind("<<TreeviewSelect>>", self.editor_album_selected)
        album_actions = ttk.Frame(albums, style="Card.TFrame")
        album_actions.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        album_actions.columnconfigure((0, 1), weight=1, uniform="album-actions")
        self.edit_new_album = ttk.Button(album_actions, text="Новый раздел…", command=self.new_editor_album, style="Secondary.TButton")
        self.edit_new_album.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        self.edit_rename_album = ttk.Button(album_actions, text="Переименовать…", command=self.rename_editor_album, style="Secondary.TButton")
        self.edit_rename_album.grid(row=1, column=0, sticky="ew", padx=(0, 3))
        self.edit_delete_album = ttk.Button(album_actions, text="Удалить", command=self.delete_editor_album, style="Secondary.TButton")
        self.edit_delete_album.grid(row=1, column=1, sticky="ew", padx=(3, 0))

        section, photos = self.card(workspace, "Фотографии", (12, py))
        section.grid(row=0, column=1, sticky="nsew")
        photos.columnconfigure(0, weight=1)
        photos.rowconfigure(1, weight=1)
        ttk.Label(photos, textvariable=self.edit_photo_title, style="Hint.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 7))
        self.edit_photos = ttk.Treeview(photos, columns=("file",), show="tree headings", selectmode="extended",
                                        height=3, style="Pictures.Treeview")
        self.edit_photos.heading("#0", text="Миниатюра и подпись")
        self.edit_photos.heading("file", text="Файл")
        self.edit_photos.column("#0", width=250, minwidth=140, stretch=True)
        self.edit_photos.column("file", width=160, minwidth=65, stretch=True)
        self.edit_photos.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(photos, orient="vertical", command=self.edit_photos.yview, style="Form.Vertical.TScrollbar")
        scroll.grid(row=1, column=1, sticky="ns")
        self.edit_photos.configure(yscrollcommand=scroll.set)
        self.edit_photos.bind("<<TreeviewSelect>>", lambda event: self.update_editor_controls())
        self.edit_photos.bind("<Double-1>", lambda event: self.preview_editor_photo() if self.edit_photos.identify_row(event.y) else None)
        photo_actions = ttk.Frame(photos, style="Card.TFrame")
        photo_actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.edit_add_photos = ttk.Button(photo_actions, text="Добавить фото…", command=self.add_editor_photos, style="Secondary.TButton")
        self.edit_add_photos.pack(side="left")
        self.edit_rename_photo = ttk.Button(photo_actions, text="Переименовать…", command=self.rename_editor_photo, style="Secondary.TButton")
        self.edit_rename_photo.pack(side="left", padx=6)
        self.edit_delete_photos = ttk.Button(photo_actions, text="Удалить", command=self.delete_editor_photos, style="Secondary.TButton")
        self.edit_delete_photos.pack(side="left")
        self.edit_preview_button = ttk.Button(photo_actions, text="Просмотр", command=self.preview_editor_photo, style="Secondary.TButton")
        self.edit_preview_button.pack(side="right", padx=(6, 0))

    def mode_changed(self, event=None):
        mode = "edit" if self.notebook.index("current") == 1 else "create"
        if mode == self.mode:
            return
        self.mode = mode
        self.last_site = self.last_by_mode[mode]
        self.progress_heading.configure(style="Field.TLabel")
        self.recent_file.set("")
        if self.last_site:
            self.progress_title.set("Сайт готов")
            self.progress_detail.set("Открой результат в браузере.")
            self.set_bar(100)
            self.percent.set("100 %")
        else:
            self.progress_title.set("Сборка не началась")
            self.progress_detail.set("Открой существующий сайт." if mode == "edit" and self.editor_site is None
                                     else "Сайт сохраняется в новую папку.")
            self.set_bar(0)
        self.update_controls()

    def selected_album(self):
        selected = self.edit_tree.selection()
        return self.edit_album_ids.get(selected[0]) if selected else None

    def selected_photos(self):
        return sorted(int(iid) for iid in self.edit_photos.selection())

    def update_editor_controls(self):
        if not hasattr(self, "edit_tree"):
            return
        enabled = self.editor_site is not None and not self.pending
        album = self.selected_album() if enabled else None
        photo_count = len(self.selected_photos()) if album is not None else 0
        self.edit_source_field.configure(state="disabled" if self.pending else "readonly")
        self.edit_open_button.configure(state="disabled" if self.pending else "normal")
        for widget in (self.edit_output_field, self.edit_output_button, self.edit_settings_button):
            widget.configure(state="normal" if enabled else "disabled")
        for widget, allowed in ((self.edit_new_album, album is not None),
                                (self.edit_rename_album, album is not None and album != PurePosixPath(".")),
                                (self.edit_delete_album, album is not None and album != PurePosixPath(".")),
                                (self.edit_add_photos, album is not None), (self.edit_rename_photo, photo_count == 1),
                                (self.edit_delete_photos, photo_count > 0), (self.edit_preview_button, photo_count == 1)):
            widget.configure(state="normal" if enabled and allowed else "disabled")
        for tree in (self.edit_tree, self.edit_photos):
            tree.state(("!disabled",) if enabled else ("disabled",))

    def choose_edit_source(self):
        path = filedialog.askdirectory(parent=self.window, title="Папка готового сайта")
        if path:
            self.load_editor_site(path)

    def load_editor_site(self, path):
        if self.pending:
            return
        if self.editor_dirty and not messagebox.askyesno("Несохранённые изменения",
                    "Открыть другой сайт без сохранения текущих изменений?", parent=self.window):
            return
        try:
            site = open_site(path)
        except (OSError, ValueError) as error:
            messagebox.showerror("Открыть сайт", str(error), parent=self.window)
            return
        self.editor_site = site
        self.editor_dirty = False
        self.edit_source.set(str(site.root))
        self.edit_output.set(str(choose_result(site.root.parent, site.root.name, "-edited")))
        self.last_by_mode["edit"] = None
        if self.mode == "edit":
            self.last_site = None
            self.progress_heading.configure(style="Field.TLabel")
            self.progress_title.set("Сайт открыт")
            self.progress_detail.set("Выбери раздел и добавь или отредактируй фотографии.")
            self.set_bar(0)
        self.refresh_editor_tree(PurePosixPath("."))
        self.update_controls()

    def choose_edit_output(self):
        if self.editor_site is None:
            return
        parent = filedialog.askdirectory(parent=self.window, title="Родительская папка изменённого сайта")
        if parent:
            self.edit_output.set(str(choose_result(Path(parent), self.editor_site.root.name, "-edited")))

    def mark_editor_dirty(self):
        self.editor_dirty = True
        previous = self.last_by_mode["edit"]
        if previous is not None and Path(self.edit_output.get()) == previous.parent:
            self.edit_output.set(str(choose_result(previous.parent.parent, self.editor_site.root.name, "-edited")))
        self.last_by_mode["edit"] = None
        if self.mode == "edit":
            self.last_site = None
            self.progress_heading.configure(style="Field.TLabel")
            self.progress_title.set("Есть несохранённые изменения")
            self.progress_detail.set("Исходный сайт остаётся на месте.")
            self.set_bar(0)
        self.update_editor_info()
        self.update_controls()

    def update_editor_info(self):
        if self.editor_site is None:
            return
        site = self.editor_site
        count = sum(len(group) for group in site.albums.values())
        self.edit_info.set(f"{site.title}  ·  Разделов: {len(site.albums)-1}  ·  Фото: {count}")

    def refresh_editor_tree(self, selected):
        if self.editor_site is None:
            return
        opened = {iid for iid in self.edit_album_ids if self.edit_tree.exists(iid) and self.edit_tree.item(iid, "open")}
        self.edit_tree.delete(*self.edit_tree.get_children())
        self.edit_album_ids.clear()
        for folder in sorted(self.editor_site.albums, key=path_sort_key):
            iid = folder.as_posix()
            self.edit_album_ids[iid] = folder
            root = folder == PurePosixPath(".")
            self.edit_tree.insert("" if root else folder.parent.as_posix(), "end", iid=iid,
                text="Главная" if root else folder.name,
                open=root or iid in opened or folder in selected.parents)
        iid = selected.as_posix()
        if self.edit_tree.exists(iid):
            self.edit_tree.selection_set(iid)
            self.edit_tree.see(iid)
        self.update_editor_info()
        self.refresh_editor_photos()

    def editor_album_selected(self, event=None):
        if not self.pending:
            self.refresh_editor_photos()

    def refresh_editor_photos(self):
        if self.editor_preview_after is not None:
            self.window.after_cancel(self.editor_preview_after)
            self.editor_preview_after = None
        self.editor_generation += 1
        generation = self.editor_generation
        self.edit_photos.delete(*self.edit_photos.get_children())
        self.edit_preview_images = {}
        folder = self.selected_album()
        if self.editor_site is None or folder not in self.editor_site.albums:
            self.edit_photo_title.set("Выбери раздел слева.")
            self.update_editor_controls()
            return
        group = self.editor_site.albums[folder]
        ordered = sorted(enumerate(group), key=lambda pair: natural_key(pair[1].filename))
        name = "Главная" if folder == PurePosixPath(".") else folder.name
        self.edit_photo_title.set(f"{name}  ·  Фото: {len(group)}")
        for i, photo in ordered:
            self.edit_photos.insert("", "end", iid=str(i), text=photo.label, values=(photo.filename,))
        def batch(start=0):
            if generation != self.editor_generation:
                return
            self.editor_preview_after = None
            from PIL import Image, ImageOps, ImageTk
            for i, photo in ordered[start:start+16]:
                try:
                    with Image.open(photo.preview(self.editor_site.root)) as raw:
                        thumbnail = ImageOps.exif_transpose(raw).convert("RGBA")
                        thumbnail.thumbnail((88, 57), Image.Resampling.LANCZOS)
                    tile = Image.new("RGBA", (96, 62), (0, 0, 0, 0))
                    tile.alpha_composite(thumbnail, ((96-thumbnail.width)//2, (62-thumbnail.height)//2))
                    preview = ImageTk.PhotoImage(tile, master=self.window)
                    self.edit_preview_images[i] = preview
                    self.edit_photos.item(str(i), image=preview)
                except (OSError, ValueError, Image.DecompressionBombError):
                    self.edit_photos.item(str(i), text=photo.label + " (нет миниатюры)")
            if start + 16 < len(ordered):
                self.editor_preview_after = self.window.after(10, lambda: batch(start+16))
        if ordered:
            self.editor_preview_after = self.window.after_idle(batch)
        self.update_editor_controls()

    def edit_name_dialog(self, title, caption, initial, action):
        dialog, panel = self.dialog(title)
        section, card = self.card(panel, title)
        section.pack(fill="both", expand=True)
        value = tk.StringVar(value=initial)
        ttk.Label(card, text=caption, style="Field.TLabel").pack(anchor="w", pady=(0, 6))
        entry = ttk.Entry(card, textvariable=value, style="Form.TEntry")
        entry.pack(fill="x")
        self.install_text_editing(entry)
        def save():
            try:
                action(value.get())
            except (ValueError, OSError) as error:
                messagebox.showerror(title, str(error), parent=dialog)
                return
            dialog.destroy()
        self.dialog_buttons(panel, dialog, save)
        self.show_dialog(dialog, width=440)
        entry.focus_set()
        entry.selection_range(0, "end")
        entry.bind("<Return>", lambda event: save())

    def new_editor_album(self):
        parent = self.selected_album()
        if parent is None:
            return
        def create(name):
            target = self.editor_site.add_album(parent, name)
            self.mark_editor_dirty()
            self.refresh_editor_tree(target)
        self.edit_name_dialog("Новый раздел", "Название раздела", "Новый раздел", create)

    def rename_editor_album(self):
        folder = self.selected_album()
        if folder in (None, PurePosixPath(".")):
            return
        def rename(name):
            target = self.editor_site.rename_album(folder, name)
            if target != folder:
                self.mark_editor_dirty()
                self.refresh_editor_tree(target)
        self.edit_name_dialog("Переименовать раздел", "Новое название", folder.name, rename)

    def delete_editor_album(self):
        folder = self.selected_album()
        if folder in (None, PurePosixPath(".")):
            return
        count = sum(len(group) for path, group in self.editor_site.albums.items() if path == folder or folder in path.parents)
        if messagebox.askyesno("Удалить раздел", f"Убрать «{folder.name}» и все его подразделы (фото: {count}) из новой версии сайта? Исходный сайт не изменится.", parent=self.window):
            self.editor_site.delete_album(folder)
            self.mark_editor_dirty()
            self.refresh_editor_tree(folder.parent)

    def add_editor_photos(self):
        folder = self.selected_album()
        if folder is None:
            return
        files = filedialog.askopenfilenames(parent=self.window, title="Добавить фотографии",
                                           filetypes=[("Фотографии", "*.jpg *.jpeg *.png *.webp")])
        if not files:
            return
        try:
            self.editor_site.add_photos(folder, files)
        except (ValueError, OSError) as error:
            messagebox.showerror("Добавить фотографии", str(error), parent=self.window)
            return
        self.mark_editor_dirty()
        self.refresh_editor_photos()

    def rename_editor_photo(self):
        folder, indices = self.selected_album(), self.selected_photos()
        if folder is None or len(indices) != 1:
            return
        index = indices[0]
        photo = self.editor_site.albums[folder][index]
        def rename(name):
            self.editor_site.rename_photo(folder, index, name)
            if self.editor_site.albums[folder][index] != photo:
                self.mark_editor_dirty()
                self.refresh_editor_photos()
        self.edit_name_dialog("Переименовать фото", "Новое имя фотографии", photo.label, rename)

    def delete_editor_photos(self):
        folder, indices = self.selected_album(), self.selected_photos()
        if folder is None or not indices:
            return
        if messagebox.askyesno("Удалить фотографии", f"Убрать выбранные фотографии ({len(indices)}) из новой версии сайта? Исходные файлы сохранятся.", parent=self.window):
            self.editor_site.delete_photos(folder, indices)
            self.mark_editor_dirty()
            self.refresh_editor_photos()

    def preview_editor_photo(self):
        folder, indices = self.selected_album(), self.selected_photos()
        if folder is None or len(indices) != 1:
            return
        from PIL import Image, ImageOps, ImageTk
        photo = self.editor_site.albums[folder][indices[0]]
        path = self.editor_site.root / photo.original.full if photo.original else photo.source
        try:
            with Image.open(path) as raw:
                image = ImageOps.exif_transpose(raw).convert("RGBA")
                image.thumbnail((self.window.winfo_screenwidth()-120, self.window.winfo_screenheight()-180), Image.Resampling.LANCZOS)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            messagebox.showerror("Просмотр фото", str(error), parent=self.window)
            return
        dialog, panel = self.dialog(photo.label)
        preview = ImageTk.PhotoImage(image, master=dialog)
        label = ttk.Label(panel, image=preview, style="Backdrop.TLabel")
        label.image = preview
        label.pack(fill="both", expand=True)
        ttk.Button(panel, text="Закрыть", command=dialog.destroy, style="Secondary.TButton").pack(anchor="e", pady=(8,0))
        self.show_dialog(dialog, width=image.width+32)
        dialog.bind("<Escape>", lambda event: dialog.destroy())

    def show_editor_settings(self):
        if self.editor_site is None:
            return
        site = self.editor_site
        draft = deepcopy(site.settings)
        dialog, panel = self.dialog("Настройки сайта")
        name = tk.StringVar(value=site.title)
        logo = tk.StringVar(value=str(site.logo or ""))
        favicon = tk.StringVar(value=str(site.favicon or ""))
        palette_names = {key: data["name"] for key, data in draft["PALETTES"].items()}
        palette = tk.StringVar(value=palette_names[site.theme])
        theme_key = lambda: next(key for key, label in palette_names.items() if label == palette.get())

        section, content = self.card(panel, "Содержание сайта")
        section.pack(fill="both", expand=True, pady=(0, 10))
        content.columnconfigure(1, weight=1)
        content.rowconfigure(1, weight=1)
        ttk.Label(content, text="Название сайта", style="Field.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=(0,7))
        field = ttk.Entry(content, textvariable=name, style="Form.TEntry")
        field.grid(row=0, column=1, columnspan=2, sticky="ew", pady=(0,7))
        self.install_text_editing(field)
        ttk.Label(content, text="Текст главной", style="Field.TLabel").grid(row=1, column=0, sticky="nw", padx=(0, 12), pady=4)
        description = tk.Text(content, height=7, width=55, wrap="word", borderwidth=0, highlightthickness=1,
                              highlightbackground=BORDER, highlightcolor=ACCENT, padx=10, pady=8,
                              font="TkDefaultFont", foreground=INK, undo=True)
        description.grid(row=1, column=1, sticky="nsew")
        description.insert("1.0", site.description)
        self.install_text_editing(description)
        scroll = ttk.Scrollbar(content, orient="vertical", command=description.yview, style="Form.Vertical.TScrollbar")
        scroll.grid(row=1, column=2, sticky="ns")
        description.configure(yscrollcommand=scroll.set)
        buttons = ttk.Frame(content, style="Card.TFrame")
        buttons.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(9,0))
        ttk.Button(buttons, text="Политика конфиденциальности…", style="Secondary.TButton",
                   command=lambda: self.show_policy(draft, dialog)).pack(side="right")
        ttk.Button(buttons, text="Текст баннера…", style="Secondary.TButton",
                   command=lambda: self.show_banner(draft, dialog)).pack(side="right", padx=(0,8))
        section, appearance = self.card(panel, "Оформление")
        section.pack(fill="x")
        appearance.columnconfigure((0,1), weight=1, uniform="edit-brand")
        for widget in (*self.brand_field(appearance, 0, "Логотип сайта", logo, "*.png *.jpg *.jpeg *.webp"),
                       *self.brand_field(appearance, 1, "Значок вкладки (favicon)", favicon, "*.png *.ico *.jpg *.jpeg")):
            if isinstance(widget, ttk.Entry):
                self.install_text_editing(widget)
        row = ttk.Frame(appearance, style="Card.TFrame")
        row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10,0))
        ttk.Label(row, text="Цветовая тема", style="Field.TLabel").pack(side="left", padx=(0,10))
        ttk.Combobox(row, textvariable=palette, values=list(palette_names.values()), state="readonly",
                     width=16, style="Form.TCombobox").pack(side="left")
        swatch = tk.Frame(row, width=30, height=30, highlightthickness=1, highlightbackground=BORDER, borderwidth=0)
        swatch.pack(side="left", padx=8)
        def color(*_):
            swatch.configure(background=draft["PALETTES"][theme_key()]["bg"])
        palette.trace_add("write", color)
        color()
        ttk.Button(row, text="Шрифты…", style="Secondary.TButton", command=lambda: self.show_fonts(draft, theme_key(), dialog)).pack(side="right")
        ttk.Button(row, text="Фото и страницы…", style="Secondary.TButton", command=lambda: self.show_image_settings(draft, dialog)).pack(side="right", padx=(0,8))
        ttk.Label(appearance, text="Большие фотографии сохраняются без изменений. При смене размера или качества миниатюры обновляются из них.",
                  style="Hint.TLabel", wraplength=760).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8,0))
        def save():
            if not name.get().strip():
                messagebox.showerror("Настройки сайта", "Введи название сайта.", parent=dialog)
                return
            site.title = name.get().strip()
            site.description = description.get("1.0", "end-1c")
            site.logo = Path(logo.get().strip()).expanduser() if logo.get().strip() else None
            site.favicon = Path(favicon.get().strip()).expanduser() if favicon.get().strip() else None
            site.theme = theme_key()
            site.settings = load_settings(draft)
            self.mark_editor_dirty()
            dialog.destroy()
        self.dialog_buttons(panel, dialog, save)
        self.show_dialog(dialog, width=900)

    def start_edit(self):
        if self.pending or self.editor_site is None:
            return
        output = self.edit_output.get().strip()
        if not output:
            self.progress_heading.configure(style="Error.TLabel")
            self.progress_title.set("Укажи папку результата.")
            self.edit_output_field.focus_set()
            return
        site = deepcopy(self.editor_site)
        self.launch_build(output, lambda report: build_edited(site, output, on_progress=report,
                                                               is_cancelled=self.stop_requested.is_set))

    def card(self, parent, title, padding=(16, 12)):
        """An uninterrupted border with the section heading entirely inside."""
        outer = tk.Frame(parent, background=CARD, borderwidth=0, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=BORDER)
        interior = ttk.Frame(outer, style="Card.TFrame", padding=padding)
        interior.pack(fill="both", expand=True)
        ttk.Label(interior, text=title, style="CardTitle.TLabel").pack(
            anchor="w", pady=(0, 5 if self.compact else 9))
        body = ttk.Frame(interior, style="Card.TFrame")
        body.pack(fill="both", expand=True)
        return outer, body

    def theme_key(self):
        return next(key for key, name in self.palette_names.items() if name == self.palette.get())

    def refresh_palette(self, *_):
        self.palette_swatch.configure(background=self.site_settings["PALETTES"][self.theme_key()]["bg"])

    def save_preferences(self):
        values = {key: value for key, value in self.site_settings.items() if key not in {"PALETTES", "FONT_PRESETS"}}
        payload = {"theme": self.theme_key(), "title": self.title.get(), "typography_defaults_updated": True, "image_defaults_updated": True, "album_thumb_defaults_updated": True,
                   "description": self.description.get("1.0", "end-1c"), "settings": values}
        try:
            self.preferences.parent.mkdir(parents=True, exist_ok=True)
            temp = self.preferences.with_suffix(".tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(self.preferences)
        except OSError as error:
            messagebox.showwarning("Настройки", "Не удалось сохранить настройки программы: " + str(error),
                                   parent=self.window)

    def dialog(self, title, parent=None):
        parent = parent or self.window
        dialog = tk.Toplevel(parent)
        dialog.withdraw()
        dialog.title(title)
        dialog.transient(parent)
        dialog.configure(background=BG)
        panel = ttk.Frame(dialog, padding=16, style="Backdrop.TFrame")
        panel.pack(fill="both", expand=True)
        return dialog, panel

    def show_dialog(self, dialog, width=720, height=None):
        dialog.update_idletasks()
        w = min(max(width, dialog.winfo_reqwidth()), dialog.winfo_screenwidth() - 48)
        h = min(max(height or 0, dialog.winfo_reqheight()), dialog.winfo_screenheight() - 90)
        dialog.minsize(min(dialog.winfo_reqwidth(), w), min(dialog.winfo_reqheight(), h))
        x = max(0, min(dialog.winfo_screenwidth() - w, self.window.winfo_rootx() + (self.window.winfo_width() - w) // 2))
        y = max(0, min(dialog.winfo_screenheight() - h - 40, self.window.winfo_rooty() + (self.window.winfo_height() - h) // 2))
        dialog.geometry(f"{w}x{h}+{x}+{y}")
        previous = self.window.grab_current()
        dialog.deiconify()
        dialog.grab_set()
        if previous is not None and previous != dialog:
            def restore_grab(event):
                if event.widget is dialog and previous.winfo_exists():
                    previous.grab_set()
            dialog.bind("<Destroy>", restore_grab, add="+")

    def dialog_buttons(self, panel, dialog, save):
        buttons = ttk.Frame(panel, style="Backdrop.TFrame")
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(buttons, text="Отмена", command=dialog.destroy, style="Secondary.TButton").pack(side="right")
        ttk.Button(buttons, text="Сохранить", command=save, style="Action.TButton").pack(side="right", padx=(0, 8))

    def show_text_editor(self, title, key, hint, height, settings=None, parent=None):
        creation = settings is None
        settings = self.site_settings if creation else settings
        dialog, panel = self.dialog(title, parent)
        section, card = self.card(panel, title)
        section.pack(fill="both", expand=True)
        card.columnconfigure(0, weight=1)
        card.rowconfigure(1, weight=1)
        ttk.Label(card, text=hint, style="Hint.TLabel", wraplength=660).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 9))
        field = tk.Text(card, height=height, width=65, wrap="word", undo=True, font="TkDefaultFont",
                        highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                        borderwidth=0, padx=10, pady=8, foreground=INK)
        field.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(card, orient="vertical", command=field.yview, style="Form.Vertical.TScrollbar")
        scroll.grid(row=1, column=1, sticky="ns")
        field.configure(yscrollcommand=scroll.set)
        field.insert("1.0", settings[key])
        self.install_text_editing(field)

        def save():
            value = field.get("1.0", "end-1c").strip()
            if not value:
                messagebox.showerror(title, "Текст не должен быть пустым.", parent=dialog)
                return
            settings[key] = value
            if creation:
                self.save_preferences()
            dialog.destroy()

        self.dialog_buttons(panel, dialog, save)
        self.show_dialog(dialog, width=760)
        field.focus_set()

    def show_banner(self, settings=None, parent=None):
        self.show_text_editor("Текст баннера", "BANNER_TEXT",
                              "Этот текст посетитель увидит перед выбором согласия.", 8, settings, parent)

    def show_policy(self, settings=None, parent=None):
        self.show_text_editor("Политика конфиденциальности", "PRIVACY_TEXT",
                              "Заполни фактические данные своего сайта перед публикацией. Текст будет на отдельной странице сайта.", 20, settings, parent)

    def show_fonts(self, settings=None, theme=None, parent=None):
        creation = settings is None
        settings = self.site_settings if creation else settings
        theme = theme or self.theme_key()
        dialog, panel = self.dialog("Шрифты сайта", parent)
        section, card = self.card(panel, "Шрифты и цвета текста")
        section.pack(fill="both", expand=True)
        card.columnconfigure(1, weight=1)
        for col, label in enumerate(("Элемент", "Шрифт", "Размер, px", "Цвет")):
            ttk.Label(card, text=label, style="Field.TLabel").grid(row=0, column=col, sticky="w", padx=5, pady=(0, 8))
        choices = settings["FONT_PRESETS"]
        rows = {}
        for row, (key, label) in enumerate((("TITLE","Заголовок"), ("MENU","Меню"),
                                           ("SUBMENU","Подменю"), ("MAIN_TEXT","Основной текст")), 1):
            values = dict(choices)
            current = settings[key+"_FONT_FAMILY"]
            name = next((name for name, value in values.items() if value == current), None)
            if name is None:
                name = current
                values[name] = current
            family = tk.StringVar(value=name)
            size = tk.StringVar(value=str(settings[key+"_FONT_SIZE_PX"]))
            color = tk.StringVar(value=settings[key+"_FONT_COLOR"] or "")
            ttk.Label(card, text=label, style="Field.TLabel").grid(row=row, column=0, sticky="w", padx=5, pady=8)
            ttk.Combobox(card, values=list(values), textvariable=family, state="readonly", width=20, style="Form.TCombobox").grid(row=row, column=1, sticky="ew", padx=5, pady=4)
            spin = ttk.Spinbox(card, from_=8, to=100, textvariable=size, width=6, style="Form.TSpinbox")
            spin.grid(row=row, column=2, sticky="w", padx=5, pady=4)
            self.install_text_editing(spin)
            group = ttk.Frame(card, style="Card.TFrame")
            group.grid(row=row, column=3, sticky="ew", padx=5, pady=4)
            color_key = {"MAIN_TEXT": "muted", "MENU": "accent", "SUBMENU": "accent"}.get(key, "text")
            default_color = settings["PALETTES"][theme][color_key]
            swatch = tk.Frame(group, width=23, height=23, highlightbackground=BORDER, highlightthickness=1)
            swatch.pack(side="left", padx=(0, 5))
            def update(*_, c=color, box=swatch, fallback=default_color):
                box.configure(background=c.get() or fallback)
            color.trace_add("write", update)
            update()
            def pick(c=color, fallback=default_color):
                chosen = colorchooser.askcolor(color=c.get() or fallback, parent=dialog, title="Цвет текста")[1]
                if chosen:
                    c.set(chosen)
            ttk.Button(group, text="Выбрать…", command=pick, style="Secondary.TButton").pack(side="left", padx=(0, 5))
            ttk.Button(group, text="По теме", command=lambda c=color: c.set(""), style="Secondary.TButton").pack(side="left")
            rows[key] = family, size, color, values
        ttk.Label(card, text="Merriweather и Roboto загружаются только после согласия посетителя. Остальные шрифты — системные.",
                  style="Hint.TLabel", wraplength=660).grid(row=5, column=0, columnspan=4, sticky="w", padx=5, pady=(10, 0))

        def save():
            try:
                changes = {}
                for key, (family, size, color, values) in rows.items():
                    changes.update({key+"_FONT_FAMILY":values[family.get()], key+"_FONT_SIZE_PX":int(size.get()),
                                    key+"_FONT_COLOR":color.get() or None})
                updated = load_settings({**settings, **changes})
                settings.clear()
                settings.update(updated)
            except (ValueError, KeyError) as error:
                messagebox.showerror("Шрифты сайта", str(error), parent=dialog)
                return
            if creation:
                self.save_preferences()
            dialog.destroy()
        self.dialog_buttons(panel, dialog, save)
        self.show_dialog(dialog, width=790)

    def show_image_settings(self, settings=None, parent=None):
        creation = settings is None
        settings = self.site_settings if creation else settings
        dialog, panel = self.dialog("Фото и страницы", parent)
        values = {}
        def number_pair(card, row, label, key):
            ttk.Label(card, text=label, style="Field.TLabel").grid(row=row, column=0, sticky="w", padx=5, pady=6)
            a, b = [tk.StringVar(value=str(n)) for n in settings[key]]
            ttk.Label(card, text="×", style="Field.TLabel").grid(row=row, column=2)
            for column, var in ((1,a),(3,b)):
                entry = ttk.Entry(card, textvariable=var, width=8, style="Form.TEntry")
                entry.grid(row=row, column=column, padx=5, pady=3)
                self.install_text_editing(entry)
            values[key] = (a,b)
        def number(card, row, label, key):
            ttk.Label(card, text=label, style="Field.TLabel").grid(row=row, column=0, sticky="w", padx=5, pady=6)
            v = tk.StringVar(value="" if settings[key] is None else str(settings[key]))
            entry = ttk.Entry(card, textvariable=v, width=8, style="Form.TEntry")
            entry.grid(row=row, column=1, sticky="w", padx=5, pady=3)
            self.install_text_editing(entry)
            values[key] = v
        section, images = self.card(panel, "Изображения")
        section.pack(fill="x", pady=(0, 10))
        images.columnconfigure(0, weight=1)
        number_pair(images, 0, "Миниатюры, px", "THUMB_SIZE")
        number_pair(images, 1, "Миниатюры главной, px", "MAIN_THUMB_SIZE")
        number(images, 2, "Качество миниатюр, %", "THUMB_QUALITY")
        number(images, 3, "Качество миниатюр главной, %", "MAIN_THUMB_QUALITY")
        number(images, 4, "Качество больших фото, %", "FULL_QUALITY")
        number(images, 5, "Длинная сторона большого фото, px (0 — исходная)", "FULL_LONG_SIDE_PX")
        crop = tk.BooleanVar(value=settings["FULL_CROP"])
        ttk.Checkbutton(images, text="Кадрировать большие фото", variable=crop, style="Form.TCheckbutton").grid(row=6, column=0, sticky="w", padx=5, pady=5)
        section, pages = self.card(panel, "Страницы и подборка")
        section.pack(fill="x")
        pages.columnconfigure(0, weight=1)
        number(pages, 0, "Столбцов на странице", "COLUMNS")
        number(pages, 1, "Строк на странице", "ROWS")
        number(pages, 2, "Фото на странице (пусто — по строкам и столбцам)", "PER_PAGE")
        number(pages, 3, "Фото в подборке главной", "MAIN_COUNT")
        number(pages, 4, "Ширина меню, px", "SUBMENU_MIN_WIDTH_PX")
        # Match the input columns in both groups, including the reserved second dimension.
        dialog.update_idletasks()
        for column in (1, 2, 3):
            width = max((widget.winfo_reqwidth() + 10 for widget in images.grid_slaves(column=column)), default=0)
            for block in (images, pages):
                block.columnconfigure(column, minsize=width)
        def save():
            try:
                changes = {"FULL_CROP":crop.get()}
                for key, var in values.items():
                    changes[key] = [int(x.get()) for x in var] if isinstance(var, tuple) else (None if key=="PER_PAGE" and not var.get().strip() else int(var.get()))
                updated = load_settings({**settings, **changes})
                settings.clear()
                settings.update(updated)
            except ValueError as error:
                messagebox.showerror("Фото и страницы", str(error), parent=dialog)
                return
            if creation:
                self.save_preferences()
            dialog.destroy()
        self.dialog_buttons(panel, dialog, save)
        self.show_dialog(dialog, width=700)

    def install_text_editing(self, widget):
        actions = {65: "<<SelectAll>>", 67: "<<Copy>>",
                   86: "<<Paste>>", 88: "<<Cut>>"}
        menu = tk.Menu(widget, tearoff=False)

        def perform(action):
            if str(widget.cget("state")) != "disabled":
                widget.event_generate(action)

        for label, action, shortcut in (
            ("Вырезать", "<<Cut>>", "Ctrl+X"),
            ("Копировать", "<<Copy>>", "Ctrl+C"),
            ("Вставить", "<<Paste>>", "Ctrl+V"),
            ("Выделить всё", "<<SelectAll>>", "Ctrl+A"),
        ):
            menu.add_command(label=label, accelerator=shortcut,
                             command=lambda a=action: perform(a))

        def popup(event):
            if str(widget.cget("state")) == "disabled":
                return "break"
            widget.focus_set()
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"

        def shortcut(event):
            if event.state & (0x0001 | 0x20000):
                return
            action = actions.get(event.keycode)
            if action:
                perform(action)
                return "break"

        widget.bind("<Button-3>", popup, add="+")
        if widget.tk.call("tk", "windowingsystem") == "win32":
            widget.bind("<Control-KeyPress>", shortcut, add="+")
    
    
    def setup_styles(self):
        default = font.nametofont("TkDefaultFont")
        families = {name.casefold(): name for name in font.families()}
        family = next((families[name] for name in ("segoe ui", "dejavu sans", "arial")
                       if name in families), default.cget("family"))
        default.configure(family=family, size=9 if self.compact else 10)
        family = default.cget("family")
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure("Backdrop.TFrame", background=BG)
        style.configure("Backdrop.TLabel", background=BG, foreground=INK)
        for name, background, foreground in (("Mode.Active", ACCENT, "#ffffff"), ("Mode.Inactive", CARD, INK)):
            style.configure(name+".TButton", background=background, foreground=foreground,
                            bordercolor=BORDER, focuscolor=foreground, padding=(12, 4 if self.compact else 6),
                            font=(family, 10, "bold"))
            style.map(name+".TButton", background=[("disabled", BG), ("active", "#35628e" if name.endswith("Active") else SOFT)],
                      foreground=[("disabled", MUTED)])
        style.configure("Album.Treeview", background=CARD, fieldbackground=CARD, foreground=INK,
                        rowheight=27, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, relief="flat", font=(family, 10))
        style.configure("Pictures.Treeview", background=CARD, fieldbackground=CARD, foreground=INK,
                        rowheight=70, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, relief="flat", font=(family, 10))
        for name in ("Album.Treeview", "Pictures.Treeview"):
            style.map(name, background=[("selected", SOFT)], foreground=[("selected", ACCENT)])
        style.configure("Pictures.Treeview.Heading", background=BG, foreground=INK, bordercolor=BORDER,
                        lightcolor=BG, darkcolor=BG, relief="flat", font=(family, 10, "bold"))
        style.configure("Card.TFrame", background=CARD, bordercolor=BORDER, relief="flat")
        for name, background, foreground, size, weight in (
            ("PageTitle", BG, INK, 22, "bold"), ("PageHint", BG, MUTED, 10, "normal"),
            ("CardTitle", CARD, ACCENT, 11, "bold"),
            ("Field", CARD, INK, 10, "bold"), ("Hint", CARD, MUTED, 9, "normal"),
            ("Good", CARD, GREEN, 10, "bold"), ("Error", CARD, ERROR, 10, "bold")
        ):
            style.configure(name + ".TLabel", background=background, foreground=foreground,
                            font=(family, (18 if name == "PageTitle" else max(9, size-1)) if self.compact else size, weight))
        for name, bg, fg, active in (("Action", ACCENT, "#ffffff", "#35628e"),
                                     ("Secondary", CARD, INK, SOFT)):
            style.configure(name + ".TButton", background=bg, foreground=fg, bordercolor=BORDER,
                            focuscolor=fg, padding=(12, 4 if self.compact else 7), font=(family, 9 if self.compact else 10, "bold"))
            style.map(name + ".TButton", background=[("disabled", BG), ("active", active)],
                      foreground=[("disabled", "#526277")])
        style.configure("Palette.TRadiobutton", background=CARD, foreground=INK,
                        indicatorcolor=CARD, focuscolor=ACCENT)
        style.map("Palette.TRadiobutton", indicatorcolor=[("selected", ACCENT)])
        style.configure("Form.TEntry", padding=(6, 3 if self.compact else 4), fieldbackground=CARD,
                        foreground=INK, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        style.map("Form.TEntry", bordercolor=[("focus", ACCENT)],
                  fieldbackground=[("readonly", CARD), ("disabled", BG)])
        for element in ("TCombobox", "TSpinbox"):
            style.configure("Form."+element, padding=(6, 3 if self.compact else 4), fieldbackground=CARD, background=CARD,
                            foreground=INK, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
            style.map("Form."+element, fieldbackground=[("readonly", CARD), ("disabled", BG)],
                      foreground=[("disabled", MUTED)], bordercolor=[("focus", ACCENT)])
        style.configure("Form.TCombobox", selectbackground=CARD, selectforeground=INK, arrowcolor=INK)
        style.map("Form.TCombobox", selectbackground=[("readonly", CARD)],
                  selectforeground=[("readonly", INK)])
        style.configure("Form.Vertical.TScrollbar", background="#e2e8ef", troughcolor="#f4f6f8",
                        bordercolor=BORDER, lightcolor="#e2e8ef", darkcolor="#e2e8ef", arrowcolor=MUTED)
        style.configure("Form.TCheckbutton", background=CARD, foreground=INK, focuscolor=ACCENT)
        style.configure("Build.Horizontal.TProgressbar", background=ACCENT,
                        troughcolor=SOFT, bordercolor=SOFT, lightcolor=ACCENT, darkcolor=ACCENT,
                        thickness=8)

    def path_row(self, parent, row, variable, choose, label, column=0):
        wrap = ttk.Frame(parent, style="Card.TFrame")
        wrap.grid(row=row, column=column, sticky="ew", pady=(0, 4 if self.compact else 7), padx=(8,0) if column else (0,0))
        wrap.columnconfigure(0, weight=1)
        options = {"textvariable": label} if isinstance(label, tk.Variable) else {"text": label}
        ttk.Label(wrap, **options, style="Field.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 3))
        field = ttk.Entry(wrap, textvariable=variable, style="Form.TEntry")
        field.grid(row=1, column=0, sticky="nsew")
        button = ttk.Button(wrap, text="Выбрать…", command=choose, style="Secondary.TButton")
        button.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        return field, button

    def brand_field(self, parent, column, label, variable, extensions):
        group = ttk.Frame(parent, style="Card.TFrame")
        group.grid(row=0, column=column, sticky="ew", padx=(0, 5) if column == 0 else (5, 0))
        group.columnconfigure(0, weight=1)
        ttk.Label(group, text=label, style="Field.TLabel").grid(row=0, column=0, columnspan=2,
                                                              sticky="w", pady=(0, 3))
        field = ttk.Entry(group, textvariable=variable, style="Form.TEntry", width=13)
        field.grid(row=1, column=0, sticky="nsew")
        def choose():
            path = filedialog.askopenfilename(parent=group.winfo_toplevel(), title=label,
                                              filetypes=[("Поддерживаемые изображения", extensions)])
            if path:
                variable.set(path)
                field.xview_moveto(1)
        button = ttk.Button(group, text="Выбрать…", command=choose, style="Secondary.TButton")
        button.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        return field, button

    def choose_source(self):
        path = filedialog.askdirectory(title="Папка с фотографиями", parent=self.window)
        if path:
            self.source.set(path)

    def choose_destination(self):
        path = filedialog.askdirectory(title="Куда сохранить? Выбери папку для результата",
                                        parent=self.window)
        if path:
            stem = Path(self.source.get().strip()).name or "gallery"
            self.suggested_output = str(choose_result(Path(path), stem))
            self.output.set(self.suggested_output)

    def suggest_destination(self, *_):
        raw = self.source.get().strip()
        folder = Path(raw)
        if raw and folder.is_absolute() and folder.name and (not self.output.get() or self.output.get() == self.suggested_output):
            self.suggested_output = str(choose_result(folder.parent, folder.name))
            self.output.set(self.suggested_output)

    def update_controls(self):
        for widget in (*self.path_fields, *self.brand_fields, self.title_field,
                       self.banner_button, self.policy_button, self.font_button, self.image_button):
            widget.configure(state="disabled" if self.pending else "normal")
        self.palette_box.configure(state="disabled" if self.pending else "readonly")
        self.description.configure(state="disabled" if self.pending else "normal")
        can_build = not self.pending and (self.mode == "create" or self.editor_site is not None)
        self.run_button.configure(state="normal" if can_build else "disabled")
        self.run_button.configure(text="Собрать сайт" if self.mode == "create" else "Сохранить изменённый сайт")
        for index, mode in enumerate(("create", "edit")):
            self.notebook.tab(index, state="disabled" if self.pending and mode != self.mode else "normal")
        self.update_editor_controls()
        self.open_button.configure(state="normal" if self.last_site and not self.pending else "disabled")
        if self.pending and not self.cancel_button.winfo_manager():
            self.cancel_button.pack(side="right")
        if not self.pending:
            self.cancel_button.pack_forget()
        self.cancel_button.configure(state="disabled" if self.stop_requested.is_set() else "normal")

    def set_bar(self, value=None):
        if value is None:
            if not self.indeterminate:
                self.bar.configure(mode="indeterminate", value=0)
                self.bar.start(14)
                self.indeterminate = True
            self.percent.set("")
        else:
            if self.indeterminate:
                self.bar.stop()
                self.bar.configure(mode="determinate")
                self.indeterminate = False
            self.bar.configure(value=value)
            self.percent.set("")

    def render_progress(self, progress):
        if self.stop_requested.is_set():
            return
        phase, text = PHASES[progress.step]
        self.progress_title.set(f"Этап {phase} из 4  ·  {text}")
        self.progress_heading.configure(style="Field.TLabel")
        if progress.step == "inspect":
            extra = "Проверенные файлы и папки: " + str(progress.done) if progress.done else "Ищем файлы для сборки."
        elif progress.step == "photos":
            extra = f"Фотографии: {progress.done} из {progress.total}"
        elif progress.step == "pages":
            extra = f"Страницы: {progress.done} из {progress.total}"
        else:
            extra = "Переносим готовый сайт в папку результата."
        self.progress_detail.set(extra)
        self.recent_file.set(("Текущий файл: " + progress.detail[-58:]) if progress.detail else "")
        if progress.total is None:
            self.set_bar()
        else:
            if progress.total:
                percentage = min(100, (100 * progress.done) // progress.total)
            else:
                percentage = 100
            self.set_bar(percentage)
            self.percent.set(f"{percentage} %")

    def start(self):
        if self.pending:
            return
        if self.mode == "edit":
            self.start_edit()
            return
        source, output = self.source.get().strip(), self.output.get().strip()
        name = self.title.get().strip()
        for message, focus, invalid in (
            ("Выбери исходную папку.", self.path_fields[0], not source),
            ("Укажи папку для готового сайта.", self.path_fields[2], not output),
            ("Введи название сайта.", self.title_field, not name)
        ):
            if invalid:
                self.progress_heading.configure(style="Error.TLabel")
                self.progress_title.set(message)
                self.progress_detail.set("Сборка ещё не началась.")
                self.recent_file.set("")
                self.set_bar(0)
                focus.focus_set()
                return
        description = self.description.get("1.0", "end-1c")
        logo = self.logo.get().strip()
        favicon = self.favicon.get().strip()
        theme = self.theme_key()
        self.save_preferences()
        settings = deepcopy(self.site_settings)
        self.launch_build(output, lambda report: build(source, output, theme, name, description,
            on_progress=report, is_cancelled=self.stop_requested.is_set, logo=logo, favicon=favicon, settings=settings))

    def launch_build(self, output, work):
        self.last_site = None
        self.last_by_mode[self.mode] = None
        self.stop_requested.clear()
        self.pending = True
        self.update_controls()
        self.progress_heading.configure(style="Field.TLabel")
        self.progress_title.set("Этап 1 из 4  ·  Проверяем исходную папку")
        self.progress_detail.set("Ищем файлы для сборки.")
        self.recent_file.set("")
        self.set_bar()

        def run():
            last_step, last_time = None, 0.0

            def report(progress):
                nonlocal last_step, last_time
                now = time.monotonic()
                if progress.step != last_step or now - last_time >= 0.075:
                    self.events.put(("progress", progress))
                    last_step, last_time = progress.step, now

            try:
                count = work(report)
            except BuildCancelled:
                self.events.put(("cancelled", None))
            except Exception as error:
                self.events.put(("error", str(error)))
            else:
                self.events.put(("done", (Path(output).expanduser().resolve() / "index.html", count)))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        latest = None
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                latest = payload
            else:
                latest = None
                self.finish(kind, payload)
        if latest:
            self.render_progress(latest)
        self.poll_token = self.window.after(50, self.poll)

    def finish(self, kind, payload):
        self.pending = False
        self.stop_requested.clear()
        self.recent_file.set("")
        if kind == "done":
            self.last_site, pages = payload
            self.last_by_mode[self.mode] = self.last_site
            if self.mode == "edit":
                self.editor_dirty = False
            self.progress_heading.configure(style="Good.TLabel")
            self.progress_title.set("Сайт готов")
            self.progress_detail.set(f"Страниц: {pages}. Нажми «Открыть в браузере», чтобы проверить результат.")
            self.set_bar(100)
            self.percent.set("100 %")
        else:
            self.set_bar(0)
            if kind == "cancelled":
                self.progress_heading.configure(style="Field.TLabel")
                self.progress_title.set("Сборка остановлена")
                self.progress_detail.set("Исходники на месте. Папка результата не создана.")
            else:
                self.progress_heading.configure(style="Error.TLabel")
                self.progress_title.set("Не удалось собрать сайт")
                self.progress_detail.set(payload)
        self.update_controls()

    def cancel(self):
        if self.pending and not self.stop_requested.is_set():
            self.stop_requested.set()
            self.cancel_button.configure(state="disabled")
            self.progress_title.set("Останавливаем сборку")
            self.progress_detail.set("Дожидаемся окончания текущей операции.")

    def close(self):
        if not self.pending:
            if self.editor_dirty and not messagebox.askyesno("Несохранённые изменения", "Закрыть без сохранения изменений сайта?", parent=self.window):
                return
            self.save_preferences()
            if self.editor_preview_after is not None:
                self.window.after_cancel(self.editor_preview_after)
            self.window.after_cancel(self.poll_token)
            self.window.destroy()
        elif messagebox.askyesno("Сборка ещё идёт", "Остановить сборку? После остановки окно можно закрыть.",
                                  parent=self.window):
            self.cancel()

    def show_about(self):
        dialog = tk.Toplevel(self.window)
        dialog.withdraw()
        dialog.title("О программе")
        dialog.transient(self.window)
        dialog.resizable(False, False)
        content = ttk.Frame(dialog, padding=(24, 20), style="Card.TFrame")
        content.pack(fill="both", expand=True)
        family = font.nametofont("TkDefaultFont").cget("family")
        ttk.Label(content, text=APP_INFO["name"], style="Field.TLabel",
                  font=(family, 14, "bold")).pack(pady=(0, 8))
        for text in (f'Версия {APP_INFO["version"]}', APP_INFO["copyright"],
                     f'Лицензия {APP_INFO["license"]}'):
            ttk.Label(content, text=text, style="Hint.TLabel").pack(pady=3)

        buttons = ttk.Frame(content, style="Card.TFrame")
        buttons.pack(pady=(16, 0))
        ttk.Button(buttons, text="GitHub", width=12, style="Secondary.TButton",
                   command=lambda: webbrowser.open(APP_INFO["repository"])).pack(side="left", padx=5)
        ttk.Button(buttons, text="Закрыть", width=12, style="Secondary.TButton",
                   command=dialog.destroy).pack(side="left", padx=5)

        dialog.update_idletasks()
        w = max(360, dialog.winfo_reqwidth())
        h = dialog.winfo_reqheight()
        x = max(0, min(dialog.winfo_screenwidth() - w, self.window.winfo_rootx() + (self.window.winfo_width() - w) // 2))
        y = max(0, min(dialog.winfo_screenheight() - h - 40, self.window.winfo_rooty() + (self.window.winfo_height() - h) // 2))
        dialog.geometry(f"{w}x{h}+{x}+{y}")
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.deiconify()
        dialog.focus_set()

    def open_result(self):
        if self.last_site:
            try:
                opened = webbrowser.open(self.last_site.as_uri())
            except OSError:
                opened = False
            if not opened:
                self.progress_detail.set(f"Браузер не открылся. Открой файл: {self.last_site}")


def main():
    window = tk.Tk()
    try:
        GalleryWindow(window)
    except (OSError, ValueError) as error:
        messagebox.showerror("Настройки конструктора", str(error), parent=window)
        window.destroy()
        return
    window.mainloop()


if __name__ == "__main__":
    main()
