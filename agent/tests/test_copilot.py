"""The Copilot's hand-written graph, with a stub model and the app in place."""

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent.copilot import api, graph
from agent.copilot.context import route as context_route
from agent.copilot.tools import CopilotContext
from agent.tests.stubs import call, stub
from backend.tests import claim_requests
from backend.tests.sign_in import DANA, MARCUS, token


@pytest.fixture
def conversation():
    """A conversation and turn in the app, as the handler's sign-in created them."""

    def create(email=DANA, message="What needs me today?"):
        token_ = token(email)
        created = api.call(token_, "POST", "/copilot/conversations")
        turn = api.call(
            token_,
            "POST",
            f"/copilot/conversations/{created['conversation_id']}/messages",
            json={"message": message},
        )
        return created["conversation_id"], turn["turn_id"], token_

    return create


def who(token_, conversation_id, turn_id):
    """The graph's context for one turn, built as the entry point builds it."""
    handler = api.me(token_)
    return CopilotContext(
        handler_id=handler["handler_id"],
        handler_name=handler["name"],
        token=token_,
        can_sign_off=handler["can_approve_over_limit"],
        route=context_route(),
        conversation_id=conversation_id,
        turn_id=turn_id,
    )


def build(model, saver):
    """A graph with a memory off, as it is on the laptop by default."""
    return graph.copilot_graph(
        model, saver, "Answer briefly, with every figure from a tool."
    )


def invoke(copilot, conversation_id, context, start=None, question="What do I need?"):
    return copilot.invoke(
        start
        or {
            "messages": [HumanMessage(question)],
            "model_calls": 0,
            "cost": 0,
            "pending_sign_off": {},
        },
        {"configurable": {"thread_id": conversation_id}},
        context=context,
        durability="sync",
    )


def turn_of(token_, conversation_id):
    return api.call(token_, "GET", f"/copilot/conversations/{conversation_id}")[
        "turns"
    ][0]


def test_the_graph_is_a_hand_written_loop_with_a_pause(conversation):
    cid, tid, token_ = conversation()
    copilot = build(stub("Done."), InMemorySaver())
    assert {"agent", "tools", "confirm"} <= set(copilot.get_graph().nodes)
    assert "remember" not in copilot.get_graph().nodes


def test_a_tool_call_appears_as_a_step_and_the_sign_in_is_not_saved(conversation):
    cid, tid, token_ = conversation()
    saver = InMemorySaver()
    model = stub(call("list_claims"), "Here is the queue.")
    state = invoke(build(model, saver), cid, who(token_, cid, tid))
    assert "Here is the queue." in state["messages"][-1].text
    steps = turn_of(token_, cid)["steps"]
    assert [step["tool"] for step in steps] == ["list_claims"]
    assert steps[0]["state"] == "done"
    assert all(token_ != str(value) for value in saver.storage.values())


def test_a_refusal_reaches_the_model(conversation):
    cid, tid, token_ = conversation(email=MARCUS)
    model = stub(
        call("send_back", claim_id="CLM-1003", note="Look again"),
        "I can't do that.",
    )
    state = invoke(build(model, InMemorySaver()), cid, who(token_, cid, tid))
    assert "can't" in state["messages"][-1].text
    assert turn_of(token_, cid)["steps"][0]["state"] == "refused"


def test_a_sign_off_pauses_and_resumes_on_a_fresh_graph(conversation, client):
    cid, tid, token_ = conversation(message="Sign off on a held claim")
    claim_requests.held(client, "CLM-1003", 3750.0)
    saver = InMemorySaver()
    who_ = who(token_, cid, tid)
    model = stub(call("sign_off", claim_id="CLM-1003"), "It's paid.")
    paused = invoke(build(model, saver), cid, who_)
    assert "__interrupt__" in paused
    turn = turn_of(token_, cid)
    assert turn["status"] == "waiting_for_confirmation"
    assert turn["confirmation"]["claim_id"] == "CLM-1003"
    assert turn["confirmation"]["payout"] == 3750.0
    resumed = invoke(build(model, saver), cid, who_, Command(resume="sign_off"))
    assert "paid" in resumed["messages"][-1].text
    claim = api.call(token_, "GET", "/claims/CLM-1003")
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 3750.0
