"""Exercise the same Tk window that Start.cmd launches. Needs Python/Tk and Pillow."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import os
import time
import tkinter as tk

from PIL import Image

import app

def snapshot(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}

def until(window, predicate, limit=38):
    deadline = time.monotonic() + limit
    while not predicate():
        window.update()
        if time.monotonic() > deadline:
            raise AssertionError("Состояние окна: " + window.title())
        time.sleep(0.012)
    window.update()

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
    launcher = subprocess.Popen([os.environ["COMSPEC"], "/d", "/c", "Start.cmd"], cwd=here,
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


if os.name == "nt":
    check_windows_launcher()
    print("PASS: Start.cmd opened and closed the desktop window on Windows.")


with TemporaryDirectory(prefix="gallery-ui-") as tmp:
    base = Path(tmp)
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
    assert '_gallery_design/logo.png' in built_text and '_gallery_design/favicon.png' in built_text
    assert snapshot(source) == source_before

    app_view.run_button.invoke()
    until(window, lambda: not app_view.pending)
    assert app_view.progress_title.get() == "Не удалось собрать сайт"
    assert "уже существует" in app_view.progress_detail.get()
    assert (built / "index.html").exists()

    legacy = base / "Старый сайт"
    (legacy / "photos").mkdir(parents=True)
    (legacy / "Серия").mkdir()
    original_intro = '<section class="main-text"><p>Текст существующего сайта</p></section>'
    html = ('<html lang="ru"><head><title>Старый сайт</title></head><body><header><nav class="site-menu">'
            '<a href="Серия/index.html">Серия</a></nav></header>' + original_intro
            + '<section class="main-gallery"></section></body></html>')
    (legacy / "index.html").write_text(html, encoding="utf-8")
    (legacy / "Серия/index.html").write_text('<html><head><title>Серия</title></head><body><main class="content">Альбом</main></body></html>',
                                            encoding="utf-8")
    for n in range(5):
        (legacy / "photos" / f"block {n}.jpg").write_bytes(sample * 400)
    legacy_before = snapshot(legacy)
    app_view.mode_buttons[1].invoke()
    window.update()
    assert not app_view.new_fields.winfo_ismapped()
    assert all(not field.winfo_ismapped() for field in app_view.brand_fields)
    restyled = base / "Копия сайта"
    app_view.source.set(str(legacy))
    app_view.output.set(str(restyled))
    app_view.palette_buttons[1].invoke()
    app_view.run_button.invoke()
    until(window, lambda: not app_view.pending)
    assert app_view.progress_title.get() == "Сайт готов"
    home = (restyled / "index.html").read_text(encoding="utf-8")
    assert original_intro in home and 'data-gallery-theme="olive"' in home
    assert snapshot(legacy) == legacy_before
    assert snapshot(restyled / "photos") == snapshot(legacy / "photos")
    window.destroy()
print("PASS: desktop window, both modes, real progress, cancel, retry and existing-output protection.")
