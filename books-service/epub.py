"""Разбор и правка EPUB через zipfile и xml.etree. Чужие библиотеки каталогов не используются."""

import io
import zipfile
import xml.etree.ElementTree as ET
from urllib.parse import unquote


class EpubError(Exception):
    """Файл не является читаемым EPUB. Текст исключения показываем пользователю."""


def parse_epub(data: bytes) -> dict:
    """Название, автор и главы по порядку spine.

    Глава: index, href из манифеста, название из nav (EPUB 3), иначе NCX (EPUB 2),
    иначе имя файла внутри архива. Пустой spine, не-zip и META-INF/encryption.xml
    отклоняются.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise EpubError("Файл не является архивом EPUB.") from exc

    with archive:
        members = _member_map(archive)
        if "META-INF/encryption.xml" in members:
            raise EpubError("Зашифрованный EPUB не поддерживается.")

        container_name = members.get("META-INF/container.xml")
        if container_name is None:
            raise EpubError("В архиве нет META-INF/container.xml.")

        container = _xml_root(archive.read(container_name))
        opf_path = _opf_path(container)
        opf_name = members.get(opf_path)
        if opf_name is None:
            raise EpubError("В архиве нет файла OPF.")

        package = _xml_root(archive.read(opf_name))
        title, creator = _metadata(package)
        manifest = _manifest(package)
        chapters = _chapters(package, manifest, opf_path, archive, members)

    return {"title": title, "creator": creator, "chapters": chapters}


def _member_map(archive: zipfile.ZipFile) -> dict[str, str]:
    """Имя внутри архива в том виде, как его записал упаковщик, по нормализованному пути."""
    members: dict[str, str] = {}
    for name in archive.namelist():
        normalized = name.replace("\\", "/").lstrip("/")
        if normalized and not normalized.endswith("/"):
            members[normalized] = name
    return members


def _xml_root(payload: bytes) -> ET.Element:
    if payload.startswith(b"\xef\xbb\xbf"):
        payload = payload[3:]
    try:
        return ET.fromstring(payload)
    except ET.ParseError as exc:
        raise EpubError("Не удалось разобрать XML внутри EPUB.") from exc


def _local(tag: str) -> str:
    if tag.startswith("{"):
        return tag.rsplit("}", 1)[-1]
    return tag


def _attr(element: ET.Element, name: str) -> str:
    wanted = name.lower()
    for key, value in element.attrib.items():
        if _local(key).lower() == wanted:
            return value.strip()
    return ""


def _text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _first(root: ET.Element, name: str) -> ET.Element | None:
    for element in root.iter():
        if _local(element.tag) == name:
            return element
    return None


def _opf_path(container: ET.Element) -> str:
    rootfiles = [element for element in container.iter() if _local(element.tag) == "rootfile"]
    if not rootfiles:
        raise EpubError("В container.xml не указан файл OPF.")

    chosen = rootfiles[0]
    for element in rootfiles:
        if _attr(element, "media-type") == "application/oebps-package+xml":
            chosen = element
            break

    full_path = _zip_join("", _attr(chosen, "full-path"))
    if not full_path or ".." in full_path.split("/"):
        raise EpubError("Некорректный путь к OPF.")
    return full_path


def _metadata(package: ET.Element) -> tuple[str, str]:
    metadata = _first(package, "metadata")
    title = ""
    creator = ""
    if metadata is not None:
        for element in metadata.iter():
            kind = _local(element.tag)
            if kind == "title" and not title:
                title = _text(element)
            elif kind == "creator" and not creator:
                creator = _text(element)
    return title or "Без названия", creator


def _manifest(package: ET.Element) -> dict[str, dict]:
    manifest_el = _first(package, "manifest")
    if manifest_el is None:
        raise EpubError("В книге нет описания OPF.")

    manifest: dict[str, dict] = {}
    for element in list(manifest_el):
        if _local(element.tag) != "item":
            continue
        item_id = _attr(element, "id")
        href = _attr(element, "href")
        if not item_id or not href:
            continue
        manifest[item_id] = {
            "href": href,
            "media_type": _attr(element, "media-type"),
            "properties": _attr(element, "properties").split(),
        }
    return manifest


def _chapters(
    package: ET.Element,
    manifest: dict[str, dict],
    opf_path: str,
    archive: zipfile.ZipFile,
    members: dict[str, str],
) -> list[dict]:
    spine_el = _first(package, "spine")
    if spine_el is None:
        raise EpubError("В книге нет глав.")

    itemrefs = [element for element in list(spine_el) if _local(element.tag) == "itemref"]
    if not itemrefs:
        raise EpubError("В книге нет глав.")

    opf_dir = opf_path.rsplit("/", 1)[0] if "/" in opf_path else ""
    titles = _titles(spine_el, manifest, opf_dir, archive, members)

    chapters: list[dict] = []
    for index, itemref in enumerate(itemrefs):
        idref = _attr(itemref, "idref")
        item = manifest.get(idref)
        if item is None or not item["href"]:
            raise EpubError("В оглавлении есть глава без файла.")
        href = item["href"]
        title = _lookup_title(titles, opf_dir, href) or _file_name(href)
        chapters.append({"index": index, "href": href, "title": title})
    return chapters


def _titles(
    spine_el: ET.Element,
    manifest: dict[str, dict],
    opf_dir: str,
    archive: zipfile.ZipFile,
    members: dict[str, str],
) -> dict[str, str]:
    """Названия глав. Сначала NCX, затем nav: у EPUB 3 подпись из nav важнее."""
    titles: dict[str, str] = {}
    ncx = _ncx_item(spine_el, manifest)
    if ncx is not None:
        _remember_document(titles, ncx["href"], opf_dir, archive, members, _ncx_titles)
    nav = _nav_item(manifest)
    if nav is not None:
        _remember_document(titles, nav["href"], opf_dir, archive, members, _nav_titles)
    return titles


def _ncx_item(spine_el: ET.Element, manifest: dict[str, dict]) -> dict | None:
    toc_id = _attr(spine_el, "toc")
    if toc_id and toc_id in manifest:
        return manifest[toc_id]
    for item in manifest.values():
        if item["media_type"] == "application/x-dtbncx+xml":
            return item
    return None


def _nav_item(manifest: dict[str, dict]) -> dict | None:
    for item in manifest.values():
        if "nav" in item["properties"]:
            return item
    return None


def _remember_document(titles, href, opf_dir, archive, members, reader) -> None:
    path = _zip_join(opf_dir, href)
    member = members.get(path)
    if member is None:
        return
    try:
        root = _xml_root(archive.read(member))
    except EpubError:
        return
    doc_dir = path.rsplit("/", 1)[0] if "/" in path else ""
    for link, title in reader(root):
        _remember(titles, doc_dir, link, title)


def _remember(titles: dict[str, str], doc_dir: str, href: str, title: str) -> None:
    raw = _norm_href(href)
    if not raw or not title:
        return
    path = _zip_join(doc_dir, raw)
    titles[path] = title
    titles[raw] = title


def _nav_titles(root: ET.Element) -> list[tuple[str, str]]:
    navs = [element for element in root.iter() if _local(element.tag) == "nav"]
    toc_navs = [element for element in navs if "toc" in _attr(element, "type").split()]
    chosen = toc_navs or navs
    found: list[tuple[str, str]] = []
    for nav in chosen:
        for anchor in nav.iter():
            if _local(anchor.tag) != "a":
                continue
            href = _attr(anchor, "href")
            title = _text(anchor)
            if href and title:
                found.append((href, title))
    return found


def _ncx_titles(root: ET.Element) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for point in root.iter():
        if _local(point.tag) != "navPoint":
            continue
        label_el = _child(point, "navLabel")
        content_el = _child(point, "content")
        if label_el is None or content_el is None:
            continue
        text_el = _child(label_el, "text")
        title = _text(text_el) if text_el is not None else ""
        src = _attr(content_el, "src")
        if src and title:
            found.append((src, title))
    return found


def _child(element: ET.Element, name: str) -> ET.Element | None:
    for child in list(element):
        if _local(child.tag) == name:
            return child
    return None


def _lookup_title(titles: dict[str, str], opf_dir: str, href: str) -> str:
    raw = _norm_href(href)
    path = _zip_join(opf_dir, raw)
    if path in titles:
        return titles[path]
    if raw in titles:
        return titles[raw]
    base = raw.rsplit("/", 1)[-1]
    matches = [title for key, title in titles.items() if key.rsplit("/", 1)[-1] == base]
    unique = list(dict.fromkeys(matches))
    if len(unique) == 1:
        return unique[0]
    return ""


def _file_name(href: str) -> str:
    name = _norm_href(href).rsplit("/", 1)[-1]
    return name or "Глава"


def _norm_href(href: str) -> str:
    href = unquote(href.strip()).replace("\\", "/")
    href = href.split("#", 1)[0].split("?", 1)[0].strip()
    while href.startswith("./"):
        href = href[2:]
    return href


def _zip_join(directory: str, href: str) -> str:
    """Путь внутри архива. Ведущий слэш у href считается корнем архива."""
    raw = unquote(href.strip()).replace("\\", "/")
    absolute = raw.startswith("/")
    parts = [] if absolute else [part for part in directory.split("/") if part not in ("", ".")]
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return ""
            parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


_XHTML_NS = "http://www.w3.org/1999/xhtml"
_OPS_NS = "http://www.idpf.org/2007/ops"
_MIMETYPE = b"application/epub+zip"


def add_chapter(data: bytes, title: str, text: str) -> bytes:
    """Дописывает главу и возвращает новый архив.

    В каталоге OPF появляется chapter-<n>.xhtml, где n ещё не занято.
    Туда же — пункт manifest, itemref в spine и ссылка в nav. Текст главы
    пишется абзацами: пустая строка начинает новый, <, > и & экранируются.
    Разметку формы в архив не кладём. Шифрование и битый EPUB отклоняются
    до пересборки.
    """
    entries, members = _entries(data)
    blobs = {name: payload for name, payload in entries}
    opf_path, opf_name, package = _read_package(members, blobs)
    manifest = _manifest(package)
    opf_dir = _directory(opf_path)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        current = _chapters(package, manifest, opf_path, archive, members)

    zip_path, href = _unused_chapter_href(opf_dir, members, manifest)
    stem = href[: -len(".xhtml")] if href.endswith(".xhtml") else href
    item_id = _unused_xml_id(package, stem)
    _append_manifest_item(package, item_id, href)
    _append_spine_item(package, item_id)

    label = " ".join((title or "").split()) or "Глава"
    extras = [(zip_path, _chapter_document(label, text))]
    replacements: dict[str, bytes] = {}

    nav = _nav_item(manifest)
    if nav is not None:
        nav_path = _zip_join(opf_dir, _norm_href(nav["href"]))
        nav_name = members.get(nav_path)
        if nav_name is None:
            raise EpubError("В архиве нет оглавления.")
        nav_root = _xml_root(blobs[nav_name])
        _append_nav_link(nav_root, _relative_href(_directory(nav_path), zip_path), label)
        replacements[nav_name] = _serialize_xml(nav_root, blobs[nav_name])
    else:
        nav_path, nav_href = _unused_named_href(opf_dir, members, "nav.xhtml", also={zip_path})
        _append_manifest_item(package, _unused_xml_id(package, "nav"), nav_href, properties="nav")
        links = [(chapter["href"], chapter["title"]) for chapter in current]
        links.append((href, label))
        extras.append((nav_path, _nav_document(links)))

    replacements[opf_name] = _serialize_xml(package, blobs[opf_name])
    return _repack(entries, replacements, extras)


def update_chapter(data: bytes, href: str, text: str) -> bytes:
    """Заменяет байты XHTML по сохранённому href. Адрес главы не меняется."""
    entries, members = _entries(data)
    blobs = {name: payload for name, payload in entries}
    opf_path, _opf_name, package = _read_package(members, blobs)
    manifest = _manifest(package)
    opf_dir = _directory(opf_path)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        _chapters(package, manifest, opf_path, archive, members)

    member = _member_for_href(members, opf_dir, href)
    label = _xhtml_title(blobs[member]) or _file_name(href)
    return _repack(entries, {member: _chapter_document(label, text)}, [])


def _entries(data: bytes) -> tuple[list[tuple[str, bytes]], dict[str, str]]:
    """Имена и байты архива. Шифрование проверяется до любой пересборки."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise EpubError("Файл не является архивом EPUB.") from exc
    with archive:
        members = _member_map(archive)
        if "META-INF/encryption.xml" in members:
            raise EpubError("Зашифрованный EPUB не поддерживается.")
        entries = [
            (info.filename, archive.read(info.filename))
            for info in archive.infolist()
            if not info.is_dir()
        ]
    return entries, members


