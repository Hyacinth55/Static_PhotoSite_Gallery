"""Desktop window for creating and restyling a photo site."""
import queue
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from builder import BuildCancelled, THEMES, build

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
    "copy": (2, "Копируем файлы сайта"),
    "pages": (3, "Оформляем страницы"),
    "finish": (4, "Сохраняем готовый сайт"),
}


def choose_result(parent, stem):
    candidate = parent / (stem + "-site")
    i = 2
    while candidate.exists():
        candidate = parent / f"{stem}-site-{i}"
        i += 1
    return candidate


def human_bytes(size):
    for amount, unit in ((1024 ** 3, "ГБ"), (1024 ** 2, "МБ"), (1024, "КБ")):
        if size >= amount:
            return f"{size / amount:.1f}".replace(".", ",") + " " + unit
    return f"{size} Б"


class GalleryWindow:
    def __init__(self, window):
        self.window = window
        self.events = queue.Queue()
        self.stop_requested = threading.Event()
        self.pending = False
        self.last_site = None
        self.indeterminate = False
        self.suggested_output = ""
        self.mode = tk.StringVar(value="new")
        self.source = tk.StringVar()
        self.output = tk.StringVar()
        self.title = tk.StringVar()
        self.logo = tk.StringVar()
        self.favicon = tk.StringVar()
        self.palette = tk.StringVar(value=THEMES["slate"])
        self.mode_hint = tk.StringVar()
        self.source_label = tk.StringVar()
        self.progress_title = tk.StringVar(value="Сборка не началась")
        self.progress_detail = tk.StringVar(value="Выбери исходную папку и место для результата.")
        self.recent_file = tk.StringVar()
        self.percent = tk.StringVar()

        window.title("Конструктор фотосайтов")
        window.configure(background=BG)
        self.setup_styles()
        outer = ttk.Frame(window, style="Backdrop.TFrame", padding=(24, 16))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        ttk.Label(outer, text="Конструктор фотосайтов", style="PageTitle.TLabel").grid(sticky="w")
        ttk.Label(outer, text="Сайт сохраняется на компьютере. Исходники остаются на месте.",
                  style="PageHint.TLabel").grid(sticky="w", pady=(3, 10))

        form = ttk.Frame(outer, padding=(16, 11), style="Card.TFrame")
        form.grid(row=2, sticky="nsew")
        form.columnconfigure(0, weight=1)
        modes = ttk.Frame(form, style="Card.TFrame")
        modes.grid(row=0, sticky="ew")
        modes.columnconfigure((0, 1), weight=1, uniform="mode")
        self.mode_buttons = []
        for i, (value, label) in enumerate((("new", "Создать из фотографий"),
                                           ("restyle", "Переоформить готовый сайт"))):
            radio = ttk.Radiobutton(modes, text=label, variable=self.mode, value=value,
                                    style="Mode.TRadiobutton")
            radio.grid(row=0, column=i, sticky="ew", padx=(0, 5) if i == 0 else (5, 0))
            self.mode_buttons.append(radio)
        ttk.Label(form, textvariable=self.mode_hint, style="Hint.TLabel").grid(row=1, sticky="w", pady=(6, 8))
        self.path_fields = []
        self.path_fields.extend(self.path_row(form, 2, self.source, self.choose_source, self.source_label))
        self.path_fields.extend(self.path_row(form, 3, self.output, self.choose_destination, "Папка результата"))

        self.new_fields = ttk.Frame(form, style="Card.TFrame")
        self.new_fields.grid(row=4, sticky="new", pady=(3, 0))
        self.new_fields.columnconfigure(1, weight=1)
        ttk.Label(self.new_fields, text="Название сайта", style="Field.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 14))
        self.title_field = ttk.Entry(self.new_fields, textvariable=self.title, style="Form.TEntry")
        self.title_field.grid(row=0, column=1, sticky="ew", pady=(0, 5))
        ttk.Label(self.new_fields, text="Текст главной", style="Field.TLabel").grid(row=1, column=0, sticky="nw", padx=(0, 14), pady=4)
        self.description = tk.Text(self.new_fields, height=2, width=30, wrap="word", borderwidth=0,
                                   highlightthickness=1, highlightbackground=BORDER,
                                   highlightcolor=ACCENT, padx=8, pady=4, undo=True,
                                   font="TkDefaultFont", foreground=INK)
        self.description.grid(row=1, column=1, sticky="ew")
        branding = ttk.Frame(self.new_fields, style="Card.TFrame")
        branding.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 1))
        branding.columnconfigure((0, 1), weight=1, uniform="branding")
        self.brand_fields = []
        self.brand_fields.extend(self.brand_field(branding, 0, "Логотип сайта", self.logo,
                                                   "*.png *.jpg *.jpeg *.webp"))
        self.brand_fields.extend(self.brand_field(branding, 1, "Значок вкладки (favicon)", self.favicon,
                                                   "*.png *.ico *.jpg *.jpeg"))
        palettes = ttk.Frame(form, style="Card.TFrame")
        palettes.grid(row=5, sticky="ew", pady=(8, 0))
        ttk.Label(palettes, text="Палитра", style="Field.TLabel").pack(side="left", padx=(0, 12))
        self.palette_buttons = []
        for key, name in THEMES.items():
            swatch = "#34597f" if key == "slate" else "#5b6d48"
            tk.Frame(palettes, background=swatch, width=9, height=9).pack(side="left", padx=(5, 0))
            option = ttk.Radiobutton(palettes, text=name, value=name, variable=self.palette,
                                     style="Palette.TRadiobutton")
            option.pack(side="left", padx=(3, 10))
            self.palette_buttons.append(option)

        progress = ttk.Frame(outer, padding=(16, 10), style="Card.TFrame")
        progress.grid(row=3, sticky="ew", pady=(9, 0))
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
        ttk.Label(progress, textvariable=self.recent_file, style="Hint.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="w")
        buttons = ttk.Frame(outer, style="Backdrop.TFrame")
        buttons.grid(row=4, sticky="ew", pady=(10, 0))
        self.run_button = ttk.Button(buttons, text="Собрать сайт", command=self.start, style="Action.TButton")
        self.run_button.pack(side="left")
        self.open_button = ttk.Button(buttons, text="Открыть в браузере", command=self.open_result,
                                      style="Secondary.TButton")
        self.open_button.pack(side="left", padx=8)
        self.cancel_button = ttk.Button(buttons, text="Остановить", command=self.cancel, style="Secondary.TButton")
        self.mode.trace_add("write", self.refresh_mode)
        self.source.trace_add("write", self.suggest_destination)
        self.refresh_mode()
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.update_idletasks()
        req_width = max(630, outer.winfo_reqwidth())
        req_height = outer.winfo_reqheight()
        window.minsize(req_width, req_height)
        window.geometry(f"{max(740, req_width)}x{req_height + 12}")
        window.after(50, self.poll)

    def setup_styles(self):
        default = font.nametofont("TkDefaultFont")
        families = {name.casefold(): name for name in font.families()}
        family = next((families[name] for name in ("segoe ui", "dejavu sans", "arial")
                       if name in families), default.cget("family"))
        default.configure(family=family, size=10)
        family = default.cget("family")
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure("Backdrop.TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD, bordercolor=BORDER, relief="flat")
        for name, background, foreground, size, weight in (
            ("PageTitle", BG, INK, 22, "bold"), ("PageHint", BG, MUTED, 10, "normal"),
            ("Field", CARD, INK, 10, "bold"), ("Hint", CARD, MUTED, 9, "normal"),
            ("Good", CARD, GREEN, 10, "bold"), ("Error", CARD, ERROR, 10, "bold")
        ):
            style.configure(name + ".TLabel", background=background, foreground=foreground,
                            font=(family, size, weight))
        for name, bg, fg, active in (("Action", ACCENT, "#ffffff", "#35628e"),
                                     ("Secondary", CARD, INK, SOFT)):
            style.configure(name + ".TButton", background=bg, foreground=fg, bordercolor=BORDER,
                            focuscolor=fg, padding=(12, 7), font=(family, 10, "bold"))
            style.map(name + ".TButton", background=[("disabled", BG), ("active", active)],
                      foreground=[("disabled", "#526277")])
        style.configure("Mode.TRadiobutton", padding=(9, 6), font=(family, 10, "bold"),
                        background="#f7f9fb", foreground=INK, indicatorcolor=CARD, focuscolor=ACCENT)
        style.map("Mode.TRadiobutton", background=[("selected", SOFT), ("active", "#f0f5fa")],
                  indicatorcolor=[("selected", ACCENT)])
        style.configure("Palette.TRadiobutton", background=CARD, foreground=INK,
                        indicatorcolor=CARD, focuscolor=ACCENT)
        style.map("Palette.TRadiobutton", indicatorcolor=[("selected", ACCENT)])
        style.configure("Form.TEntry", padding=(6, 4), fieldbackground=CARD,
                        foreground=INK, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        style.map("Form.TEntry", bordercolor=[("focus", ACCENT)])
        style.configure("Build.Horizontal.TProgressbar", background=ACCENT,
                        troughcolor=SOFT, bordercolor=SOFT, lightcolor=ACCENT, darkcolor=ACCENT,
                        thickness=8)

    def path_row(self, parent, row, variable, choose, label):
        wrap = ttk.Frame(parent, style="Card.TFrame")
        wrap.grid(row=row, sticky="ew", pady=(0, 7))
        wrap.columnconfigure(0, weight=1)
        options = {"textvariable": label} if isinstance(label, tk.Variable) else {"text": label}
        ttk.Label(wrap, **options, style="Field.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 3))
        field = ttk.Entry(wrap, textvariable=variable, style="Form.TEntry")
        field.grid(row=1, column=0, sticky="ew")
        button = ttk.Button(wrap, text="Выбрать…", command=choose, style="Secondary.TButton")
        button.grid(row=1, column=1, padx=(7, 0))
        return field, button

    def brand_field(self, parent, column, label, variable, extensions):
        group = ttk.Frame(parent, style="Card.TFrame")
        group.grid(row=0, column=column, sticky="ew", padx=(0, 5) if column == 0 else (5, 0))
        group.columnconfigure(0, weight=1)
        ttk.Label(group, text=label, style="Field.TLabel").grid(row=0, column=0, columnspan=2,
                                                              sticky="w", pady=(0, 3))
        field = ttk.Entry(group, textvariable=variable, style="Form.TEntry", width=13)
        field.grid(row=1, column=0, sticky="ew")
        def choose():
            path = filedialog.askopenfilename(parent=self.window, title=label,
                                              filetypes=[("Поддерживаемые изображения", extensions)])
            if path:
                variable.set(path)
                field.xview_moveto(1)
        button = ttk.Button(group, text="Выбрать…", command=choose, style="Secondary.TButton")
        button.grid(row=1, column=1, padx=(6, 0))
        return field, button

    def choose_source(self):
        path = filedialog.askdirectory(title=self.source_label.get(), parent=self.window)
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

    def refresh_mode(self, *_):
        if self.mode.get() == "new":
            self.source_label.set("Папка с фотографиями")
            self.mode_hint.set("Подпапки с фотографиями станут альбомами нового сайта.")
            self.new_fields.grid()
        else:
            self.source_label.set("Папка готового сайта")
            self.mode_hint.set("Текст, фотографии и адреса страниц берутся из исходного сайта.")
            self.new_fields.grid_remove()
        self.update_controls()

    def update_controls(self):
        for widget in (*self.path_fields, *self.mode_buttons, *self.palette_buttons, *self.brand_fields, self.title_field):
            widget.configure(state="disabled" if self.pending else "normal")
        self.description.configure(state="disabled" if self.pending else "normal")
        self.run_button.configure(state="disabled" if self.pending else "normal")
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
        elif progress.step == "copy":
            extra = f"Файлы: {progress.files_done} из {progress.files_total}. Скопировано: {human_bytes(progress.done)} из {human_bytes(progress.total)}."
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
                percentage = 100 if progress.files_done == progress.files_total else 0
            self.set_bar(percentage)
            self.percent.set(f"{percentage} %")

    def start(self):
        if self.pending:
            return
        source, output = self.source.get().strip(), self.output.get().strip()
        name = self.title.get().strip()
        mode = self.mode.get()
        for message, focus, invalid in (
            ("Выбери исходную папку.", self.path_fields[0], not source),
            ("Укажи папку для готового сайта.", self.path_fields[2], not output),
            ("Введи название сайта.", self.title_field, mode == "new" and not name)
        ):
            if invalid:
                self.progress_heading.configure(style="Error.TLabel")
                self.progress_title.set(message)
                self.progress_detail.set("Сборка ещё не началась.")
                self.recent_file.set("")
                self.set_bar(0)
                focus.focus_set()
                return
        description = self.description.get("1.0", "end-1c") if mode == "new" else ""
        logo = self.logo.get().strip() if mode == "new" else None
        favicon = self.favicon.get().strip() if mode == "new" else None
        theme = next(k for k, v in THEMES.items() if v == self.palette.get())
        self.last_site = None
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
                count = build(mode, source, output, theme, name, description,
                              on_progress=report, is_cancelled=self.stop_requested.is_set, logo=logo, favicon=favicon)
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
        self.window.after(50, self.poll)

    def finish(self, kind, payload):
        self.pending = False
        self.stop_requested.clear()
        self.recent_file.set("")
        if kind == "done":
            self.last_site, pages = payload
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
            self.window.destroy()
        elif messagebox.askyesno("Сборка ещё идёт", "Остановить сборку? После остановки окно можно закрыть.",
                                  parent=self.window):
            self.cancel()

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
    GalleryWindow(window)
    window.mainloop()


if __name__ == "__main__":
    main()
