#v1.0
from pathlib import Path
import shutil
import math
import re
import sys
import os
import random
import json
import urllib.request
from urllib.parse import quote
from jinja2 import Template
from PIL import Image

try:
    from tqdm import tqdm
except Exception:
    # fallback simple iterator if tqdm is not available
    tqdm = lambda x, **kw: x



# locate config.json:
env_cfg = os.environ.get('GALLERY_CONFIG')
if env_cfg:
    CONFIG_PATH = Path(env_cfg)
else:
    if getattr(sys, 'frozen', False):
        # When frozen by PyInstaller, try to find config next to the executable
        exe_path = Path(sys.argv[0]).resolve()
        exe_dir = exe_path.parent
        meipass_dir = Path(getattr(sys, '_MEIPASS', '')) if getattr(sys, '_MEIPASS', None) else None

        if (exe_dir / "config.json").exists():
            CONFIG_PATH = exe_dir / "config.json"
        elif meipass_dir and (meipass_dir / "config.json").exists():
            CONFIG_PATH = meipass_dir / "config.json"
        else:
            CONFIG_PATH = exe_dir / "config.json"
    else:
        # default: config.json next to the script
        CONFIG_PATH = Path(__file__).resolve().parent / "config.json"

def load_config():
    # Ensure configuration file exists
    if not CONFIG_PATH.exists():
        print(f"Error: config.json not found at: {CONFIG_PATH}")
        sys.exit(1)

    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    except Exception as e:
        print(f"Error: failed to read/parse config.json: {e}")
        sys.exit(1)

    if not isinstance(cfg, dict):
        print("Error: config.json must contain a JSON object (dictionary) with settings.")
        sys.exit(1)

    required = [
        "GALLERY_DIR", "IMAGES_DIR", "MAIN_DIR", "OUTPUT_DIR", "FAVICON_SRC_DIR",
        "THUMB_SIZE", "MAIN_THUMB_SIZE", "THUMB_QUALITY", "MAIN_THUMB_QUALITY", "FULL_QUALITY",
        "COLUMNS", "ROWS", "TITLE", "TITLE_FONT_FAMILY", "TITLE_FONT_SIZE_PX", "TITLE_FONT_COLOR",
        "MAIN_TEXT_FONT_FAMILY", "MAIN_TEXT_FONT_SIZE_PX", "MAIN_TEXT_FONT_COLOR",
        "MAIN_COUNT", "FORCE_RECREATE", "CLEAN_NON_WEBP", "FULL_CROP", "FULL_LONG_SIDE_PX",
        "BAGUETTE_CSS_URL", "BAGUETTE_JS_URL"
    ]

    missing = [k for k in required if k not in cfg]
    if missing:
        print("Error: the following required keys are missing in config.json:")
        for k in missing:
            print("  -", k)
        sys.exit(1)

    # Normalize types/paths
    try:
        cfg['GALLERY_DIR'] = Path(cfg['GALLERY_DIR'])
        cfg['IMAGES_DIR'] = Path(cfg['IMAGES_DIR'])
        cfg['MAIN_DIR'] = Path(cfg['MAIN_DIR'])
        cfg['OUTPUT_DIR'] = Path(cfg['OUTPUT_DIR'])
        cfg['FAVICON_SRC_DIR'] = Path(cfg['FAVICON_SRC_DIR'])

        cfg['THUMB_SIZE'] = tuple(cfg['THUMB_SIZE'])
        cfg['MAIN_THUMB_SIZE'] = tuple(cfg['MAIN_THUMB_SIZE'])

        if 'PER_PAGE' not in cfg:
            cfg['PER_PAGE'] = None

        cfg['THUMB_QUALITY'] = int(cfg['THUMB_QUALITY'])
        cfg['MAIN_THUMB_QUALITY'] = int(cfg['MAIN_THUMB_QUALITY'])
        cfg['FULL_QUALITY'] = int(cfg['FULL_QUALITY'])
        cfg['COLUMNS'] = int(cfg['COLUMNS'])
        cfg['ROWS'] = int(cfg['ROWS'])
        cfg['TITLE_FONT_SIZE_PX'] = int(cfg['TITLE_FONT_SIZE_PX'])
        cfg['MENU_FONT_SIZE_PX'] = int(cfg.get('MENU_FONT_SIZE_PX', 16))
        cfg['SUBMENU_FONT_SIZE_PX'] = int(cfg.get('SUBMENU_FONT_SIZE_PX', 15))
        cfg['MAIN_TEXT_FONT_SIZE_PX'] = int(cfg['MAIN_TEXT_FONT_SIZE_PX'])
        cfg['SUBMENU_MIN_WIDTH_PX'] = int(cfg.get('SUBMENU_MIN_WIDTH_PX', 220))

        cfg['MAIN_COUNT'] = int(cfg['MAIN_COUNT'])
        cfg['FORCE_RECREATE'] = bool(cfg['FORCE_RECREATE'])
        cfg['CLEAN_NON_WEBP'] = bool(cfg['CLEAN_NON_WEBP'])
        cfg['FULL_CROP'] = bool(cfg['FULL_CROP'])
        cfg['FULL_LONG_SIDE_PX'] = int(cfg['FULL_LONG_SIDE_PX'])
    except Exception as e:
        print("Error in config.json values (invalid type/format):", e)
        sys.exit(1)

    # compute PER_PAGE if it was null
    if cfg['PER_PAGE'] is None:
        cfg['PER_PAGE'] = int(cfg['COLUMNS']) * int(cfg['ROWS'])
    else:
        cfg['PER_PAGE'] = int(cfg['PER_PAGE'])

    return cfg

cfg = load_config()
GLOBAL_LOGO_LINK = None

# Shortcut vars from cfg
GALLERY_DIR = cfg['GALLERY_DIR']
IMAGES_DIR = cfg['IMAGES_DIR']
MAIN_DIR = cfg['MAIN_DIR']
OUTPUT_DIR = cfg['OUTPUT_DIR']
FAVICON_SRC_DIR = cfg['FAVICON_SRC_DIR']

THUMB_SIZE = cfg['THUMB_SIZE']
MAIN_THUMB_SIZE = cfg['MAIN_THUMB_SIZE']
THUMB_QUALITY = int(cfg['THUMB_QUALITY'])
MAIN_THUMB_QUALITY = int(cfg['MAIN_THUMB_QUALITY'])
FULL_QUALITY = int(cfg['FULL_QUALITY'])

