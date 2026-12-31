"""A crafted DOCX must not expand word/document.xml unbounded into RAM.

The upload cap is on compressed bytes; without an uncompressed-size check
a small zip bomb kills the daemon during indexing.
"""

import zipfile

from aegis_core.memory import document_rag
from aegis_core.memory.document_rag import DocumentRAGEngine

_XML = (
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    "<w:body><w:p><w:r><w:t>Hello document</w:t></w:r></w:p></w:body></w:document>"
)


def _docx(tmp_path):
    path = tmp_path / "note.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", _XML)
    return path


def _engine():
    return DocumentRAGEngine.__new__(DocumentRAGEngine)


def test_oversized_document_xml_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(
        document_rag, "MAX_DOCX_DOCUMENT_XML_BYTES", 10, raising=False
    )
    assert _engine().extract_text(_docx(tmp_path), "note.docx") == []


def test_normal_document_xml_still_extracts(tmp_path, monkeypatch):
    monkeypatch.setattr(
        document_rag, "MAX_DOCX_DOCUMENT_XML_BYTES", 1024 * 1024, raising=False
    )
    pages = _engine().extract_text(_docx(tmp_path), "note.docx")
    assert pages and "Hello document" in pages[0]["text"]
