"""ask_document(language="auto") must follow the question's language.

The old condition OR-ed ``language == "auto"`` in unconditionally, so
the default path always instructed the model to answer in Arabic,
even for English questions.
"""

from unittest.mock import patch

from aegis_core.memory.document_rag import DocumentRAGEngine


async def _instruction_for(tmp_path, query, language):
    from aegis_core.ai_runtime.base import LLMChunk

    captured = {}

    async def mock_generator(*args, **kwargs):
        captured["prompt"] = kwargs["messages"][-1].content
        yield LLMChunk(delta="ok", provider="local", model="mock")

    sample = tmp_path / "doc.txt"
    sample.write_text("Aegis AI operates fully locally on the device.", encoding="utf-8")
    engine = DocumentRAGEngine()
    indexed = engine.index_document(sample, "doc.txt")
    try:
        with patch(
            "aegis_core.ai_runtime.router.ai_router.stream_chat",
            side_effect=mock_generator,
        ):
            res = await engine.ask_document(query, doc_id=indexed["doc_id"], language=language)
        assert res["success"] is True
    finally:
        engine.delete_document(indexed["doc_id"])
    return captured["prompt"]


async def test_auto_english_question_answers_in_english(tmp_path):
    prompt = await _instruction_for(tmp_path, "What does this document say?", "auto")
    assert "Answer in English" in prompt


async def test_auto_arabic_question_answers_in_arabic(tmp_path):
    prompt = await _instruction_for(tmp_path, "شو بيقول هالمستند؟", "auto")
    assert "Answer in Arabic" in prompt


async def test_explicit_language_wins_over_question(tmp_path):
    prompt = await _instruction_for(tmp_path, "شو بيقول هالمستند؟", "en")
    assert "Answer in English" in prompt
    prompt = await _instruction_for(tmp_path, "What does this say?", "ar")
    assert "Answer in Arabic" in prompt
