Содержание репозитория
- generate_gallery.py — скрипт генерации сайта (конвертация изображений, генерация HTML, assets).
- add_cookie_banner.py — скрипт добавления cookie-banner и создания privacy.html, патча HTML (отложенная загрузка Google Fonts).
- generate_gallery.exe — Windows-исполняемый файл эквивалентный generate_gallery.py (в ZIP рядом с исходниками).
- add_cookie_banner.exe — Windows-исполняемый файл эквивалентный add_cookie_banner.py (в ZIP рядом с исходниками).
- config.json — конфигурационный файл (пример ниже). Для удобства можете переименовать config_example.json из репозитария.
- site_structure — папка с примером требуемой структуры и шаблоном для заполнения перед запуском.
- LICENSE — MIT

Важно: папка `output` будет создана автоматически, если её нет.

Особое замечание
- Баннер согласия на использование Google Fonts обязателен. Скрипт add_cookie_banner.py делает загрузку шрифтов отложенной и выполняет её только при явном согласии пользователя. Без баннера сайт будет пытаться загружать шрифты сразу (что нежелательно с точки зрения приватности/согласия).

Требования (если запускаете исходники на Python)
- Python 3.7+
- Установленные библиотеки:
  - Pillow — обработка изображений
  - Jinja2 — шаблонизатор
  - tqdm — (опционально, но рекомендуется для прогресс-индикатора)
Пример установки:
```
pip install pillow jinja2 tqdm
```

Если вы используете .exe версии (generate_gallery.exe и add_cookie_banner.exe), дополнительных установок не требуется — запускайте exe напрямую.  
Внимание — предварительно скомпилированные .exe
- В репозитории находятся два предварительно скомпилированных Windows‑файла: generate_gallery.exe и add_cookie_banner.exe. Эти бинарники собраны из исходников в репозитории и проверены автором — в них нет вредоносного ПО. Тем не менее некоторые антивирусы и Windows SmartScreen иногда ошибочно помечают неподписанные PyInstaller‑бинарники как угрозу. Если при загрузке/запуске появится предупреждение, вы можете:
  1) запустить скрипты из исходников (python generate_gallery.py / python add_cookie_banner.py),  
  2) либо, если доверяете файлу, в окне SmartScreen выбрать “More info” → “Run anyway”, или восстановить файл из карантина и добавить исключение в Windows Defender.

Переменная окружения
- При необходимости указать альтернативный путь к config.json можно поставить переменную окружения GALLERY_CONFIG, например:
  - Windows (cmd): `set GALLERY_CONFIG=C:\path\to\config.json`
  - PowerShell: `$env:GALLERY_CONFIG = 'C:\path\to\config.json'`
  - Linux/macOS: `export GALLERY_CONFIG=/path/to/config.json`

Конфигурация — config.json
Ниже — пример config.json (используйте его как шаблон). Обязательно замените пути и параметры на свои значения.

```json
{
  "GALLERY_DIR": "C:/Users/xxx/Documents/Site/",
  "IMAGES_DIR": "C:/Users/xxx/Documents/Site/images",
  "MAIN_DIR": "C:/Users/xxx/Documents/Site/main",
  "OUTPUT_DIR": "C:/Users/xxx/Documents/Site/output",
  "FAVICON_SRC_DIR": "C:/Users/xxx/Documents/Site/favicon",

  "THUMB_SIZE": [400, 300],
  "MAIN_THUMB_SIZE": [400, 300],
  "THUMB_QUALITY": 80,
  "MAIN_THUMB_QUALITY": 80,
  "FULL_QUALITY": 85,

  "COLUMNS": 3,
  "ROWS": 10,
  "PER_PAGE": null,

  "TITLE": "your_domain_name",
  "TITLE_FONT_FAMILY": "Merriweather, Georgia, 'Times New Roman', serif",
  "TITLE_FONT_SIZE_PX": 36,
  "TITLE_FONT_COLOR": "#5B3A29",

  "MENU_FONT_FAMILY": "Roboto, Arial, Helvetica, sans-serif",
  "MENU_FONT_SIZE_PX": 24,
  "MENU_FONT_COLOR": "#5B3A29",

  "SUBMENU_FONT_FAMILY": "Roboto, Arial, Helvetica, sans-serif",
  "SUBMENU_FONT_SIZE_PX": 20,
  "SUBMENU_FONT_COLOR": "#5B3A29",
  "SUBMENU_MIN_WIDTH_PX": 260,

  "MAIN_TEXT_FONT_FAMILY": "Roboto, Arial, Helvetica, sans-serif",
  "MAIN_TEXT_FONT_SIZE_PX": 18,
  "MAIN_TEXT_FONT_COLOR": "#111111",

  "MAIN_COUNT": 4,
  "FORCE_RECREATE": true,
  "CLEAN_NON_WEBP": false,

  "FULL_CROP": true,
  "FULL_LONG_SIDE_PX": 800,

  "BAGUETTE_CSS_URL": "https://unpkg.com/baguettebox.js@1.11.1/dist/baguetteBox.min.css",
  "BAGUETTE_JS_URL": "https://unpkg.com/baguettebox.js@1.11.1/dist/baguetteBox.min.js"
}
```

