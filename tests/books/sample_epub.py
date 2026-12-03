"""Минимальный EPUB для тестов: container, OPF и одна глава."""

import io
import zipfile


CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

PACKAGE = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">book-1</dc:identifier>
    <dc:title>Сказка</dc:title>
    <dc:creator>Автор</dc:creator>
  </metadata>
  <manifest>
    <item id="chap" href="chap.xhtml" media-type="application/xhtml+xml"/>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
  </manifest>
  <spine>
    <itemref idref="chap"/>
  </spine>
</package>
"""

NAV = """<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
  <body>
    <nav epub:type="toc">
      <ol><li><a href="chap.xhtml">Первая глава</a></li></ol>
    </nav>
  </body>
</html>
"""

CHAPTER = """<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Текст</p></body></html>
"""


def build_minimal_epub(*, encrypted: bool = False) -> bytes:
    """Собирает архив в памяти. encrypted добавляет META-INF/encryption.xml."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("content.opf", PACKAGE)
        archive.writestr("nav.xhtml", NAV)
        archive.writestr("chap.xhtml", CHAPTER)
        if encrypted:
            archive.writestr("META-INF/encryption.xml", "<encryption/>")
    return buffer.getvalue()
