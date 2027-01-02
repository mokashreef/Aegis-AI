"""Multi-document RAG answers must attribute excerpts to their own file.

ask_document without a doc_id can retrieve chunks from several
documents, but every excerpt used to be labelled with the first
chunk's filename (and sources carried no filename at all), so the
grounded answer cited document B's content and page numbers as if
they came from document A.
"""

from unittest.mock import patch

import pytest

from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.document_rag import DocumentRAGEngine


@pytest.mark.asyncio
async def test_excerpts_keep_their_own_filename(tmp_path):
    from aegis_core.ai_runtime.base import LLMChunk

    captured = {}

    async def mock_generator(*args, **kwargs):
        captured["messages"] = kwargs.get("messages") or args[0]
        yield LLMChunk(delta="إجابة", provider="local", model="mock")

    engine = DocumentRAGEngine(
        db=DatabaseEngine(db_path=tmp_path / "test.db")
    )
    a = tmp_path / "alpha.txt"
    a.write_text(
        "The shared keyword zanzibar appears in alpha with budget figures.",
        encoding="utf-8",
    )
    b = tmp_path / "beta.txt"
    b.write_text(
        "The shared keyword zanzibar appears in beta with hiring plans.",
        encoding="utf-8",
    )
    engine.index_document(a, "alpha.txt")
    engine.index_document(b, "beta.txt")

    with patch(
        "aegis_core.ai_runtime.router.ai_router.stream_chat",
        side_effect=mock_generator,
    ):
        res = await engine.ask_document("zanzibar", language="en")

    assert res["success"] is True
    prompt = captured["messages"][-1].content
    # Both files named in the prompt header and per-excerpt labels.
    assert "alpha.txt" in prompt
    assert "beta.txt" in prompt
    # Result does not pretend everything came from one document.
    assert res["filename"] is None
    assert sorted(res["filenames"]) == ["alpha.txt", "beta.txt"]
    assert {s["filename"] for s in res["sources"]} == {
        "alpha.txt", "beta.txt",
    }
