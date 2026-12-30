"""Settings must reject impossible port/threshold/timeout values.

Regression: port, wake_word_threshold and the timeouts had no range
validation, so AEGIS_PORT=99999, AEGIS_WAKE_WORD_THRESHOLD=1.5 (wake
word can never fire) or a negative request timeout were accepted
silently and only failed obscurely at runtime.
"""

import pytest
from pydantic import ValidationError

from aegis_core.config import Settings


@pytest.mark.parametrize(
    "kwargs",
    [
        {"port": 0},
        {"port": 99999},
        {"wake_word_threshold": 1.5},
        {"wake_word_threshold": -0.1},
        {"request_timeout_seconds": -1},
        {"first_token_timeout_seconds": 0},
    ],
)
def test_out_of_range_values_rejected(kwargs):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **kwargs)


def test_valid_values_still_accepted():
    s = Settings(
        _env_file=None,
        port=8420,
        wake_word_threshold=0.55,
        request_timeout_seconds=25.0,
        first_token_timeout_seconds=30.0,
    )
    assert s.port == 8420
    assert s.wake_word_threshold == 0.55
