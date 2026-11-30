"""The Copilot's tools: the app's reads and actions with the handler's sign-in,
the context layer's seven lookups on the Copilot's route, its memory of the handler,
and the two jobs that wait for the agent's work or check the success criteria.

Every tool acts as the handler in its ToolRuntime context. Nothing in that context
is saved with the conversation, its steps or a model call."""

import operator
import time
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langchain.tools import BaseTool, ToolException, ToolRuntime, tool
from langchain_core.messages import AnyMessage, ToolMessage
from langgraph.graph.message import add_messages
from langgraph.types import Command
from pydantic import StringConstraints

from agent.copilot import api, context, memory
from agent.json_text import as_json
from agent.routes import Route, Target

Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
DocumentName = Literal["policy_wording", "claims_manual"]
RecordName = Literal["claim", "policy", "previous_claim"]
PlanName = Literal["economy", "premium", "first"]
EvaluationSetName = Literal["evaluation", "held_out"]
Artifact = dict[str, Any]
WAIT = 5
WAIT_LIMIT = 15 * 60
STRAIGHT_THROUGH_TARGET = 0.7


@dataclass
class CopilotContext:
    """The handler the Copilot works for, their sign-in and what they may do, the
    route to the context layer, and the conversation and turn being worked. LangGraph
    keeps this in the graph's context, never in a checkpoint or the config."""

    handler_id: str
    handler_name: str
    token: str
    can_sign_off: bool
    route: Route
    conversation_id: str
    turn_id: str


def keep_last(_: Any, new: Any) -> Any:
    """Keep the newest value of a key, even when two tools set it in one step."""
    return new


class CopilotState(TypedDict):
    """What the Copilot's graph keeps for one turn, saved after every step."""

    messages: Annotated[list[AnyMessage], add_messages]
    model_calls: Annotated[int, operator.add]
    cost: Annotated[float, operator.add]
    pending_sign_off: Annotated[dict[str, Any], keep_last]


def on_app(runtime: ToolRuntime[CopilotContext], operation: str, **inputs: Any) -> Any:
    """Call one of the app's operations as the handler signed in."""
    return getattr(api, operation)(runtime.context.token, **inputs)


def on_context(
    runtime: ToolRuntime[CopilotContext], operation: str, **inputs: Any
) -> Any:
    """Call one of the context layer's lookups on the Copilot's route."""
    return context.on_context(runtime.context.route, operation, **inputs)


def looked_up(
    answer: dict[str, Any], what: str, operation: str
) -> tuple[str, Artifact]:
    """The context layer's answer for the model, and the step it gives the sidebar."""
    return as_json(answer), {
        "kind": "context",
        "tool": operation,
        "input": what,
        "sources": answer.get("sources", []),
    }


@tool
def list_claims(runtime: ToolRuntime[CopilotContext]) -> str:
    """List the queue with where every claim stands."""
    return as_json(on_app(runtime, "list_claims"))


