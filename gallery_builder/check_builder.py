from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
from PIL import Image
from builder import BuildCancelled, build, load_settings, open_site, build_edited, SITE_INFO

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]
    def handle_starttag(self,tag,attrs):
        for k,v in attrs:
            if k in ('href','src') and v:
                self.urls.append(v)

def links_exist(root):
    for p in root.rglob('*.html'):
        parser=Links()
        parser.feed(p.read_text(encoding='utf-8'))
        for url in parser.urls:
            bits=urlsplit(url)
            if not bits.scheme and not bits.netloc and bits.path:
                assert (p.parent/unquote(bits.path)).exists(), (p,url)

def snapshot(root):
    return {f.relative_to(root).as_posix():sha256(f.read_bytes()).hexdigest()
            for f in root.rglob('*') if f.is_file()}

def denied(task):
    try: task()
    except ValueError: pass
    else: raise AssertionError('Expected clear rejection')

with TemporaryDirectory() as td:
    base=Path(td).resolve()
    src=base/'Фото исходники'
    src.mkdir()
    folder=src/'Города'/'Берлин и окрестности'
    folder.mkdir(parents=True)
    for i in range(31):
        Image.new('RGB',(90,70),(20,120,i)).save(folder/f'img {i:02}.jpg')
    Image.new('RGBA',(100,55),(2,30,10,90)).save(folder/'img 00.png')
    Image.new('RGB',(32,50)).save(src/'Портрет.webp')
    original=snapshot(src)
    new=base/'Новый сайт'
    assert build(src,new,'slate','Сайт & фото','Первый абзац\n\nФото <без тега>')==6
    links_exist(new)
    assert 'Фото &lt;без тега&gt;' in (new/'index.html').read_text(encoding='utf-8')
    assert (new/'Города'/'Берлин и окрестности'/'_page_2.html').exists()
    assert len(list((new/'photos').rglob('*.webp')))==33
    assert len(list((new/'thumbs_main').rglob('*.webp')))==33
    for page in new.rglob('*.html'):
        t=page.read_text(encoding='utf-8')
        assert 'id="cookie-consent-banner"' in t
        assert 'id="cookie-accept-btn"' in t and 'id="cookie-decline-btn"' in t
        assert 'class="footer-privacy-link"' in t
        assert '<link data-href="https://fonts.googleapis.com/' in t
        assert '<link href="https://fonts.googleapis.com/' not in t
    policy = (new/'privacy.html').read_text(encoding='utf-8')
    assert 'Политика конфиденциальности' in policy and 'Управление cookie' in policy
    assert 'thumbs_main/' in (new/'index.html').read_text(encoding='utf-8')
    assert 'rel="next"' in (new/'Города'/'Берлин и окрестности'/'index.html').read_text(encoding='utf-8')
    assert 'rel="prev"' in (new/'Города'/'Берлин и окрестности'/'_page_2.html').read_text(encoding='utf-8')

    assert 'rel="icon"' not in (new / 'index.html').read_text(encoding='utf-8')
    brand = base / 'Знак фирмы.png'
    favicon = base / 'Фавикон.ico'
    Image.new('RGBA',(700,400),(40,62,90,120)).save(brand)
    Image.new('RGBA',(64,64),(40,62,90,255)).save(favicon, sizes=[(16,16),(32,32),(64,64)])
    branded = base / 'Фирменный сайт'
    assert build(src,branded,'olive','Сайт',logo=brand, favicon=favicon)==6
    links_exist(branded)
    home = (branded/'index.html').read_text(encoding='utf-8')
    nested = (branded/'Города'/'Берлин и окрестности'/'index.html').read_text(encoding='utf-8')
    assert '<img class="site-logo" src="_gallery_design/logo.png" alt="">' in home
    assert '<link rel="icon" href="../../_gallery_design/favicon.ico">' in nested
    assert (branded/'_gallery_design'/'favicon.ico').read_bytes() == favicon.read_bytes()
    with Image.open(branded/'_gallery_design'/'logo.png') as logo_file:
        assert logo_file.height <= 240 and logo_file.mode == 'RGBA'
    broken_brand=base/'logo.svg'
    broken_brand.write_text('<svg/>',encoding='utf-8')
    denied(lambda:build(src,base/'Bad Logo','slate','Сайт',logo=broken_brand))
    denied(lambda:build(src,base/'Bad Icon','slate','Сайт',favicon=broken_brand))
    assert not (base/'Bad Logo').exists() and not (base/'Bad Icon').exists()

    assert snapshot(src)==original
    denied(lambda:build(src,new,'slate','Test'))
    denied(lambda:build(src,src/'inside','slate','Test'))


    bad=base/'Bad'
    bad.mkdir()
    (bad/'broken.jpg').write_bytes(b'broken')
    denied(lambda:build(bad,base/'Не создаётся','slate','Test'))
    assert not (base/'Не создаётся').exists()

    stopped = base / "Отмена обработки"
    tick = []
    def cancel_during_photos(event):
        if event.step == "photos" and event.done > 0:
            tick.append(event)
    try:
        build(src, stopped, "slate", "Сайт", on_progress=cancel_during_photos, is_cancelled=lambda: bool(tick))
    except BuildCancelled:
        pass
    else:
        raise AssertionError("Expected cancelled build")
    assert not stopped.exists() and not list(base.glob(".gallery-build-*"))
    assert snapshot(src) == original

    # Exercise restored settings and distinct image variants on real input files.
    custom_src=base/'Custom photos'
    (custom_src/'Album 10').mkdir(parents=True)
    (custom_src/'Album 2').mkdir()
    for number in (10,2,1):
        Image.new('RGB',(1000,500),(20,30,number)).save(custom_src/'Album 2'/f'photo {number}.jpg')
    Image.new('RGB',(500,1000),(110,80,40)).save(custom_src/'Album 10'/'photo.jpg')
    custom=base/'Custom site'
    settings={'THUMB_SIZE':[200,100],'MAIN_THUMB_SIZE':[300,200], 'FULL_LONG_SIDE_PX':800,
              'FULL_CROP':True,'COLUMNS':2,'ROWS':1,'PER_PAGE':None,'MAIN_COUNT':2,
              'BANNER_TEXT':'Пользовательский баннер <тест>', 'PRIVACY_TEXT':'Первая строка.\nВторая строка.\n\nОтдельный абзац.'}
    assert build(custom_src,custom,'slate','Custom',settings=settings)==5
    links_exist(custom)
    text=(custom/'Album 2'/'index.html').read_text(encoding='utf-8')
    assert text.index('photo%201.jpg.webp')<text.index('photo%202.jpg.webp')
    assert (custom/'Album 2'/'_page_2.html').is_file()
    assert 'photo%2010.jpg.webp' in (custom/'Album 2'/'_page_2.html').read_text(encoding='utf-8')
    home=(custom/'index.html').read_text(encoding='utf-8')
    assert home.index('Album%202/index.html') < home.index('Album%2010/index.html')
    assert '--gallery-columns:2' in home and 'Пользовательский баннер &lt;тест&gt;' in home
    assert 'window.galleryMainCount = 2;' in (custom/'_gallery_design'/'home-photos.js').read_text(encoding='utf-8')
    privacy=(custom/'privacy.html').read_text(encoding='utf-8')
    assert 'Первая строка.<br>' in privacy and '<p>Отдельный абзац.</p>' in privacy
    for sub,expected in (('thumbs',(200,100)),('thumbs_main',(300,150)),('photos',(750,500))):
        with Image.open(custom/sub/'Album 2'/'photo 1.jpg.webp') as im:
            assert im.size==expected,(sub,im.size)
    denied(lambda:build(custom_src,base/'Bad config','slate','Test',settings={'THUMB_QUALITY':0}))
    denied(lambda:build(custom_src,base/'Bad url','slate','Test',settings={'GOOGLE_FONTS_URL':'https://example.com/font.css'}))
    assert not (base/'Bad config').exists() and not (base/'Bad url').exists()

    palettes=load_settings()["PALETTES"]
    assert len(palettes)==10
    for theme, palette in palettes.items():
        dest=base/("theme-"+theme)
        build(custom_src,dest,theme,"Проверка",settings={"TITLE_FONT_FAMILY":"Georgia, serif", "TITLE_FONT_SIZE_PX":42,"TITLE_FONT_COLOR":"#123456"})
        links_exist(dest)
        home=(dest/"index.html").read_text(encoding="utf-8")
        assert f'data-gallery-theme="{theme}"' in home
        assert f'--bg:{palette["bg"]}' in home and f'--accent:{palette["accent"]}' in home
        assert '--title-local-font:Georgia, serif' in home and '--title-size:42px' in home and '--title-color:#123456' in home

    # Edit the generated site, including a prior copy made before the manifest existed.
    d = open_site(custom)
    assert d.title == "Custom" and d.theme == "slate"
    assert d.settings["BANNER_TEXT"] == settings["BANNER_TEXT"]
    assert d.settings["PRIVACY_TEXT"] == settings["PRIVACY_TEXT"]
    assert d.settings["FULL_CROP"] is True and d.settings["PER_PAGE"] is None
    original_site = snapshot(custom)
    assert str(custom_src) not in (custom/SITE_INFO).read_text(encoding="utf-8")
    assert str(custom) not in (custom/SITE_INFO).read_text(encoding="utf-8")
    album = PurePosixPath("Album 2")
    before = {item.original.full: (custom/item.original.full).read_bytes() for item in d.albums[album]}
    new_section = d.add_album(PurePosixPath("."), "Новый раздел")
    nested_section = d.add_album(new_section, "Подраздел")
    d.add_photos(nested_section, [custom_src/"Album 2"/"photo 1.jpg", custom_src/"Album 2"/"photo 1.jpg"])
    assert len({photo.filename.casefold() for photo in d.albums[nested_section]}) == 2
    d.rename_photo(album, 0, "Переименовано")
    d.delete_photos(album, [1])
    renamed = d.rename_album(album, "Новый альбом")
    d.delete_album(PurePosixPath("Album 10"))
    denied(lambda:d.add_album(PurePosixPath("."), "photos"))
    denied(lambda:d.add_album(PurePosixPath("."), "../escape"))
    denied(lambda:d.delete_album(PurePosixPath(".")))
    d.title = "Обновлённый сайт"
    d.description = "Новое описание"
    d.theme = "coral"
    edited=base/"Edited"
    build_edited(d, edited)
    links_exist(edited)
    assert snapshot(custom)==original_site
    assert (edited/"Новый альбом"/"index.html").is_file()
    assert not (edited/"Album 2").exists() and not (edited/"Album 10").exists()
    assert len(list((edited/"photos"/"Новый альбом").glob("*.webp")))==2
    for item in d.albums[renamed]:
        for prefix, ref in (("photos",item.original.full),("thumbs",item.original.thumb),("thumbs_main",item.original.main_thumb)):
            assert (edited/prefix/renamed/item.filename).read_bytes()==(custom/ref).read_bytes()
    reopened = open_site(edited)
    assert reopened.title==d.title and reopened.description==d.description and reopened.theme=="coral"
    assert reopened.settings==d.settings and reopened.albums[renamed][0].label in {photo.label for photo in d.albums[renamed]}
    denied(lambda:build_edited(d,custom))
    denied(lambda:build_edited(d,custom/"inside"))
    cancelled = base/"Cancelled edit"
    stopped = []
    try:
        build_edited(d,cancelled,on_progress=lambda e: stopped.append(e) if e.step=="photos" and e.done>0 else None,
                     is_cancelled=lambda: bool(stopped))
    except BuildCancelled:
        pass
    else:
        raise AssertionError("Expected cancelled edit")
    assert not cancelled.exists() and not list(base.glob(".gallery-build-*"))

    # Remove only the new manifest from a test copy to exercise importing already-built sites.
    import shutil
    legacy_current = base/"Earlier generated site"
    shutil.copytree(branded, legacy_current)
    (legacy_current/SITE_INFO).unlink()
    imported=open_site(legacy_current)
    assert imported.title=="Сайт" and imported.theme=="olive"
    assert imported.logo and imported.favicon and len(imported.albums[PurePosixPath("Города/Берлин и окрестности")])==32
    unchanged = snapshot(legacy_current)
    imported_result=base/"Imported result"
    build_edited(imported, imported_result)
    links_exist(imported_result)
    assert snapshot(legacy_current)==unchanged
    assert (imported_result/"_gallery_design"/"logo.png").read_bytes()==(legacy_current/"_gallery_design"/"logo.png").read_bytes()
    assert (imported_result/"photos"/"Портрет.webp.webp").read_bytes()==(legacy_current/"photos"/"Портрет.webp.webp").read_bytes()
    assert (imported_result/SITE_INFO).is_file()
    before_manifest = base/"Before metadata"
    shutil.copytree(custom, before_manifest)
    (before_manifest/SITE_INFO).unlink()
    imported_text = open_site(before_manifest)
    assert imported_text.settings["PRIVACY_TEXT"] == settings["PRIVACY_TEXT"]
    assert imported_text.settings["BANNER_TEXT"] == settings["BANNER_TEXT"]
    assert imported_text.settings["PER_PAGE"] == 2
    for folder in list(imported_text.albums):
        if len(folder.parts)==1:
            imported_text.delete_album(folder)
    emptied = base/"Empty edited site"
    build_edited(imported_text, emptied)
    assert len(open_site(emptied).albums)==1
    links_exist(emptied)

    # Rebuild just the requested thumbnail variant after a setting change.
    original_thumbs = snapshot(custom)
    refresh = open_site(custom)
    refresh.settings.update(THUMB_SIZE=[600,450], THUMB_QUALITY=90)
    thumbs_site = base/"Refreshed thumbs"
    build_edited(refresh, thumbs_site)
    links_exist(thumbs_site)
    for folder, items in refresh.albums.items():
        for item in items:
            assert (thumbs_site/item.original.full).read_bytes() == (custom/item.original.full).read_bytes()
            assert (thumbs_site/item.original.main_thumb).read_bytes() == (custom/item.original.main_thumb).read_bytes()
            with Image.open(thumbs_site/item.original.thumb) as im:
                with Image.open(custom/item.original.full) as full:
                    expected = full.copy()
                    expected.thumbnail((600,450))
                assert im.size==expected.size
    assert snapshot(custom)==original_thumbs
    refresh_again = open_site(thumbs_site)
    refresh_again.settings.update(MAIN_THUMB_SIZE=[800,600], MAIN_THUMB_QUALITY=90)
    thumbs_again = base/"Refreshed main thumbs"
    build_edited(refresh_again,thumbs_again)
    for folder, items in refresh_again.albums.items():
        for item in items:
            assert (thumbs_again/item.original.full).read_bytes()==(thumbs_site/item.original.full).read_bytes()
            assert (thumbs_again/item.original.thumb).read_bytes()==(thumbs_site/item.original.thumb).read_bytes()
            with Image.open(thumbs_again/item.original.main_thumb) as im:
                with Image.open(thumbs_site/item.original.full) as full:
                    expected=full.copy()
                    expected.thumbnail((800,600))
                assert im.size==expected.size
    print("PASS: edited site selectively regenerates thumbnails; original full images stay byte-identical.")

print('PASS: original image settings, consent and policy, ten themes and custom typography, natural sorting, Unicode links, pagination, full site editing, lossless copies, no overwrite or partial export.')
