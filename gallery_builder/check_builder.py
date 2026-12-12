from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
from PIL import Image
from builder import BuildCancelled, build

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

def oldpage(root, rel, html):
    p=root/rel
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(html,encoding='utf-8')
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
    assert build('new',src,new,'slate','Сайт & фото','Первый абзац\n\nФото <без тега>')==4
    links_exist(new)
    assert 'Фото &lt;без тега&gt;' in (new/'index.html').read_text(encoding='utf-8')
    assert (new/'Города'/'Берлин и окрестности'/'_page_2.html').exists()
    assert len(list((new/'photos').rglob('*.webp')))==33

    assert 'rel="icon"' not in (new / 'index.html').read_text(encoding='utf-8')
    brand = base / 'Знак фирмы.png'
    favicon = base / 'Фавикон.ico'
    Image.new('RGBA',(700,400),(40,62,90,120)).save(brand)
    Image.new('RGBA',(64,64),(40,62,90,255)).save(favicon, sizes=[(16,16),(32,32),(64,64)])
    branded = base / 'Фирменный сайт'
    assert build('new',src,branded,'olive','Сайт',logo=brand, favicon=favicon)==4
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
    denied(lambda:build('new',src,base/'Bad Logo','slate','Сайт',logo=broken_brand))
    denied(lambda:build('new',src,base/'Bad Icon','slate','Сайт',favicon=broken_brand))
    assert not (base/'Bad Logo').exists() and not (base/'Bad Icon').exists()

    assert snapshot(src)==original
    denied(lambda:build('new',src,new,'slate','Test'))
    denied(lambda:build('new',src,src/'inside','slate','Test'))

    old=base/'Старый сайт'
    nav='<nav class="site-menu"><ul class="menu"><li><a href="{base}Города/index.html">Города</a><ul><li><a href="{base}Города/Берлин/index.html">Берлин</a></li></ul></li></ul></nav>'
    template='<html lang="ru"><head><title>Старое &amp; важное</title></head><body><header><h1>Старое &amp; важное</h1></header><aside class="sidebar">{nav}</aside><main class="content">{content}</main><footer><a href="{base}privacy.html">Политика</a></footer></body></html>'
    def oldhtml(rel, prefix, content):
        oldpage(old,rel,template.format(nav=nav.format(base=prefix),base=prefix,content=content))
    oldhtml('index.html','','<p>Оригинальный текст &amp; пунктуация</p>')
    oldhtml('Города/index.html','../','<a href="Берлин/index.html">Смотреть</a>')
    oldhtml('Города/Берлин/index.html','../../','<div class="gallery"><a href="../../photos/Города/Берлин/a.webp"><img src="../../thumbs/Города/Берлин/a.webp" alt="Исходная подпись"></a></div><a href="page_2.html">Дальше</a>')
    oldhtml('Города/Берлин/page_2.html','../../','<p>Вторая страница</p>')
    oldhtml('privacy.html','','<p>Текст политики</p>')
    for p in [old/'photos'/'Города'/'Берлин'/'a.webp',old/'thumbs'/'Города'/'Берлин'/'a.webp']:
        p.parent.mkdir(parents=True); Image.new('RGB',(9,9)).save(p)
    before=snapshot(old)
    themed=base/'Копия сайта'
    assert build('restyle',old,themed,'olive')==5
    links_exist(themed)
    assert snapshot(old)==before
    copied=snapshot(themed)
    assert set(before) <= set(copied)
    assert all(copied[k]==v for k,v in before.items() if not k.endswith('.html'))
    home=(themed/'index.html').read_text(encoding='utf-8')
    assert 'Оригинальный текст &amp; пунктуация' in home and 'data-gallery-theme="olive"' in home and 'gallery-section-grid' in home
    album=(themed/'Города'/'Берлин'/'index.html').read_text(encoding='utf-8')
    assert 'alt="Исходная подпись"' in album and 'href="page_2.html"' in album and 'gallery-breadcrumb' in album
    assert 'Текст политики' in (themed/'privacy.html').read_text(encoding='utf-8')
    denied(lambda:build('restyle',themed,base/'Повторная сборка','slate'))
    assert not (base/'Повторная сборка').exists()
    # Another legacy export has a section for the home gallery but no main.content.
    legacy_home = template.format(nav=nav.format(base=''), base='', content='')
    legacy_gallery = '<section class="main-text"><p>Текст главной</p></section><section class="main-gallery server-main-gallery"><a href="photos/Города/Берлин/a.webp"><img src="thumbs/Города/Берлин/a.webp" alt="Исходное фото"></a></section>'
    oldpage(old, 'index.html', legacy_home.replace('<main class="content"></main>', legacy_gallery))
    before = snapshot(old)
    themed = base / 'Копия с секцией галереи'
    assert build('restyle', old, themed, 'slate') == 5
    links_exist(themed)
    assert snapshot(old) == before
    home = (themed / 'index.html').read_text(encoding='utf-8')
    assert legacy_gallery.split('</section>', 1)[0] + '</section>' in home
    assert 'gallery-section-grid' not in home
    assert home.index('Текст главной') < home.index('class="design-nav design-nav-wide"') < home.index('<section class="main-gallery')
    assert 'data-design-home' in home and 'data-design-menu' in home
    assert 'summary>Города</summary>' in home and 'aria-label="Разделы"' in home
    assert 'legacy-nav.js' in home
    assert legacy_gallery.split('</section>', 1)[1] in home
    oldpage(old, 'index.html', legacy_home.replace('<main class="content"></main>', '<section class="not-main-gallery"></section>'))
    denied(lambda: build('restyle', old, base / 'Неподдерживаемая разметка', 'slate'))
    assert not (base / 'Неподдерживаемая разметка').exists()

    bad=base/'Bad'
    bad.mkdir()
    (bad/'broken.jpg').write_bytes(b'broken')
    denied(lambda:build('new',bad,base/'Не создаётся','slate','Test'))
    assert not (base/'Не создаётся').exists()

    # Bytes are reported as they are written, not as placeholder time estimates.
    oldhtml('index.html', '', '<p>Оригинальный текст</p>')
    block = old / 'photos' / 'large.webp'
    block.write_bytes(bytes(1024 * 1024 * 3 + 157))
    source_bytes = sum(p.stat().st_size for p in old.rglob('*') if p.is_file())
    progress = []
    output = base / 'С прогрессом'
    assert build('restyle', old, output, on_progress=progress.append) == 5
    copying = [event for event in progress if event.step == 'copy']
    assert copying[0].done == 0 and copying[-1].done == source_bytes == copying[-1].total
    assert copying[-1].files_done == copying[-1].files_total
    large_steps = [event.done for event in copying if event.detail == block.name]
    assert len(set(large_steps)) >= 4
    assert [event.done for event in copying] == sorted(event.done for event in copying)
    pages = [event for event in progress if event.step == 'pages']
    assert [event.done for event in pages] == list(range(6))
    assert progress[-1].step == 'finish'
    stopped = base / 'Отмена копирования'
    tick = []
    def cancel_during_copy(event):
        if event.step == 'copy' and event.detail == block.name:
            tick.append(event)
    try:
        build('restyle', old, stopped, on_progress=cancel_during_copy, is_cancelled=lambda: bool(tick))
    except BuildCancelled:
        pass
    else:
        raise AssertionError('Expected cancelled copy')
    assert not stopped.exists() and not list(base.glob('.gallery-build-*'))

print('PASS: new gallery, both themes, nested/Unicode links, pagination, exact legacy text/photos/URLs, no overwrite or partial export.')