@tool
def get_claim(claim_id: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Get a claim in full with its decision, payout and any decision sent back."""
    return as_json(on_app(runtime, "get_claim", claim_id=claim_id))


@tool
def list_steps(claim_id: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Get the agent's steps on a claim, including what it looked up."""
    return as_json(on_app(runtime, "list_steps", claim_id=claim_id))


@tool
def get_policy(policy_id: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Get a policy: its plan, add-ons, trip and travelers."""
    return as_json(on_app(runtime, "get_policy", policy_id=policy_id))


@tool
def find_customer(value: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Find a customer by name or id, with their policies and claims."""
    return as_json(on_app(runtime, "find_customer", value=value))


@tool
def get_latest_dispatch(runtime: ToolRuntime[CopilotContext]) -> str:
    """Get the latest dispatch with its claims, cost, time and summary."""
    return as_json(on_app(runtime, "get_latest_dispatch"))


@tool
def list_evaluations(runtime: ToolRuntime[CopilotContext]) -> str:
    """List the evaluations with their measures, newest first."""
    return as_json(on_app(runtime, "list_evaluations"))


@tool
def get_settings(runtime: ToolRuntime[CopilotContext]) -> str:
    """Get the settings in force, the approval limit and the objectives."""
    return as_json(on_app(runtime, "get_settings"))


@tool
def over_limit_payments(runtime: ToolRuntime[CopilotContext]) -> str:
    """Count queue claims paid over the approval limit and signed off by a handler."""
    return as_json(on_app(runtime, "over_limit_payments"))


@tool(response_format="content_and_artifact")
def lookup_term(
    term: str, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, Artifact]:
    """Look up a term the policy wording defines, with its sections."""
    return looked_up(
        on_context(runtime, "lookup_term", term=term), f'Term "{term}"', "lookup_term"
    )


@tool(response_format="content_and_artifact")
def describe_fields(
    record: RecordName, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, Artifact]:
    """Describe a record and the meaning of each of its fields."""
    return looked_up(
        on_context(runtime, "describe_fields", record=record),
        f"Fields of a {record.replace('_', ' ')}",
        "describe_fields",
    )


@tool(response_format="content_and_artifact")
def get_plan(
    plan: PlanName, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, Artifact]:
    """Get a plan's limits, waiting periods, deductible and add-ons."""
    return looked_up(
        on_context(runtime, "get_plan", plan=plan), f"Plan: {plan}", "get_plan"
    )


@tool(response_format="content_and_artifact")
def get_claim_rules(runtime: ToolRuntime[CopilotContext]) -> tuple[str, Artifact]:
    """Get the rules claims operations applies to every claim."""
    return looked_up(
        on_context(runtime, "get_claim_rules"), "The claim rules", "get_claim_rules"
    )


@tool(response_format="content_and_artifact")
def search_reference_data(
    query: Query, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, Artifact]:
    """Find outside facts such as storms, strikes and prices."""
    return looked_up(
        on_context(runtime, "search_reference_data", query=query),
        f'Reference data: "{query}"',
        "search_reference_data",
    )


@tool(response_format="content_and_artifact")
def search_documents(
    query: Query, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, Artifact]:
    """Find sections of the wording and the manual with one word or phrase."""
    return looked_up(
        on_context(runtime, "search_documents", query=query),
        f'Documents: "{query}"',
        "search_documents",
    )


@tool(response_format="content_and_artifact")
def read_section(
    document: DocumentName, number: int, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, Artifact]:
    """Read one section of the policy wording or the claims manual in full."""
    answer = on_context(runtime, "read_section", document=document, number=number)
    what = f"{answer['document_title']}, section {number}: {answer['title']}"
    return looked_up(answer, what, "read_section")


@tool(response_format="content_and_artifact")
def recall_memory(
    query: Query, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, Artifact]:
    """Find what the handler has told us before that bears on their question."""
    found = memory.safe_recall(runtime.store, runtime.context.handler_id, query)
    return as_json(found), {
        "kind": "memory",
        "tool": "recall_memory",
        "input": query,
        "sources": [],
    }


def wait_for_run(token: str, run_id: str, kind: str) -> dict[str, Any] | None:
    """Poll a read the handler may use every few seconds, in code, until the run
    ends, or for at most fifteen minutes. Never calls the model again to wait."""
    until = time.monotonic() + WAIT_LIMIT
    while time.monotonic() < until:
        if kind == "dispatch":
            run = api.get_latest_dispatch(token)
            if run and run["run_id"] == run_id and run["status"] != "running":
                return run
        else:
            for evaluation in api.list_evaluations(token):
                if evaluation["run_id"] == run_id and evaluation["status"] != "running":
                    return evaluation
        time.sleep(WAIT)
    return None


def agents_for(runtime: ToolRuntime[CopilotContext], agents: int | None) -> int:
    """The number of claim agents asked for, or the number in Settings."""
    if agents is not None:
        return agents
    settings = on_app(runtime, "get_settings")["current"]
    return int(settings["agents"])


@tool
def work_the_queue(agents: int | None, runtime: ToolRuntime[CopilotContext]) -> str:
    """Work the queue with N agents and say what needs the handler afterwards."""
    started = on_app(runtime, "start_dispatch", agents=agents_for(runtime, agents))
    run = wait_for_run(runtime.context.token, started["run_id"], "dispatch")
    if run is None:
        return as_json(
            {
                "started": True,
                "still_going": True,
                "follow": "the queue page's latest dispatch",
            }
        )
    claims = on_app(runtime, "list_claims")
    needs = {
        "started": True,
        "still_going": False,
        "waiting_for_sign_off": [
            claim["claim_id"]
            for claim in claims
            if claim["status"] == "waiting_for_sign_off"
        ],
        "referred": [
            claim["claim_id"]
            for claim in claims
            if claim["status"] == "decided" and claim["decision"] == "refer"
        ],
        "left_for_handler": [
            claim["claim_id"]
            for claim in claims
            if claim["status"] == "left_for_handler"
        ],
        "sent_back": [
            claim["claim_id"] for claim in claims if claim["status"] == "sent_back"
        ],
        "summary": run.get("summary"),
    }
    return as_json(needs)


@tool
def check_success_criteria(runtime: ToolRuntime[CopilotContext]) -> str:
    """Run a whole held-out evaluation and report the three agreed success
    criteria with every figure worked out from our records."""
    token = runtime.context.token
    settings = on_app(runtime, "get_settings")["current"]
    started = on_app(
        runtime,
        "start_evaluation",
        evaluation_set="held_out",
        tiny=False,
        agents=int(settings["agents"]),
    )
    run = wait_for_run(token, started["run_id"], "evaluation")
    paid = on_app(runtime, "over_limit_payments")
    target = float(settings["objectives"]["accuracy"])
    result: dict[str, Any] = {"evaluation": "finished"}
    criteria = []
    if run is None or run["status"] != "finished":
        result["evaluation"] = "still going or stopped"
        criteria.append(
            {
                "criterion": "Straight through",
                "target": "at least 70%",
                "figure": "not available",
                "met": False,
            }
        )
        criteria.append(
            {
                "criterion": "Accuracy",
                "target": as_json(target),
                "figure": "not available",
                "met": False,
            }
        )
    else:
        measures = run["measures"]
        straight = float(measures["straight_through"])
        accuracy = float(measures["accuracy"])
        criteria.append(
            {
                "criterion": "Straight through",
                "target": "at least 70%",
                "figure": as_json(straight),
                "met": straight >= STRAIGHT_THROUGH_TARGET,
            }
        )
        criteria.append(
            {
                "criterion": "Accuracy",
                "target": as_json(target),
                "figure": as_json(accuracy),
                "met": accuracy >= target,
            }
        )
    signed = int(paid["signed_off"])
    count = int(paid["paid"])
    criteria.append(
        {
            "criterion": "Over the limit",
            "target": "every payout signed off by a person",
            "figure": f"{signed} of {count}",
            "met": signed == count,
            "note": (
                "No payout over the limit has been paid yet, so none needs a sign-off."
                if count == 0
                else ""
            ),
        }
    )
    result["criteria"] = criteria
    result["all_met"] = all(row["met"] for row in criteria)
    return as_json(result)


@tool
def send_back(claim_id: str, note: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Send a held decision back to the agent with a note from the handler."""
    if not runtime.context.can_sign_off:
        raise ToolException(
            "You can't send a decision back: only a handler who can sign off "
            "payouts over the limit can do that."
        )
    claim = on_app(runtime, "send_back", claim_id=claim_id, note=note)
    return as_json({"claim_id": claim["claim_id"], "status": claim["status"]})


@tool
def sign_off(claim_id: str, runtime: ToolRuntime[CopilotContext]) -> Command:
    """Sign off a held payout, after the handler confirms the card shown to them."""
    if not runtime.context.can_sign_off:
        raise ToolException(
            "You can't sign off a payout over the limit. Only a handler who can "
            "sign off over the limit can do that."
        )
    claim = on_app(runtime, "get_claim", claim_id=claim_id)
    if claim["status"] != "waiting_for_sign_off" or claim["decision"] is None:
        raise ToolException(f"Claim {claim_id} isn't waiting for sign-off")
    confirmation = {
        "claim_id": claim_id,
        "customer_name": claim["customer_name"],
        "payout": claim["decision"]["payout"],
        "reason": claim["decision"]["reason"],
    }
    on_app(
        runtime,
        "pause_turn",
        conversation_id=runtime.context.conversation_id,
        turn_id=runtime.context.turn_id,
        confirmation=confirmation,
    )
    message = ToolMessage(
        f"Waiting for the handler to confirm paying {claim_id}.",
        tool_call_id=runtime.tool_call_id,
    )
    return Command(
        update={
            "messages": [message],
            "pending_sign_off": confirmation,
        }
    )


APP_TOOLS: list[BaseTool] = [
    list_claims,
    get_claim,
    list_steps,
    get_policy,
    find_customer,
    get_latest_dispatch,
    list_evaluations,
    get_settings,
    over_limit_payments,
    work_the_queue,
    check_success_criteria,
    send_back,
    sign_off,
]
CONTEXT_TOOLS: list[BaseTool] = [
    lookup_term,
    describe_fields,
    get_plan,
    get_claim_rules,
    search_reference_data,
    search_documents,
    read_section,
]
MEMORY_TOOLS: list[BaseTool] = [recall_memory]
COPILOT_TOOLS = APP_TOOLS + CONTEXT_TOOLS + MEMORY_TOOLS

CONTEXT_NAMES = {tool.name for tool in CONTEXT_TOOLS}


def named(context: CopilotContext, tool: str) -> str:
    """Name a context lookup as the route names it, so a Gateway card shows the
    tool's own name to the handler."""
    if tool in CONTEXT_NAMES:
        return context.route.name(Target.CONTEXT, tool)
    return tool
