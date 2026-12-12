"""Local builder for new photo sites and existing gallery exports."""
from __future__ import annotations

import html
import json
import random
import os
import posixpath
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit

ASSETS = Path(__file__).with_name("assets")
THEMES = {"slate": "Сланец", "olive": "Олива"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
MARK = "gallery-builder-design"
ASSET_DIR = "_gallery_design"


def esc(value):
    return html.escape(str(value), quote=True)


def plain_tree(folder, report):
    """Do not follow symlinks or Windows junctions when copying or importing."""
    folders = [folder]
    checked = 0
    files = 0
    size = 0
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
                elif stat.S_ISREG(info.st_mode):
                    files += 1
                    size += info.st_size
                else:
                    raise ValueError(f"Необычный тип файла: {entry.path}")
    return files, size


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
    return source, target, plain_tree(source, report)


def relative_link(page, target):
    return quote(posixpath.relpath(target.as_posix(), page.parent.as_posix()), safe="/")


def local_target(page, href):
    try:
        parts = urlsplit(href)
    except ValueError:
        return None
    if parts.scheme or parts.netloc or not parts.path:
        return None
    raw = unquote(parts.path)
    if "\\" in raw:
        return None
    value = posixpath.normpath(raw.lstrip("/") if raw.startswith("/") else
                             posixpath.join(page.parent.as_posix(), raw))
    if value == ".." or value.startswith("../"):
        return None
    if raw.endswith("/"):
        value = posixpath.join(value, "index.html")
    return PurePosixPath(value)


def install_assets(root, include_js=False):
    assets = root / ASSET_DIR
    if assets.exists():
        raise ValueError(f"Название папки {ASSET_DIR} уже занято в исходном сайте.")
    assets.mkdir()
    shutil.copyfile(ASSETS / "gallery.css", assets / "gallery.css")
    if not include_js:
        shutil.copyfile(ASSETS / "legacy-nav.js", assets / "legacy-nav.js")
    if include_js:
        shutil.copyfile(ASSETS / "photos.js", assets / "photos.js")


def sorted_paths(root):
    return sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix().casefold())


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
    for child in children.get(folder, []):
        target = page_path(child)
        current = ' aria-current="page"' if target == page else ""
        links.append(f'<li><a href="{relative_link(page,target)}"{current}>{esc(names[target])}</a>'
                     + nav_list(page, children, names, child) + "</li>")
    return "<ul>" + "".join(links) + "</ul>" if links else ""


def mobile_nav(nav):
    if not nav:
        return ""
    return '<details class="gallery-mobile-nav"><summary>Разделы</summary><nav aria-label="Разделы">' + nav + "</nav></details>"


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