def _read_package(members: dict[str, str], blobs: dict[str, bytes]):
    container_name = members.get("META-INF/container.xml")
    if container_name is None:
        raise EpubError("В архиве нет META-INF/container.xml.")
    opf_path = _opf_path(_xml_root(blobs[container_name]))
    opf_name = members.get(opf_path)
    if opf_name is None:
        raise EpubError("В архиве нет файла OPF.")
    return opf_path, opf_name, _xml_root(blobs[opf_name])


def _directory(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _unused_chapter_href(
    opf_dir: str,
    members: dict[str, str],
    manifest: dict[str, dict],
) -> tuple[str, str]:
    """Путь в архиве и href вида chapter-<n>.xhtml в каталоге OPF."""
    occupied = set(members)
    for item in manifest.values():
        raw = _norm_href(item["href"])
        if raw:
            occupied.add(_zip_join(opf_dir, raw))
    number = 1
    while number < 100000:
        href = f"chapter-{number}.xhtml"
        path = _zip_join(opf_dir, href)
        if path and path not in occupied:
            return path, href
        number += 1
    raise EpubError("Не удалось добавить главу.")


def _unused_named_href(
    opf_dir: str,
    members: dict[str, str],
    first: str,
    also: set[str] | None = None,
) -> tuple[str, str]:
    occupied = set(members)
    if also:
        occupied.update(also)
    stem = first[: -len(".xhtml")] if first.endswith(".xhtml") else first
    number = 1
    while number < 100000:
        href = first if number == 1 else f"{stem}-{number}.xhtml"
        path = _zip_join(opf_dir, href)
        if path and path not in occupied:
            return path, href
        number += 1
    raise EpubError("Не удалось добавить главу.")


def _unused_xml_id(package: ET.Element, stem: str) -> str:
    used: set[str] = set()
    for element in package.iter():
        item_id = _attr(element, "id")
        if item_id:
            used.add(item_id)
    if stem not in used:
        return stem
    number = 2
    while f"{stem}-{number}" in used:
        number += 1
        if number > 100000:
            raise EpubError("Не удалось добавить главу.")
    return f"{stem}-{number}"


def _append_manifest_item(
    package: ET.Element,
    item_id: str,
    href: str,
    properties: str = "",
) -> None:
    manifest_el = _first(package, "manifest")
    if manifest_el is None:
        raise EpubError("В книге нет описания OPF.")
    sample = _child(manifest_el, "item")
    tag = sample.tag if sample is not None else _qualified(manifest_el, "item")
    item = ET.SubElement(manifest_el, tag)
    item.set("id", item_id)
    item.set("href", href)
    item.set("media-type", "application/xhtml+xml")
    if properties:
        item.set("properties", properties)


def _append_spine_item(package: ET.Element, item_id: str) -> None:
    spine_el = _first(package, "spine")
    if spine_el is None:
        raise EpubError("В книге нет глав.")
    sample = _child(spine_el, "itemref")
    if sample is None:
        raise EpubError("В книге нет глав.")
    ref = ET.SubElement(spine_el, sample.tag)
    ref.set("idref", item_id)


def _qualified(element: ET.Element, name: str) -> str:
    if isinstance(element.tag, str) and element.tag.startswith("{"):
        return element.tag[: element.tag.rfind("}") + 1] + name
    return name


def _append_nav_link(root: ET.Element, href: str, title: str) -> None:
    nav = _toc_nav(root)
    if nav is None:
        body = _first(root, "body")
        parent = body if body is not None else root
        nav = ET.SubElement(parent, _qualified(parent, "nav"))
        nav.set(f"{{{_OPS_NS}}}type", "toc")
    listing = None
    for element in nav.iter():
        if _local(element.tag) == "ol":
            listing = element
            break
    if listing is None:
        listing = ET.SubElement(nav, _qualified(nav, "ol"))
    item = ET.SubElement(listing, _qualified(listing, "li"))
    anchor = ET.SubElement(item, _qualified(item, "a"))
    anchor.set("href", href)
    anchor.text = title


def _toc_nav(root: ET.Element) -> ET.Element | None:
    navs = [element for element in root.iter() if _local(element.tag) == "nav"]
    toc = [element for element in navs if "toc" in _attr(element, "type").split()]
    if toc:
        return toc[0]
    if navs:
        return navs[0]
    return None


def _chapter_document(title: str, text: str) -> bytes:
    """XHTML главы. В абзац попадает только текст, не разметка формы."""
    ET.register_namespace("", _XHTML_NS)
    html = ET.Element(f"{{{_XHTML_NS}}}html")
    head = ET.SubElement(html, f"{{{_XHTML_NS}}}head")
    title_el = ET.SubElement(head, f"{{{_XHTML_NS}}}title")
    title_el.text = title
    body = ET.SubElement(html, f"{{{_XHTML_NS}}}body")
    paragraphs = _paragraphs(text) or [""]
    for paragraph in paragraphs:
        node = ET.SubElement(body, f"{{{_XHTML_NS}}}p")
        node.text = paragraph
    return ET.tostring(html, encoding="utf-8", xml_declaration=True)


def _nav_document(links: list[tuple[str, str]]) -> bytes:
    ET.register_namespace("", _XHTML_NS)
    ET.register_namespace("epub", _OPS_NS)
    html = ET.Element(f"{{{_XHTML_NS}}}html")
    head = ET.SubElement(html, f"{{{_XHTML_NS}}}head")
    title_el = ET.SubElement(head, f"{{{_XHTML_NS}}}title")
    title_el.text = "Оглавление"
    body = ET.SubElement(html, f"{{{_XHTML_NS}}}body")
    nav = ET.SubElement(body, f"{{{_XHTML_NS}}}nav")
    nav.set(f"{{{_OPS_NS}}}type", "toc")
    listing = ET.SubElement(nav, f"{{{_XHTML_NS}}}ol")
    for href, label in links:
        item = ET.SubElement(listing, f"{{{_XHTML_NS}}}li")
        anchor = ET.SubElement(item, f"{{{_XHTML_NS}}}a")
        anchor.set("href", href)
        anchor.text = label
    return ET.tostring(html, encoding="utf-8", xml_declaration=True)


def _paragraphs(text: str) -> list[str]:
    """Пустая строка начинает новый абзац. Перенос внутри абзаца сохраняется."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    paragraphs: list[str] = []
    lines: list[str] = []
    for line in normalized.split("\n"):
        if not line.strip():
            if lines:
                paragraphs.append("\n".join(lines))
                lines = []
            continue
        lines.append(line)
    if lines:
        paragraphs.append("\n".join(lines))
    return paragraphs


def _xhtml_title(payload: bytes) -> str:
    try:
        root = _xml_root(payload)
    except EpubError:
        return ""
    title_el = _first(root, "title")
    if title_el is None:
        return ""
    return _text(title_el)


def _member_for_href(members: dict[str, str], opf_dir: str, href: str) -> str:
    raw = _norm_href(href)
    path = _zip_join(opf_dir, raw)
    member = members.get(path) if path else None
    if member is None:
        fallback = _zip_join(opf_dir, href.strip())
        member = members.get(fallback) if fallback else None
    if member is None:
        raise EpubError("Глава не найдена в архиве.")
    return member


def _relative_href(origin_dir: str, target: str) -> str:
    """Ссылка из каталога nav на файл главы."""
    origin = [part for part in origin_dir.split("/") if part not in ("", ".")]
    dest = [part for part in target.split("/") if part not in ("", ".")]
    shared = 0
    while shared < len(origin) and shared < len(dest) and origin[shared] == dest[shared]:
        shared += 1
    relative = "/".join([".."] * (len(origin) - shared) + dest[shared:])
    return relative or dest[-1]


def _serialize_xml(root: ET.Element, original: bytes) -> bytes:
    _register_namespaces(original)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _register_namespaces(payload: bytes) -> None:
    if payload.startswith(b"\xef\xbb\xbf"):
        payload = payload[3:]
    try:
        for _event, (prefix, uri) in ET.iterparse(io.BytesIO(payload), events=("start-ns",)):
            ET.register_namespace(prefix or "", uri)
    except ET.ParseError as exc:
        raise EpubError("Не удалось разобрать XML внутри EPUB.") from exc


def _repack(
    entries: list[tuple[str, bytes]],
    replacements: dict[str, bytes],
    extras: list[tuple[str, bytes]],
) -> bytes:
    """Собирает zip заново: mimetype первый и без сжатия."""
    mimetype = _MIMETYPE
    rest: list[tuple[str, bytes]] = []
    wrote_mimetype = False
    for name, payload in entries:
        data = replacements.get(name, payload)
        if name.replace("\\", "/").lstrip("/") == "mimetype":
            if not wrote_mimetype:
                mimetype = data
                wrote_mimetype = True
            continue
        rest.append((name, data))
    rest.extend(extras)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo("mimetype", (1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        archive.writestr(info, mimetype, compress_type=zipfile.ZIP_STORED)
        for name, payload in rest:
            archive.writestr(name, payload)
    return buffer.getvalue()
