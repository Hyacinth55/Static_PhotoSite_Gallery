"""Visitor regression: a real browser, including touch input."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
import threading
from urllib.parse import unquote
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from builder import build, load_settings, open_site, build_edited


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
    banner = page.locator("#cookie-consent-banner")
    expect(banner).to_be_visible()
    bounded(page, banner)
    page.get_by_role("button", name="Отклонить").click()
    expect(banner).to_be_hidden()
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
    # file:// storage behavior varies across browsers; a local preview can ask again.
    if banner.is_visible():
        page.get_by_role("button", name="Отклонить").click()
    alternate = pinned.evaluate_all("(links) => links.map(a => a.href)")
    assert len(set(alternate)) == 4 and set(alternate) != set(pictures)
    page.goto(base_url)
    if banner.is_visible():
        page.get_by_role("button", name="Отклонить").click()

    nav = page.locator(".gallery-mobile-nav" if touch else ".design-nav-wide")
    if touch:
        click(nav.locator(":scope > summary"))
    click(nav.locator(".design-submenu > summary").filter(has_text="Брелки"))
    click(nav.get_by_role("link", name="Бирка", exact=True))
    page.wait_for_url("**/%D0%91%D0%B8%D1%80%D0%BA%D0%B0/index.html")
    if banner.is_visible():
        page.get_by_role("button", name="Отклонить").click()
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
    if banner.is_visible():
        page.get_by_role("button", name="Отклонить").click()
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
    if banner.is_visible():
        page.get_by_role("button", name="Отклонить").click()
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
    if banner.is_visible():
        page.get_by_role("button", name="Отклонить").click()
    click(page.locator(".gallery-section-grid").get_by_role("link", name="Брелки"))
    click(page.get_by_role("link", name="Страница 2"))
    page.wait_for_url("**/_page_2.html")
    if banner.is_visible():
        page.get_by_role("button", name="Отклонить").click()
    expect(current).to_have_count(7)
    subfolders = {unquote(url).split("/")[-2] for url in current.evaluate_all("(a)=>a.map(e=>e.href)")}
    assert subfolders == {"Бирка", "Винт"}, subfolders
    assert not offsite, offsite
    assert not errors, errors
    ctx.close()



def check_consent(browser, root_url, touch):
    """Real browser requests: block before choice/rejection, permit only after accept and revoke."""
    ctx = browser.new_context(viewport={"width": 320 if touch else 1380, "height": 800},
                              has_touch=touch, is_mobile=touch)
    page = ctx.new_page()
    requests = []
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    def capture(route):
        url = route.request.url
        if url.startswith("https://fonts.googleapis.com/"):
            requests.append(url)
            # Keep the network check deterministic and offline; the browser issues a real request.
            route.fulfill(status=200, content_type="text/css", body="/* font CSS response */")
        elif url.startswith(root_url.rsplit("/",1)[0]+"/"):
            route.continue_()
        else:
            raise AssertionError("Unexpected external request: " + url)
    ctx.route("**/*", capture)
    page.goto(root_url)
    palette=load_settings()["PALETTES"][root_url.split("/")[-2]]
    def rgb(value):
        return "rgb(" + ", ".join(str(int(value[i:i+2],16)) for i in (1,3,5)) + ")"
    assert page.locator("body").evaluate("e => getComputedStyle(e).backgroundColor") == rgb(palette["bg"])
    assert page.locator("#cookie-accept-btn").evaluate("e => getComputedStyle(e).backgroundColor") == rgb(palette["accent"])
    assert page.locator("#cookie-accept-btn").evaluate("e => getComputedStyle(e).color") == rgb(palette["accent_text"])
    assert page.locator(".site-title").evaluate("e => getComputedStyle(e).color") == rgb(palette["text"])
    assert page.locator(".main-text").evaluate("e => getComputedStyle(e).color") == rgb(palette["muted"])
    assert page.locator("#cookie-consent-banner .cc-card").evaluate("e => getComputedStyle(e).backgroundColor") == rgb(palette["surface"])
    assert page.locator("#cookie-consent-banner .cc-card").evaluate("e => getComputedStyle(e).borderTopColor") == rgb(palette["accent"])
    assert page.locator("#cookie-consent-banner").evaluate("e => getComputedStyle(e).position") == "fixed"
    expect(page.locator("#cookie-title")).to_be_visible()
    assert page.locator(".sidebar").count() == 0
    assert page.locator(".photo-label").count() == 0
    logo_box=page.locator(".site-logo").bounding_box()
    title_box=page.locator(".brand h1").bounding_box()
    assert abs((logo_box["x"]+title_box["x"]+title_box["width"])/2 - page.viewport_size["width"]/2) < 3
    nav=page.locator(".gallery-mobile-nav" if touch else ".design-nav-wide")
    expect(nav).to_be_visible()
    expect(page.locator(".design-nav-wide" if touch else ".gallery-mobile-nav")).to_be_hidden()
    assert nav.bounding_box()["y"] > title_box["y"]+title_box["height"]
    banner=page.locator("#cookie-consent-banner")
    expect(banner).to_be_visible()
    bounded(page,banner)
    bounded(page,page.get_by_role("button",name="Принять"))
    bounded(page,page.get_by_role("button",name="Отклонить"))
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    assert not requests
    page.get_by_role("button",name="Отклонить").click()
    expect(banner).to_be_hidden()
    assert page.evaluate("localStorage.getItem('cookie_consent')") == "declined"
    page.reload()
    expect(banner).to_be_hidden()
    assert not requests
    if touch:
        nav.locator(":scope > summary").tap()
    nav.locator(".design-submenu > summary").filter(has_text="Брелки").click()
    popover=nav.locator(".design-submenu[open] .design-popover")
    expect(popover).to_be_visible()
    bounded(page,popover)
    assert popover.evaluate("e => getComputedStyle(e).backgroundColor") == rgb(palette["surface"])
    nav.get_by_role("link",name="Бирка",exact=True).click()
    page.wait_for_url("**/%D0%91%D0%B8%D1%80%D0%BA%D0%B0/index.html")
    expect(page.locator(".gallery-breadcrumb [aria-current=page]")).to_have_text("Бирка")
    expect(page.locator(".gallery a[data-full]")).to_have_count(30)
    assert page.locator("body").evaluate("e => getComputedStyle(e).backgroundColor") == rgb(palette["bg"])
    assert page.locator(".photo-label").count()==0
    assert page.locator(".gallery img").first.evaluate("e => getComputedStyle(e).objectFit")=="cover"
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    expect(banner).to_be_hidden()
    page.locator(".footer-privacy-link").click()
    page.wait_for_url("**/privacy.html")
    expect(page.locator(".privacy-content")).to_be_visible()
    expect(banner).to_be_hidden()
    page.get_by_role("button",name="Управление cookie").click()
    expect(banner).to_be_visible()
    assert not requests
    with page.expect_request(lambda r:r.url.startswith("https://fonts.googleapis.com/")):
        page.get_by_role("button",name="Принять").click()
    expect(banner).to_be_hidden()
    expect(page.locator("html")).to_have_attribute("data-font-consent","accepted")
    assert page.evaluate("localStorage.getItem('cookie_consent')") == "accepted"
    assert "Merriweather" in page.locator(".brand h1").evaluate("e => getComputedStyle(e).fontFamily")
    with page.expect_request(lambda r:r.url.startswith("https://fonts.googleapis.com/")):
        page.reload()
    expect(banner).to_be_hidden()
    count=len(requests)
    page.get_by_role("button",name="Управление cookie").click()
    expect(banner).to_be_visible()
    assert page.locator("link[data-gallery-fonts]").get_attribute("href") is None
    assert page.evaluate("localStorage.getItem('cookie_consent')") is None
    assert "Merriweather" not in page.locator(".brand h1").evaluate("e => getComputedStyle(e).fontFamily")
    page.get_by_role("button",name="Отклонить").click()
    page.reload()
    expect(banner).to_be_hidden()
    assert len(requests)==count and not errors,(requests,errors)
    ctx.close()


def check_large_viewer(browser, url):
    """The full photo fits the viewport without distortion or clipped controls."""
    for width, height in ((1905, 953), (1380, 800), (320, 790), (390, 844)):
        mobile = width < 600
        context = browser.new_context(viewport={"width": width, "height": height},
                                      has_touch=mobile, is_mobile=mobile)
        page = context.new_page()
        page.goto(url)
        page.get_by_role("button", name="Отклонить").click()
        photos = page.locator("[data-photo-gallery] a[data-full]")
        expect(photos).to_have_count(2)
        photos.first.click()
        dialog = page.locator("dialog[data-photo-viewer]")
        image = dialog.locator("img")
        for index in (0, 1):
            expect(dialog.locator(".viewer-count")).to_have_text(f"{index+1} из 2")
            page.wait_for_function(
                "e => e.complete && Math.max(e.naturalWidth,e.naturalHeight) === 1600", arg=image.element_handle())
            page.wait_for_function("args => {const e=document.querySelector('dialog img');return e.complete && (args===0 ? e.naturalWidth>e.naturalHeight : e.naturalHeight>e.naturalWidth)}", arg=index)
            box = image.bounding_box()
            ratio = image.evaluate("e => e.naturalWidth/e.naturalHeight")
            assert abs(box["width"]/box["height"] - ratio) < .02
            for control in (image, dialog, dialog.locator("[data-close]")):
                bounds = control.bounding_box()
                assert bounds and bounds["x"] >= 0 and bounds["y"] >= 0
                assert bounds["x"]+bounds["width"] <= width+.5 and bounds["y"]+bounds["height"] <= height+.5
            if width == 1905:
                assert box["width"] > 1300 if index == 0 else box["height"] > 750
            if index == 0:
                dialog.locator("[data-next]").click()
        dialog.locator("[data-close]").click()
        expect(dialog).to_be_hidden()
        context.close()
    print("PASS: large landscape and portrait photos fit desktop and mobile.", flush=True)


def check_edited_site(browser, url):
    for touch in (False, True):
        ctx = browser.new_context(viewport={"width": 320 if touch else 1380, "height": 800},
                                  has_touch=touch, is_mobile=touch)
        page = ctx.new_page()
        page.goto(url)
        expect(page.locator(".site-title")).to_have_text("Обновлённая галерея")
        expect(page.locator(".cc-text")).to_have_text("Новый баннер")
        expect(page.locator("#cookie-consent-banner")).to_be_visible()
        page.get_by_role("button", name="Отклонить").click()
        nav = page.locator(".gallery-mobile-nav" if touch else ".design-nav-wide")
        if touch:
            nav.locator(":scope > summary").click()
        nav.locator(".design-submenu > summary").filter(has_text="Брелки").click()
        expect(nav.get_by_role("link", name="Новая бирка")).to_be_visible()
        expect(nav.get_by_role("link", name="Бирка", exact=True)).to_have_count(0)
        nav.get_by_role("link", name="Новая бирка").click()
        expect(page.locator(".gallery-breadcrumb [aria-current=page]")).to_have_text("Новая бирка")
        expect(page.locator("[data-photo-gallery] a[data-full]")).to_have_count(30)
        page.locator("[data-photo-gallery] a[data-full]").first.click()
        expect(page.locator("dialog[data-photo-viewer]")).to_be_visible()
        page.wait_for_function("document.querySelector('dialog img').naturalWidth > 0")
        page.locator("[data-close]").click()
        page.locator(".site-title").click()
        if touch:
            nav.locator(":scope > summary").click()
        expect(nav.get_by_role("link", name="Отдельный", exact=True)).to_have_count(0)
        nav.get_by_role("link", name="Новый альбом", exact=True).click()
        expect(page.locator("[data-photo-gallery] a[data-full]")).to_have_count(1)
        page.locator("[data-photo-gallery] a[data-full]").first.click()
        expect(page.locator(".viewer-caption")).to_have_text("Новое фото")
        page.locator("[data-close]").click()
        page.locator(".footer-privacy-link").click()
        expect(page.locator(".privacy-content")).to_contain_text("Новая политика")
        assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
        ctx.close()
    print("PASS: edited site in desktop and mobile browser; renamed and new albums, removed album, texts and viewer.", flush=True)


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
        for theme in load_settings()["PALETTES"]:
            build( source, temp / theme, theme, "Галерея", "Текст с главной.", logo=logo, favicon=icon)
        edited = open_site(temp / "slate")
        edited.rename_album(PurePosixPath("Брелки/Бирка"), "Новая бирка")
        edited.delete_album(PurePosixPath("Отдельный"))
        new_album = edited.add_album(PurePosixPath("."), "Новый альбом")
        edited.add_photos(new_album, [source/"Брелки"/"Бирка"/"образец 00.jpg"])
        edited.rename_photo(new_album, 0, "Новое фото")
        edited.title = "Обновлённая галерея"
        edited.settings.update(BANNER_TEXT="Новый баннер", PRIVACY_TEXT="Новая политика")
        build_edited(edited, temp/"edited")
        large_source = temp / "large-source" / "Album"
        large_source.mkdir(parents=True)
        for name, size in (("01 wide", (2400, 1350)), ("02 portrait", (1350, 2400))):
            Image.new("RGB", size, (50, 80, 120)).save(large_source / f"{name}.png")
        large_site = temp / "large-site"
        build(large_source.parent, large_site, "lavender", "Viewer")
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
                    for theme in load_settings()["PALETTES"]:
                        for touch in (False, True):
                            print("Checking theme", theme, "320px" if touch else "desktop", flush=True)
                            check_consent(browser,f"http://127.0.0.1:{server.server_port}/{theme}/index.html",touch)
                    check_large_viewer(browser, f"http://127.0.0.1:{server.server_port}/large-site/Album/index.html")
                    check_edited_site(browser, f"http://127.0.0.1:{server.server_port}/edited/index.html")
                    browser.close()
            finally:
                server.shutdown()
    print("PASS: visitor scenarios over file and HTTP, desktop and touch, centered header, navigation, palette colors, consent and gallery on all ten themes.")


if __name__ == "__main__":
    main()