COLUMNS = int(cfg['COLUMNS'])
ROWS = int(cfg['ROWS'])
PER_PAGE = int(cfg['PER_PAGE'])

TITLE = cfg['TITLE']
TITLE_FONT_FAMILY = cfg['TITLE_FONT_FAMILY']
TITLE_FONT_SIZE_PX = int(cfg['TITLE_FONT_SIZE_PX'])
TITLE_FONT_COLOR = cfg['TITLE_FONT_COLOR']
PAGE_HEADING_FONT_SIZE_PX = max(12, int(round(TITLE_FONT_SIZE_PX * 0.78)))

MENU_FONT_FAMILY = cfg.get('MENU_FONT_FAMILY', "Arial, Helvetica, sans-serif")
MENU_FONT_SIZE_PX = int(cfg.get('MENU_FONT_SIZE_PX', 16))
MENU_FONT_COLOR = cfg.get('MENU_FONT_COLOR', "#333333")

SUBMENU_FONT_FAMILY = cfg.get('SUBMENU_FONT_FAMILY', "Arial, Helvetica, sans-serif")
SUBMENU_FONT_SIZE_PX = int(cfg.get('SUBMENU_FONT_SIZE_PX', 15))
SUBMENU_FONT_COLOR = cfg.get('SUBMENU_FONT_COLOR', "#333333")
SUBMENU_MIN_WIDTH_PX = int(cfg.get('SUBMENU_MIN_WIDTH_PX', 220))

MAIN_TEXT_FONT_FAMILY = cfg['MAIN_TEXT_FONT_FAMILY']
MAIN_TEXT_FONT_SIZE_PX = int(cfg['MAIN_TEXT_FONT_SIZE_PX'])
MAIN_TEXT_FONT_COLOR = cfg['MAIN_TEXT_FONT_COLOR']

MAIN_COUNT = int(cfg.get('MAIN_COUNT', 4))
FORCE_RECREATE = bool(cfg.get('FORCE_RECREATE', False))
CLEAN_NON_WEBP = bool(cfg.get('CLEAN_NON_WEBP', False))

FULL_CROP = bool(cfg.get('FULL_CROP', True))
FULL_LONG_SIDE_PX = int(cfg.get('FULL_LONG_SIDE_PX', 800))

BAGUETTE_CSS_URL = cfg['BAGUETTE_CSS_URL']
BAGUETTE_JS_URL = cfg['BAGUETTE_JS_URL']

SRC_EXTS = {'.jpg', '.jpeg', '.png'}

# ----------------- utilities -----------------
def natural_sort_key(s: str):
    # alphanumeric natural sort key (numbers are compared numerically)
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', s)]

def url_quote_path(path: Path):
    # produce a URL-quoted path with forward slashes
    return quote(str(path).replace('\\', '/'))

def ensure_dirs(out_dir: Path):
    # create directory tree required for site output
    (out_dir / "photos").mkdir(parents=True, exist_ok=True)
    (out_dir / "thumbs").mkdir(parents=True, exist_ok=True)
    (out_dir / "thumbs_main").mkdir(parents=True, exist_ok=True)
    (out_dir / "assets" / "css").mkdir(parents=True, exist_ok=True)
    (out_dir / "assets" / "js").mkdir(parents=True, exist_ok=True)
    (out_dir / "assets" / "data").mkdir(parents=True, exist_ok=True)
    (out_dir / "favicon").mkdir(parents=True, exist_ok=True)

def download_asset(url: str, dest: Path):
    # download a remote asset into dest; return True on success
    try:
        print(f"Downloading {url} -> {dest}")
        urllib.request.urlretrieve(url, dest)
        return True
    except Exception as e:
        print(f"Warning: failed to download {url}: {e}")
        return False

def clean_non_webp(out_dir: Path):
    # if configured, delete non-webp images from output to avoid duplicates
    if not CLEAN_NON_WEBP:
        return
    exts = ('.jpg', '.jpeg', '.png')
    print("CLEAN_NON_WEBP=True: removing jpg/png files from output...")
    for root, _, files in os.walk(out_dir):
        for fn in files:
            if fn.lower().endswith(exts):
                try:
                    fp = Path(root) / fn
                    fp.unlink()
                    print("Removed:", fp)
                except Exception as e:
                    print("Failed to remove", fp, ":", e)

# ------------- webp conversion -------------
def save_webp_from_source(src: Path, dest: Path, quality=85, force=False, crop=True, long_side_px=1600, target_aspect=None):
    # Convert a source image to webp and optionally crop/resize it.
    # If force=False and destination is newer than source, skip conversion.
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and not force:
            try:
                if dest.stat().st_mtime >= src.stat().st_mtime:
                    return
            except Exception:
                pass

        with Image.open(src) as im:
            ow, oh = im.size
            if ow <= 0 or oh <= 0:
                return
            has_alpha = (im.mode in ("RGBA", "LA")) or ('transparency' in im.info)

            try:
                long_side_px = int(long_side_px) if long_side_px is not None else None
            except Exception:
                long_side_px = None

            if not crop:
                # scale preserving aspect ratio so the longest side is long_side_px (if given)
                if long_side_px and long_side_px > 0:
                    max_src = max(ow, oh)
                    if max_src == 0:
                        return
                    scale = long_side_px / max_src
                    new_w = max(1, int(round(ow * scale)))
                    new_h = max(1, int(round(oh * scale)))
                    resized = im.resize((new_w, new_h), Image.LANCZOS)
                else:
                    resized = im.copy()

                if has_alpha:
                    out_im = resized.convert("RGBA")
                    out_im.save(dest, "WEBP", quality=quality, method=6)
                else:
                    out_im = resized.convert("RGB")
                    out_im.save(dest, "WEBP", quality=quality, method=6)
                return

            # When cropping: determine target aspect ratio
            if target_aspect and isinstance(target_aspect, (tuple, list)) and len(target_aspect) == 2:
                tw_aspect, th_aspect = target_aspect
            else:
                tw_aspect, th_aspect = MAIN_THUMB_SIZE

            # If target dimensions invalid, fallback to scaling only
            if tw_aspect <= 0 or th_aspect <= 0:
                if long_side_px and long_side_px > 0:
                    max_src = max(ow, oh)
                    scale = long_side_px / max_src
                    new_w = max(1, int(round(ow * scale)))
                    new_h = max(1, int(round(oh * scale)))
                    resized = im.resize((new_w, new_h), Image.LANCZOS)
                    if has_alpha:
                        out_im = resized.convert("RGBA")
                        out_im.save(dest, "WEBP", quality=quality, method=6)
                    else:
                        out_im = resized.convert("RGB")
                        out_im.save(dest, "WEBP", quality=quality, method=6)
                return

            target_ratio = float(tw_aspect) / float(th_aspect)
            current_ratio = ow / oh

            # center-crop to the target aspect ratio
            if current_ratio > target_ratio:
                new_width = int(oh * target_ratio)
                left = (ow - new_width) // 2
                box = (left, 0, left + new_width, oh)
            else:
                new_height = int(ow / target_ratio)
                top = (oh - new_height) // 2
                box = (0, top, ow, top + new_height)

            cropped = im.crop(box)

            cw, ch = cropped.size
            if long_side_px and long_side_px > 0:
                max_c = max(cw, ch)
                scale = long_side_px / max_c
                new_w = max(1, int(round(cw * scale)))
                new_h = max(1, int(round(ch * scale)))
                resized = cropped.resize((new_w, new_h), Image.LANCZOS)
            else:
                resized = cropped

            if has_alpha:
                out_im = resized.convert("RGBA")
                out_im.save(dest, "WEBP", quality=quality, method=6)
            else:
                out_im = resized.convert("RGB")
                out_im.save(dest, "WEBP", quality=quality, method=6)

    except Exception as e:
        print(f"Error converting to webp: {src} -> {dest}: {e}")

