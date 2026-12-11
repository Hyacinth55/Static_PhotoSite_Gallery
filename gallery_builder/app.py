"""Windows-friendly graphical launcher; no automatic publication."""
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from builder import THEMES, build


def main():
    window = tk.Tk()
    window.title("Конструктор фотосайтов")
    window.geometry("760x545")
    window.minsize(630, 510)
    panel = ttk.Frame(window, padding=18)
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(1, weight=1)
    mode = tk.StringVar(value="new")
    source = tk.StringVar()
    output = tk.StringVar()
    title = tk.StringVar()
    palette = tk.StringVar(value=THEMES["slate"])
    status = tk.StringVar(value="Выбери режим и исходную папку.")
    source_label = tk.StringVar(value="Папка с фото")
    events = queue.Queue()
    pending = False
    last_site = None

    ttk.Label(panel, text="Конструктор фотосайтов", font=("Segoe UI", 19, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
    ttk.Label(panel, text="Готовые файлы сохраняются локально. Публикации нет.").grid(row=1, column=0, columnspan=3, sticky="w", pady=(1, 13))
    modes = ttk.Frame(panel)
    modes.grid(row=2, column=0, columnspan=3, sticky="w", pady=(0, 10))
    new_mode = ttk.Radiobutton(modes, text="Новый фотосайт", value="new", variable=mode)
    old_mode = ttk.Radiobutton(modes, text="Переоформить готовый сайт", value="restyle", variable=mode)
    new_mode.pack(side="left", padx=(0,16))
    old_mode.pack(side="left")

    def choose_src():
        path = filedialog.askdirectory(title=source_label.get(), parent=window)
        if path:
            folder = Path(path)
            source.set(str(folder))
            if not output.get():
                output.set(str(folder.with_name(folder.name + "-site")))

    def choose_output():
        path = filedialog.askdirectory(title="Куда сохранить? Выбери родительскую папку",
                                        parent=window)
        if path:
            parent = Path(path)
            source_name = Path(source.get()).name or "gallery"
            name = source_name + "-site"
            candidate = parent / name
            n = 2
            while candidate.exists():
                candidate = parent / f"{name}-{n}"
                n += 1
            output.set(str(candidate))

    def input_row(row, label, var, choose=None, labelvar=None):
        ttk.Label(panel, text=label, textvariable=labelvar).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=6)
        field = ttk.Entry(panel, textvariable=var)
        field.grid(row=row, column=1, sticky="ew", pady=6)
        button = None
        if choose:
            button = ttk.Button(panel, text="Выбрать…", command=choose)
            button.grid(row=row, column=2, padx=(8,0))
        return field, button

    source_field, source_button = input_row(3, "", source, choose_src, source_label)
    result_field, result_button = input_row(4, "Новая папка сайта", output, choose_output)
    title_field, _ = input_row(5, "Название", title)
    description_field = tk.Text(panel, height=5, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1)
    description_label = ttk.Label(panel, text="Текст главной")
    description_label.grid(row=6, column=0, sticky="nw", pady=6)
    description_field.grid(row=6, column=1, columnspan=2, sticky="nsew", pady=6)
    panel.rowconfigure(6, weight=1)
    ttk.Label(panel, text="Палитра").grid(row=7, column=0, sticky="w", pady=7)
    chooser = ttk.Combobox(panel, textvariable=palette, values=list(THEMES.values()), state="readonly")
    chooser.grid(row=7, column=1, sticky="w")
    ttk.Label(panel, textvariable=status, wraplength=670).grid(row=9, column=0, columnspan=3, sticky="w", pady=10)

    def set_state(*_):
        new = mode.get() == "new"
        source_label.set("Папка с фото" if new else "Папка готового сайта")
        title_field.configure(state="normal" if new and not pending else "disabled")
        description_field.configure(state="normal" if new and not pending else "disabled")
        for widget in (source_field, result_field, source_button, result_button, new_mode, old_mode, run_button):
            widget.configure(state="disabled" if pending else "normal")
        chooser.configure(state="disabled" if pending else "readonly")
        open_button.configure(state="normal" if last_site and not pending else "disabled")
        if not pending and not new and not last_site:
            status.set("Переоформление не меняет тексты, фотографии и адреса страниц.")

    def open_result():
        if last_site:
            webbrowser.open(last_site.as_uri())

    def work():
        nonlocal pending, last_site
        if not source.get().strip() or not output.get().strip():
            messagebox.showwarning("Не выбраны папки", "Укажи исходную папку и новую папку сайта.", parent=window)
            return
        name = title.get()
        note = description_field.get("1.0", "end-1c")
        theme = next(k for k, v in THEMES.items() if v == palette.get())
        target = Path(output.get().strip()).expanduser()
        args = (mode.get(), source.get().strip(), str(target), theme, name, note)
        last_site = None
        pending = True
        status.set("Собираю сайт. Исходная папка не меняется…")
        set_state()

        def run():
            try:
                count = build(*args)
            except Exception as err:
                events.put((None, 0, str(err)))
            else:
                events.put((target.resolve() / "index.html", count, None))

        threading.Thread(target=run, daemon=True).start()

    def poll():
        nonlocal pending, last_site
        try:
            last_site, count, error = events.get_nowait()
        except queue.Empty:
            pass
        else:
            pending = False
            set_state()
            if error:
                status.set("Сборка не завершена. Исходная папка не изменена.")
                messagebox.showerror("Не удалось собрать сайт", error, parent=window)
            else:
                status.set(f"Готово. Страниц: {count}. Папка: {last_site.parent}")
                open_result()
        window.after(100,poll)

    def close():
        if pending:
            messagebox.showinfo("Идёт сборка","Дождись окончания записи файлов.",parent=window)
        else:
            window.destroy()

    buttons = ttk.Frame(panel)
    buttons.grid(row=8,column=0,columnspan=3,sticky="w",pady=(10,0))
    run_button = ttk.Button(buttons,text="Собрать и посмотреть",command=work)
    run_button.pack(side="left")
    open_button = ttk.Button(buttons,text="Открыть готовый сайт",command=open_result)
    open_button.pack(side="left",padx=8)
    mode.trace_add("write",set_state)
    set_state()
    window.protocol("WM_DELETE_WINDOW",close)
    window.after(100,poll)
    window.mainloop()


if __name__ == "__main__":
    main()
