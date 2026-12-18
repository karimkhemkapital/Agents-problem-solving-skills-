"""Introspection 180. Importing this package never starts an agent."""

import json
import logging
from pathlib import Path

from .loop_detector import CONTROL
from .memory import dump
from .runtime import PROMPT, Runtime
from .situation import QUESTION

__all__ = ["PROMPT", "QUESTION", "SCHEMA", "Runtime", "register"]

HOOKS = (
    "on_session_open",
    "on_session_start",
    "pre_llm_call",
    "pre_api_request",
    "pre_tool_call",
    "post_tool_call",
    "transform_llm_output",
    "post_llm_call",
)
SCHEMA = {
    "name": CONTROL,
    "description": "Inspect the active task, report missed failures, reverse a loop and request evidence-based validation. See the introspection-180 skill.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "status",
                    "contract",
                    "study",
                    "history",
                    "focus",
                    "plan",
                    "failure",
                    "draft",
                    "reverse",
                    "validate",
                    "invalidate",
                    "reassess",
                ],
            },
            "data": {
                "type": "object",
                "description": "Action fields. For draft pass fields. For failure pass ref and gap or strategy, actual and gap. For validate pass only ref or expected. No secrets.",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    },
}


def register(ctx):
    """Optional Hermes entry point. No other plugins required."""
    from hermes_constants import get_hermes_home

    runtime = Runtime(Path(get_hermes_home()) / "plugin-data" / CONTROL)

    def callback(event):
        def observe(**kw):
            try:
                return runtime.event(event, **kw)
            except Exception as exc:
                logging.getLogger(__name__).error("I180 %s %s", event, type(exc).__name__)
                if event == "pre_tool_call":
                    return dict(
                        action="block",
                        message="I180 could not verify this call. Check local storage and event identifiers.",
                    )
                if event == "pre_llm_call":
                    return dict(context="I180 unavailable. Do not claim verification.")

        observe.__name__ = "i180_" + event
        return observe

    def handler(args, **kw):
        try:
            data = args.get("data") or {}
            if isinstance(data, str):
                data = json.loads(data)
            return dump(
                {"result": runtime.event("control", **dict(kw, action=args["action"], data=data))}
            )
        except (KeyError, ValueError, TypeError) as exc:
            return dump({"error": "I180 " + str(exc)[:180]})

    ctx.register_system_prompt_section("introspection-180", PROMPT)
    for event in HOOKS:
        ctx.register_hook(event, callback(event))

    def iteration(request, **kw):
        reminder = runtime.event("iteration", **kw)
        messages = request.get("messages")
        if not reminder or not isinstance(messages, list) or not messages:
            return
        first = messages[0]
        if (
            not isinstance(first, dict)
            or first.get("role") != "system"
            or not isinstance(first.get("content"), str)
        ):
            return
        if reminder in first["content"]:
            return
        head = dict(first, content=first["content"] + "\n" + reminder)
        return dict(
            request=dict(request, messages=[head, *messages[1:]]), source="introspection-180"
        )

    ctx.register_middleware("llm_request", iteration)
    ctx.register_tool(name=CONTROL, toolset="introspection-180", schema=SCHEMA, handler=handler)