def create_thumbnail_webp(src: Path, dest: Path, size=(300, 200), quality=80, force=False):
    # Create a thumbnail webp keeping the aspect ratio; do not upscale.
    tw, th = size
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and not force:
            try:
                if dest.stat().st_mtime >= src.stat().st_mtime:
                    return
            except Exception:
                pass
        with Image.open(src) as im:
            ow, oh = im.size
            if ow <= 0 or oh <= 0:
                return

            scale = min(float(tw) / ow, float(th) / oh)
            if scale < 1.0:
                new_w = max(1, int(round(ow * scale)))
                new_h = max(1, int(round(oh * scale)))
                resized = im.resize((new_w, new_h), Image.LANCZOS)
            else:
                resized = im.copy()
            has_alpha = (resized.mode in ("RGBA", "LA")) or ('transparency' in resized.info)
            if has_alpha:
                out_im = resized.convert("RGBA")
                out_im.save(dest, "WEBP", quality=quality, method=6)
            else:
                out_im = resized.convert("RGB")
                out_im.save(dest, "WEBP", quality=quality, method=6)
    except Exception as e:
        print(f"Error creating thumbnail for {src}: {e}")

# ------------- scan folders / menu -------------
def build_folder_nodes(root: Path):
    # Build a tree of folders relative to root.
    root = Path(root)
    nodes = {'': {'name':'', 'rel':'', 'children':[]}}
    for dirpath, dirnames, _ in os.walk(root):
        for d in dirnames:
            full = Path(dirpath) / d
            rel = str(full.relative_to(root)).replace('\\','/')
            nodes[rel] = {'name': d, 'rel': rel, 'children': []}
    for rel in list(nodes.keys()):
        if rel == '':
            continue
        parent = str(Path(rel).parent)
        if parent == '.':
            parent = ''
        parent = parent.replace('\\','/')
        if parent not in nodes:
            parent = ''
        nodes[parent]['children'].append(nodes[rel])
    def sort_children(node):
        node['children'].sort(key=lambda x: natural_sort_key(x['name']))
        for c in node['children']:
            sort_children(c)
    sort_children(nodes[''])
    return nodes['']['children']

def collect_all_images(root: Path):
    # Recursively collect all source image files with accepted extensions
    items = []
    for p in root.rglob('*'):
        if p.is_file() and p.suffix.lower() in SRC_EXTS:
            items.append(p)
    items.sort(key=lambda p: natural_sort_key(p.name))
    return items

# ------------- templates -------------
PAGE_TEMPLATE = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link href="https://fonts.googleapis.com/css2?family=Merriweather:wght@400;700&family=Roboto:wght@400;500;700&display=swap" rel="stylesheet">
<title>{{ title }}{% if page_number>1 %} — page {{ page_number }}{% endif %}</title>
{% if favicon_link %}
<link rel="icon" href="{{ favicon_link }}" type="{{ favicon_type }}">
{% endif %}
<link rel="stylesheet" href="{{ base_path }}assets/css/baguetteBox.min.css">
<link rel="stylesheet" href="{{ base_path }}assets/css/styles.css">
</head>
<body>
<div class="container">
  <header class="topbar">
    <div class="container topbar-inner">
      <div class="brand">
        {% if logo_link %}
          <img class="site-logo" src="{{ base_path }}{{ logo_link }}" alt="{{ title }} logo">
        {% endif %}
        <h1 style="margin:0;"><a class="site-title" href="{{ base_path }}index.html">{{ title }}</a></h1>
      </div>

      <!-- keep menu-toggle in header for mobile; the actual <nav> will be placed below (sidebar in desktop) -->
      <button class="menu-toggle" aria-expanded="false" aria-label="Toggle menu">
        <span class="bar"></span>
      </button>
    </div>
  </header>

  <!-- main-text / description (full width under header) -->
  {% if is_main %}
    <section class="main-text">{{ main_text|safe }}</section>
  {% else %}
    <section class="main-text"><h2 class="page-heading">{{ page_heading }}</h2></section>
  {% endif %}

  <!-- site-body: on desktop becomes two-column grid (sidebar + content) -->
  <div class="site-body">

    <!-- Sidebar / navigation (vertical on desktop; slide-out on mobile) -->
    <aside class="sidebar">
      <nav class="site-menu" aria-label="Main navigation">
        {% macro render_menu(items) -%}
          <ul class="menu">
          {%- for it in items %}
            {%- set has_children = (it.children and it.children|length > 0) %}
            <li class="menu-item{% if has_children %} has-sub{% endif %}">
              <a href="{{ base_path }}{{ it.link }}">{{ it.name }}</a>
              {% if has_children %}
                {{ render_menu(it.children) }}
              {% endif %}
            </li>
          {%- endfor %}
          </ul>
        {%- endmacro %}
        {{ render_menu(menu) }}
      </nav>
    </aside>

    <!-- Main content: either main-gallery or folder gallery -->
    <main class="content">
      {% if is_main %}
        <!-- main-gallery: initially server-rendered (fallback), but JS will replace with random ones on each visit -->
        <section class="main-gallery server-main-gallery">
          {% for img in main_images %}
            <a href="{{ base_path }}{{ img.full_url }}" data-caption="{{ img.caption }}">
              <img src="{{ base_path }}{{ img.main_thumb_url }}" alt="{{ img.caption }}">
            </a>
          {% endfor %}
        </section>
      {% else %}
        <div class="gallery" style="--cols: {{ columns }};">
        {% for img in images %}
          <a href="{{ base_path }}{{ img.full_url }}" data-caption="{{ img.caption }}">
            <img src="{{ base_path }}{{ img.thumb_url }}" alt="{{ img.caption }}">
          </a>
        {% endfor %}
        </div>

        <div class="pagination">
          {% if prev_link %}
            <a class="page-link" href="{{ base_path }}{{ prev_link }}">← Prev</a>
          {% endif %}
          {% for p in pages %}
            {% if p.is_current %}
              <span class="page current">{{ p.num }}</span>
            {% else %}
              <a class="page" href="{{ base_path }}{{ p.link }}">{{ p.num }}</a>
            {% endif %}
          {% endfor %}
          {% if next_link %}
            <a class="page-link" href="{{ base_path }}{{ next_link }}">Next →</a>
          {% endif %}
        </div>
      {% endif %}
    </main>

  </div> <!-- .site-body -->