Описание полей config.json (что и как заполнить)
- GALLERY_DIR — базовая папка проекта (можете указать корневую папку сайта). Обычно необязательно изменять, но можно указать.
- IMAGES_DIR — папка с исходными изображениями. Обязательно: заполните её изображениями .jpg/.jpeg/.png. Скрипт обходит рекурсивно; подпапки станут разделами галереи.
- MAIN_DIR — папка с главным контентом. Требуемое содержимое:
  - `text.txt` — текст для главной страницы (абзацы разделять пустой строкой).
  - `banner.txt` — текст, который будет показываться в cookie-banner (заменяет стандартный текст).
  - хотя бы один файл изображения (.jpg/.jpeg/.png) — первый найденный файл будет скопирован как логотип в `output/assets/logo/`.
- OUTPUT_DIR — директория, куда будет складываться сгенерированный сайт. Если папки нет — она будет создана автоматически. Скрипт создаёт внутри поддиректории (photos, thumbs и др.).
- FAVICON_SRC_DIR — папка, где лежит favicon (.ico/.png/.jpg/.jpeg). Первый найденный файл будет скопирован в `output/favicon/` и подключён.
- THUMB_SIZE — размер миниатюр (width, height). Миниатюры масштабируются с сохранением пропорций и не увеличивают изображение.
- MAIN_THUMB_SIZE — размер миниатюр для главной страницы (width, height).
- THUMB_QUALITY / MAIN_THUMB_QUALITY / FULL_QUALITY — качество webp (1-100).
- COLUMNS — количество колонок в сетке галереи.
- ROWS — количество строк на страницу (вместе с COLUMNS задаёт количество по умолчанию).
- PER_PAGE — количество изображений на странице пагинации. Если null — будет вычислено как COLUMNS * ROWS.
- TITLE — заголовок сайта (отображается в шапке).
- TITLE_FONT_FAMILY / TITLE_FONT_SIZE_PX / TITLE_FONT_COLOR — стили заголовка.
- MENU_FONT_FAMILY / MENU_FONT_SIZE_PX / MENU_FONT_COLOR — стили меню.
- SUBMENU_* — стили подменю.
- MAIN_TEXT_FONT_FAMILY / MAIN_TEXT_FONT_SIZE_PX / MAIN_TEXT_FONT_COLOR — стили основного текста.
- MAIN_COUNT — сколько картинок на главной (клиент выбирает случайные MAIN_COUNT из assets/data/main_images.json; сервер при генерации также кладёт запасной серверный набор).
- FORCE_RECREATE — true/false: если true — скрипт всегда перегенерирует выходные webp-файлы; если false — пропускает, когда целевой файл свежее источника.
- CLEAN_NON_WEBP — true/false: если true — удаляет из OUTPUT_DIR все .jpg/.jpeg/.png файлы.
- FULL_CROP — true/false: если true — полноразмерные webp будут центрированно обрезаны под аспект MAIN_THUMB_SIZE; если false — только масштабируются.
- FULL_LONG_SIDE_PX — если >0, задаёт максимальный размер для стороны у полноразмерных изображений.
- BAGUETTE_CSS_URL / BAGUETTE_JS_URL — URL для скачивания baguetteBox (lightbox). Если скачивание не удалось, создаются заглушки.

Требуемая структура исходных папок (подготовьте перед запуском)
- Самая важная часть: перед запуском заполните `site_structure` (или создайте аналогичные папки и файлы, как в примере):
```
site_structure/
  images/                 # обязательно: картинкы (.jpg/.jpeg/.png) и/или подпапки с изображениями
    folder1/
      img1.jpg
      img2.png
    folder2/
      ...
  main/                   # обязательно: главный контент для страницы
    text.txt              # обязательно: текст для главной (абзацы через пустую строку)
    banner.txt            # обязательно: текст для cookie-banner (заменяет стандартный)
    logo.png (или jpg)    # обязательно: хотя бы один файл — будет использован как логотип
  favicon/                # обязательно: favicon (ico/png/jpg) — первый файл будет использован
```
Все перечисленные элементы должны присутствовать в заготовке: изображения, main/text.txt, main/banner.txt, хотя бы один логотип в main/, и favicon в папке favicon/. Эти ресурсы нужны для корректной генерации сайта и баннера.

