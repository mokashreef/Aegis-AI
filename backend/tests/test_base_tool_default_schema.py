"""A tool relying on the default parameters_schema gets a real dict.

BaseTool is an ABC, not a pydantic BaseModel, so
Field(default_factory=dict) was never processed: the default schema
was a FieldInfo object and json.dumps(get_tool_definition()) raised
TypeError. Existing tests masked this by always assigning a schema.
"""

import json

from aegis_core.plugins.base import BaseTool, ToolResult


class _MinimalTool(BaseTool):
    name = "minimal"
    description = "Minimal tool with no explicit schema"

    async def execute(self, **kwargs):
        return ToolResult(success=True)


def test_default_parameters_schema_is_empty_dict():
    definition = _MinimalTool().get_tool_definition()
    assert definition["function"]["parameters"] == {}
    # Must be JSON-serializable for LLM function calling.
    json.dumps(definition)


def test_returned_schema_is_a_copy():
    tool = _MinimalTool()
    tool.get_tool_definition()["function"]["parameters"]["x"] = 1
    assert tool.get_tool_definition()["function"]["parameters"] == {}
