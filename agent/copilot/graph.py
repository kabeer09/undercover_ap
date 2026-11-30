"""The Copilot's agent loop, a LangGraph StateGraph written by hand: a node that
calls the model, LangGraph's ToolNode, the loop between them, a node of its own for
the pause before a sign-off, and a node that saves the handler's memory. The graph
is synchronous throughout and saves every step with a PostgresSaver."""

import time
from collections.abc import Callable
from contextlib import AbstractContextManager, suppress
from functools import partial
from typing import Any, cast

from langchain.tools import ToolException
from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import Runnable
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore
from langgraph.types import Command, RetryPolicy, interrupt

from agent import connection
from agent.copilot import api, memory
from agent.copilot.tools import (
    CONTEXT_NAMES,
    COPILOT_TOOLS,
    CopilotContext,
    CopilotState,
    named,
)
from agent.harness import open_checkpoint_pool
from agent.openrouter import usage_of
from agent.routes import GatewayRefused

AGENT = "agent"
TOOLS = "tools"
CONFIRM = "confirm"
REMEMBER = "remember"
MOST_CALLS = 25
SIGNED_OFF = "sign_off"
CANCELLED = "cancel"
MODEL_LIMIT = (
    "The Copilot made {calls} model calls without finishing. "
    "Please try a shorter question."
)
RETRY = RetryPolicy(
    retry_on=(ModelRateLimitError, ModelTimeoutError),
    initial_interval=10,
    backoff_factor=2,
    max_interval=20,
    max_attempts=3,
)

CopilotGraph = CompiledStateGraph[CopilotState, CopilotContext, Any, Any]


def checkpoint_pool() -> AbstractContextManager[Any]:
    """The process's checkpoint pool, open while a turn runs."""
    return open_checkpoint_pool()


def refusal(error: Exception) -> str:
    """Show the model why a tool was refused, and let any other error stop it."""
    if isinstance(error, (connection.Refused, GatewayRefused, ToolException)):
        return f"Refused: {error}"
    raise error


def record_result(
    request: ToolCallRequest,
    execute: Callable[[ToolCallRequest], ToolMessage | Command],
) -> ToolMessage | Command:
    """Run a tool, time it and record its step with the app, with what came back,
    the files a context lookup came from, and whether it worked or was refused."""
    started = time.monotonic()
    try:
        result = execute(request)
    except Exception as error:
        if isinstance(error, (connection.Refused, GatewayRefused, ToolException)):
            context = cast(CopilotContext, request.runtime.context)
            step = result_of(request, str(error), "refused", time.monotonic() - started)
            api.record_step(
                context.token, context.conversation_id, context.turn_id, **step
            )
        raise
    message = (
        result
        if isinstance(result, ToolMessage)
        else cast(dict[str, Any], result.update)["messages"][0]
    )
    state = "refused" if message.status == "error" else "done"
    step = result_of(request, message.text, state, time.monotonic() - started)
    artifact = message.artifact
    if artifact:
        step["sources"] = artifact.get("sources", [])
        step["input"] = artifact.get("input", step["input"])
    context = cast(CopilotContext, request.runtime.context)
    api.record_step(context.token, context.conversation_id, context.turn_id, **step)
    return result


def result_of(
    request: ToolCallRequest, text: str, state: str, seconds: float
) -> dict[str, Any]:
    """Build one step's contents from a tool call and its answer."""
    name = request.tool_call["name"]
    context = cast(CopilotContext, request.runtime.context)
    args = request.tool_call.get("args", {})
    main = ", ".join(str(value) for value in args.values()) or ""
    return {
        "kind": "context" if name in CONTEXT_NAMES else "work",
        "tool": named(context, name),
        "main_input": main,
        "result": text,
        "state": state,
        "seconds": seconds,
        "sources": [],
    }


