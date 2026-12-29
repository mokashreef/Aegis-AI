"""DOCX tab/break separators must survive extraction."""

import zipfile

from aegis_core.memory.document_rag import DocumentRAGEngine

XML = """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p>
<w:r><w:t>Alpha</w:t></w:r><w:r><w:tab/></w:r>
<w:r><w:t>Beta</w:t></w:r><w:r><w:br/></w:r>
<w:r><w:t>Gamma</w:t></w:r>
</w:p></w:body></w:document>
"""


def test_tab_and_break_preserved(tmp_path):
    path = tmp_path / "sample.docx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", XML)
    pages = DocumentRAGEngine().extract_text(path, "sample.docx")
    text = "\n".join(p["text"] for p in pages)
    assert "Alpha Beta" in text
    assert "Beta\nGamma" in text
    assert "AlphaBetaGamma" not in text
