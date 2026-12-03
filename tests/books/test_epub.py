import xml.etree.ElementTree as ET
from io import BytesIO
import zipfile

import pytest

from epub import EpubError, add_chapter, parse_epub, update_chapter
from sample_epub import build_minimal_epub


def test_parse_minimal_epub_returns_title_and_chapter():
    """container, OPF и одна глава дают название и главу."""
    parsed = parse_epub(build_minimal_epub())

    assert parsed["title"] == "Сказка"
    assert parsed["chapters"] == [
        {"index": 0, "href": "chap.xhtml", "title": "Первая глава"},
    ]


def test_random_bytes_are_rejected():
    """Случайный набор байтов — не EPUB."""
    with pytest.raises(EpubError):
        parse_epub(b"this is not a zip file")


def test_encryption_xml_is_rejected():
    """Архив с META-INF/encryption.xml отклоняется."""
    with pytest.raises(EpubError, match="Зашифрованный"):
        parse_epub(build_minimal_epub(encrypted=True))


def test_add_chapter_joins_spine_and_nav_and_escapes_markup():
    """Новая глава есть в spine и nav, а «<» хранится текстом, не разметкой."""
    revised = add_chapter(build_minimal_epub(), "Вторая", "см. <em>a & b</em>")

    parsed = parse_epub(revised)
    assert [chapter["href"] for chapter in parsed["chapters"]] == [
        "chap.xhtml",
        "chapter-1.xhtml",
    ]
    assert parsed["chapters"][1]["title"] == "Вторая"

    files = _zip_files(revised)
    assert _spine_hrefs(files["content.opf"]) == ["chap.xhtml", "chapter-1.xhtml"]
    assert ("chapter-1.xhtml", "Вторая") in _nav_links(files["nav.xhtml"])

    chapter = files["chapter-1.xhtml"]
    assert b"<em>" not in chapter
    assert b"&lt;em&gt;" in chapter
    assert b"a &amp; b" in chapter
    assert "см. <em>a & b</em>" in _page_text(chapter)
    assert _element_names(chapter) <= {"html", "head", "title", "body", "p"}


def test_update_chapter_keeps_href_and_replaces_body():
    """Обновление не меняет href и подменяет тело страницы."""
    original = build_minimal_epub()
    revised = update_chapter(original, "chap.xhtml", "Новый <текст>")

    parsed = parse_epub(revised)
    assert parsed["chapters"] == [
        {"index": 0, "href": "chap.xhtml", "title": "Первая глава"},
    ]

    before = _zip_files(original)
    after = _zip_files(revised)
    assert after["content.opf"] == before["content.opf"]
    assert after["nav.xhtml"] == before["nav.xhtml"]
    assert "chapter-1.xhtml" not in after
    assert after["chap.xhtml"] != before["chap.xhtml"]

    chapter = after["chap.xhtml"]
    stored = chapter.decode("utf-8")
    assert "Новый <текст>" not in stored
    assert "Новый &lt;текст&gt;" in stored
    assert "<p>Текст</p>" not in stored
    assert "Новый <текст>" in _page_text(chapter)


def test_add_and_update_reject_random_bytes():
    """Случайные байты отклоняются до пересборки."""
    with pytest.raises(EpubError):
        add_chapter(b"this is not a zip file", "Глава", "Текст")
    with pytest.raises(EpubError):
        update_chapter(b"this is not a zip file", "chap.xhtml", "Текст")


def test_add_and_update_reject_encryption_xml():
    """Архив с META-INF/encryption.xml отклоняется до пересборки."""
    encrypted = build_minimal_epub(encrypted=True)
    with pytest.raises(EpubError, match="Зашифрованный"):
        add_chapter(encrypted, "Глава", "Текст")
    with pytest.raises(EpubError, match="Зашифрованный"):
        update_chapter(encrypted, "chap.xhtml", "Текст")


def _zip_files(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _local(tag: str) -> str:
    if tag.startswith("{"):
        return tag.rsplit("}", 1)[-1]
    return tag


def _attr(element: ET.Element, name: str) -> str:
    for key, value in element.attrib.items():
        if _local(key) == name:
            return value
    return ""


def _spine_hrefs(package_bytes: bytes) -> list[str]:
    package = ET.fromstring(package_bytes)
    items = {
        _attr(element, "id"): _attr(element, "href")
        for element in package.iter()
        if _local(element.tag) == "item"
    }
    return [
        items[_attr(element, "idref")]
        for element in package.iter()
        if _local(element.tag) == "itemref"
    ]


def _nav_links(nav_bytes: bytes) -> list[tuple[str, str]]:
    nav = ET.fromstring(nav_bytes)
    return [
        (_attr(element, "href"), "".join(element.itertext()).strip())
        for element in nav.iter()
        if _local(element.tag) == "a"
    ]


def _page_text(chapter_bytes: bytes) -> str:
    return "".join(ET.fromstring(chapter_bytes).itertext())


def _element_names(chapter_bytes: bytes) -> set[str]:
    return {_local(element.tag) for element in ET.fromstring(chapter_bytes).iter()}