def call_model(
    state: CopilotState,
    runtime: Runtime[CopilotContext],
    llm: Runnable[LanguageModelInput, BaseMessage],
    instructions: SystemMessage,
) -> dict[str, Any]:
    """Ask the model for its next step, up to 25 calls in a turn, and add its cost."""
    calls = state.get("model_calls", 0)
    if calls >= MOST_CALLS:
        raise RuntimeError(MODEL_LIMIT.format(calls=calls))
    reply = llm.invoke([instructions, *state["messages"]])
    _, _, cost = usage_of(reply)
    return {"messages": [reply], "model_calls": 1, "cost": cost}


def after_agent(state: CopilotState) -> str:
    """Run the tools the model asked for, or finish the turn."""
    reply = state["messages"][-1]
    return TOOLS if isinstance(reply, AIMessage) and reply.tool_calls else END


def after_tools(state: CopilotState, end: str) -> str:
    """Pause before a sign-off, or hand the tool results back to the model."""
    if state.get("pending_sign_off"):
        return CONFIRM
    return AGENT


def confirm(state: CopilotState, runtime: Runtime[CopilotContext]) -> dict[str, Any]:
    """Pause the turn until the handler answers. A resume runs this node again from
    the top, so nothing goes before the interrupt; the payment is made only after
    the answer, with the handler's sign-in."""
    answer = interrupt(state["pending_sign_off"])
    claim_id = state["pending_sign_off"]["claim_id"]
    if answer == SIGNED_OFF:
        api.sign_off(runtime.context.token, claim_id)
        note = f"Signed off and paid {claim_id}."
    else:
        note = (
            "You cancelled, so nothing was signed off or paid. "
            "What would you like instead?"
        )
    return {
        "pending_sign_off": {},
        "messages": [HumanMessage(note)],
    }


def remember(state: CopilotState, runtime: Runtime[CopilotContext]) -> None:
    """Save only the handler's message and the Copilot's answer to their memory."""
    store = runtime.store
    if store is None:
        return
    messages = state["messages"]
    question = next(
        (message.text for message in messages if isinstance(message, HumanMessage)), ""
    )
    answer = next(
        (
            message.text
            for message in reversed(messages)
            if isinstance(message, AIMessage) and message.text
        ),
        "",
    )
    if not question or not answer:
        return
    with suppress(*memory.UNREACHABLE):
        memory.save(
            cast(BaseStore, store),
            runtime.context.handler_id,
            runtime.context.conversation_id,
            question,
            answer,
        )


def copilot_graph(
    llm: BaseChatModel,
    saver: BaseCheckpointSaver[Any],
    instructions: str,
    store: BaseStore | None = None,
) -> CopilotGraph:
    """Build the Copilot's hand-written graph. A memory store saves the handler's
    preferences after each turn; without one the graph works the same."""
    end = REMEMBER if store is not None else END
    builder = StateGraph(CopilotState, context_schema=CopilotContext)
    builder.add_node(
        AGENT,
        partial(
            call_model,
            llm=llm.bind_tools(COPILOT_TOOLS),
            instructions=SystemMessage(instructions),
        ),
        retry_policy=RETRY,
    )
    builder.add_node(
        TOOLS,
        ToolNode(
            COPILOT_TOOLS,
            handle_tool_errors=refusal,
            wrap_tool_call=record_result,
        ),
    )
    builder.add_node(CONFIRM, confirm)
    if store is not None:
        builder.add_node(REMEMBER, remember)
    builder.add_edge(START, AGENT)
    builder.add_conditional_edges(AGENT, after_agent, [TOOLS, end])
    builder.add_conditional_edges(
        TOOLS,
        partial(after_tools, end=end),
        {AGENT: AGENT, CONFIRM: CONFIRM, end: end},
    )
    builder.add_edge(CONFIRM, AGENT)
    if store is not None:
        builder.add_edge(REMEMBER, END)
    return builder.compile(checkpointer=saver, store=store)
