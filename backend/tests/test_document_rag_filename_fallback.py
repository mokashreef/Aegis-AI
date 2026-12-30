"""Every query_chunks branch must carry the filename ask_document relies on.

Only the FTS5 branch selected filename; the substring-fallback and
empty-query intro branches omitted it, so ask_document answered with
filename=None and prompted the model with "Document Excerpts from 'None'".
"""

import asyncio
from unittest.mock import patch

from aegis_core.ai_runtime.base import LLMChunk
from aegis_core.ai_runtime.router import ai_router
from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.document_rag import DocumentRAGEngine


def _indexed_engine(tmp_path):
    engine = DocumentRAGEngine(db=DatabaseEngine(tmp_path / "rag.db"))
    doc = tmp_path / "guide.txt"
    doc.write_text("Performance benchmarks and offline models.",
                   encoding="utf-8")
    indexed = engine.index_document(doc, "guide.txt")
    return engine, indexed["doc_id"]


def test_substring_fallback_chunks_carry_filename(tmp_path):
    engine, doc_id = _indexed_engine(tmp_path)
    # "bench" is a substring of "benchmarks", not an FTS5 token, so this
    # exercises the substring-fallback branch.
    chunks = engine.query_chunks("bench", doc_id=doc_id)
    assert chunks
    assert chunks[0].get("filename") == "guide.txt"


def test_empty_query_intro_chunks_carry_filename(tmp_path):
    engine, doc_id = _indexed_engine(tmp_path)
    chunks = engine.query_chunks("", doc_id=doc_id)
    assert chunks
    assert chunks[0].get("filename") == "guide.txt"


def test_ask_document_reports_real_filename(tmp_path):
    engine, doc_id = _indexed_engine(tmp_path)

    async def fake_stream(messages, model=None, tools=None, temperature=0.7):
        yield LLMChunk(delta="Benchmarks are mentioned.",
                       provider="fake", model="fake")

    with patch.object(ai_router, "stream_chat", fake_stream):
        result = asyncio.run(
            engine.ask_document("bench", doc_id=doc_id, language="en"))
    assert result["success"] is True
    assert result["filename"] == "guide.txt"
