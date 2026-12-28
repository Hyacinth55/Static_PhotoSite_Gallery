"""Exercise the same Tk window that Start.cmd launches. Needs Python/Tk and Pillow."""
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from contextlib import contextmanager
import shutil
import hashlib
import json
import os
import time
import tkinter as tk

from PIL import Image

import app

def snapshot(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}

def until(window, predicate, limit=180):
    deadline = time.monotonic() + limit
    while not predicate():
        window.update()
        if time.monotonic() > deadline:
            raise AssertionError(f"Время ожидания ({limit} с) истекло: {window.title()}")
        time.sleep(0.012)
    window.update()

@contextmanager
def test_workspace():
    base = Path(mkdtemp(prefix="gallery-ui-"))
    views = []
    try:
        yield base, views
    finally:
        for view in views:
            if view.pending:
                view.cancel()
                try:
                    until(view.window, lambda: not view.pending, limit=30)
                except Exception as error:
                    raise RuntimeError(f"Сборка не остановилась; временная папка сохранена: {base}") from error
        shutil.rmtree(base)


def check_windows_launcher():
    import ctypes
    from ctypes import wintypes
    import subprocess

    here = Path(__file__).resolve().parent
    user32 = ctypes.windll.user32
    find_window = user32.FindWindowW
    find_window.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    find_window.restype = wintypes.HWND
    close_window = user32.PostMessageW
    close_window.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    prefs = TemporaryDirectory(prefix="gallery-launcher-")
    launcher = subprocess.Popen([os.environ["COMSPEC"], "/d", "/c", "Start.cmd"], cwd=here,
                                env={**os.environ, "LOCALAPPDATA": prefs.name},
                                stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        until_at = time.monotonic() + 30
        handle = None
        while launcher.poll() is None and time.monotonic() < until_at:
            handle = find_window(None, "Конструктор фотосайтов")
            if handle:
                break
            time.sleep(.1)
        assert handle, "Start.cmd did not open the main window"
        assert close_window(handle, 0x0010, 0, 0)
        assert launcher.wait(timeout=10) == 0
    finally:
        if launcher.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(launcher.pid)],
                           capture_output=True, check=False)
        prefs.cleanup()


if os.name == "nt":
    check_windows_launcher()
    print("PASS: Start.cmd opened and closed the desktop window on Windows.")


