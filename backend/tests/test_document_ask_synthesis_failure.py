"""ask_document must report synthesis failure honestly.

Regression: when the model stream raised (or returned nothing),
ask_document still returned success=True with the raw provider
error as the "answer", so the API and the query_document tool
reported a failed synthesis as a successful answer.
"""

from unittest.mock import patch

from aegis_core.memory.document_rag import DocumentRAGEngine


def _engine(monkeypatch):
    engine = DocumentRAGEngine.__new__(DocumentRAGEngine)
    monkeypatch.setattr(
        engine,
        "query_chunks",
        lambda query, doc_id=None, top_k=4: [{
            "chunk_id": "doc_1_c0",
            "doc_id": "doc_1",
            "chunk_index": 0,
            "content": "Aegis AI operates fully locally on the device.",
            "page": 1,
            "filename": "doc.txt",
            "score": 1.0,
        }],
    )
    return engine


async def test_synthesis_exception_is_failure_not_success(monkeypatch):
    engine = _engine(monkeypatch)

    async def failing_stream(*args, **kwargs):
        raise RuntimeError("provider exploded")
        yield  # pragma: no cover - makes this an async generator

    with patch("aegis_core.ai_runtime.router.ai_router.stream_chat",
               side_effect=failing_stream):
        result = await engine.ask_document(
            "What does this document say?", doc_id="doc_1")

    assert result["success"] is False
    assert result["error"]
    assert "provider exploded" not in result["answer"]
    assert result["chunks_retrieved"] == 1


async def test_empty_synthesis_is_failure_not_success(monkeypatch):
    engine = _engine(monkeypatch)

    async def empty_stream(*args, **kwargs):
        if False:  # pragma: no cover - yields nothing
            yield

    with patch("aegis_core.ai_runtime.router.ai_router.stream_chat",
               side_effect=empty_stream):
        result = await engine.ask_document(
            "What does this document say?", doc_id="doc_1")

    assert result["success"] is False
    assert result["error"]
    assert result["answer"] == result["error"]
