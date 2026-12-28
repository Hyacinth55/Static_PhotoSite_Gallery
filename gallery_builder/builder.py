"""Local builder for new photo sites."""
from __future__ import annotations

import html
import json
import random
import os
import posixpath
import re
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit

ASSETS = Path(__file__).with_name("assets")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
ASSET_DIR = "_gallery_design"
SITE_INFO = PurePosixPath(ASSET_DIR, "site.json")
SITE_FORMAT = "Static_PhotoSite_Gallery"
RESERVED_ROOT = {"photos", "thumbs", "thumbs_main", ASSET_DIR, "index.html", "privacy.html"}


def load_settings(overrides=None):
    """Use the original generator's editable settings; keep frozen defaults available."""
    defaults = json.loads((ASSETS / "settings.json").read_text(encoding="utf-8-sig"))
    settings = defaults.copy()
    external = Path(sys.executable).resolve().parent / "settings.json" if getattr(sys, "frozen", False) else None
    if external and external.is_file():
        data = json.loads(external.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("settings.json должен содержать объект настроек.")
        settings.update(data)
    if overrides is not None:
        if not isinstance(overrides, dict):
            raise ValueError("Настройки должны быть словарём.")
        settings.update(overrides)
    unexpected = set(settings) - set(defaults)
    if unexpected:
        raise ValueError("Неизвестные настройки: " + ", ".join(sorted(unexpected)))
    for key in ("THUMB_SIZE", "MAIN_THUMB_SIZE"):
        value = settings[key]
        if not isinstance(value, (list, tuple)) or len(value) != 2 or any(type(n) is not int or not 1 <= n <= 8192 for n in value):
            raise ValueError(f"{key}: укажи два целых положительных размера до 8192.")
    for key in ("THUMB_QUALITY", "MAIN_THUMB_QUALITY", "FULL_QUALITY"):
        if type(settings[key]) is not int or not 1 <= settings[key] <= 100:
            raise ValueError(f"{key}: качество должно быть от 1 до 100.")
    for key, limit in (("COLUMNS", 20), ("ROWS", 100), ("MAIN_COUNT", 100), ("FULL_LONG_SIDE_PX", 16384)):
        minimum = 0 if key == "FULL_LONG_SIDE_PX" else 1
        if type(settings[key]) is not int or not minimum <= settings[key] <= limit:
            raise ValueError(f"{key}: допустимое значение от {minimum} до {limit}.")
    if settings["PER_PAGE"] is not None and (type(settings["PER_PAGE"]) is not int or not 1 <= settings["PER_PAGE"] <= 2000):
        raise ValueError("PER_PAGE: укажи null или целое число от 1 до 2000.")
    if type(settings["FULL_CROP"]) is not bool:
        raise ValueError("FULL_CROP: укажи true или false.")
    for key in ("TITLE", "MENU", "SUBMENU", "MAIN_TEXT"):
        family = settings[key + "_FONT_FAMILY"]
        if not isinstance(family, str) or not re.fullmatch(r"[\w\s,.'\-]+", family) or not family.strip():
            raise ValueError(f"{key}_FONT_FAMILY: недопустимое имя шрифта.")
        size = settings[key + "_FONT_SIZE_PX"]
        if type(size) is not int or not 8 <= size <= 100:
            raise ValueError(f"{key}_FONT_SIZE_PX: размер от 8 до 100.")
        color = settings[key + "_FONT_COLOR"]
        if color is not None and (not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", color)):
            raise ValueError(f"{key}_FONT_COLOR: укажи null или цвет #RRGGBB.")
    width = settings["SUBMENU_MIN_WIDTH_PX"]
    if type(width) is not int or not 100 <= width <= 800:
        raise ValueError("SUBMENU_MIN_WIDTH_PX: допустимое значение от 100 до 800.")
    url = settings["GOOGLE_FONTS_URL"]
    if not isinstance(url, str):
        raise ValueError("GOOGLE_FONTS_URL: требуется адрес Google Fonts.")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "fonts.googleapis.com" or parts.path not in {"/css", "/css2"} or parts.fragment:
        raise ValueError("GOOGLE_FONTS_URL: требуется HTTPS-адрес fonts.googleapis.com/css или css2.")
    for key in ("BANNER_TEXT", "PRIVACY_TEXT"):
        if not isinstance(settings[key], str) or not settings[key].strip():
            raise ValueError(f"{key}: текст не должен быть пустым.")
    palettes = settings["PALETTES"]
    required = {"name", "bg", "surface", "text", "muted", "line", "accent", "tint", "accent_text", "scheme"}
    if not isinstance(palettes, dict) or len(palettes) != 10 or "slate" not in palettes:
        raise ValueError("PALETTES: требуются десять тем, включая slate.")
    names = set()
    for key, palette in palettes.items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", key) or not isinstance(palette, dict) or set(palette) != required:
            raise ValueError("PALETTES: неверное описание темы.")
        if not isinstance(palette["name"], str) or not palette["name"].strip() or palette["name"] in names or palette["scheme"] not in ("light", "dark"):
            raise ValueError("PALETTES: укажи уникальное название и цветовую схему.")
        names.add(palette["name"])
        for color in required - {"name", "scheme"}:
            if not isinstance(palette[color], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", palette[color]):
                raise ValueError(f"PALETTES: неверный цвет {key}/{color}.")
    presets = settings["FONT_PRESETS"]
    if not isinstance(presets, dict) or not presets or any(not name.strip() or not isinstance(value, str) or not re.fullmatch(r"[\w ,.'\-]+", value) for name, value in presets.items()):
        raise ValueError("FONT_PRESETS: неверный список шрифтов.")
    return settings


def natural_key(value):
    return tuple((0, int(part)) if part.isdigit() else (1, part.casefold())
                 for part in re.split(r"(\d+)", value))


def path_sort_key(path):
    return tuple(natural_key(part) for part in path.parts)


def css_settings(settings, theme):
    values = {"--gallery-columns": str(settings["COLUMNS"]),
              "--main-aspect": f'{settings["MAIN_THUMB_SIZE"][0]}/{settings["MAIN_THUMB_SIZE"][1]}',
              "--thumb-aspect": f'{settings["THUMB_SIZE"][0]}/{settings["THUMB_SIZE"][1]}',
              "--submenu-min-width": f'{settings["SUBMENU_MIN_WIDTH_PX"]}px'}
    palette = settings["PALETTES"][theme]
    values.update({"--" + key.replace("_", "-"): value for key, value in palette.items() if key != "name"})
    values["color-scheme"] = palette["scheme"]
    for key, name in (("TITLE", "title"), ("MENU", "menu"), ("SUBMENU", "submenu"), ("MAIN_TEXT", "main-text")):
        family = settings[key + "_FONT_FAMILY"]
        values[f"--{name}-font"] = family
        # The two original web fonts are available only after consent; local choices
        # are applied immediately, without requesting a remote stylesheet.
        local = [part.strip() for part in family.split(",") if part.strip().strip("'\"").casefold() not in {"merriweather", "roboto"}]
        values[f"--{name}-local-font"] = ", ".join(local) or "system-ui, sans-serif"
        values[f"--{name}-size"] = f'{settings[key + "_FONT_SIZE_PX"]}px'
        if settings[key + "_FONT_COLOR"]:
            values[f"--{name}-color"] = settings[key + "_FONT_COLOR"]
    return ";".join(f"{key}:{value}" for key, value in values.items())


def paragraphs(text):
    return "".join("<p>" + "<br>\n".join(esc(line.strip()) for line in block.splitlines()) + "</p>"
                   for block in re.split(r"\n\s*\n", text.strip()) if block.strip())


def esc(value):
    return html.escape(str(value), quote=True)


def plain_tree(folder, report):
    """Do not follow symlinks or Windows junctions when importing."""
    folders = [folder]
    checked = 0
    while folders:
        here = folders.pop()
        with os.scandir(here) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & REPARSE:
                    raise ValueError(f"В исходной папке есть ссылка: {entry.path}. Выбери копию без ссылок.")
                checked += 1
                if checked % 64 == 0:
                    report("inspect", checked)
                if stat.S_ISDIR(info.st_mode):
                    folders.append(Path(entry.path))
                elif not stat.S_ISREG(info.st_mode):
                    raise ValueError(f"Необычный тип файла: {entry.path}")


def check_paths(source, target, report):
    if not Path(source).expanduser().is_absolute() or not Path(target).expanduser().is_absolute():
        raise ValueError("Укажи полные пути к исходной и новой папкам.")
    source = Path(source).expanduser().resolve(strict=True)
    target = Path(target).expanduser().resolve(strict=False)
    if not source.is_dir():
        raise ValueError("Выбери исходную папку, а не файл.")
    if source == target or source in target.parents:
        raise ValueError("Для результата выбери новую папку вне исходной.")
    if target.exists():
        raise ValueError(f"Папка результата уже существует: {target}. Укажи новое имя.")
    if not target.parent.is_dir():
        raise ValueError("Родительская папка для результата не существует.")
    plain_tree(source, report)
    return source, target


def relative_link(page, target):
    return quote(posixpath.relpath(target.as_posix(), page.parent.as_posix()), safe="/")


def install_assets(root):
    assets = root / ASSET_DIR
    if assets.exists():
        raise ValueError(f"Название папки {ASSET_DIR} уже занято.")
    assets.mkdir()
    shutil.copyfile(ASSETS / "gallery.css", assets / "gallery.css")
    shutil.copyfile(ASSETS / "photos.js", assets / "photos.js")


def sorted_paths(root):
    return sorted(root.rglob("*"), key=lambda p: path_sort_key(p.relative_to(root)))


def photo_files(root):
    if not root.is_dir():
        return []
    return [p for p in sorted_paths(root) if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]


def page_path(folder):
    return folder / "index.html"


def breadcrumb(page, names):
    if page == PurePosixPath("index.html"):
        return ""
    ancestors = [p for p in reversed(page.parent.parents) if p != PurePosixPath(".")]
    parts = ['<a href="' + relative_link(page, PurePosixPath("index.html")) + '">Главная</a>']
    for p in ancestors:
        target = page_path(p)
        if target in names:
            parts.extend(("<span aria-hidden=\"true\">/</span>", f'<a href="{relative_link(page, target)}">{esc(names[target])}</a>'))
    if page_path(page.parent) in names:
        parts.extend(("<span aria-hidden=\"true\">/</span>", '<span aria-current="page">' + esc(names[page_path(page.parent)]) + "</span>"))
    return '<nav class="gallery-breadcrumb" aria-label="Путь к разделу">' + "".join(parts) + "</nav>"


def nav_list(page, children, names, folder=PurePosixPath(".")):
    links = []
    top = folder == PurePosixPath(".")
    for child in children.get(folder, []):
        target = page_path(child)
        name = esc(names[target])
        href = relative_link(page, target)
        current = ' aria-current="page"' if page.parent == child else ""
        sub = nav_list(page, children, names, child)
        if top and sub:
            links.append(f'<li><details class="design-submenu"><summary>{name}</summary>'
                         f'<div class="design-popover"><a class="open-section" href="{href}"'
                         f' aria-label="Открыть раздел «{name}»"{current}>Открыть раздел</a>'
                         f'{sub}</div></details></li>')
        else:
            links.append(f'<li><a href="{href}"{current}>{name}</a>{sub}</li>')
    cls = ' class="design-menu"' if top else ""
    return f"<ul{cls}>" + "".join(links) + "</ul>" if links else ""


def site_navigation(nav):
    if not nav:
        return ""
    return ('<nav class="design-nav design-nav-wide" aria-label="Разделы">' + nav + '</nav>'
            '<details class="design-nav gallery-mobile-nav"><summary>Разделы</summary>'
            '<nav aria-label="Разделы">' + nav + '</nav></details>')


def cards(page, folders, names, covers):
    content = []
    for folder in folders:
        target = page_path(folder)
        cover = covers.get(folder)
        thumb = (f'<img src="{relative_link(page, cover)}" alt="" loading="lazy">' if cover else
                 '<div class="gallery-cover-empty" aria-hidden="true"></div>')
        content.append(f'<a href="{relative_link(page,target)}">{thumb}<span>{esc(names[target])}</span></a>')
    if not content:
        return ""
    return '<section class="gallery-sections"><h2>Разделы</h2><div class="gallery-section-grid">' + "".join(content) + "</div></section>"


def branch_map(folders):
    children = {}
    folder_set = set(folders)
    for folder in folders:
        parent = folder.parent
        while parent != PurePosixPath(".") and parent not in folder_set:
            parent = parent.parent
        children.setdefault(parent, []).append(folder)
    return children


@dataclass(frozen=True)
class Photo:
    thumb: PurePosixPath
    main_thumb: PurePosixPath
    full: PurePosixPath
    label: str


def convert_photo(source, root, relative, settings):
    from PIL import Image, ImageOps

    # Retain the source extension to avoid collisions such as a.jpg and a.png.
    output_name = relative.name + ".webp"
    full = PurePosixPath("photos", relative.parent, output_name)
    thumb = PurePosixPath("thumbs", relative.parent, output_name)
    main_thumb = PurePosixPath("thumbs_main", relative.parent, output_name)
    for dest in (full, thumb, main_thumb):
        (root / dest).parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(source) as raw:
            image = ImageOps.exif_transpose(raw)
            image = image.convert("RGBA" if ("A" in image.getbands() or "transparency" in image.info) else "RGB")
            resample = getattr(Image, "Resampling", Image).LANCZOS
            for dest, size, quality in ((thumb, settings["THUMB_SIZE"], settings["THUMB_QUALITY"]),
                                        (main_thumb, settings["MAIN_THUMB_SIZE"], settings["MAIN_THUMB_QUALITY"])):
                variant = image.copy()
                variant.thumbnail(tuple(size), resample)
                variant.save(root / dest, "WEBP", quality=quality, method=6)
            full_image = image
            if settings["FULL_CROP"]:
                ratio = settings["MAIN_THUMB_SIZE"][0] / settings["MAIN_THUMB_SIZE"][1]
                width, height = image.size
                if width / height > ratio:
                    cropped = min(width, max(1, round(height * ratio)))
                    left = (width - cropped) // 2
                    full_image = image.crop((left, 0, left + cropped, height))
                else:
                    cropped = min(height, max(1, round(width / ratio)))
                    top = (height - cropped) // 2
                    full_image = image.crop((0, top, width, top + cropped))
            longest = settings["FULL_LONG_SIDE_PX"]
            if longest:
                full_image = full_image.copy()
                full_image.thumbnail((longest, longest), resample)
            full_image.save(root / full, "WEBP", quality=settings["FULL_QUALITY"], method=6)
    except (OSError, ValueError) as err:
        raise ValueError(f"Не удалось обработать фото {relative}: {err}") from err
    return Photo(thumb, main_thumb, full, relative.stem)


def nav_pages(page, pages):
    if len(pages) < 2:
        return ""
    parts = []
    position = pages.index(page)
    if position > 0:
        parts.append(f'<a class="page-link" rel="prev" href="{relative_link(page, pages[position - 1])}">← Назад</a>')
    for n, other in enumerate(pages, 1):
        parts.append(f'<span aria-current="page">{n}</span>' if other == page else
                     f'<a href="{relative_link(page, other)}" aria-label="Страница {n}">{n}</a>')
    if position + 1 < len(pages):
        parts.append(f'<a class="page-link" rel="next" href="{relative_link(page, pages[position + 1])}">Вперёд →</a>')
    return '<nav class="pagination" aria-label="Страницы альбома">' + "".join(parts) + "</nav>"


def install_branding(root, logo, favicon):
    """Prepare optional assets next to the generated stylesheet."""
    from PIL import Image, ImageOps

    refs = {}
    for kind, source, allowed, label in (
        ("logo", logo, {"PNG", "JPEG", "WEBP"}, "логотип"),
        ("favicon", favicon, {"PNG", "ICO", "JPEG"}, "значок вкладки"),
    ):
        if not source:
            continue
        file = Path(source).expanduser()
        try:
            with Image.open(file) as raw:
                if raw.format not in allowed:
                    raise ValueError(f"Недопустимый формат: {raw.format}.")
                if kind == "favicon" and raw.format == "ICO":
                    raw.load()  # Validate the file and retain its original icon sizes.
                    target = PurePosixPath(ASSET_DIR, "favicon.ico")
                    shutil.copyfile(file, root / target)
                else:
                    image = ImageOps.exif_transpose(raw).convert("RGBA")
                    image.thumbnail((600, 240) if kind == "logo" else (128, 128),
                                    getattr(Image, "Resampling", Image).LANCZOS)
                    target = PurePosixPath(ASSET_DIR, kind + ".png")
                    image.save(root / target, "PNG", optimize=True)
                refs[kind] = target
        except (OSError, ValueError, Image.DecompressionBombError) as err:
            formats = "PNG, JPEG или WebP" if kind == "logo" else "PNG, ICO или JPEG"
            raise ValueError(f"Не удалось прочитать {label} «{file.name}». Нужен файл {formats}.") from err
    return refs


def new_page(root, page, title, lead, heading, content, nav, crumbs, options, theme, branding, settings):
    css = relative_link(page, PurePosixPath(ASSET_DIR, "gallery.css"))
    js = relative_link(page, PurePosixPath(ASSET_DIR, "photos.js"))
    data = (f'<script defer src="{relative_link(page, PurePosixPath(ASSET_DIR, "home-photos.js"))}"></script>'
            if page == PurePosixPath("index.html") else "")
    home = relative_link(page, PurePosixPath("index.html"))
    logo = (f'<img class="site-logo" src="{relative_link(page, branding["logo"])}" alt="">'
            if branding.get("logo") else "")
    icon = (f'<link rel="icon" href="{relative_link(page, branding["favicon"])}">'
            if branding.get("favicon") else "")
    prefix = f"{esc(heading)} · " if heading else ""
    intro = f'<section class="main-text">{lead}</section>' if lead and not heading else ""
    if heading:
        cls = "page-heading" if page == PurePosixPath("privacy.html") else "page-heading album-heading"
        page_heading = f'<h2 class="{cls}">{esc(heading)}</h2>'
    else:
        page_heading = ""
    privacy = relative_link(page, PurePosixPath("privacy.html"))
    page_class = "builder-page privacy-page" if page == PurePosixPath("privacy.html") else "builder-page"
    rendered = f"""<!doctype html>
<html lang="ru" data-gallery-theme="{theme}" style="{esc(css_settings(settings, theme))}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{prefix}{esc(title)}</title>{icon}<link rel="stylesheet" href="{css}">
<link data-href="{esc(settings["GOOGLE_FONTS_URL"])}" data-gallery-fonts>
{data}<script defer src="{js}"></script></head>
<body class="{page_class}"><div class="shell">
<header class="topbar"><div class="topbar-inner"><div class="brand">{logo}<h1><a class="site-title" href="{home}">{esc(title)}</a></h1></div></div></header>
{intro}{site_navigation(nav)}
<main class="content">{page_heading}{crumbs}{content}{options}</main>
<footer><a class="footer-privacy-link" href="{privacy}">Политика конфиденциальности</a></footer>
</div>
<div id="cookie-consent-banner" role="dialog" aria-modal="false" aria-labelledby="cookie-title" hidden>
  <div class="cc-card">
    <h2 id="cookie-title">Настройки конфиденциальности</h2>
    <div class="cc-top">
      <div class="cc-text" role="status">{esc(settings["BANNER_TEXT"])}</div>
      <div class="cc-actions">
        <button type="button" class="cc-btn cc-btn-decline" id="cookie-decline-btn">Отклонить</button>
        <button type="button" class="cc-btn cc-btn-accept" id="cookie-accept-btn">Принять</button>
      </div>
    </div>
    <div class="cookie-footer-links"><a href="{privacy}">Политика конфиденциальности</a></div>
  </div>
</div>
<dialog aria-label="Просмотр фотографий" data-photo-viewer>
  <div class="viewer-toolbar"><output class="viewer-count" aria-live="polite"></output><button type="button" class="viewer-close" data-close autofocus aria-label="Закрыть просмотр">×</button></div>
  <div class="viewer-frame">
    <button type="button" class="viewer-prev" data-prev aria-label="Предыдущая фотография">‹</button>
    <div class="viewer-stage"><img alt="" draggable="false"></div>
    <button type="button" class="viewer-next" data-next aria-label="Следующая фотография">›</button>
  </div>
  <p class="viewer-caption"></p>
</dialog>
</body></html>"""
    dest = root / page
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(rendered, encoding="utf-8")


def photo_grid(page, pictures, featured=False):
    if not pictures:
        return ""
    links = []
    for pic in pictures:
        label = esc(pic.label)
        links.append(f'<a href="{relative_link(page, pic.full)}" data-full>'
                     f'<img src="{relative_link(page, pic.main_thumb if featured else pic.thumb)}" alt="{label}" loading="lazy"></a>')
    attr = ' data-featured aria-label="Фотографии на главной"' if featured else ''
    css = "gallery home-showcase" if featured else "gallery"
    return f'<div class="{css}" data-photo-gallery{attr}>' + "".join(links) + "</div>"


def create_new(source, root, theme, title, description, report, logo, favicon, settings):
    if not title.strip():
        raise ValueError("Введи название сайта.")
    pics = photo_files(source)
    if not pics:
        raise ValueError("В выбранной папке нет фотографий JPEG, PNG или WebP.")
    install_assets(root)
    branding = install_branding(root, logo, favicon) if logo or favicon else {}
    albums = {}
    report("photos", 0, len(pics))
    for done, src in enumerate(pics, 1):
        relative = PurePosixPath(src.relative_to(source).as_posix())
        if len(relative.parts) > 1 and relative.parts[0].casefold() in RESERVED_ROOT:
            raise ValueError(f"Имя раздела «{relative.parts[0]}» зарезервировано. Переименуй исходную папку.")
        report("photos", done - 1, len(pics), src.name)
        albums.setdefault(relative.parent, []).append(convert_photo(src, root, relative, settings))
        report("photos", done, len(pics), src.name)
        for folder in relative.parent.parents:
            albums.setdefault(folder, [])
    albums.setdefault(PurePosixPath("."), [])
    return render_site(root, albums, theme, title, description, report, branding, settings)


def render_site(root, albums, theme, title, description, report, branding, settings):
    if not title.strip():
        raise ValueError("Введи название сайта.")
    albums = {folder: sorted(group, key=lambda pic: natural_key(pic.full.name))
              for folder, group in sorted(albums.items(), key=lambda item: path_sort_key(item[0]))}
    folders = sorted((p for p in albums if p != PurePosixPath(".")), key=path_sort_key)
    def album_page(folder):
        # Make separate paging files without colliding with nested album directories.
        return page_path(folder)
    names = {album_page(f): f.name for f in folders}
    children = branch_map(folders)
    all_albums = list(albums.items())
    home = PurePosixPath("index.html")
    all_photos = [pic for _, group in all_albums for pic in group]
    home_data = [[relative_link(home, photo.full), relative_link(home, photo.main_thumb), photo.label]
                 for photo in all_photos]
    # A local script works when index.html is opened directly as well as over HTTP.
    (root / ASSET_DIR / "home-photos.js").write_text(
        "window.galleryHomePhotos = " + json.dumps(home_data, ensure_ascii=True) + ";\n" +
        "window.galleryMainCount = " + str(settings["MAIN_COUNT"]) + ";\n",
        encoding="utf-8")
    showcase = photo_grid(home, random.sample(all_photos, min(settings["MAIN_COUNT"], len(all_photos))), featured=True)
    root_folder = PurePosixPath(".")
    visible = {folder: [] for folder in folders}
    visible[root_folder] = albums[root_folder]
    for folder, group in all_albums:
        if folder == root_folder:
            continue
        visible[folder].extend(group)
        for ancestor in folder.parents:
            if ancestor != root_folder:
                visible[ancestor].extend(group)
    covers = {}
    for folder in folders:
        representative = next((pic for album, ls in all_albums if album == folder for pic in ls), None)
        if representative is None:
            representative = next((pic for album, ls in all_albums if album.parts[:len(folder.parts)] == folder.parts for pic in ls), None)
        if representative:
            covers[folder] = representative.thumb
    intro = "".join("<p>" + esc(line.strip()) + "</p>" for line in description.splitlines() if line.strip())
    count = 0
    per_page = settings["PER_PAGE"] or settings["COLUMNS"] * settings["ROWS"]
    page_count = 1 + sum(max(1, (len(items) + per_page - 1) // per_page) for items in visible.values())
    report("pages", 0, page_count)
    for folder in [PurePosixPath("."), *folders]:
        photos = visible[folder]
        chunks = [photos[i:i+per_page] for i in range(0,len(photos),per_page)] or [[]]
        pages = [album_page(folder)] + [folder / f"_page_{n}.html" for n in range(2,len(chunks)+1)]
        for page, chunk in zip(pages,chunks):
            grid = photo_grid(page, chunk)
            if page == home and grid:
                grid = '<h2 class="gallery-label">Фотографии</h2>' + grid
            section_cards = cards(page,children.get(folder,[]),names,covers) if page == pages[0] else ""
            new_page(root,page,title.strip(),intro,folder.name if folder != PurePosixPath(".") else "",
                     (showcase if page == home else "") + section_cards + grid,
                     nav_list(page,children,names),breadcrumb(page,names),nav_pages(page,pages),theme,branding,settings)
            count += 1
            report("pages", count, page_count, page.as_posix())
    privacy = PurePosixPath("privacy.html")
    policy_content = '<section class="privacy-content">' + paragraphs(settings["PRIVACY_TEXT"]) + (
        '<p><button class="cookie-manage-link cc-btn" type="button">Управление cookie</button></p></section>')
    new_page(root, privacy, title.strip(), "", "Политика конфиденциальности", policy_content,
             nav_list(privacy, children, names), breadcrumb(privacy, names), "", theme, branding, settings)
    count += 1
    report("pages", count, page_count, privacy.as_posix())
    info = {"format": SITE_FORMAT, "version": 1, "title": title.strip(), "description": description,
            "theme": theme, "settings": settings,
            "branding": {key: value.as_posix() for key, value in branding.items()},
            "albums": [{"path": "" if folder == PurePosixPath(".") else folder.as_posix(),
                        "photos": [{"name": photo.full.name, "label": photo.label} for photo in group]}
                       for folder, group in albums.items()]}
    (root / SITE_INFO).write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return count



def valid_edit_name(value):
    """Portable album/photo name, not a path."""
    value = value.strip()
    if (not value or value in {".", ".."} or value.endswith((".", " "))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
            or re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value, re.I)):
        raise ValueError("Недопустимое имя файла или альбома.")
    return value


def valid_album_name(value, parent):
    value = valid_edit_name(value)
    if (value.casefold() in {"index.html", "privacy.html"}
            or re.fullmatch(r"_page_\d+\.html", value, re.I)
            or (parent == PurePosixPath(".") and value.casefold() in RESERVED_ROOT)):
        raise ValueError(f"Имя «{value}» зарезервировано.")
    return value


def relative_part(value):
    if not isinstance(value, str) or "\\" in value or ":" in value or len(value) > 4096:
        raise ValueError("Недопустимый путь в данных сайта.")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("Недопустимый путь в данных сайта.")
    return path


def existing_asset(root, rel):
    path = (root / rel)
    if not path.is_file() or path.resolve().parent != path.parent.resolve() or root not in path.resolve().parents:
        raise ValueError(f"Не найден файл сайта: {rel}")
    return path


@dataclass(frozen=True)
class EditPhoto:
    filename: str
    label: str
    original: Photo | None = None
    source: Path | None = None

    def preview(self, root):
        return root / self.original.thumb if self.original else self.source


@dataclass
class EditableSite:
    root: Path
    title: str
    description: str
    theme: str
    settings: dict
    albums: dict
    logo: Path | None = None
    favicon: Path | None = None
    original_thumb_settings: dict = field(init=False, repr=False)

    def __post_init__(self):
        # Record the actual settings of the loaded site independently of later edits.
        self.original_thumb_settings = {key: tuple(self.settings[key]) if key.endswith("_SIZE") else self.settings[key]
                                        for key in ("THUMB_SIZE", "THUMB_QUALITY", "MAIN_THUMB_SIZE", "MAIN_THUMB_QUALITY")}

    def add_album(self, parent, name):
        if parent not in self.albums:
            raise ValueError("Выбери существующий раздел.")
        target = parent / valid_album_name(name, parent)
        if any(str(path).casefold() == str(target).casefold() for path in self.albums):
            raise ValueError("Раздел с таким именем уже существует.")
        self.albums[target] = []
        return target

    def rename_album(self, folder, name):
        if folder == PurePosixPath(".") or folder not in self.albums:
            raise ValueError("Главную страницу переименовать здесь нельзя.")
        target = folder.parent / valid_album_name(name, folder.parent)
        if target == folder:
            return folder
        if any(path != folder and str(path).casefold() == str(target).casefold() for path in self.albums):
            raise ValueError("Раздел с таким именем уже существует.")
        moved = {}
        for path, group in self.albums.items():
            dest = target / path.relative_to(folder) if path == folder or folder in path.parents else path
            moved[dest] = group
        self.albums = moved
        return target

    def delete_album(self, folder):
        if folder == PurePosixPath(".") or folder not in self.albums:
            raise ValueError("Главную страницу удалить нельзя.")
        self.albums = {path: group for path, group in self.albums.items()
                       if path != folder and folder not in path.parents}

    def add_photos(self, folder, paths):
        if folder not in self.albums:
            raise ValueError("Выбери раздел для фотографий.")
        group = self.albums[folder]
        occupied = {photo.filename.casefold() for photo in group}
        additions = []
        for source in paths:
            source = Path(source).expanduser().resolve(strict=True)
            if not source.is_file() or source.suffix.lower() not in IMAGE_SUFFIXES:
                raise ValueError(f"Выбери файл JPEG, PNG или WebP: {source.name}")
            normalized = PurePosixPath(valid_edit_name(source.name))
            stem, suffix = normalized.stem, normalized.suffix
            filename = normalized.name + ".webp"
            n = 2
            while filename.casefold() in occupied:
                filename = f"{stem} ({n}){suffix}.webp"
                n += 1
            label = filename[:-5]
            label = PurePosixPath(label).stem
            occupied.add(filename.casefold())
            additions.append(EditPhoto(filename, label, source=source))
        group.extend(additions)

    def rename_photo(self, folder, index, name):
        group = self.albums[folder]
        current = group[index]
        name = valid_edit_name(name)
        if name == current.label:
            return
        filename = name + ".webp"
        if any(i != index and item.filename.casefold() == filename.casefold() for i, item in enumerate(group)):
            raise ValueError("Фото с таким именем уже есть в этом разделе.")
        group[index] = replace(current, filename=filename, label=name)

    def delete_photos(self, folder, indices):
        removed = set(indices)
        self.albums[folder] = [photo for i, photo in enumerate(self.albums[folder]) if i not in removed]


class _Node:
    def __init__(self, tag, attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def nodes(self, tag=None, cls=None):
        for child in self.children:
            if not isinstance(child, _Node):
                continue
            if (tag is None or child.tag == tag) and (cls is None or cls in child.attrs.get("class", "").split()):
                yield child
            yield from child.nodes(tag, cls)

    def text(self):
        if self.tag == "br":
            return "\n"
        if self.tag == "button":
            return ""
        value = "".join(child.text() if isinstance(child, _Node) else child for child in self.children)
        return value.strip() if self.tag in {"p", "section", "title"} else value


class _GeneratedHTML(HTMLParser):
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.root = _Node("document")
        self.stack = [self.root]
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in self.void:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _paragraph_text(node):
    if node is None:
        return ""
    return "\n\n".join(re.sub(r"\n[ \t]*\n", "\n", text) for p in node.nodes("p") if (text := p.text().strip()))


def _photo_from_site(root, folder, filename, label):
    if not isinstance(filename, str) or not valid_edit_name(filename) or not filename.lower().endswith(".webp"):
        raise ValueError("Неверное имя фотографии в данных сайта.")
    if not isinstance(label, str):
        raise ValueError("Неверная подпись фотографии.")
    paths = [PurePosixPath(prefix, folder, filename) for prefix in ("thumbs", "thumbs_main", "photos")]
    for rel in paths:
        existing_asset(root, rel)
    return EditPhoto(filename, label, original=Photo(*paths, label))


def _validate_albums(albums):
    root_folder = PurePosixPath(".")
    albums.setdefault(root_folder, [])
    seen = set()
    for path, group in albums.items():
        key = str(path).casefold()
        if key in seen:
            raise ValueError("В данных сайта есть повторяющиеся разделы.")
        seen.add(key)
        for parent in path.parents:
            if parent not in albums:
                raise ValueError("В данных сайта отсутствует родительский раздел.")
        names = [item.filename.casefold() for item in group]
        if len(set(names)) != len(names):
            raise ValueError("В данных сайта есть повторяющиеся фотографии.")
    return albums


def _brand_path(root, value, kind):
    if not value:
        return None
    rel = relative_part(value)
    allowed = {PurePosixPath(ASSET_DIR, "logo.png")} if kind == "logo" else {
        PurePosixPath(ASSET_DIR, "favicon.png"), PurePosixPath(ASSET_DIR, "favicon.ico")}
    if rel not in allowed:
        raise ValueError("Неподдерживаемый путь логотипа или значка сайта.")
    return existing_asset(root, rel)


def _load_current_site(root, document):
    """Import earlier output of this constructor, before it wrote a project manifest."""
    html_node = next(document.nodes("html"))
    theme = html_node.attrs.get("data-gallery-theme")
    defaults = load_settings()
    if theme not in defaults["PALETTES"]:
        raise ValueError("Неизвестная цветовая тема сайта.")
    css = dict(part.split(":", 1) for part in html_node.attrs.get("style", "").split(";") if ":" in part)
    changes = {}
    for css_name, setting in (("--gallery-columns", "COLUMNS"), ("--submenu-min-width", "SUBMENU_MIN_WIDTH_PX")):
        if css_name in css:
            changes[setting] = int(re.sub(r"px$", "", css[css_name]))
    for css_name, setting in (("--thumb-aspect", "THUMB_SIZE"), ("--main-aspect", "MAIN_THUMB_SIZE")):
        if css_name in css:
            changes[setting] = [int(n) for n in css[css_name].split("/")]
    for key, prefix in (("TITLE", "title"), ("MENU", "menu"), ("SUBMENU", "submenu"), ("MAIN_TEXT", "main-text")):
        for suffix, css_suffix in (("_FONT_FAMILY", "-font"), ("_FONT_SIZE_PX", "-size"), ("_FONT_COLOR", "-color")):
            value = css.get("--" + prefix + css_suffix)
            if value is not None:
                changes[key + suffix] = int(re.sub(r"px$", "", value)) if css_suffix=="-size" else value
    palette = dict(defaults["PALETTES"][theme])
    for key in ("bg", "surface", "text", "muted", "line", "accent", "tint", "accent_text", "scheme"):
        if "--" + key.replace("_", "-") in css:
            palette[key] = css["--" + key.replace("_", "-")]
    changes["PALETTES"] = {**defaults["PALETTES"], theme: palette}
    banner = next(document.nodes(cls="cc-text"), None)
    if banner is None:
        raise ValueError("На сайте не найден текст баннера.")
    changes["BANNER_TEXT"] = banner.text().strip()
    privacy = _GeneratedHTML(root / "privacy.html").root
    changes["PRIVACY_TEXT"] = _paragraph_text(next(privacy.nodes(cls="privacy-content"), None))
    font_link = next((node for node in document.nodes("link") if "data-gallery-fonts" in node.attrs), None)
    if font_link is not None:
        changes["GOOGLE_FONTS_URL"] = font_link.attrs.get("data-href", defaults["GOOGLE_FONTS_URL"])
    js = existing_asset(root, PurePosixPath(ASSET_DIR, "home-photos.js")).read_text(encoding="utf-8")
    match = re.search(r"window\.galleryHomePhotos\s*=\s*", js)
    if not match:
        raise ValueError("Не найдена структура фотографий сайта.")
    data, _ = json.JSONDecoder().raw_decode(js[match.end():])
    count = re.search(r"window\.galleryMainCount\s*=\s*(\d+)", js)
    if count:
        changes["MAIN_COUNT"] = int(count.group(1))
    albums = {PurePosixPath("."): []}
    for full, main, label in data:
        full_rel = relative_part(unquote(full))
        main_rel = relative_part(unquote(main))
        if not full_rel.parts or full_rel.parts[0] != "photos" or main_rel != PurePosixPath("thumbs_main", *full_rel.parts[1:]):
            raise ValueError("Неверная структура фотографий сайта.")
        folder = PurePosixPath(*full_rel.parts[1:-1])
        for i, part in enumerate(folder.parts):
            valid_album_name(part, PurePosixPath(*folder.parts[:i]))
        for parent in folder.parents:
            albums.setdefault(parent, [])
        albums.setdefault(folder, []).append(_photo_from_site(root, folder, full_rel.name, label))
    # Effective pagination can be recovered when at least one original album has a second page.
    for folder in albums:
        if (root / folder / "_page_2.html").is_file():
            first = _GeneratedHTML(root / folder / "index.html").root
            grids = [node for node in first.nodes(cls="gallery") if "data-featured" not in node.attrs]
            per_page = sum(len([a for a in grid.nodes("a") if "data-full" in a.attrs]) for grid in grids)
            if per_page:
                changes["PER_PAGE"] = per_page
                break
    logo = next(document.nodes(cls="site-logo"), None)
    favicon = next((node for node in document.nodes("link") if node.attrs.get("rel") == "icon"), None)
    title_node = next(document.nodes(cls="site-title"), None)
    if title_node is None:
        raise ValueError("Не найдено название сайта.")
    return EditableSite(root, title_node.text().strip(), _paragraph_text(next(document.nodes(cls="main-text"), None)),
                        theme, load_settings(changes), _validate_albums(albums),
                        _brand_path(root, logo.attrs.get("src") if logo else None, "logo"),
                        _brand_path(root, favicon.attrs.get("href") if favicon else None, "favicon"))


def open_site(folder):
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Укажи папку готового сайта.")
    plain_tree(root, lambda *_: None)
    if not (root / "index.html").is_file() or not (root / ASSET_DIR / "photos.js").is_file():
        raise ValueError("Это не сайт, созданный данным конструктором.")
    try:
        document = _GeneratedHTML(root / "index.html").root
        if next(document.nodes(cls="builder-page"), None) is None:
            raise ValueError("Поддерживаются только сайты новой программы.")
        metadata = root / SITE_INFO
        if not metadata.is_file():
            return _load_current_site(root, document)
        info = json.loads(metadata.read_text(encoding="utf-8"))
        if info.get("format") != SITE_FORMAT or info.get("version") != 1:
            raise ValueError("Неподдерживаемый формат данных сайта.")
        settings = load_settings(info["settings"])
        if info["theme"] not in settings["PALETTES"] or not isinstance(info["description"], str) or not isinstance(info["title"], str) or not info["title"].strip():
            raise ValueError("Неверное описание сайта.")
        albums = {}
        for record in info["albums"]:
            folder = relative_part(record["path"])
            if folder in albums:
                raise ValueError("Повторяющийся раздел.")
            for i, part in enumerate(folder.parts):
                valid_album_name(part, PurePosixPath(*folder.parts[:i]))
            albums[folder] = [_photo_from_site(root, folder, item["name"], item["label"]) for item in record["photos"]]
        return EditableSite(root, info["title"], info["description"], info["theme"], settings,
                            _validate_albums(albums), _brand_path(root, info["branding"].get("logo"), "logo"),
                            _brand_path(root, info["branding"].get("favicon"), "favicon"))
    except (OSError, KeyError, TypeError, AttributeError, StopIteration, json.JSONDecodeError) as error:
        raise ValueError(f"Не удалось прочитать данные сайта: {error}") from error


def _copy_edited_photo(site, root, item, folder, settings):
    from PIL import Image, ImageOps

    refs = [PurePosixPath(prefix, folder, item.filename) for prefix in ("thumbs", "thumbs_main", "photos")]
    for dest in refs:
        (root / dest).parent.mkdir(parents=True, exist_ok=True)
    full_source = existing_asset(site.root, item.original.full)
    shutil.copyfile(full_source, root / refs[2])
    refresh = []
    for old, dest, size_key, quality_key in (
        (item.original.thumb, refs[0], "THUMB_SIZE", "THUMB_QUALITY"),
        (item.original.main_thumb, refs[1], "MAIN_THUMB_SIZE", "MAIN_THUMB_QUALITY"),
    ):
        size, quality = tuple(settings[size_key]), settings[quality_key]
        if (size, quality) != (site.original_thumb_settings[size_key], site.original_thumb_settings[quality_key]):
            refresh.append((dest, size, quality))
        else:
            shutil.copyfile(existing_asset(site.root, old), root / dest)
    if refresh:
        try:
            with Image.open(full_source) as raw:
                image = ImageOps.exif_transpose(raw)
                image = image.convert("RGBA" if ("A" in image.getbands() or "transparency" in image.info) else "RGB")
                for dest, size, quality in refresh:
                    variant = image.copy()
                    variant.thumbnail(size, Image.Resampling.LANCZOS)
                    variant.save(root / dest, "WEBP", quality=quality, method=6)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise ValueError(f"Не удалось обновить миниатюры «{item.label}»: {error}") from error
    return Photo(*refs, item.label)


def _edited_output(site, root, report):
    settings = load_settings(site.settings)
    if site.theme not in settings["PALETTES"]:
        raise ValueError("Неизвестная цветовая тема.")
    _validate_albums(site.albums)
    for folder, group in site.albums.items():
        relative_part(folder.as_posix())
        for i, part in enumerate(folder.parts):
            valid_album_name(part, PurePosixPath(*folder.parts[:i]))
        for item in group:
            if not valid_edit_name(item.filename) or not item.filename.lower().endswith(".webp"):
                raise ValueError("Недопустимое имя файла в редактируемом сайте.")
    install_assets(root)
    branding = {}
    for kind, source in (("logo", site.logo), ("favicon", site.favicon)):
        if source is None:
            continue
        source = Path(source).resolve(strict=True)
        rel = PurePosixPath(ASSET_DIR, source.name)
        original_names = {"logo": {"logo.png"}, "favicon": {"favicon.png", "favicon.ico"}}[kind]
        if source.parent == site.root / ASSET_DIR and source.name in original_names:
            shutil.copyfile(source, root / rel)
            branding[kind] = rel
        else:
            branding.update(install_branding(root, source if kind == "logo" else None,
                                            source if kind == "favicon" else None))
    albums = {}
    total = sum(len(group) for group in site.albums.values())
    done = 0
    report("photos", done, total)
    for folder, group in site.albums.items():
        albums[folder] = []
        for item in group:
            report("photos", done, total, item.label)
            if item.original:
                photo = _copy_edited_photo(site, root, item, folder, settings)
            else:
                photo = convert_photo(item.source, root, folder / item.filename[:-5], settings)
                photo = replace(photo, label=item.label)
            albums[folder].append(photo)
            done += 1
            report("photos", done, total, item.label)
    return render_site(root, albums, site.theme, site.title, site.description, report, branding, settings)


class BuildCancelled(Exception):
    """The user stopped before the result was moved into place."""


@dataclass(frozen=True)
class BuildProgress:
    step: str
    done: int = 0
    total: int | None = None
    detail: str = ""


def build(source, target, theme="slate", title="", description="", *,
          on_progress=None, is_cancelled=None, logo=None, favicon=None, settings=None):
    settings = load_settings(settings)
    if theme not in settings["PALETTES"]:
        raise ValueError("Выбери одну из доступных тем.")

    return _stage_build(source, target, lambda source, stage, report:
                        create_new(source, stage, theme, title, description, report, logo, favicon, settings),
                        on_progress, is_cancelled)


def build_edited(site, target, *, on_progress=None, is_cancelled=None):
    return _stage_build(site.root, target, lambda source, stage, report: _edited_output(site, stage, report),
                        on_progress, is_cancelled)


def _stage_build(source, target, create, on_progress, is_cancelled):
    def report(step, done=0, total=None, detail=""):
        if is_cancelled and is_cancelled():
            raise BuildCancelled()
        if on_progress:
            on_progress(BuildProgress(step, done, total, detail))

    report("inspect")
    source, target = check_paths(source, target, report)
    with tempfile.TemporaryDirectory(prefix=".gallery-build-", dir=target.parent) as temp:
        stage = Path(temp) / "site"
        stage.mkdir()
        count = create(source, stage, report)
        if target.exists():
            raise ValueError("Папка результата появилась во время сборки. Файлы не заменены.")
        report("finish")
        stage.rename(target)
    return count
