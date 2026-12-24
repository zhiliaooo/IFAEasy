# -*- coding: utf-8 -*-
"""MCP tool result helpers."""
import json


def tool_ok(data):
    return {
        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=1)}],
        "isError": False,
    }


def tool_error(data):
    if not isinstance(data, dict):
        data = {"ok": False, "error": str(data)}
    return {
        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=1)}],
        "isError": True,
    }
