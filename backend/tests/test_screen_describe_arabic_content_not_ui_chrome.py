"""Real Arabic screen lines must not be dropped as Aegis UI chrome.

_AEGIS_UI_PHRASES listed generic words («جاهز», «متصل», «مؤقت»,
«اسأل») and _is_meaningful_line matched them as substrings, so any
real OCR line containing one was silently deleted from the screen
description. Standalone overlay labels are still rejected by the
single-word rule, so removing the generic words leaks nothing.
"""

from aegis_core.automation.screen_describe import clean_ocr_lines


def test_real_arabic_lines_survive():
    lines = [
        "الطلب جاهز للاستلام الآن",
        "المؤقت انتهى قبل قليل",
        "الجهاز متصل بالشبكة الآن",
        "اسأل المعلم عن الدرس غدا",
    ]
    assert clean_ocr_lines(lines) == lines


def test_standalone_overlay_labels_still_dropped():
    assert clean_ocr_lines(["جاهز", "متصل", "مؤقت", "اسأل"]) == []
