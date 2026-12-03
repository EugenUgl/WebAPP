# Сервис книг

## Описание

Сервис принимает файл EPUB, проверяет, что это читаемая книга, хранит файл и метаданные и отдаёт страницу читалки. Публикация книги или главы создаёт обычный пост ленты со ссылкой. Сам пост хранит лента: сервис книг вызывает её `POST /internal/posts` и передаёт cookie сессии. Брокера нет, к базе пользователей сервис не подключается.

Кто вошёл, решает авторизация: перед страницей сервис вызывает `GET /internal/me`. Гость с этих путей уходит на `/login`. Книгу по адресу читает любой вошедший. Публиковать может только тот, чей `author_id` записан у книги. Идентификатор книги — UUID. Отдельной проверки подписки нет.

Загрузка со страницы `/books` пост не создаёт. Автор на странице книги публикует книгу целиком или одну главу. Повторная публикация той же главы разрешена: это новый пост.

Формы с домашней ленты сохраняют книгу или главу и сразу публикуют пост. После успеха браузер возвращается на `/feed/home`, не на страницу книги.

Прогресс чтения, закладки, удаление и замена файла, DRM и события NATS в сервис не входят.

## Хранилище

Своя база `booksdb` на общем PostgreSQL. Таблица `book`: `id` (UUID), `author_id` и `author_username` (копии на момент загрузки, без внешнего ключа), `title`, `creator`, имя файла на диске, `chapters` (JSON), `created_at`.

Файл лежит в томе. В контейнере путь `/data/books/<uuid>.epub`. Исходное имя клиента в путь не входит. Каталог задаёт `BOOKS_DIR`, по умолчанию `/data/books`.

| Запуск | База | Том файлов | Порт |
| :--- | :--- | :--- | :--- |
| Docker Compose | `DATABASE_URL` на `booksdb` | `books_data` | наружу не публикуется, внутри `5000` |
| .NET Aspire | `ConnectionStrings__booksdb` | `webapp-books-data` | хост **5105**, контейнер `5000` |

Строку подключения собирает `books-service/database.py`: сначала `DATABASE_URL`, затем `ConnectionStrings__booksdb`. Пакет `shared-auth` не подключается.

В Docker Compose базу создаёт `postgres/init/01-booksdb.sql` (`CREATE DATABASE booksdb`). Каталог смонтирован в `/docker-entrypoint-initdb.d`. Скрипт выполняется только на пустом томе `postgres_data`. Уже заполненный том надо пересоздать или один раз выполнить `CREATE DATABASE booksdb`.

## Разбор EPUB

`parse_epub` принимает байты и возвращает название, автора и список глав либо отказ (`EpubError`). Разбор — `zipfile` и `xml.etree`.

*   Это zip. Внутри есть `META-INF/container.xml` и указанный там OPF.
*   Из OPF читаются `dc:title`, `dc:creator`, `manifest` и `spine`. Пустое название заменяется на «Без названия».
*   Глава — элемент `spine` по порядку: индекс, `href` из манифеста, название из nav (EPUB 3) или NCX (EPUB 2). Если названия нет, берётся имя файла внутри архива.
*   Пустой `spine`, не-zip, битый XML и архив с `META-INF/encryption.xml` отклоняются. Зашифрованный EPUB браузерная читалка не откроет.
*   Потолок загрузки `MAX_CONTENT_LENGTH` — 20 МиБ.

Текст новой или обновлённой главы — обычные абзацы. Пустая строка начинает новый абзац. Символы `<`, `>` и `&` экранируются, разметка из формы в архив не попадает.

`add_chapter` дописывает XHTML в каталог OPF, пункт `manifest`, элемент `spine` и ссылку в nav. Новый `href` имеет вид `chapter-<n>.xhtml`, где `n` ещё не занято.

`update_chapter` заменяет байты XHTML по сохранённому `href`. Адрес главы не меняется, поэтому старые посты открывают уже новый текст. Следом всё равно создаётся новый пост с тем же `chapter_href`.

Случайные байты и архив с `META-INF/encryption.xml` эти две операции отклоняют до пересборки. Если новый архив больше 20 МиБ, запись отменяется. `mimetype` при пересборке пишется первым и без сжатия.

На публикации клиент передаёт индекс главы. `href` сервис берёт из сохранённого списка.

## Страницы

Общий каркас как у ленты: «Домашняя лента | Лента | Книги | Кабинет».

| Метод | Путь | Поведение |
| :--- | :--- | :--- |
| `GET` | `/books` | Книги текущего автора и форма загрузки `.epub` |
| `POST` | `/books` | Сохранение. Ошибка разбора показывается сообщением, файл не пишется. Успех открывает страницу этой книги |
| `GET` | `/books/<id>` | Читалка и оглавление. У автора — поле текста, «Опубликовать книгу» и кнопка у каждой главы. Чужому автору кнопок нет. Нет книги — `404` |
| `GET` | `/books/<id>/file` | Тело файла, `Content-Type: application/epub+zip` |
| `POST` | `/books/<id>/publish` | Пост на всю книгу. Чужой автор — `403` |
| `POST` | `/books/<id>/chapters/<index>/publish` | Пост на главу. Чужой индекс — `404`, чужой автор — `403` |
| `POST` | `/books/from-feed` | То же сохранение, что `POST /books`, затем публикация. Возврат на `/feed/home` |
| `POST` | `/books/<id>/chapters` | Новая глава: поля `title` и `text`. Текст — абзацы, разметка экранируется. Пост со ссылкой из архива, возврат на `/feed/home` |
| `POST` | `/books/<id>/chapters/<index>` | Замена текста главы по сохранённому `href`. Адрес не меняется. Новый пост, возврат на `/feed/home`. Чужой индекс — `404`, чужой автор — `403` |
| `GET` | `/internal/books` | JSON книг текущего автора для форм ленты: `id`, `title`, главы `{index, title}` без `href`. Шлюз путь не выпускает, снаружи `404` |

