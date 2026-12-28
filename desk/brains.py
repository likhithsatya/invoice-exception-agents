"""How an agent decides what to do next: a language model, or fixed rules when none is configured.

Both answer in the same way, with tool calls or a final message, so the rest of the system can't tell
them apart.
"""

import json
import os
from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool

from desk.policy import recommended


class Brain(Protocol):
    name: str

    def think(self, role: str, messages: list[BaseMessage], tools: list[BaseTool]) -> AIMessage: ...


class RuleBrain:
    """Uses every tool once, then applies the policy table. Predictable, free and offline."""

    name = "rules"

    def think(self, role: str, messages: list[BaseMessage], tools: list[BaseTool]) -> AIMessage:
        used = {m.name for m in messages if isinstance(m, ToolMessage)}
        waiting = [t for t in tools if t.name not in used]
        if waiting:
            calls = [{"name": t.name, "args": {}, "id": f"{role}-{t.name}"} for t in waiting]
            return AIMessage("", tool_calls=calls)
        if role != "resolver":
            return AIMessage("All checks done.")
        case = json.loads(messages[-1].content)
        action = recommended({f["code"] for f in case["findings"]})
        reason = " ".join(f["text"] for f in case["findings"]) or "The invoice matches its order and receipt."
        return AIMessage(json.dumps({"action": action, "reason": reason}))


class ModelBrain:
    """Any LangChain chat model that supports tool calling."""

    def __init__(self, model) -> None:
        self.model = model
        self.name = getattr(model, "model_name", type(model).__name__)

    def think(self, role: str, messages: list[BaseMessage], tools: list[BaseTool]) -> AIMessage:
        return (self.model.bind_tools(tools) if tools else self.model).invoke(messages)


def from_env() -> Brain:
    if not os.getenv("LLM_URL"):
        return RuleBrain()
    from langchain_openai import ChatOpenAI

    return ModelBrain(
        ChatOpenAI(
            base_url=os.environ["LLM_URL"],
            model=os.getenv("LLM_MODEL", "llama3.1"),
            api_key=os.getenv("LLM_API_KEY") or "none",
            temperature=0,
            timeout=60,
        )
    )
