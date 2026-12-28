"""Corrupt/scanned binary documents must be rejected, not indexed
as latin-1 garbage (latin-1 decodes any byte sequence, so the raw
fallback turned a broken PDF/DOCX into searchable nonsense)."""
from aegis_core.memory.document_rag import DocumentRAGEngine


def _engine():
    return DocumentRAGEngine.__new__(DocumentRAGEngine)


def test_corrupt_pdf_extracts_nothing(tmp_path):
    f = tmp_path / "broken.pdf"
    f.write_bytes(b"%PDF-1.7\n\x00\x01\x02binarygarbage" * 20)
    assert _engine().extract_text(f, "broken.pdf") == []


def test_corrupt_docx_extracts_nothing(tmp_path):
    f = tmp_path / "broken.docx"
    f.write_bytes(b"PK\x03\x04\x00\x00not-a-real-zip" * 20)
    assert _engine().extract_text(f, "broken.docx") == []


def test_binary_disguised_as_text_extracts_nothing(tmp_path):
    f = tmp_path / "note.txt"
    f.write_bytes(b"hello\x00world\x00" * 20)
    assert _engine().extract_text(f, "note.txt") == []


def test_plain_text_still_extracts(tmp_path):
    f = tmp_path / "note.txt"
    f.write_text("مرحبا بالعالم\nhello world", encoding="utf-8")
    pages = _engine().extract_text(f, "note.txt")
    assert pages and "hello world" in pages[0]["text"]
