"""A malformed ```tool_call block must not crash the planner.

The block is parsed with ``json.loads`` and the result was returned
unchecked: a JSON array/string/number (``[{"name": ...}]``) reached
``execute_task`` as ``immediate_tool`` and ``immediate_tool.get(...)``
raised ``AttributeError``, killing the whole chat turn. A dict with a
non-string ``name`` or non-dict ``arguments`` was likewise passed to
the registry unchecked.
"""

import pytest

from aegis_core.agent.planner import AgentPlanner
from aegis_core.ai_runtime.base import LLMChunk
from aegis_core.plugins.base import ToolResult


class _FakeMemory:
    def get_all_preferences(self):
        return {}

    def add_message(self, session_id, role, content):
        pass

    def get_messages(self, session_id, limit=100):
        return []

    def log_tool_execution(self, session_id, **kwargs):
        pass


class _FakeRegistry:
    def __init__(self):
        self.calls = []

    def list_tools(self):
        return [{"name": "custom_tool"}]

    def get(self, tool_name):
        return None

    async def execute_tool(self, tool_name, arguments, user_confirmed=False,
                           language="ar"):
        self.calls.append((tool_name, arguments))
        return ToolResult(success=True, message="done")


class _FakeRouter:
    async def stream_chat(self, messages, model=None, tools=None,
                          temperature=0.7):
        yield LLMChunk(delta="ok", provider="fake", model="fake")


def _planner(registry=None):
    return AgentPlanner(router=_FakeRouter(),
                        registry=registry or _FakeRegistry(),
                        memory=_FakeMemory())


@pytest.mark.parametrize("block", [
    '[{"name": "custom_tool", "arguments": {}}]',
    '"custom_tool"',
    "42",
    '{"arguments": {}}',
    '{"name": 42, "arguments": {}}',
    '{"name": "  ", "arguments": {}}',
    '{"name": "custom_tool", "arguments": [1, 2]}',
    '{"name": "custom_tool", "arguments": "x=1"}',
])
def test_malformed_tool_call_block_is_not_a_tool_call(block):
    planner = _planner()
    assert planner._extract_tool_call(f"```tool_call\n{block}\n```") is None


def test_valid_tool_call_block_still_parsed():
    planner = _planner()
    call = planner._extract_tool_call(
        '```tool_call\n{"name": "custom_tool", "arguments": {"x": 1}}\n```')
    assert call == {"name": "custom_tool", "arguments": {"x": 1}}


@pytest.mark.asyncio
async def test_malformed_tool_call_block_does_not_crash_or_execute():
    registry = _FakeRegistry()
    planner = _planner(registry)
    prompt = '```tool_call\n[{"name": "custom_tool", "arguments": {}}]\n```'
    events = [event async for event in planner.execute_task(
        user_prompt=prompt, session_id="s1", user_confirmed=True)]
    assert registry.calls == []
    assert any(e["type"] == "stream_end" for e in events)