</div> <!-- .container -->

<!-- expose some globals for gallery.js -->
<script>window.BASE_PATH = "{{ base_path }}"; window.MAIN_COUNT = {{ main_count }};</script>

<script src="{{ base_path }}assets/js/baguetteBox.min.js"></script>
<script src="{{ base_path }}assets/js/gallery.js"></script>
</body>
</html>
"""

STYLES_CSS_TEMPLATE = """
:root{
  --gap:10px;
  --thumb-height: __THUMB_HEIGHT__px;
}
body{
  font-family: Arial, Helvetica, sans-serif;
  margin:0; padding:20px; background:#f7f7f7; color:#222;
}
.container{
  max-width:1100px;
  margin:0 auto;
  background:#fff;
  padding:20px;
  box-shadow:0 0 8px rgba(0,0,0,0.06);
  overflow-x: visible; /* allow overflowing submenus to be visible (otherwise clipped) */
}
.site-title{ text-decoration:none; color: inherit; }
h1{ margin:0 0 8px 0; text-align:center; font-family: __TITLE_FONT_FAMILY__; font-size: __TITLE_FONT_SIZE_PX__px; }
h1 a.site-title { color: __TITLE_FONT_COLOR__; }

.page-heading {
  font-family: __TITLE_FONT_FAMILY__;
  font-size: __PAGE_HEADING_FONT_SIZE_PX__px;
  color: __TITLE_FONT_COLOR__;
  margin: 6px 0 12px 0;
  text-align: center;
  font-weight: 500;
}

