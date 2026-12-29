"""A question about document A must never be answered from document B."""

import asyncio

from aegis_core.memory.document_rag import DocumentRAGEngine


def _manager(monkeypatch):
    mgr = DocumentRAGEngine.__new__(DocumentRAGEngine)
    calls = []

    def fake_query(query, doc_id=None, top_k=4):
        calls.append((query, doc_id))
        if doc_id == "doc_B":
            return [{"filename": "b.pdf", "page": 1, "content": "SECRET_B"}]
        return []

    monkeypatch.setattr(mgr, "query_chunks", fake_query)
    monkeypatch.setattr(mgr, "list_documents",
                        lambda: [{"id": "doc_B", "filename": "b.pdf"}])
    return mgr, calls


def test_named_doc_no_match_fails_honestly(monkeypatch):
    mgr, calls = _manager(monkeypatch)
    result = asyncio.run(mgr.ask_document("سؤال", doc_id="doc_A"))
    assert result["success"] is False
    assert "SECRET_B" not in result["answer"]
    assert all(doc != "doc_B" for _q, doc in calls)
