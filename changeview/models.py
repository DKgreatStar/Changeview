"""Connections to AI models. The model itself is never modified.

Messages are written once in a neutral form and translated per provider:
    {"type": "text", "text": "..."}     {"type": "image", "data": <PNG bytes>}
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field
from typing import Callable

Blocks = list[dict]
ToolRunner = Callable[[str, dict], Blocks]


@dataclass
class Reply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: list[dict] = field(default_factory=list)


def _b64(block: dict) -> str:
    return base64.b64encode(block["data"]).decode()


def _require(package: str):
    try:
        return __import__(package)
    except ImportError as exc:
        raise RuntimeError(f"This needs the {package} package: pip install {package}") from exc


class ClaudeModel:
    def __init__(self, name: str, base_url: str | None = None):
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("Set the ANTHROPIC_API_KEY environment variable first.")
        self.name = name
        self.client = _require("anthropic").Anthropic(max_retries=5, **(
            {"base_url": base_url} if base_url else {}))

    @staticmethod
    def _blocks(blocks: Blocks) -> list[dict]:
        return [{"type": "text", "text": b["text"]} if b["type"] == "text" else
                {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                             "data": _b64(b)}} for b in blocks]

    def ask(self, system: str, blocks: Blocks, tools: list[dict] = (),
            run_tool: ToolRunner | None = None, max_rounds: int = 6,
            max_tokens: int = 4000) -> Reply:
        messages = [{"role": "user", "content": self._blocks(blocks)}]
        extra = {"tools": [{"name": t["name"], "description": t["description"],
                            "input_schema": t["parameters"]} for t in tools]} if tools else {}
        reply = Reply("")
        for round_number in range(max_rounds + 1):
            if tools and round_number == max_rounds:
                extra["tool_choice"] = {"type": "none"}
            answer = self.client.messages.create(model=self.name, max_tokens=max_tokens,
                                                 system=system, messages=messages, **extra)
            reply.input_tokens += answer.usage.input_tokens
            reply.output_tokens += answer.usage.output_tokens
            calls = [b for b in answer.content if b.type == "tool_use"]
            if not calls or not run_tool:
                reply.text = "".join(b.text for b in answer.content if b.type == "text").strip()
                return reply
            messages.append({"role": "assistant", "content": answer.content})
            results = []
            for call in calls:
                reply.tool_calls.append({"name": call.name, "input": call.input})
                results.append({"type": "tool_result", "tool_use_id": call.id,
                                "content": self._blocks(run_tool(call.name, call.input))})
            messages.append({"role": "user", "content": results})
        return reply


class OpenAIStyleModel:
    """OpenAI, or any service or local program that offers the same chat format."""

    def __init__(self, name: str, base_url: str | None = None):
        if not os.environ.get("OPENAI_API_KEY"):
            if not base_url:
                raise RuntimeError("Set the OPENAI_API_KEY environment variable first.")
            os.environ["OPENAI_API_KEY"] = "not-needed"
        self.name = name
        self.client = _require("openai").OpenAI(max_retries=5, **(
            {"base_url": base_url} if base_url else {}))

    @staticmethod
    def _blocks(blocks: Blocks) -> list[dict]:
        return [{"type": "text", "text": b["text"]} if b["type"] == "text" else
                {"type": "image_url", "image_url": {
                    "url": f"data:image/png;base64,{_b64(b)}", "detail": "high"}} for b in blocks]

    def ask(self, system: str, blocks: Blocks, tools: list[dict] = (),
            run_tool: ToolRunner | None = None, max_rounds: int = 6,
            max_tokens: int = 4000) -> Reply:
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": self._blocks(blocks)}]
        extra = {"tools": [{"type": "function", "function": t} for t in tools]} if tools else {}
        reply = Reply("")
        for round_number in range(max_rounds + 1):
            if tools and round_number == max_rounds:
                extra["tool_choice"] = "none"
            answer = self.client.chat.completions.create(
                model=self.name, messages=messages, max_completion_tokens=max_tokens, **extra)
            if answer.usage:
                reply.input_tokens += answer.usage.prompt_tokens
                reply.output_tokens += answer.usage.completion_tokens
            message = answer.choices[0].message
            if not message.tool_calls or not run_tool:
                reply.text = (message.content or "").strip()
                return reply
            messages.append(message.model_dump(exclude_none=True))
            pictures: Blocks = []
            for call in message.tool_calls:
                try:
                    arguments = json.loads(call.function.arguments or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                reply.tool_calls.append({"name": call.function.name, "input": arguments})
                result = run_tool(call.function.name, arguments)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": "\n".join(
                    b["text"] for b in result if b["type"] == "text") or "See the picture below."})
                pictures += [b for b in result if b["type"] == "image"]
            if pictures:   # this format does not allow pictures inside tool results
                messages.append({"role": "user", "content": self._blocks(
                    [{"type": "text", "text": "Pictures you asked for:"}] + pictures)})
        return reply


def connect(provider: str, name: str, base_url: str | None = None):
    if provider == "claude":
        return ClaudeModel(name, base_url)
    if provider == "openai":
        return OpenAIStyleModel(name, base_url)
    raise ValueError(f"Unknown provider: {provider}")