class LegacyNav(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.anchor = None
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "nav" and "site-menu" in (values.get("class") or "").split():
            self.active = True
        if self.active and tag == "a" and values.get("href"):
            self.anchor = (values["href"], [])

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            href, pieces = self.anchor
            self.links.append((href, "".join(pieces).strip()))
            self.anchor = None
        if tag == "nav":
            self.active = False


def branch_map(folders):
    children = {}
    folder_set = set(folders)
    for folder in folders:
        parent = folder.parent
        while parent != PurePosixPath(".") and parent not in folder_set:
            parent = parent.parent
        children.setdefault(parent, []).append(folder)
    return children


def choose_covers(root, images, folders):
    for base in ("thumbs", "photos"):
        files = images.get(base, [])
        if files:
            pairs = [(fp.relative_to(root / base).parts[:-1], PurePosixPath(fp.relative_to(root).as_posix())) for fp in files]
            result = {}
            for folder in folders:
                exact = next((rel for parts, rel in pairs if parts == folder.parts), None)
                deeper = next((rel for parts, rel in pairs if parts[:len(folder.parts)] == folder.parts), None)
                if exact or deeper:
                    result[folder] = exact or deeper
            return result
    return {}


LEGACY_CONTENT = re.compile(r'<main\b[^>]*\bcontent\b[^>]*>', re.I)
LEGACY_HOME_GALLERY = re.compile(
    r'''<section\b[^>]*\sclass\s*=\s*(?:"(?:[^"]*\s)?main-gallery(?:\s[^"]*)?"|'(?:[^']*\s)?main-gallery(?:\s[^']*)?')[^>]*>''',
    re.I,
)


LEGACY_INTRO = re.compile(
    r"""<section\b[^>]*\bclass\s*=\s*(?:"(?:[^"]*\s)?main-text(?:\s[^"]*)?"|'(?:[^']*\s)?main-text(?:\s[^']*)?')[^>]*>.*?</section\s*>""",
    re.I | re.S,
)
LEGACY_ALBUM_GALLERY = re.compile(
    r"""<div\b[^>]*\bclass\s*=\s*(?:"(?:[^"]*\s)?gallery(?:\s[^"]*)?"|'(?:[^']*\s)?gallery(?:\s[^']*)?')[^>]*>""",
    re.I,
)


def legacy_navigation(page, children, names, extras):
    def item(target, overview=False):
        active = ' aria-current="page"' if target == page else ""
        name = esc(names[target])
        wording = "Открыть раздел" if overview else name
        label = f' aria-label="Открыть раздел «{name}»"' if overview else ""
        return f'<a href="{relative_link(page, target)}"{active}{label}>{wording}</a>'

    rows = []
    for folder in children.get(PurePosixPath("."), []):
        target = page_path(folder)
        descendants = nav_list(page, children, names, folder)
        if descendants:
            descendants = descendants.replace("<ul>", "<ul><li>" + item(target, overview=True) + "</li>", 1)
            label = esc(names[target])
            rows.append(f'<li><details class="design-submenu"><summary>{label}</summary>'
                        f'<div class="design-popover">{descendants}</div></details></li>')
        else:
            rows.append(f'<li>{item(target)}</li>')
    for href, label, local in extras:
        if local:
            bits = urlsplit(href)
            href = relative_link(page, local) + (("?" + bits.query) if bits.query else "") + (("#" + bits.fragment) if bits.fragment else "")
        rows.append(f'<li><a href="{esc(href)}">{esc(label)}</a></li>')
    if not rows:
        return ""
    content = '<ul class="design-menu">' + "".join(rows) + '</ul>'
    return (
        '<nav class="design-nav design-nav-wide" aria-label="Разделы">' + content + '</nav>'
        '<details class="design-nav design-nav-small"><summary>Разделы</summary>'
        '<nav aria-label="Разделы">' + content + '</nav></details>'
    )


def restyle(source, root, theme, report, copy_summary):
    home = source / "index.html"
    if not home.is_file() or not (source / "photos").is_dir():
        raise ValueError("В исходной папке нужны index.html и папка photos.")
    home_text = home.read_text(encoding="utf-8-sig")
    parser = LegacyNav()
    parser.feed(home_text)
    if MARK in home_text:
        raise ValueError("Новый дизайн уже применён. Для другой палитры открой исходную папку.")
    if not parser.links or not (LEGACY_CONTENT.search(home_text) or LEGACY_HOME_GALLERY.search(home_text)):
        raise ValueError("Не нашёл меню и галерею старого генератора. Исходная папка не изменена.")
    files_total, bytes_total = copy_summary
    files_done = bytes_done = 0
    report("copy", 0, bytes_total, files_total=files_total)

    def copy_file(src, dst):
        nonlocal files_done, bytes_done
        with open(src, "rb") as src_file, open(dst, "wb") as dst_file:
            while True:
                block = src_file.read(1024 * 1024)
                if not block:
                    break
                dst_file.write(block)
                bytes_done += len(block)
                report("copy", bytes_done, bytes_total, Path(src).name, files_done, files_total)
        shutil.copystat(src, dst)
        files_done += 1
        report("copy", bytes_done, bytes_total, Path(src).name, files_done, files_total)
        return dst

    shutil.copytree(source, root, dirs_exist_ok=True, copy_function=copy_file)
    install_assets(root)
    names = {}
    extras = []
    front = PurePosixPath("index.html")
    for href, label in parser.links:
        link = local_target(front, href)
        if (link and link != front and link.name == "index.html"
                and (root / link).is_file() and label):
            names.setdefault(link, label)
        elif label:
            try:
                bits = urlsplit(href)
            except ValueError:
                continue
            if (bits.scheme or bits.netloc or bits.path) and bits.scheme.lower() in {"", "http", "https", "mailto", "tel"}:
                entry = (href, label, link)
                if entry not in extras:
                    extras.append(entry)
    folders = [page.parent for page in names]
    children = branch_map(folders)
    covers = choose_covers(root, {k: photo_files(root / k) for k in ("thumbs", "photos")}, folders)
    pages = [p for p in sorted_paths(root) if p.is_file() and p.suffix.lower() in {".htm", ".html"}]
    report("pages", 0, len(pages))
    converted = 0
    for target in pages:
        page = PurePosixPath(target.relative_to(root).as_posix())
        original = target.read_text(encoding="utf-8-sig")
        if not re.search(r"</head\s*>", original, re.I):
            raise ValueError(f"Не удалось найти <head> в {page}. Копия не создана.")
        if MARK in original:
            raise ValueError(f"В {page} уже применён новый дизайн. Выбери исходную папку старого сайта.")
        styled = re.sub(r"<html\b", f'<html data-gallery-layout="legacy" data-gallery-theme="{theme}"', original, count=1, flags=re.I)
        if styled == original:
            raise ValueError(f"Не удалось обработать {page}. Копия не создана.")
        stylesheet = relative_link(page, PurePosixPath(ASSET_DIR, "gallery.css"))
        styled = re.sub(r"</head\s*>", lambda m: f'<link rel="stylesheet" id="{MARK}" href="{stylesheet}">\n' + m[0], styled, count=1, flags=re.I)
        page_nav = LegacyNav()
        page_nav.feed(original)
        header = re.search(r"</header\s*>", styled, re.I)
        nav = legacy_navigation(page, children, names, extras) if header and page_nav.links else ""
        if nav:
            nav_script = relative_link(page, PurePosixPath(ASSET_DIR, "legacy-nav.js"))
            intro = LEGACY_INTRO.search(styled, header.end()) if page == front else None
            insert_at = intro.end() if intro else header.end()
            styled = styled[:insert_at] + "\n" + nav + "\n" + styled[insert_at:]
            styled = styled.replace('data-gallery-layout="legacy"', 'data-gallery-layout="legacy" data-design-menu', 1)
            styled = re.sub(r"</head\s*>", lambda m: f'<script src="{nav_script}" defer></script>\n' + m[0],
                            styled, count=1, flags=re.I)
        else:
            styled = styled.replace('data-gallery-layout="legacy"', 'data-gallery-layout="legacy" data-keep-menu', 1)
        # The original intro, photo grid, scripts and links remain unchanged.
        if page == front and LEGACY_HOME_GALLERY.search(styled):
            styled = styled.replace('data-gallery-layout="legacy"', 'data-gallery-layout="legacy" data-design-home', 1)
        else:
            known_album = page_path(page.parent) in names
            extra = (breadcrumb(page, names) if known_album else "")
            if page == front or known_album:
                extra += cards(page, children.get(page.parent, []), names, covers)
            if extra and LEGACY_CONTENT.search(styled):
                styled = LEGACY_CONTENT.sub(lambda m: m[0] + extra, styled, count=1)
            elif extra and known_album:
                styled = LEGACY_ALBUM_GALLERY.sub(lambda m: extra + m[0], styled, count=1)
        target.write_text(styled, encoding="utf-8")
        converted += 1
        report("pages", converted, len(pages), page.as_posix())
    return converted


@dataclass(frozen=True)
class Photo:
    thumb: PurePosixPath
    full: PurePosixPath
    label: str


def convert_photo(source, root, relative):
    from PIL import Image, ImageOps

    # Keep the source extension in the generated stem to distinguish a.jpg and a.png.
    output_name = relative.name + ".webp"
    full = PurePosixPath("photos", relative.parent, output_name)
    thumb = PurePosixPath("thumbs", relative.parent, output_name)
    for dest in (full, thumb):
        (root / dest).parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(source) as raw:
            image = ImageOps.exif_transpose(raw)
            image = image.convert("RGBA" if ("A" in image.getbands() or "transparency" in image.info) else "RGB")
            image.thumbnail((1800, 1800))
            image.save(root / full, "WEBP", quality=86)
            image.thumbnail((560, 560))
            image.save(root / thumb, "WEBP", quality=80)
    except (OSError, ValueError) as err:
        raise ValueError(f"Не удалось обработать фото {relative}: {err}") from err
    return Photo(thumb, full, relative.stem)


def nav_pages(page, pages):
    if len(pages) < 2:
        return ""
    parts = []
    for n, other in enumerate(pages, 1):
        parts.append(f'<span aria-current="page">{n}</span>' if other == page else
                     f'<a href="{relative_link(page, other)}" aria-label="Страница {n}">{n}</a>')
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


def new_page(root, page, title, lead, heading, content, nav, crumbs, options, theme, branding):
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
    section = f'<h2 class="page-heading">{esc(heading)}</h2>' if heading else lead
    sidebar = ('<aside class="sidebar"><nav class="site-menu" aria-label="Разделы">' + nav + "</nav></aside>") if nav else ""
    layout = "site-body" if nav else "site-single"
    rendered = f"""<!doctype html>
<html lang="ru" data-gallery-theme="{theme}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{prefix}{esc(title)}</title>{icon}<link rel="stylesheet" href="{css}">
{data}<script defer src="{js}"></script></head>
<body class="builder-page"><div class="shell">
<header class="topbar"><div class="topbar-inner"><div class="brand">{logo}<h1><a class="site-title" href="{home}">{esc(title)}</a></h1></div></div></header>
{mobile_nav(nav)}<section class="main-text">{section}</section>
<div class="{layout}">{sidebar}<main class="content">{crumbs}{content}{options}</main></div>
<footer>{esc(title)}</footer>
</div><dialog aria-label="Просмотр фотографий" data-photo-viewer>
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
        note = "" if featured else f'<span class="photo-label">{label}</span>'
        links.append(f'<a href="{relative_link(page, pic.full)}" data-full>'
                     f'<img src="{relative_link(page, pic.thumb)}" alt="{label}" loading="lazy">{note}</a>')
    attr = ' data-featured aria-label="Фотографии на главной"' if featured else ''
    css = "gallery home-showcase" if featured else "gallery"
    return f'<div class="{css}" data-photo-gallery{attr}>' + "".join(links) + "</div>"


def create_new(source, root, theme, title, description, report, logo, favicon):
    if not title.strip():
        raise ValueError("Введи название сайта.")
    pics = photo_files(source)
    if not pics:
        raise ValueError("В выбранной папке нет фотографий JPEG, PNG или WebP.")
    reserved = {"photos", "thumbs", ASSET_DIR, "index.html"}
    install_assets(root, include_js=True)
    branding = install_branding(root, logo, favicon) if logo or favicon else {}
    albums = {}
    report("photos", 0, len(pics))
    for done, src in enumerate(pics, 1):
        relative = PurePosixPath(src.relative_to(source).as_posix())
        if len(relative.parts) > 1 and relative.parts[0].casefold() in reserved:
            raise ValueError(f"Имя раздела «{relative.parts[0]}» зарезервировано. Переименуй исходную папку.")
        report("photos", done - 1, len(pics), src.name)
        albums.setdefault(relative.parent, []).append(convert_photo(src, root, relative))
        report("photos", done, len(pics), src.name)
        for folder in relative.parent.parents:
            albums.setdefault(folder, [])
    albums.setdefault(PurePosixPath("."), [])
    folders = sorted((p for p in albums if p != PurePosixPath(".")), key=lambda p:p.as_posix().casefold())
    def album_page(folder):
        # Make separate paging files without colliding with nested album directories.
        return page_path(folder)
    names = {album_page(f): f.name for f in folders}
    children = branch_map(folders)
    all_albums = list(albums.items())
    home = PurePosixPath("index.html")
    all_photos = [pic for _, group in all_albums for pic in group]
    home_data = [[relative_link(home, photo.full), relative_link(home, photo.thumb), photo.label]
                 for photo in all_photos]
    # A local script works when index.html is opened directly as well as over HTTP.
    (root / ASSET_DIR / "home-photos.js").write_text(
        "window.galleryHomePhotos = " + json.dumps(home_data, ensure_ascii=True) + ";\n",
        encoding="utf-8")
    showcase = photo_grid(home, random.sample(all_photos, min(4, len(all_photos))), featured=True)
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
    per_page = 30
    page_count = sum(max(1, (len(items) + per_page - 1) // per_page) for items in visible.values())
    report("pages", 0, page_count)
    for folder in [PurePosixPath("."), *folders]:
        photos = visible[folder]
        chunks = [photos[i:i+per_page] for i in range(0,len(photos),per_page)] or [[]]
        pages = [album_page(folder)] + [folder / f"_page_{n}.html" for n in range(2,len(chunks)+1)]
        for page, chunk in zip(pages,chunks):
            grid = photo_grid(page, chunk)
            if page == home and grid:
                grid = '<h2 class="gallery-label">Все фотографии в корне</h2>' + grid
            section_cards = cards(page,children.get(folder,[]),names,covers) if page == pages[0] else ""
            new_page(root,page,title.strip(),intro,folder.name if folder != PurePosixPath(".") else "",
                     (showcase if page == home else "") + section_cards + grid,
                     nav_list(page,children,names),breadcrumb(page,names),nav_pages(page,pages),theme,branding)
            count += 1
            report("pages", count, page_count, page.as_posix())
    return count


class BuildCancelled(Exception):
    """The user stopped before the result was moved into place."""


@dataclass(frozen=True)
class BuildProgress:
    step: str
    done: int = 0
    total: int | None = None
    detail: str = ""
    files_done: int = 0
    files_total: int = 0


def build(mode, source, target, theme="slate", title="", description="", *,
          on_progress=None, is_cancelled=None, logo=None, favicon=None):
    if theme not in THEMES or mode not in {"new", "restyle"}:
        raise ValueError("Выбери режим и одну из двух тем.")

    def report(step, done=0, total=None, detail="", files_done=0, files_total=0):
        if is_cancelled and is_cancelled():
            raise BuildCancelled()
        if on_progress:
            on_progress(BuildProgress(step, done, total, detail, files_done, files_total))

    report("inspect")
    source, target, copy_summary = check_paths(source, target, report)
    # Write a complete result next to the destination; nothing partial appears at the final path.
    with tempfile.TemporaryDirectory(prefix=".gallery-build-", dir=target.parent) as temp:
        stage = Path(temp) / "site"
        stage.mkdir()
        count = (restyle(source, stage, theme, report, copy_summary) if mode == "restyle" else
                 create_new(source, stage, theme, title, description, report, logo, favicon))
        if target.exists():
            raise ValueError("Папка результата появилась во время сборки. Файлы не заменены.")
        report("finish")
        stage.rename(target)
    return count