/* Topbar/header */
.topbar { width:100%; background:#fff; border-bottom:1px solid rgba(0,0,0,0.06); position:relative; z-index:60; }
.topbar .topbar-inner { max-width:1100px; margin:0 auto; padding:8px 16px; display:flex; align-items:center; justify-content:space-between; gap:12px; box-sizing:border-box; }
.brand { display:flex; align-items:center; gap:12px; }

/* logo styles */
.site-logo{
    height: 8em;
    width: auto;
    display:block;
    object-fit:contain;
    margin-right:10px;
    flex-shrink:0;
}

/* hamburger button */
.menu-toggle { display:none; width:40px; height:40px; border:0; background:transparent; align-items:center; justify-content:center; cursor:pointer; }
.menu-toggle .bar { display:block; width:22px; height:2px; background:#222; position:relative; }
.menu-toggle .bar::before, .menu-toggle .bar::after { content:""; position:absolute; left:0; width:22px; height:2px; background:#222; }
.menu-toggle .bar::before { top:-6px; } .menu-toggle .bar::after { top:6px; }

/* main-text (description) */
.main-text{
  font-family: __MAIN_TEXT_FONT_FAMILY__;
  font-size: __MAIN_TEXT_FONT_SIZE_PX__px;
  color: __MAIN_TEXT_FONT_COLOR__;
  margin:12px 0 18px 0;
  text-align:left;
  display:block;
}

/* site-body: by default stacked (mobile/tablet) */
.site-body { display:block; }

/* Sidebar (nav) and content defaults (mobile-first). The UL.menu is used for both slide-out and sidebar */
.sidebar { margin-bottom: 12px; }
.site-menu { box-sizing:border-box; }

/* menu list base (mobile/header default) */
.menu{ list-style:none; margin:0; padding:0; display:flex; gap:24px; justify-content:center; align-items:center; max-width:1100px; margin-left:auto; margin-right:auto; box-sizing:border-box; }
.menu-item{ position:relative; display:block; } 
.menu-item > a{
  display:inline-block;
  vertical-align:middle;
  text-decoration:none;
  color: __MENU_FONT_COLOR__;
  font-family: __MENU_FONT_FAMILY__;
  font-size: __MENU_FONT_SIZE_PX__px;
  line-height:1.2;
  padding:8px 16px;
  background:transparent;
  border-radius:6px;
  box-sizing:border-box;
  cursor:pointer;
  white-space:nowrap;
}
.menu-item > a:hover{ background:#eee; }

/* ---------- desktop (>=900px): switch to two-column layout with left sidebar ---------- */
@media (min-width:900px) {
  .container { max-width:1200px; }
  
    
  .topbar .topbar-inner { justify-content: center; }

  .site-body {
    display: grid;
    grid-template-columns: 260px 1fr; /* sidebar fixed, content flexible */
    gap: 24px;
    align-items: start;
    overflow: visible;
  }

  /* Sidebar specific */
  .sidebar { order: 0; }
  .sidebar .site-menu { position: static; }
  .sidebar .menu {
    display:flex;
    flex-direction:column;
    gap:0;
    padding:8px 4px;
    background: transparent;
    box-shadow:none;
    transform:none;
    width:100%;
    max-height: none;
    height: auto;
    overflow: visible;
    align-items: stretch;
    justify-content: flex-start;
  }

  .sidebar .menu > li { border-bottom: 1px solid rgba(0,0,0,0.04); }
  .sidebar .menu > li > a {
    display:flex;
    align-items:center;
    justify-content:flex-start;
    padding:10px 14px;
    font-size: 16px;
    white-space:normal;
    overflow:hidden;
    text-overflow:ellipsis;
    text-align:left;
  }

  .sidebar .menu li { position: relative; }

  .sidebar .menu .menu {
    position: absolute;
    left: calc(100% - 6px);
    right: auto;
    top: 0;
    transform: none;
    transform-origin: left top;
    visibility: hidden;
    opacity: 0;
    pointer-events: none;
    display: block;
    background: #fff;
    padding: 6px;
    box-shadow: 0 8px 26px rgba(0,0,0,0.12);
    border-radius: 6px;
    min-width: __SUBMENU_MIN_WIDTH_PX__px;
    white-space: nowrap;
    z-index: 9999;
    transition: opacity .12s ease;
  }


  .sidebar .menu li:hover > .menu,
  .sidebar .menu li:focus-within > .menu,
  .sidebar .menu .menu:hover {
    visibility: visible;
    opacity: 1;
    pointer-events: auto;
  }


  .sidebar .menu > li > a { padding-right: 22px; }


  .content { min-width: 0; } /* allow flex items to shrink correctly */
  .gallery{ margin-bottom:16px; }
}


@media (min-width:701px) {
  .topbar .menu .menu{
    position:absolute;
    top: calc(100% - 6px);
    left: 50%;
    transform: translateX(-50%);
    opacity: 0;
    visibility: hidden;
    pointer-events: none;
    transition: opacity 140ms ease, transform 140ms ease;
    display:flex;
    flex-direction:column;
    gap:6px;
    background:#fff;
    padding:6px;
    box-shadow:0 6px 14px rgba(0,0,0,0.10);
    border-radius:6px;
    min-width: auto;
    width: auto;
    box-sizing: border-box;
    z-index: 150;
  }
  .topbar .menu-item:hover > .menu,
  .topbar .menu-item:focus-within > .menu {
    opacity:1;
    visibility:visible;
    pointer-events:auto;
    transform: translateX(-50%) translateY(0);
  }
}

/* ---------- mobile (<=700px): slide-out vertical menu (unchanged behavior) ---------- */
@media (max-width: 700px) {
  .menu-toggle { display:flex; }

  /* Hide logo on very small screens if needed (unchanged from before) */
  .site-logo { display: none !important; }

  .menu {
    position: fixed;
    top: 0;
    right: 0;
    height: 100vh;
    width: 280px;
    max-width: 90%;
    background:#fff;
    flex-direction:column;
    padding:64px 0 16px 0;
    box-shadow:-8px 0 24px rgba(0,0,0,0.12);
    transform: translateX(100%);
    transition: transform .22s ease;
    overflow-y:auto;
    z-index:75;
    display:flex;
  }
  .menu.open { transform: translateX(0); }

  .menu, .menu ul, .menu li { margin:0; padding:0; }

  .menu > li {
    display:block;
    width:100%;
    box-sizing:border-box;
  }
  .menu > li > a {
    display:flex;
    align-items:center;
    justify-content:space-between;
    width:100%;
    padding:12px 16px;
    text-decoration:none;
    color: __MENU_FONT_COLOR__;
    font-family: __MENU_FONT_FAMILY__;
    font-size: 16px;
    line-height:1;
    box-sizing:border-box;
    white-space:nowrap;
    overflow:hidden;
    text-overflow:ellipsis;
    background:transparent;
  }

  .menu .menu {
    position: static;
    transform:none;
    opacity:1;
    visibility:visible;
    box-shadow:none;
    padding-left:12px;
    max-height:0;
    overflow:hidden;
    transition: max-height .22s ease;
    display:block;
  }
  .menu .menu.open { max-height: 2000px; }

  .menu > li.has-sub > a::after {
    content: "▸";
    margin-left:12px;
    font-size:18px;
    line-height:1;
    transform:rotate(0);
    transition: transform .18s ease;
    opacity:0.9;
  }
  .menu > li.has-sub.open > a::after { transform:rotate(90deg); }

  .menu > li + li > a { border-top: 1px solid rgba(0,0,0,0.04); }

  .topbar .topbar-inner { padding:8px 12px; }
  body.menu-open { overflow:hidden; }
}

/* gallery styles */
.gallery{
  display:grid;
  gap: var(--gap);
  margin-bottom:16px;
  grid-template-columns: repeat(var(--cols, 3), 1fr);
}
.gallery a{ display:block; overflow:hidden; border-radius:4px; }
.gallery img{ width:100%; height:auto; object-fit:contain; display:block; }

.main-gallery{ display:grid; grid-template-columns: repeat(2,1fr); gap: var(--gap); margin:12px 0 20px 0; }
.main-gallery a{ display:block; overflow:hidden; border-radius:6px; }
.main-gallery img{ width:100%; height:auto; object-fit:contain; display:block; }

/* pagination */
.pagination{ display:flex; gap:8px; flex-wrap:wrap; align-items:center; justify-content:center; margin:16px 0; }
.page, .page-link{ padding:6px 10px; background:#eee; color:#111; text-decoration:none; border-radius:4px; }
.page.current{ background:#333; color:#fff; }
.page-link{ background:#ddd; }

footer{ font-size:12px; color:#666; margin-top:12px; text-align:center; }

/* responsive tweaks */
@media (max-width:900px){
  .gallery{ grid-template-columns: repeat(2, 1fr); }
}

/* phones */
@media (max-width:700px){
  .gallery{ grid-template-columns: 1fr !important; }
  .main-gallery{ grid-template-columns: 1fr !important; }
}

@media (max-width:480px){
  .gallery{ grid-template-columns: 1fr; }
  :root{ --thumb-height:180px; }
  .main-gallery img{ aspect-ratio: __MAIN_ASPECT_W__ / __MAIN_ASPECT_H__; }
}
"""

GALLERY_JS = """
/*
 gallery.js
 - initialize baguetteBox for .gallery and .main-gallery
 - client-side randomization of MAIN_COUNT images for main gallery
 - responsive menu handling (hamburger / accordion)
*/
document.addEventListener('DOMContentLoaded', function () {
  function initLightbox() {
    if (typeof baguetteBox === 'undefined') return;
    try {
      // Re-run baguetteBox to ensure handlers are attached to current DOM.
      // Re-initializing is safe and helps recovery after zoom/resize/orientationchange.
      baguetteBox.run('.gallery, .main-gallery', { animation: 'fadeIn' });
    } catch (e) {
      // Not critical — just log to console.
      console.warn('Error initializing baguetteBox:', e);
    }
  }


  // --- main gallery loading (client-side random selection for the main page) ---
(function(){
  var mainGallery = document.querySelector('.main-gallery');
  if (!mainGallery) { initLightbox(); return; }

  var url = (window.BASE_PATH || '') + 'assets/data/main_images.json?_=' + Date.now();

  fetch(url, { cache: 'no-store' }).then(function(resp){
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    return resp.json();
  }).then(function(list){
    if (!Array.isArray(list) || list.length === 0) { initLightbox(); return; }
    var count = parseInt(window.MAIN_COUNT || 4, 10) || 4;
    var chosen = [];
    var copy = list.slice();
    while (chosen.length < count && copy.length) {
      var idx = Math.floor(Math.random() * copy.length);
      chosen.push(copy.splice(idx,1)[0]);
    }
    mainGallery.innerHTML = '';
    chosen.forEach(function(it){
      var a = document.createElement('a');
      a.href = (window.BASE_PATH || '') + it.full_url;
      a.setAttribute('data-caption', it.caption || '');
      var img = document.createElement('img');
      img.src = (window.BASE_PATH || '') + it.main_thumb_url;
      img.alt = it.caption || '';
      a.appendChild(img);
      mainGallery.appendChild(a);
    });
    initLightbox();
  }).catch(function(err){
    // on error fallback: initialize lightbox for server-rendered thumbnails
    initLightbox();
  });
})();

// --- ensure lightbox recovers after resize/orientation/visibility (mobile fix) ---
function debounce(fn, wait){ var t = null; return function(){ if(t) clearTimeout(t); t = setTimeout(fn, wait); }; }
var reinitLightbox = debounce(function(){ try{ initLightbox(); }catch(e){} }, 250);

// reinitialize on orientation/resize
window.addEventListener('orientationchange', reinitLightbox);
window.addEventListener('resize', reinitLightbox);

// when tab becomes visible again, reinitialize (fixes issues after zoom/hiding)
document.addEventListener('visibilitychange', function(){ if(!document.hidden) reinitLightbox(); });

  // --- menu: hamburger + accordion for submenus ---
  (function(){
    var menuToggle = document.querySelector('.menu-toggle');
    var menu = document.querySelector('.menu');
    if(!menuToggle || !menu) return;

    // toggle the slide-out menu on hamburger click
    menuToggle.addEventListener('click', function(e){
      var opened = menu.classList.toggle('open');
      document.body.classList.toggle('menu-open', opened);
      menuToggle.setAttribute('aria-expanded', opened ? 'true' : 'false');

      // when opening, close all nested submenus
      if(opened){
        menu.querySelectorAll('li.has-sub.open').forEach(function(li){
          li.classList.remove('open');
          var sub = li.querySelector('ul.menu');
          if(sub){
            sub.style.maxHeight = "0px";
            sub.classList.remove('open');
          }
          var a = li.querySelector('a');
          if(a) a.setAttribute('aria-expanded', 'false');
        });
      }
    });

    // delegate clicks inside the menu to open/close submenus on touch/mobile
    menu.addEventListener('click', function(e){
      var target = e.target;
      var li = target.closest('li');
      if(!li || !menu.contains(li)) return;

      if(li.classList.contains('has-sub') && window.innerWidth <= 700){
        e.preventDefault();

        var sub = li.querySelector('ul.menu');
        var isOpen = li.classList.toggle('open');

        if(sub){
          if(isOpen){
            // open: set maxHeight to actual height for smooth accordion
            sub.classList.add('open');
            // remove fixed maxHeight first so scrollHeight is correct
            sub.style.maxHeight = sub.scrollHeight + "px";
          } else {
            // close
            sub.style.maxHeight = "0px";
            setTimeout(function(){ sub.classList.remove('open'); }, 260);
          }
        }

        var a = li.querySelector('a');
        if(a) a.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
      }
    });

    // close the menu when clicking outside (mobile)
    document.addEventListener('click', function(e){
      if(window.innerWidth > 700) return;
      if(!menu.classList.contains('open')) return;
      if(e.target.closest('.topbar')) return;
      if(!e.target.closest('.menu') && !e.target.closest('.menu-toggle')){
        menu.classList.remove('open');
        document.body.classList.remove('menu-open');
        menuToggle.setAttribute('aria-expanded','false');
        // close opened submenus
        menu.querySelectorAll('li.has-sub.open').forEach(function(it){
          it.classList.remove('open');
          var sub = it.querySelector('ul.menu');
          if(sub){
            sub.style.maxHeight = "0px";
            sub.classList.remove('open');
          }
          var a = it.querySelector('a');
          if(a) a.setAttribute('aria-expanded','false');
        });
      }
    });

    // mark touch-capable devices
    function isTouch(){ return ('ontouchstart' in window) || navigator.maxTouchPoints > 0; }
    if(isTouch()){ document.documentElement.classList.add('is-touch'); }
  })();

});
"""

# -------------------- Generation helpers --------------------
def render_and_write(out_path: Path, tpl: Template, context: dict):
    # render Jinja template and write to out_path (creating parent dirs)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    html = tpl.render(**context)
    out_path.write_text(html, encoding='utf-8')
    print("Generated:", out_path.relative_to(OUTPUT_DIR))

def generate_folder_pages_for_rel(rel: str, images_meta_all: list, menu, tpl: Template, favicon_link=None, favicon_type="image/png"):
    # Generate paginated gallery pages for a given relative folder (rel).
    if rel == '':
        return
    imgs = [m for m in images_meta_all if m['folder_rel'] == rel or m['folder_rel'].startswith(rel + '/')]
    if not imgs:
        return
    total = len(imgs)
    pages_count = math.ceil(total / PER_PAGE) if total > 0 else 1
    for p in range(1, pages_count+1):
        start = (p-1)*PER_PAGE
        chunk = imgs[start:start+PER_PAGE]
        images_for_template = [{'thumb_url': m['thumb_rel'], 'full_url': m['full_rel'], 'caption': m['caption']} for m in chunk]
        prev_link = None
        next_link = None
        base_dir = rel.rstrip('/') + '/'
        if p > 1:
            prev_link = base_dir + ("index.html" if p-1==1 else f"page{p-1}.html")
        if p < pages_count:
            next_link = base_dir + f"page{p+1}.html"
        pages = []
        for i in range(1, pages_count+1):
            pages.append({
                'num': i,
                'link': base_dir + ("index.html" if i==1 else f"page{i}.html"),
                'is_current': (i==p)
            })
        out_file = OUTPUT_DIR / rel / ("index.html" if p==1 else f"page{p}.html")
        depth = 0 if rel == '' else len(rel.split('/'))
        base_path = '../' * depth
        page_favicon = (base_path + favicon_link) if favicon_link else None
        context = {
            'title': TITLE,
            'page_number': p,
            'images': images_for_template,
            'prev_link': prev_link,
            'next_link': next_link,
            'pages': pages,
            'columns': COLUMNS,
            'menu': menu,
            'is_main': False,
            # page_heading: folder name or site title
            'page_heading': Path(rel).name if rel else TITLE,
            'favicon_link': page_favicon,
            'favicon_type': favicon_type,
            'logo_link': GLOBAL_LOGO_LINK,
            'base_path': '../' * depth,
            'main_count': MAIN_COUNT
        }
        render_and_write(out_file, tpl, context)

def generate_main_page(main_text_html, main_images_server, menu, tpl: Template, favicon_link=None, favicon_type="image/png"):
    # Generate the main index.html (server-side fallback main gallery)
    out_file = OUTPUT_DIR / "index.html"
    context = {
        'title': TITLE,
        'page_number': 1,
        'images': [],
        'prev_link': None,
        'next_link': None,
        'pages': [],
        'columns': 2,
        'menu': menu,
        'is_main': True,
        'main_text': main_text_html,
        'main_images': [{'main_thumb_url': m['main_thumb_rel'], 'full_url': m['full_rel'], 'caption': m['caption']} for m in main_images_server],
        'favicon_link': favicon_link,
        'favicon_type': favicon_type,
        'logo_link': GLOBAL_LOGO_LINK,
        'base_path': '',
        'main_count': MAIN_COUNT
    }
    render_and_write(out_file, tpl, context)

def read_main_text(main_dir: Path):
    # Read optional main text from MAIN_DIR/text.txt and convert to simple paragraphs
    txt = ''
    if not main_dir.exists():
        return ''
    f = main_dir / "text.txt"
    if f.exists():
        try:
            txt = f.read_text(encoding='utf-8')
        except Exception:
            try:
                txt = f.read_text(encoding='cp1251')
            except Exception:
                txt = ''
    paragraphs = [p.strip() for p in txt.splitlines() if p.strip() != '']
    html = ''
    if paragraphs:
        html = ''.join(f"<p>{p}</p>" for p in paragraphs)
    return html

# -------------------- MAIN --------------------
def main():
    # Ensure images input directory exists
    if not IMAGES_DIR.exists() or not IMAGES_DIR.is_dir():
        print("Error: images folder not found:", IMAGES_DIR)
        sys.exit(1)

    # Prepare output directories
    ensure_dirs(OUTPUT_DIR)

    if CLEAN_NON_WEBP:
        clean_non_webp(OUTPUT_DIR)

    # Build folder tree for menu
    menu_nodes = build_folder_nodes(IMAGES_DIR)
    def attach_links(nodes):
        # attach index links to each menu node and propagate children recursively
        res = []
        for n in nodes:
            link = n['rel'].rstrip('/') + '/index.html' if n['rel'] else 'index.html'
            item = {'name': n['name'], 'link': link, 'children': attach_links(n['children']), 'rel': n['rel']}
            res.append(item)
        return res
    menu = attach_links(menu_nodes)

    # Collect source images
    all_images = collect_all_images(IMAGES_DIR)
    if not all_images:
        print("No images found in the images directory.")
    images_meta = []
    # Convert images: create thumbnails and full-size webp
    for src in tqdm(all_images, desc="Converting images"):
        rel_parent = str(src.parent.relative_to(IMAGES_DIR)).replace('\\','/') if src.parent != IMAGES_DIR else ''
        folder_rel = rel_parent
        base = src.stem
        if folder_rel:
            thumb_rel_path = Path("thumbs") / Path(folder_rel) / f"thumb_{base}.webp"
            main_thumb_rel_path = Path("thumbs_main") / Path(folder_rel) / f"mainthumb_{base}.webp"
            full_rel_path = Path("photos") / Path(folder_rel) / f"{base}.webp"
        else:
            thumb_rel_path = Path("thumbs") / f"thumb_{base}.webp"
            main_thumb_rel_path = Path("thumbs_main") / f"mainthumb_{base}.webp"
            full_rel_path = Path("photos") / f"{base}.webp"
        thumb_fs = OUTPUT_DIR / thumb_rel_path
        main_thumb_fs = OUTPUT_DIR / main_thumb_rel_path
        full_fs = OUTPUT_DIR / full_rel_path

        create_thumbnail_webp(src, thumb_fs, THUMB_SIZE, quality=THUMB_QUALITY, force=FORCE_RECREATE)
        create_thumbnail_webp(src, main_thumb_fs, MAIN_THUMB_SIZE, quality=MAIN_THUMB_QUALITY, force=FORCE_RECREATE)
        save_webp_from_source(src, full_fs,
                      quality=FULL_QUALITY,
                      force=FORCE_RECREATE,
                      crop=False,
                      long_side_px=FULL_LONG_SIDE_PX,
                      target_aspect=None)

        images_meta.append({
            'src_path': src,
            'folder_rel': folder_rel,
            'thumb_rel': url_quote_path(thumb_rel_path),
            'main_thumb_rel': url_quote_path(main_thumb_rel_path),
            'full_rel': url_quote_path(full_rel_path),
            'caption': src.name
        })

    # download baguetteBox assets (CSS/JS)
    css_dest = OUTPUT_DIR / "assets" / "css" / "baguetteBox.min.css"
    js_dest = OUTPUT_DIR / "assets" / "js" / "baguetteBox.min.js"
    got_css = download_asset(BAGUETTE_CSS_URL, css_dest)
    got_js = download_asset(BAGUETTE_JS_URL, js_dest)
    if not got_css:
        css_dest.write_text("/* baguetteBox CSS not downloaded */\n", encoding='utf-8')
    if not got_js:
        js_dest.write_text("// baguetteBox JS not downloaded\n", encoding='utf-8')

    # write CSS/JS (inject main aspect ratio and fonts)
    main_aspect_w, main_aspect_h = MAIN_THUMB_SIZE[0], MAIN_THUMB_SIZE[1]
    styles = STYLES_CSS_TEMPLATE \
    .replace("__TITLE_FONT_FAMILY__", TITLE_FONT_FAMILY) \
    .replace("__TITLE_FONT_SIZE_PX__", str(TITLE_FONT_SIZE_PX)) \
    .replace("__TITLE_FONT_COLOR__", TITLE_FONT_COLOR) \
    .replace("__MAIN_TEXT_FONT_FAMILY__", MAIN_TEXT_FONT_FAMILY) \
    .replace("__MAIN_TEXT_FONT_SIZE_PX__", str(MAIN_TEXT_FONT_SIZE_PX)) \
    .replace("__MAIN_TEXT_FONT_COLOR__", MAIN_TEXT_FONT_COLOR) \
    .replace("__MAIN_ASPECT_W__", str(main_aspect_w)) \
    .replace("__MAIN_ASPECT_H__", str(main_aspect_h)) \
    .replace("__MENU_FONT_FAMILY__", MENU_FONT_FAMILY) \
    .replace("__MENU_FONT_SIZE_PX__", str(MENU_FONT_SIZE_PX)) \
    .replace("__MENU_FONT_COLOR__", MENU_FONT_COLOR) \
    .replace("__SUBMENU_FONT_FAMILY__", SUBMENU_FONT_FAMILY) \
    .replace("__SUBMENU_FONT_SIZE_PX__", str(SUBMENU_FONT_SIZE_PX)) \
    .replace("__SUBMENU_FONT_COLOR__", SUBMENU_FONT_COLOR) \
    .replace("__SUBMENU_MIN_WIDTH_PX__", str(SUBMENU_MIN_WIDTH_PX)) \
    .replace("__THUMB_HEIGHT__", str(THUMB_SIZE[1])) \
    .replace("__PAGE_HEADING_FONT_SIZE_PX__", str(PAGE_HEADING_FONT_SIZE_PX))
    (OUTPUT_DIR / "assets" / "css" / "styles.css").write_text(styles, encoding='utf-8')
    (OUTPUT_DIR / "assets" / "js" / "gallery.js").write_text(GALLERY_JS, encoding='utf-8')

    # write main_images.json (list of all main thumbnails -> client will pick random)
    data_list = [{'main_thumb_url': m['main_thumb_rel'], 'full_url': m['full_rel'], 'caption': m['caption']} for m in images_meta]
    (OUTPUT_DIR / "assets" / "data" / "main_images.json").write_text(json.dumps(data_list, ensure_ascii=False, indent=2), encoding='utf-8')

    # favicon: pick the first supported file from FAVICON_SRC_DIR and copy into output
    favicon_file = None
    if FAVICON_SRC_DIR.exists() and FAVICON_SRC_DIR.is_dir():
        for p in FAVICON_SRC_DIR.iterdir():
            if p.is_file() and p.suffix.lower() in ('.ico', '.png', '.jpg', '.jpeg'):
                favicon_file = p
                break
    favicon_link = None
    favicon_type = "image/png"
    if favicon_file:
        dest_fav = OUTPUT_DIR / "favicon" / favicon_file.name
        try:
            shutil.copy2(favicon_file, dest_fav)
            favicon_link = url_quote_path(Path("favicon") / dest_fav.name)
            ext = dest_fav.suffix.lower()
            if ext == ".ico":
                favicon_type = "image/x-icon"
            elif ext in ('.jpg', '.jpeg'):
                favicon_type = "image/jpeg"
            else:
                favicon_type = "image/png"
            print("Favicon set:", dest_fav)
        except Exception as e:
            print("Failed to copy favicon:", e)

    # --- logo: take one image from MAIN_DIR and copy to output/assets/logo/
    try:
        logo_src = None
        if MAIN_DIR.exists() and MAIN_DIR.is_dir():
            for p in MAIN_DIR.iterdir():
                if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png'):
                    logo_src = p
                    break
        if logo_src:
            logo_dest_dir = OUTPUT_DIR / "assets" / "logo"
            logo_dest_dir.mkdir(parents=True, exist_ok=True)
            logo_dest = logo_dest_dir / logo_src.name
            try:
                shutil.copy2(logo_src, logo_dest)
                # update global logo link (relative url-quoted path)
                global GLOBAL_LOGO_LINK
                GLOBAL_LOGO_LINK = url_quote_path(Path("assets") / "logo" / logo_dest.name)
                print("Logo set:", logo_dest)
            except Exception as e:
                print("Failed to copy logo:", e)
    except Exception:
        # not critical — continue
        pass

    tpl = Template(PAGE_TEMPLATE)

    # generate pages for each folder node
    def walk_and_generate(nodes):
        for n in nodes:
            generate_folder_pages_for_rel(n['rel'], images_meta, menu, tpl, favicon_link, favicon_type)
            if n['children']:
                walk_and_generate(n['children'])
    walk_and_generate(menu_nodes)

    # main page (provide server-side fallback: random selection at generation time)
    main_text_html = read_main_text(MAIN_DIR)
    main_choices = []
    if images_meta:
        main_choices = random.sample(images_meta, min(MAIN_COUNT, len(images_meta)))
    generate_main_page(main_text_html, main_choices, menu, tpl, favicon_link=favicon_link, favicon_type=favicon_type)

    print("\nDone. The folder", OUTPUT_DIR, "contains the generated site.")
    print("To run locally: python -m http.server --directory " + str(OUTPUT_DIR.resolve()))

if __name__ == "__main__":
    main()