"""Visitor regression: a real browser, including touch input."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from urllib.parse import unquote
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from builder import build


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def swipe(context, page, right_to_left=True):
    stage = page.locator(".viewer-stage").bounding_box()
    y = int(stage["y"] + stage["height"] / 2)
    left = stage["x"] + stage["width"] * .22
    right = stage["x"] + stage["width"] * .78
    start, end = (right, left) if right_to_left else (left, right)
    session = context.new_cdp_session(page)
    for i, kind in enumerate(("touchStart", "touchMove", "touchMove", "touchMove", "touchEnd")):
        x = int(start + (end - start) * i / 3)
        session.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints":
                     [] if kind == "touchEnd" else [{"x": x, "y": y}]})
    session.detach()


def bounded(page, loc):
    box = loc.bounding_box()
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"] + .5, box


def visit(browser, base_url, touch):
    ctx = browser.new_context(viewport={"width": 390 if touch else 1380,
                                         "height": 844 if touch else 940},
                              has_touch=touch, is_mobile=touch)
    page = ctx.new_page()
    offsite = []
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    def route_handler(route):
        if route.request.url.startswith(("file:", base_url.rsplit("/", 1)[0] + "/")):
            route.continue_()
        else:
            offsite.append(route.request.url)
            route.abort()
    ctx.route("**/*", route_handler)
    ctx.add_init_script("Math.random = () => location.search ? 0.99 : 0")
    page.goto(base_url, wait_until="load")
    page.get_by_text("Текст с главной.", exact=True).wait_for()
    assert page.locator('link[rel=icon]').get_attribute("href") == "_gallery_design/favicon.ico"
    assert page.locator(".brand .site-logo").evaluate("(im) => im.naturalWidth > 0")
    pinned = page.locator("[data-featured] a[data-full]")
    expect(pinned).to_have_count(4)
    pictures = pinned.evaluate_all("(links) => links.map(a => a.href)")
    assert len(set(pictures)) == 4
    dialog = page.locator("dialog[data-photo-viewer]")
    overlay_image = dialog.locator("img")
    number = dialog.locator(".viewer-count")
    next_button = dialog.get_by_role("button", name="Следующая фотография")
    prev_button = dialog.get_by_role("button", name="Предыдущая фотография")
    close = dialog.get_by_role("button", name="Закрыть просмотр")
    click = lambda element: element.tap() if touch else element.click()
    if touch:
        click(pinned.first)
    else:
        pinned.first.focus()
        page.keyboard.press("Enter")
    expect(number).to_have_text("1 из 4")
    expect(overlay_image).to_have_attribute("src", pictures[0])
    page.wait_for_function("document.querySelector('dialog img').naturalWidth > 0")
    expect(prev_button).to_have_attribute("aria-disabled", "true")
    click(next_button)
    expect(number).to_have_text("2 из 4")
    expect(overlay_image).to_have_attribute("src", pictures[1])
    click(close)
    expect(dialog).to_be_hidden()
    page.goto(base_url + "?shuffle=1")
    alternate = pinned.evaluate_all("(links) => links.map(a => a.href)")
    assert len(set(alternate)) == 4 and set(alternate) != set(pictures)
    page.goto(base_url)

    if touch:
        nav = page.locator(".gallery-mobile-nav")
        click(nav.locator("summary"))
        click(nav.get_by_role("link", name="Бирка", exact=True))
    else:
        click(page.locator(".sidebar").get_by_role("link", name="Бирка", exact=True))
    page.wait_for_url("**/%D0%91%D0%B8%D1%80%D0%BA%D0%B0/index.html")
    expect(page.locator(".page-heading")).to_have_text("Бирка")
    expect(page.locator(".gallery-breadcrumb [aria-current=page]")).to_have_text("Бирка")
    current = page.locator("[data-photo-gallery] a[data-full]")
    expect(current).to_have_count(30)
    hrefs = current.evaluate_all("(links) => links.map(a => a.href)")
    assert all("/Брелки/Бирка/" in unquote(href) for href in hrefs)
    click(current.nth(1))
    expect(number).to_have_text("2 из 30")
    expect(dialog.locator(".viewer-caption")).to_have_text("образец 01")
    bounded(page, next_button)
    bounded(page, prev_button)
    page.wait_for_function("document.querySelector('dialog img').naturalWidth > 0")
    if touch:
        swipe(ctx, page)
    else:
        page.keyboard.press("ArrowRight")
    expect(number).to_have_text("3 из 30")
    expect(overlay_image).to_have_attribute("src", hrefs[2])
    if touch:
        swipe(ctx, page, right_to_left=False)
    else:
        page.keyboard.press("ArrowLeft")
    expect(number).to_have_text("2 из 30")
    if touch:
        click(next_button)
        expect(number).to_have_text("3 из 30")
        click(prev_button)
        expect(number).to_have_text("2 из 30")
        click(close)
    else:
        click(prev_button)
        expect(number).to_have_text("1 из 30")
        page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    assert current.nth(1).evaluate("(a) => document.activeElement === a")
    click(page.get_by_role("link", name="Страница 2"))
    page.wait_for_url("**/_page_2.html")
    expect(current).to_have_count(4)
    click(current.last)
    expect(number).to_have_text("4 из 4")
    expect(next_button).to_have_attribute("aria-disabled", "true")
    page.keyboard.press("ArrowRight")
    expect(number).to_have_text("4 из 4")
    expect(dialog.locator(".viewer-caption")).to_have_text("образец 33")
    click(close)
    click(page.get_by_role("link", name="Главная", exact=True))
    page.wait_for_url(base_url)
    expect(pinned).to_have_count(4)
    click(page.locator(".gallery-section-grid").get_by_role("link", name="Отдельный"))
    expect(current).to_have_count(1)
    click(current.first)
    expect(number).to_have_text("1 из 1")
    expect(prev_button).to_be_hidden()
    expect(next_button).to_be_hidden()
    click(close)
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    click(page.get_by_role("link", name="Главная", exact=True))
    page.wait_for_url(base_url)
    click(page.locator(".gallery-section-grid").get_by_role("link", name="Брелки"))
    click(page.get_by_role("link", name="Страница 2"))
    page.wait_for_url("**/_page_2.html")
    expect(current).to_have_count(7)
    subfolders = {unquote(url).split("/")[-2] for url in current.evaluate_all("(a)=>a.map(e=>e.href)")}
    assert subfolders == {"Бирка", "Винт"}, subfolders
    assert not offsite, offsite
    assert not errors, errors
    ctx.close()



def make_legacy_footer_fixture(temp):
    source = temp / "legacy"
    (source / "photos").mkdir(parents=True)
    (source / "album").mkdir()
    (source / "album/index.html").write_text("<html><head><title>Album</title></head><body></body></html>", encoding="utf-8")
    (source / "privacy.html").write_text("<html><head><title>Политика</title></head><body>Текст политики</body></html>", encoding="utf-8")
    legacy = """<html><head><meta name="viewport" content="width=device-width, initial-scale=1"><style>.container {background:white;box-shadow:0 0 8px #1113}
    .footer-privacy-link {color:#5b3a29!important}</style></head>
    <body><div class="container"><header><nav class="site-menu"><a href="album/index.html">Альбом</a></nav></header>
    <section class="main-gallery"></section></div>
    <footer><div class="container"><div><a class="footer-privacy-link" style="color:#5b3a29" href="privacy.html">Политика конфиденциальности</a></div></div></footer>
    </body></html>"""
    (source / "index.html").write_text(legacy, encoding="utf-8")
    for theme in ("slate", "olive"):
        build("restyle", source, temp / f"legacy-{theme}", theme)


def check_legacy_footer(browser, temp):
    for theme, color in (("slate", "rgb(40, 76, 114)"), ("olive", "rgb(70, 89, 54)")):
        folder = temp / f"legacy-{theme}"
        for touch, width in ((False, 1360), (True, 390)):
            page = browser.new_page(viewport={"width": width, "height": 780},
                                    has_touch=touch, is_mobile=touch)
            page.goto((folder / "index.html").as_uri())
            box = page.locator("footer > .container")
            link = box.get_by_role("link", name="Политика конфиденциальности")
            expect(box).to_have_css("background-color", "rgba(0, 0, 0, 0)")
            expect(box).to_have_css("box-shadow", "none")
            expect(link).to_have_css("color", color)
            bounded(page, box)
            if touch:
                link.tap()
            else:
                link.click()
            page.wait_for_url("**/privacy.html")
            expect(page.locator("body")).to_have_text("Текст политики")
            page.close()

def main():
    with TemporaryDirectory(prefix="gallery-browser-") as raw:
        temp = Path(raw)
        source = temp / "Фотографии и альбомы"
        for folder, count in (("Брелки/Бирка", 34), ("Брелки/Винт", 3), ("Отдельный", 1)):
            path = source / folder
            path.mkdir(parents=True)
            for i in range(count):
                Image.new("RGB", (380, 248 + i), (65 + i, 80, 110)).save(path / f"образец {i:02}.jpg")
        logo = temp / "Лого.png"
        icon = temp / "Значок.ico"
        Image.new("RGBA", (90, 60), (45, 80, 120, 255)).save(logo)
        Image.new("RGBA", (32, 32), (45, 80, 120, 200)).save(icon)
        for theme in ("slate", "olive"):
            build("new", source, temp / theme, theme, "Галерея", "Текст с главной.", logo=logo, favicon=icon)
        make_legacy_footer_fixture(temp)
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=temp)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
                options = {"executable_path": executable} if executable else ({"channel": "msedge"} if os.name == "nt" else {})
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(**options)
                    # Same built folder, once opened directly and once over HTTP.
                    for root in ((temp / "slate" / "index.html").as_uri(),
                                 f"http://127.0.0.1:{server.server_port}/olive/index.html"):
                        for touch in (False, True):
                            print("Checking", "local file" if root.startswith("file:") else "HTTP",
                                  "touch" if touch else "keyboard and mouse", flush=True)
                            visit(browser, root, touch)
                    check_legacy_footer(browser, temp)
                    browser.close()
            finally:
                server.shutdown()
    print("PASS: visitor scenarios over file and HTTP, desktop and touch (including swipe).")


if __name__ == "__main__":
    main()
