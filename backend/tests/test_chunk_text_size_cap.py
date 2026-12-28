"""chunk_text must never emit a chunk larger than chunk_size.

A paragraph bigger than the cap was only sliced when the buffer was
empty; after a short intro paragraph it was glued whole onto the
overlap window (a 5000-char paragraph became a 5013-char chunk), and
overlap + a near-cap paragraph also overflowed the cap.
"""

from aegis_core.memory.document_rag import DocumentRAGEngine


def _chunks(text, chunk_size=700, overlap=120):
    engine = DocumentRAGEngine.__new__(DocumentRAGEngine)
    return engine.chunk_text([{"page": 1, "text": text}],
                             chunk_size=chunk_size, overlap=overlap)


def test_huge_paragraph_after_intro_is_sliced():
    chunks = _chunks("short intro\n\n" + "x" * 5000)
    assert chunks
    assert all(len(c["content"]) <= 700 for c in chunks)
    # Content is preserved (slices overlap, so just check coverage).
    joined = "".join(c["content"] for c in chunks)
    assert "short intro" in joined
    assert joined.count("x") >= 5000


def test_overlap_plus_near_cap_paragraph_stays_within_cap():
    chunks = _chunks("a" * 650 + "\n\n" + "b" * 650)
    assert all(len(c["content"]) <= 700 for c in chunks)
    joined = "".join(c["content"] for c in chunks)
    assert "a" * 650 in joined
    assert "b" * 650 in joined


def test_small_paragraphs_still_pack_together():
    chunks = _chunks("one\n\ntwo\n\nthree")
    assert len(chunks) == 1
    assert chunks[0]["content"] == "one\n\ntwo\n\nthree"
    assert chunks[0]["chunk_index"] == 0
