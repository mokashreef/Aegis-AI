"""A routine step must never execute twice on an internal TypeError.

Regression: execute_steps_events retried without the language kwarg on
ANY TypeError, so a tool that raised TypeError after doing its work
(e.g. a confirmed close/power step) ran a second time.
"""

from types import SimpleNamespace

import pytest

from aegis_core.automation.routines import execute_steps_events

_STEPS = [{
    "command": "اقفل كروم",
    "tool_name": "close_application",
    "arguments": {"process_name": "chrome"},
    "requires_confirmation": False,
}]


class _RaisingRegistry:
    """Accepts language, does its work, then raises TypeError inside."""

    def __init__(self):
        self.calls = []

    async def execute_tool(self, tool_name, arguments,
                           user_confirmed=False, language="ar"):
        self.calls.append(tool_name)
        raise TypeError("boom inside the tool")


class _OldRegistry:
    """Older double without the language kwarg."""

    def __init__(self):
        self.calls = []

    async def execute_tool(self, tool_name, arguments, user_confirmed=False):
        self.calls.append(tool_name)
        return SimpleNamespace(
            to_dict=lambda: {"success": True, "message": "تم.", "error": None}
        )


@pytest.mark.asyncio
async def test_internal_typeerror_does_not_reexecute_step():
    registry = _RaisingRegistry()
    with pytest.raises(TypeError):
        [e async for e in execute_steps_events(registry, _STEPS)]
    assert registry.calls == ["close_application"]


@pytest.mark.asyncio
async def test_registry_without_language_still_runs_once():
    registry = _OldRegistry()
    events = [e async for e in execute_steps_events(registry, _STEPS)]
    done = [e for e in events if e["type"] == "steps_done"][0]
    assert done["completed"] == 1
    assert registry.calls == ["close_application"]