Гость на этих путях получает `302` на `/login`. Файл больше 20 МиБ: гость уходит на `/login`. Вошедший с `POST /books` возвращается на `/books`, с форм ленты — на `/feed/home`.

Читалка: контейнер на всю высоту и локальные `/books/static/jszip.min.js`, `/books/static/epub.min.js`. Адрес файла и стартовый `href` из query лежат в атрибутах `data-file` и `data-href`. Скрипт вызывает `ePub(...).renderTo(...).display(href)`. Без `href` открывается начало. Пункты оглавления ведут на ту же страницу с `?href=`.

Текст поста со страницы книги: если поле пустое, подставляется «Книга: {название}» или «Глава: {название} — {глава}». У добавления и обновления главы поле `text` — тело главы, а в ленту уходит та же короткая подпись «Глава: {название} — {глава}». Если лента недоступна или не ответила `201`, книга уже сохранена: сообщение «Книга сохранена, пост не создан». Прежние маршруты публикации снова открывают страницу книги. Формы с домашней ленты возвращают на `/feed/home`.

## UML: диаграмма классов

```mermaid
classDiagram
    class Book {
        +UUID id
        +string author_id
        +string author_username
        +string title
        +string creator
        +string filename
        +json chapters
        +datetime created_at
    }
    class EpubParser {
        +parse_epub(data) dict
        +add_chapter(data, title, text) bytes
        +update_chapter(data, href, text) bytes
    }
    class BooksRoutes {
        +books_index()
        +upload_book()
        +upload_book_from_feed()
        +add_book_chapter(book_id)
        +update_book_chapter(book_id, index)
        +internal_books()
        +book_page(book_id)
        +book_file(book_id)
        +publish_book(book_id)
        +publish_chapter(book_id, index)
    }
    BooksRoutes --> Book : читает и пишет
    BooksRoutes --> EpubParser : проверяет файл
```

## UML: загрузка

```mermaid
sequenceDiagram
    participant Browser
    participant Gateway
    participant Books
    participant Auth
    Browser->>Gateway: POST /books, файл EPUB
    Gateway->>Books: тот же запрос и cookie
    Books->>Auth: GET /internal/me
    alt Нет сессии
        Auth-->>Books: не 200
        Books-->>Browser: 302 на /login
    else Файл не EPUB
        Auth-->>Books: id и username
        Books-->>Browser: 302 на /books, файл не пишется
    else Книга разобрана
        Auth-->>Books: id и username
        Books->>Books: запись uuid.epub и строка в booksdb
        Books-->>Browser: 302 на /books/id
    end
```

## UML: публикация

```mermaid
sequenceDiagram
    participant Browser
    participant Gateway
    participant Books
    participant Auth
    participant Feed
    Browser->>Gateway: POST /books/id/chapters/index/publish
    Gateway->>Books: тот же запрос и cookie
    Books->>Auth: GET /internal/me
    alt Не автор
        Books-->>Browser: 403
    else Автор
        Books->>Books: href из сохранённого списка глав
        Books->>Feed: POST /internal/posts, JSON и cookie
        alt Лента ответила 201
            Feed-->>Books: id поста
            Books-->>Browser: 302 на страницу книги
        else Лента недоступна
            Books-->>Browser: 302 на страницу книги, пост не создан
        end
    end
```

Публикация всей книги идёт тем же путём, без `chapter_href` и `chapter_title`. В JSON уходят `text`, `book_id`, `book_title` и для главы ещё `chapter_href` с `chapter_title`.

## UML: глава с домашней ленты

```mermaid
sequenceDiagram
    participant Browser
    participant Gateway
    participant Books
    participant Feed
    Browser->>Gateway: POST /books/id/chapters, title и text
    Gateway->>Books: тот же запрос и cookie
    alt Не автор
        Books-->>Browser: 403, файл не меняется
    else Автор
        Books->>Books: абзацы в EPUB, href из архива
        Books->>Feed: POST /internal/posts, подпись «Глава: …»
        Books-->>Browser: 302 на /feed/home
    end
```

Обновление главы идёт тем же путём на `POST /books/id/chapters/index`. `href` в архиве и в посте остаётся прежним, тело страницы заменяется. `POST /books/from-feed` сначала сохраняет файл, как `POST /books`, и публикует книгу без `chapter_href`. Возврат тоже на `/feed/home`.

## Запуск

Образ `python:3.11.9-slim`, `EXPOSE 5000`. Контекст сборки — каталог `books-service`. Переменную `PORT` контейнеру не передают.

Переменные: `DATABASE_URL` или `ConnectionStrings__booksdb`, `AUTH_SERVICE_URL`, `FEED_SERVICE_URL`, `BOOKS_DIR`.

## Технологический стек и стиль кода

*   **Язык:** Python 3.11
*   **Фреймворк:** Flask 3.0.3
*   **ORM:** Flask-SQLAlchemy 3.1.1, драйвер `psycopg` 3.2.3
*   **HTTP-клиент:** requests 2.31.0
*   **Читалка:** epub.js 0.3.93 (`static/epub.min.js`) и JSZip 3.7.1 (`static/jszip.min.js`). Оба файла в репозитории и в образе, сборка образа идёт без сети. Эта сборка epub.js ждёт глобальный JSZip, поэтому JSZip подключается отдельным скриптом раньше epub.js
*   **Стиль:** PEP 8, `snake_case`, комментарии на русском. Модель, разбор EPUB и строка подключения разнесены по `books.py`, `epub.py` и `database.py`
