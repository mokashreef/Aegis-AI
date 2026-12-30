"""Routine names match across إ/ا, ة/ه and shadda spelling variants."""

import json

from aegis_core.automation.routines import RoutineStore


def test_get_and_delete_by_spelling_variant(tmp_path):
    store = RoutineStore(db_path=tmp_path / "aegis.db")
    store.save("إعداد الشغل", ["صور الشاشة"])
    assert store.get("اعداد الشغل")["name"] == "إعداد الشغل"
    assert store.delete("اعداد الشغل") is True
    assert store.get("إعداد الشغل") is None


def test_legacy_key_row_found_and_replaced_not_duplicated(tmp_path):
    store = RoutineStore(db_path=tmp_path / "aegis.db")
    steps = [{"command": "صور الشاشة", "tool_name": "capture_screen",
              "arguments": {}, "requires_confirmation": False}]
    with store._connect() as conn:
        conn.execute(
            "INSERT INTO routines (name, name_key, steps) VALUES (?, ?, ?)",
            ("مدرسة الصبّاح", "مدرسة الصبّاح", json.dumps(steps, ensure_ascii=False)),
        )
    assert store.get("مدرسه الصباح")["name"] == "مدرسة الصبّاح"
    store.save("مدرسه الصباح", ["صور الشاشة"])
    assert len(store.list()) == 1