Пошаговая инструкция (рекомендуемый порядок)
1. Подготовьте/заполните папки согласно раздела выше (site_structure).
2. Отредактируйте `config.json`, указав корректные абсолютные или относительные пути и желаемые параметры.
3. Запустите генератор сайта:
   - Если используете Python-версию:
     ```
     python generate_gallery.py
     ```
   - Если используете Windows-исполняемый файл:
     ```
     generate_gallery.exe
     ```
   Скрипт выполнит:
   - рекурсивный поиск изображений в IMAGES_DIR (.jpg/.jpeg/.png),
   - создание webp-файлов: thumbnails (OUTPUT_DIR/thumbs), main thumbnails (OUTPUT_DIR/thumbs_main), full-size webp (OUTPUT_DIR/photos),
   - генерацию HTML (index.html + страницы разделов с пагинацией),
   - загрузку baguetteBox assets (если доступны по сети) или создание заглушек,
   - запись CSS/JS/assets и `assets/data/main_images.json`.
4. Запустите скрипт добавления cookie-banner:
   - Python:
     ```
     python add_cookie_banner.py
     ```
   - Или:
     ```
     add_cookie_banner.exe
     ```
   Скрипт выполнит:
   - запись `assets/js/cookie_consent.js` и `assets/css/cookie_consent.css` в OUTPUT_DIR,
   - создание `privacy.html` (сборка на основе index.html, если возможно, иначе fallback),
   - патч всех HTML: удаление/замена @import и <link> на Google Fonts (перевод в <link data-href="...">), вставка баннера в <body>, добавление ссылки на privacy в footer, подключение cookie_consent.js/css.
5. Запустите локальный HTTP-сервер для тестирования:
```
python -m http.server --directory output 8000
```
Откройте в браузере: `http://localhost:8000`

Поведение cookie-banner (что именно делает скрипт)
- В CSS скрипт создаёт `assets/css/cookie_consent.css` с стилями баннера.
- В JS создаётся `assets/js/cookie_consent.js`, который:
  - отображает баннер, если consent не сохранён в localStorage,
  - при нажатии Accept сохраняет состояние 'accepted' и динамически подгружает все `<link data-href="...">` (т.е. отложенные Google Fonts),
  - при Decline сохраняет 'declined' и скрывает баннер,
  - обеспечивает ссылку управления (class="cookie-manage-link") — на странице privacy она сбрасывает согласие и показывает баннер.
- Скрипт заменяет все `<link href="https://fonts.googleapis.com/...">` на `<link data-href="...">` и удаляет/закомментирует preconnect/@import для Google Fonts, чтобы убрать ранние обращения к внешним сервисам.

Частые проблемы и решения
- Шрифты всё ещё загружаются сразу:
  - Проверьте, не осталось ли вручную вставленных `<link rel="stylesheet" href="https://fonts.googleapis.com/...">` или `@import` в CSS с нестандартным синтаксисом. add_cookie_banner.py пытается заменить распространённые варианты, но в сложных кастомных шаблонах некоторые вхождения могут остаться.
- Ничего не генерируется / нет изображений:
  - Убедитесь, что в IMAGES_DIR есть файлы с расширениями .jpg/.jpeg/.png.
- Проблемы с правами записи:
  - Убедитесь, что у пользователя есть права на запись в OUTPUT_DIR.
- Lightbox (baguetteBox) не работает:
  - Скрипт пытается скачать baguetteBox по указанным URL; при недоступности сети создаются заглушки — в этом случае загрузите и положите реальные файлы в `assets/css` и `assets/js` вручную или исправьте URL в config.json и перезапустите генератор.

Структура, создаваемая в OUTPUT_DIR (пример)
```
output/
  index.html
  privacy.html
  photos/              # full-size webp
  thumbs/              # thumbnails webp
  thumbs_main/         # main thumbnails webp
  assets/
    css/
      styles.css
      baguetteBox.min.css
      cookie_consent.css
    js/
      gallery.js
      baguetteBox.min.js
      cookie_consent.js
    data/
      main_images.json
    logo/
  favicon/
```

Лицензия
- MIT — свободное использование и модификация. (См. файл LICENSE)