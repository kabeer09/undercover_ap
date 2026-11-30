"""The Copilot's own memory of each handler, kept apart from the claim agent's
memory of customers. The Memory itself is made by the deployment notebook; the
store is on only when UNDERCOVER_COPILOT_MEMORY_ID is set."""

import os
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.store.base import BaseStore
from langgraph_checkpoint_aws import AgentCoreMemoryStore

MEMORY_ID = "UNDERCOVER_COPILOT_MEMORY_ID"
HANDLERS = "handlers"
MOST_FOUND = 5
UNREACHABLE = (BotoCoreError, ClientError)
NOTHING = "Nothing remembered about this question yet."


def memory_store() -> BaseStore | None:
    """The Copilot's memory store, or none when it isn't set up."""
    memory_id = os.getenv(MEMORY_ID)
    if not memory_id:
        return None
    return AgentCoreMemoryStore(
        memory_id=memory_id, region_name=boto3.Session().region_name
    )


def recall(store: BaseStore, handler_id: str, query: str) -> list[str]:
    """Find what the handler told us that bears on their question."""
    found = store.search((HANDLERS, handler_id), query=query, limit=MOST_FOUND)
    return [
        str(item.value.get("content", ""))
        for item in found
        if item.value.get("content")
    ]


def save(
    store: BaseStore,
    handler_id: str,
    conversation_id: str,
    question: str,
    answer: str,
) -> None:
    """Save only the handler's message and the Copilot's answer, never the sign-in,
    the tool calls or their results."""
    namespace = (HANDLERS, handler_id)
    store.put(
        namespace,
        "question",
        {"content": HumanMessage(question), "session": conversation_id},
    )
    store.put(
        namespace,
        "answer",
        {"content": AIMessage(answer), "session": conversation_id},
    )
    # AgentCore Memory turns these events into notes; the store keeps messages as
    # values, so read them back as plain text for the memory lookup.
    store.put(namespace, "remembered", {"content": f"{question}\n{answer}"})


def as_text(value: Any) -> str:
    """Read a memory's value as text, whether it holds a message or a string."""
    if isinstance(value, str):
        return value
    content = value.get("content") if isinstance(value, dict) else None
    return str(getattr(content, "content", content) or NOTHING)


def safe_recall(store: BaseStore | None, handler_id: str, query: str) -> list[str]:
    """Look up a memory that may not be set up or reached, returning nothing then."""
    if store is None:
        return []
    try:
        return [as_text(item) for item in recall(store, handler_id, query)]
    except UNREACHABLE:
        return []
