"""A TypeError from inside a tool must not re-execute the tool.

The planner used to call execute_tool(language=...) and, on any
TypeError, call it again without language. That fallback was meant
for registries without the language kwarg, but it also fired when
the tool itself raised TypeError after acting -- running
non-idempotent actions (play/pause, mute, close) twice.
"""

import pytest

from aegis_core.agent.planner import AgentPlanner
from aegis_core.plugins.base import ToolResult


class _FakeMemory:
    def get_all_preferences(self):
        return {}

    def add_message(self, session_id, role, content):
        pass

    def log_tool_execution(self, session_id, **kwargs):
        pass


class _RaisingRegistry:
    """Registry whose tool raises TypeError after being invoked."""

    def __init__(self):
        self.calls = 0

    def list_tools(self):
        return [{"name": "custom_tool"}]

    def get(self, tool_name):
        return None

    async def execute_tool(self, tool_name, arguments, user_confirmed=False,
                           language="ar"):
        self.calls += 1
        raise TypeError("internal tool bug")


class _OldRegistry:
    """Registry without the language kwarg (older doubles)."""

    def __init__(self):
        self.calls = 0

    def list_tools(self):
        return [{"name": "custom_tool"}]

    def get(self, tool_name):
        return None

    async def execute_tool(self, tool_name, arguments, user_confirmed=False):
        self.calls += 1
        return ToolResult(success=True, message="done")


def _planner(registry):
    planner = AgentPlanner(router=object(), registry=registry,
                           memory=_FakeMemory())
    planner._extract_tool_call = lambda text: {
        "name": "custom_tool", "arguments": {},
    }
    return planner


@pytest.mark.asyncio
async def test_typeerror_inside_tool_executes_exactly_once():
    registry = _RaisingRegistry()
    planner = _planner(registry)
    with pytest.raises(TypeError):
        async for _event in planner.execute_task(
            user_prompt="run the custom tool", session_id="s1",
            user_confirmed=True,
        ):
            pass
    assert registry.calls == 1


@pytest.mark.asyncio
async def test_registry_without_language_kwarg_still_works_once():
    registry = _OldRegistry()
    planner = _planner(registry)
    events = []
    async for event in planner.execute_task(
        user_prompt="run the custom tool", session_id="s1",
        user_confirmed=True,
    ):
        events.append(event)
    assert registry.calls == 1
    assert "tool_result" in [e["type"] for e in events]