with test_workspace() as (base, views):
    app.preferences_path = lambda: base / "test-settings.json"
    old_settings = app.load_settings()
    old_settings.update(TITLE_FONT_SIZE_PX=36, MENU_FONT_SIZE_PX=24, SUBMENU_FONT_SIZE_PX=20,
                        MAIN_THUMB_SIZE=[400, 300], MAIN_THUMB_QUALITY=80, THUMB_SIZE=[400, 300], THUMB_QUALITY=80,
                        FULL_LONG_SIDE_PX=800, FULL_QUALITY=85)
    app.preferences_path().write_text(json.dumps({"settings": old_settings}), encoding="utf-8")
    source = base / "Мои фотографии"
    a = source / "Серия" / "Детали"
    a.mkdir(parents=True)
    photo = Image.effect_noise((500, 360), 28).convert("RGB")
    master = base / "reference.jpg"
    photo.save(master, quality=82)
    sample = master.read_bytes()
    photos = 180
    for i in range(photos):
        (a / f"фото {i:03}.jpg").write_bytes(sample)
    source_before = snapshot(source)

    window = tk.Tk()
    app_view = app.GalleryWindow(window)
    views.append(app_view)
    assert app_view.site_settings["TITLE_FONT_SIZE_PX"] == 56
    assert app_view.site_settings["MENU_FONT_SIZE_PX"] == 17
    assert app_view.site_settings["SUBMENU_FONT_SIZE_PX"] == 16
    assert app_view.site_settings["THUMB_SIZE"] == [800, 600]
    assert app_view.site_settings["THUMB_QUALITY"] == 90
    assert app_view.site_settings["MAIN_THUMB_SIZE"] == [800, 600]
    assert app_view.site_settings["MAIN_THUMB_QUALITY"] == 90
    assert app_view.site_settings["FULL_LONG_SIDE_PX"] == 1600
    assert app_view.site_settings["FULL_QUALITY"] == 90
    opened_urls = []
    app.webbrowser.open = lambda url: opened_urls.append(url) or True
    recorded = []
    render = app_view.render_progress

    def track(progress):
        recorded.append(progress)
        render(progress)

    app_view.render_progress = track
    window.update()
    assert app_view.new_fields.winfo_ismapped()
    assert app_view.description.winfo_height() >= 60
    for fields in (app_view.path_fields, app_view.brand_fields):
        for entry, button in zip(fields[::2], fields[1::2]):
            assert entry.winfo_height() == button.winfo_height()
    app_view.about_button.invoke()
    window.update()
    about = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
    assert about.title() == "О программе"
    about.destroy()
    def descendants(root):
        for child in root.winfo_children():
            yield child
            yield from descendants(child)
    for button, title, value in ((app_view.banner_button,"Текст баннера","Пользовательский баннер"),
                                 (app_view.policy_button,"Политика конфиденциальности","Пользовательская политика")):
        button.invoke()
        window.update()
        dialog = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
        assert dialog.title() == title
        field = next(child for child in descendants(dialog) if isinstance(child, tk.Text))
        field.delete("1.0", "end")
        field.insert("1.0", value)
        next(child for child in descendants(dialog) if isinstance(child, app.ttk.Button) and child.cget("text") == "Сохранить").invoke()
    assert app_view.site_settings["BANNER_TEXT"] == "Пользовательский баннер"
    assert app_view.site_settings["PRIVACY_TEXT"] == "Пользовательская политика"
    palettes = app_view.site_settings["PALETTES"]
    assert tuple(app_view.palette_box.cget("values")) == tuple(p["name"] for p in palettes.values())
    for i, (key, palette) in enumerate(palettes.items()):
        app_view.palette_box.current(i)
        window.update()
        assert app_view.palette_box.get() == palette["name"] and app_view.theme_key() == key
        assert app_view.palette_swatch.winfo_rgb(app_view.palette_swatch.cget("background")) == window.winfo_rgb(palette["bg"])
        assert app_view.palette_swatch.winfo_ismapped()
        app_view.font_button.invoke()
        window.update()
        font_dialog = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
        swatches = [child for child in descendants(font_dialog)
                    if isinstance(child, tk.Frame) and int(child.cget("width")) == 23]
        expected = [palette["text"], palette["accent"], palette["accent"], palette["muted"]]
        assert [window.winfo_rgb(child.cget("background")) for child in swatches] == [window.winfo_rgb(c) for c in expected]
        next(child for child in descendants(font_dialog) if isinstance(child, app.ttk.Button) and child.cget("text") == "Отмена").invoke()
    app_view.palette_box.set("Полночь")
    assert app_view.palette_swatch.cget("background") == palettes["midnight"]["bg"]
    app_view.font_button.invoke()
    window.update()
    dialog = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
    fonts = [child for child in descendants(dialog) if isinstance(child, app.ttk.Combobox)]
    assert len(fonts)==4
    fonts[0].set("Georgia")
    sizes = [child for child in descendants(dialog) if isinstance(child, app.ttk.Spinbox)]
    sizes[0].set("42")
    original_picker = app.colorchooser.askcolor
    app.colorchooser.askcolor = lambda **_: ((34, 86, 123), "#22567b")
    next(child for child in descendants(dialog) if isinstance(child, app.ttk.Button) and child.cget("text") == "Выбрать…").invoke()
    app.colorchooser.askcolor = original_picker
    next(child for child in descendants(dialog) if isinstance(child, app.ttk.Button) and child.cget("text") == "Сохранить").invoke()
    assert app_view.site_settings["TITLE_FONT_FAMILY"].startswith("Georgia")
    assert app_view.site_settings["TITLE_FONT_SIZE_PX"]==42
    assert app_view.site_settings["TITLE_FONT_COLOR"]=="#22567b"
    app_view.image_button.invoke()
    window.update()
    dialog = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
    assert dialog.title()=="Фото и страницы"
    settings_fields = [child for child in descendants(dialog) if isinstance(child, app.ttk.Entry)]
    settings_fields[0].delete(0, "end")
    settings_fields[0].insert(0, "240")
    next(child for child in descendants(dialog) if isinstance(child, app.ttk.Button) and child.cget("text") == "Сохранить").invoke()
    assert app_view.site_settings["THUMB_SIZE"] == [240,600]
    app_view.run_button.invoke()
    assert app_view.progress_title.get() == "Выбери исходную папку."

    original_dialog = app.filedialog.askdirectory
    app.filedialog.askdirectory = lambda **_: str(source)
    app_view.path_fields[1].invoke()
    app.filedialog.askdirectory = original_dialog
    built = base / (source.name + "-site")
    assert app_view.output.get() == str(built)
    app_view.title.set("Проверка фото")
    app_view.description.insert("1.0", "Сохраняемый текст.")
    logo = base / "Логотип.png"
    icon = base / "Значок.png"
    Image.new("RGBA", (90, 60), (45, 80, 120, 255)).save(logo)
    Image.new("RGBA", (32, 32), (45, 80, 120, 200)).save(icon)
    original_file_dialog = app.filedialog.askopenfilename
    app.filedialog.askopenfilename = lambda **_: str(logo)
    app_view.brand_fields[1].invoke()
    app.filedialog.askopenfilename = lambda **_: str(icon)
    app_view.brand_fields[3].invoke()
    app.filedialog.askopenfilename = original_file_dialog
    assert app_view.logo.get() == str(logo) and app_view.favicon.get() == str(icon)

    app_view.run_button.invoke()
    window.update_idletasks()
    assert app_view.pending and app_view.cancel_button.winfo_ismapped()
    until(window, lambda: any(p.step == "photos" and 0 < p.done < photos for p in recorded))
    assert "Фотографии:" in app_view.progress_detail.get()
    assert str(app_view.bar.cget("mode")) == "determinate"
    app_view.cancel_button.invoke()
    until(window, lambda: not app_view.pending)
    assert app_view.progress_title.get() == "Сборка остановлена"
    assert not built.exists()
    assert not list(base.glob(".gallery-build-*"))

    recorded.clear()
    app_view.run_button.invoke()
    until(window, lambda: not app_view.pending)
    assert app_view.progress_title.get() == "Сайт готов"
    assert app_view.percent.get() == "100 %"
    assert any(p.step == "photos" and 0 < p.done < photos for p in recorded)
    app_view.open_button.invoke()
    assert opened_urls == [(built / "index.html").resolve().as_uri()], opened_urls
    assert len(list((built / "photos").rglob("*.webp"))) == photos
    built_text = (built / "index.html").read_text(encoding="utf-8")
    assert "Сохраняемый текст." in built_text
    assert 'data-gallery-theme="midnight"' in built_text
    assert "--title-size:42px" in built_text and "--title-local-font:Georgia" in built_text
    assert "--title-color:#22567b" in built_text
    with Image.open(next((built/"thumbs").rglob("*.webp"))) as thumb:
        assert thumb.width==240
    assert "Пользовательский баннер" in built_text
    assert "Пользовательская политика" in (built / "privacy.html").read_text(encoding="utf-8")
    assert '_gallery_design/logo.png' in built_text and '_gallery_design/favicon.png' in built_text
    assert snapshot(source) == source_before

    app_view.run_button.invoke()
    until(window, lambda: not app_view.pending)
    assert app_view.progress_title.get() == "Не удалось собрать сайт"
    assert "уже существует" in app_view.progress_detail.get()
    assert (built / "index.html").exists()

    # Full workflow in the actual second tab; the original built website is untouched.
    original_site = snapshot(built)
    app_view.notebook.select(1)
    window.update()
    assert app_view.mode == "edit" and app_view.notebook.index("current")==1
    app_view.load_editor_site(built)
    assert app_view.editor_site.title == "Проверка фото"
    assert app_view.editor_site.description == "Сохраняемый текст."
    assert app_view.editor_site.theme == "midnight"
    assert app_view.editor_site.settings["BANNER_TEXT"] == "Пользовательский баннер"
    assert app_view.editor_site.settings["PRIVACY_TEXT"] == "Пользовательская политика"
    assert app_view.editor_site.logo and app_view.editor_site.favicon

    def current_dialog(parent=window):
        window.update()
        return next(child for child in parent.winfo_children() if isinstance(child, tk.Toplevel))
    def press(dialog, text):
        next(child for child in descendants(dialog) if isinstance(child, app.ttk.Button) and child.cget("text")==text).invoke()
        window.update()

    app_view.edit_settings_button.invoke()
    dialog = current_dialog()
    description = next(child for child in descendants(dialog) if isinstance(child, tk.Text))
    assert description.get("1.0", "end-1c") == "Сохраняемый текст."
    title_entry = next(child for child in descendants(dialog) if isinstance(child, app.ttk.Entry))
    assert title_entry.get() == "Проверка фото"
    title_entry.delete(0, "end"); title_entry.insert(0, "Отмена")
    press(dialog, "Отмена")
    assert app_view.editor_site.title == "Проверка фото"

    app_view.edit_settings_button.invoke()
    dialog=current_dialog()
    title_entry=next(child for child in descendants(dialog) if isinstance(child, app.ttk.Entry))
    title_entry.delete(0, "end");title_entry.insert(0, "Обновлённый сайт")
    description=next(child for child in descendants(dialog) if isinstance(child, tk.Text))
    description.delete("1.0", "end"); description.insert("1.0","Обновлённое описание.")
    palette_box=next(child for child in descendants(dialog) if isinstance(child, app.ttk.Combobox))
    swatch = next(child for child in descendants(dialog) if isinstance(child, tk.Frame) and int(child.cget("width"))==30)
    for i, palette in enumerate(app_view.editor_site.settings["PALETTES"].values()):
        palette_box.current(i);window.update()
        assert palette_box.get()==palette["name"]
        assert window.winfo_rgb(swatch.cget("background"))==window.winfo_rgb(palette["bg"])
    palette_box.set("Белый")
    press(dialog,"Текст баннера…")
    child=current_dialog(dialog)
    field=next(child for child in descendants(child) if isinstance(child, tk.Text))
    assert field.get("1.0","end-1c")=="Пользовательский баннер"
    field.delete("1.0","end");field.insert("1.0","Новый баннер")
    press(child,"Сохранить")
    assert window.grab_current()==dialog
    press(dialog,"Политика конфиденциальности…")
    child=current_dialog(dialog)
    field=next(child for child in descendants(child) if isinstance(child, tk.Text))
    assert field.get("1.0","end-1c")=="Пользовательская политика"
    field.delete("1.0","end");field.insert("1.0","Новая политика")
    press(child,"Сохранить")
    press(dialog,"Шрифты…")
    child=current_dialog(dialog)
    child_size=next(item for item in descendants(child) if isinstance(item, app.ttk.Spinbox))
    child_size.set("46")
    press(child,"Сохранить")
    press(dialog,"Фото и страницы…")
    child=current_dialog(dialog)
    first_size=next(item for item in descendants(child) if isinstance(item, app.ttk.Entry))
    assert first_size.get()=="240"
    first_size.delete(0,"end");first_size.insert(0,"300")
    press(child,"Сохранить")
    press(dialog,"Сохранить")
    assert app_view.editor_site.settings["THUMB_SIZE"]==[300,600]
    assert app_view.site_settings["THUMB_SIZE"]==[240,600]
    assert app_view.editor_site.title=="Обновлённый сайт"
    assert app_view.editor_site.theme=="white"
    assert app_view.editor_site.settings["TITLE_FONT_SIZE_PX"]==46
    assert app_view.site_settings["TITLE_FONT_SIZE_PX"]==42
    assert app_view.site_settings["BANNER_TEXT"]=="Пользовательский баннер"

    def name_action(button, name):
        button.invoke()
        dlg=current_dialog()
        ent=next(child for child in descendants(dlg) if isinstance(child, app.ttk.Entry))
        ent.delete(0,"end");ent.insert(0,name)
        press(dlg,"Сохранить")
    app_view.edit_tree.selection_set(".")
    window.update()
    name_action(app_view.edit_new_album,"Новый раздел")
    assert app_view.selected_album().as_posix()=="Новый раздел"
    name_action(app_view.edit_new_album,"Подраздел")
    assert app_view.selected_album().as_posix()=="Новый раздел/Подраздел"
    original_open=app.filedialog.askopenfilenames
    app.filedialog.askopenfilenames=lambda **_: (str(master),str(master))
    app_view.edit_add_photos.invoke()
    app.filedialog.askopenfilenames=original_open
    window.update()
    assert len(app_view.edit_photos.get_children())==2
    app_view.edit_photos.selection_set("0");window.update()
    app_view.edit_preview_button.invoke()
    preview=current_dialog()
    assert any(hasattr(widget,"image") for widget in descendants(preview))
    press(preview,"Закрыть")
    name_action(app_view.edit_rename_photo,"Новая фотография")
    assert app_view.editor_site.albums[app_view.selected_album()][0].label=="Новая фотография"
    old_confirm=app.messagebox.askyesno
    app.messagebox.askyesno=lambda *args,**kwargs: True
    app_view.edit_photos.selection_set("1");window.update()
    app_view.edit_delete_photos.invoke();window.update()
    assert len(app_view.edit_photos.get_children())==1
    app_view.edit_tree.selection_set("Новый раздел");window.update()
    name_action(app_view.edit_rename_album,"Новые фотографии")
    assert "Новые фотографии/Подраздел" in app_view.edit_album_ids
    app_view.edit_tree.selection_set(".");window.update()
    name_action(app_view.edit_new_album,"Временный раздел")
    app_view.edit_delete_album.invoke();window.update()
    assert "Временный раздел" not in app_view.edit_album_ids
    app_view.edit_tree.selection_set("Серия/Детали");window.update()
    name_action(app_view.edit_rename_album,"Детали обновлены")
    app.messagebox.askyesno=old_confirm
    assert "Серия/Детали обновлены" in app_view.edit_album_ids
    assert app_view.editor_dirty
    edited=Path(app_view.edit_output.get())
    app_view.run_button.invoke()
    until(window,lambda:not app_view.pending)
    assert app_view.progress_title.get()=="Сайт готов"
    assert not app_view.editor_dirty and snapshot(built)==original_site
    assert (edited/"Новые фотографии"/"Подраздел"/"index.html").exists()
    assert (edited/"Серия"/"Детали обновлены"/"index.html").exists()
    assert not (edited/"Серия"/"Детали").exists()
    assert len(list((edited/"photos").rglob("*.webp")))==photos+1
    old_photo = next((built/"photos"/"Серия"/"Детали").glob("*.webp"))
    assert old_photo.read_bytes()==(edited/"photos"/"Серия"/"Детали обновлены"/old_photo.name).read_bytes()
    with Image.open(edited/"thumbs"/"Серия"/"Детали обновлены"/old_photo.name) as im:
        assert im.width==300
    assert 'data-gallery-theme="white"' in (edited/"index.html").read_text(encoding="utf-8")
    assert "Новый баннер" in (edited/"index.html").read_text(encoding="utf-8")
    assert "Новая политика" in (edited/"privacy.html").read_text(encoding="utf-8")
    app_view.open_button.invoke()
    assert opened_urls[-1]==(edited/"index.html").as_uri()
    app_view.load_editor_site(edited)
    assert app_view.editor_site.title=="Обновлённый сайт"
    assert app_view.editor_site.settings["TITLE_FONT_SIZE_PX"]==46
    assert app_view.editor_site.settings["THUMB_SIZE"]==[300,600]
    assert app_view.editor_site.description=="Обновлённое описание."
    app_view.notebook.select(0);window.update()
    assert app_view.title.get()=="Проверка фото" and app_view.theme_key()=="midnight"
    print("PASS: actual edit tab, loaded settings, add/rename/delete, new output, reopen and source protection.")

    app_view.close()
    window = tk.Tk()
    restored = app.GalleryWindow(window)
    views.append(restored)
    window.update()
    assert restored.palette.get()=="Полночь"
    assert restored.title.get()=="Проверка фото"
    assert restored.description.get("1.0", "end-1c")=="Сохраняемый текст."
    assert restored.site_settings["TITLE_FONT_SIZE_PX"]==42
    assert restored.site_settings["TITLE_FONT_COLOR"]=="#22567b"
    assert restored.site_settings["THUMB_SIZE"]==[240,600]
    assert restored.site_settings["BANNER_TEXT"]=="Пользовательский баннер"
    assert restored.site_settings["PRIVACY_TEXT"]=="Пользовательская политика"
    restored.close()
print("PASS: desktop window, about, separate editors, ten palettes, typography, persistent settings, real progress, cancel, retry and existing-output protection.")
