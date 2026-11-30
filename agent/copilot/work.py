"""The work the Copilot's entry point hands off: a turn, or the answer to a
confirmation. Each reads the handler from the app before any model call, builds a
graph from a fresh saver on the conversation's thread, and tells the app how the
turn ended. Nothing about the handler is written to a checkpoint."""

import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from agent import openrouter
from agent.copilot import api, graph, memory
from agent.copilot.context import route as context_route
from agent.copilot.tools import CopilotContext

TIMEOUT = 120
CANCEL = "cancel"


def context_of(token: str, conversation_id: str, turn_id: str) -> CopilotContext:
    """Ask the app who is signed in, and build the graph's context. A refused
    sign-in ends here, before a model or a context lookup is reached."""
    handler = api.me(token)
    return CopilotContext(
        handler_id=handler["handler_id"],
        handler_name=handler["name"],
        token=token,
        can_sign_off=bool(handler["can_approve_over_limit"]),
        route=context_route(),
        conversation_id=conversation_id,
        turn_id=turn_id,
    )


def model_of(token: str) -> Any:
    """Build the model the app names for the Copilot."""
    settings = api.config(token)
    return openrouter.chat_model(
        settings["model"], settings["reasoning_effort"], TIMEOUT
    )


def thread(conversation_id: str) -> RunnableConfig:
    """A conversation's id is the graph's thread and the Runtime session id."""
    return {"configurable": {"thread_id": conversation_id}}


def answer_of(state: dict[str, Any]) -> str:
    """The Copilot's last answer in a turn."""
    return next(
        (
            message.text
            for message in reversed(state["messages"])
            if isinstance(message, AIMessage) and message.text
        ),
        "I couldn't finish that turn. Please try again.",
    )


def work_turn(conversation_id: str, turn_id: str, token: str) -> None:
    """Work a new turn from the app's saved state on the conversation's thread."""
    started = time.monotonic()
    try:
        settings = api.get_conversation(token, conversation_id)
        question = next(
            turn["question"] for turn in settings["turns"] if turn["turn_id"] == turn_id
        )
        who = context_of(token, conversation_id, turn_id)
        instructions = api.config(token)["instructions"]
        with graph.checkpoint_pool() as pool:
            copilot = graph.copilot_graph(
                model_of(token),
                PostgresSaver(pool),
                instructions,
                memory.memory_store(),
            )
            state = copilot.invoke(
                {
                    "messages": [HumanMessage(question)],
                    "model_calls": 0,
                    "cost": 0,
                    "pending_sign_off": {},
                },
                thread(conversation_id),
                context=who,
                durability="sync",
            )
        api.finish_turn(
            token,
            conversation_id,
            turn_id,
            answer_of(state),
            state.get("model_calls", 0),
            state.get("cost", 0),
            time.monotonic() - started,
        )
    except Exception as error:
        reason = getattr(error, "detail", None) or str(error)
        api.fail_turn(token, conversation_id, turn_id, reason[:500])
        raise


def answer_confirmation(
    conversation_id: str, turn_id: str, answer: str, token: str
) -> None:
    """Resume a paused turn with the handler's answer, on a fresh graph built
    from the checkpoints saved for the conversation."""
    started = time.monotonic()
    try:
        who = context_of(token, conversation_id, turn_id)
        instructions = api.config(token)["instructions"]
        with graph.checkpoint_pool() as pool:
            copilot = graph.copilot_graph(
                model_of(token),
                PostgresSaver(pool),
                instructions,
                memory.memory_store(),
            )
            state = copilot.invoke(
                Command(resume=answer),
                thread(conversation_id),
                context=who,
                durability="sync",
            )
        api.finish_turn(
            token,
            conversation_id,
            turn_id,
            answer_of(state),
            state.get("model_calls", 0),
            state.get("cost", 0),
            time.monotonic() - started,
        )
    except Exception as error:
        reason = getattr(error, "detail", None) or str(error)
        api.fail_turn(token, conversation_id, turn_id, reason[:500])
        raise
