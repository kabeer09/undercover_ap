"""The Copilot's records, reads and actions, called as its handler calls them."""

import httpx

from backend import copilot_service
from backend.copilot_service import NOT_READY
from backend.tests import claim_requests
from backend.tests.sign_in import DANA, MARCUS, signed_in

BASE = "/api/copilot/conversations"


def conversation(dashboard):
    response = dashboard.post(BASE, headers=signed_in(DANA))
    assert response.status_code == 201
    return response.json()["conversation_id"]


def test_a_conversation_belongs_to_the_handler_who_started_it(dashboard):
    mine = conversation(dashboard)
    assert (
        dashboard.get(BASE, headers=signed_in(DANA)).json()[0]["conversation_id"]
        == mine
    )
    assert dashboard.get(BASE, headers=signed_in(MARCUS)).json() == []
    refused = dashboard.get(f"{BASE}/{mine}", headers=signed_in(MARCUS))
    assert refused.status_code == 404


def test_a_message_carries_the_sign_in_and_stops_a_second_message(
    dashboard, copilot_calls
):
    mine = conversation(dashboard)
    first = dashboard.post(
        f"{BASE}/{mine}/messages",
        json={"message": "What needs me today?"},
        headers=signed_in(DANA),
    )
    assert first.status_code == 202
    payload = copilot_calls[-1]
    assert payload["operation"] == "work_turn"
    assert payload["conversation_id"] == mine
    assert payload["token"].startswith("ey")
    assert (
        dashboard.post(
            f"{BASE}/{mine}/messages",
            json={"message": "And now?"},
            headers=signed_in(DANA),
        ).status_code
        == 409
    )
    turn = dashboard.get(f"{BASE}/{mine}", headers=signed_in(DANA)).json()["turns"][0]
    assert turn["status"] == "working"
    assert turn["question"] == "What needs me today?"


def test_a_refusal_from_the_copilot_is_recorded_and_passed_on(
    dashboard, copilot_answers
):
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"refused": "A turn is already working"})

    copilot_answers(refuse)
    mine = conversation(dashboard)
    refused = dashboard.post(
        f"{BASE}/{mine}/messages",
        json={"message": "Hello"},
        headers=signed_in(DANA),
    )
    assert refused.status_code == 409
    assert refused.json()["detail"] == "A turn is already working"
    turn = dashboard.get(f"{BASE}/{mine}", headers=signed_in(DANA)).json()["turns"][0]
    assert turn["status"] == "failed"
    assert turn["failure"] == "A turn is already working"


def bad_gateway(request):
    """Stand in for a sleeping free service's edge, which returns HTML."""
    return httpx.Response(502, text="<html>Bad Gateway</html>")


def test_a_starting_copilot_is_asked_again_until_it_takes_the_turn(
    dashboard, copilot_answers, monkeypatch
):
    waits = []
    monkeypatch.setattr(copilot_service, "sleep", waits.append)
    answers = iter(
        [
            bad_gateway(None),
            bad_gateway(None),
            httpx.Response(200, json={"accepted": True}),
        ]
    )
    copilot_answers(lambda request: next(answers))
    mine = conversation(dashboard)
    started = dashboard.post(
        f"{BASE}/{mine}/messages",
        json={"message": "What needs me today?"},
        headers=signed_in(DANA),
    )
    assert started.status_code == 202
    assert waits == list(copilot_service.WAKE_UP_RETRIES[:2])


def test_a_copilot_that_stays_down_gives_a_clean_reason(
    dashboard, copilot_answers, monkeypatch
):
    waits = []
    monkeypatch.setattr(copilot_service, "sleep", waits.append)
    copilot_answers(bad_gateway)
    mine = conversation(dashboard)
    refused = dashboard.post(
        f"{BASE}/{mine}/messages",
        json={"message": "What needs me today?"},
        headers=signed_in(DANA),
    )
    assert refused.status_code == 503
    assert refused.json()["detail"] == NOT_READY
    assert waits == list(copilot_service.WAKE_UP_RETRIES[:-1])
    turn = dashboard.get(f"{BASE}/{mine}", headers=signed_in(DANA)).json()["turns"][0]
    assert (turn["status"], turn["failure"]) == ("failed", NOT_READY)


def test_steps_a_pause_and_an_answer_are_kept_with_the_turn(dashboard):
    mine = conversation(dashboard)
    dashboard.post(
        f"{BASE}/{mine}/messages", json={"message": "Sign off"}, headers=signed_in(DANA)
    )
    turn = dashboard.get(f"{BASE}/{mine}", headers=signed_in(DANA)).json()["turns"][0]
    tid = turn["turn_id"]
    path = f"{BASE}/{mine}/turns/{tid}"
    step = dashboard.post(
        f"{path}/steps",
        json={
            "kind": "claims",
            "tool": "get_claim",
            "input": "CLM-1001",
            "result": "Waiting for sign-off",
            "state": "done",
            "seconds": 1.25,
            "sources": [],
        },
        headers=signed_in(DANA),
    )
    assert step.status_code == 200
    card = {
        "claim_id": "CLM-1003",
        "customer_name": "Maya Patel",
        "payout": 3750.0,
        "reason": "A covered delay",
    }
    assert (
        dashboard.post(
            f"{path}/pause", json={"confirmation": card}, headers=signed_in(DANA)
        ).json()["status"]
        == "waiting_for_confirmation"
    )
    assert (
        dashboard.post(
            f"{BASE}/{mine}/messages",
            json={"message": "Again"},
            headers=signed_in(DANA),
        ).status_code
        == 409
    )
    answered = dashboard.post(
        f"{BASE}/{mine}/answer",
        json={"answer": "sign_off"},
        headers=signed_in(DANA),
    )
    assert answered.status_code == 202
    finished = dashboard.post(
        f"{path}/finish",
        json={"answer": "Paid.", "model_calls": 4, "cost": 0.02, "seconds": 3.0},
        headers=signed_in(DANA),
    ).json()
    assert finished["status"] == "done"
    assert finished["model_calls"] == 4
    saved = dashboard.get(f"{BASE}/{mine}", headers=signed_in(DANA)).json()["turns"][0]
    assert saved["steps"][0]["tool"] == "get_claim"
    assert saved["answer"] == "Paid."
    assert saved["confirmation"] is None


def test_cancelling_a_confirmation_starts_a_fresh_stretch_of_the_turn(dashboard):
    mine = conversation(dashboard)
    dashboard.post(
        f"{BASE}/{mine}/messages", json={"message": "Sign off"}, headers=signed_in(DANA)
    )
    tid = dashboard.get(f"{BASE}/{mine}", headers=signed_in(DANA)).json()["turns"][0][
        "turn_id"
    ]
    card = {
        "claim_id": "CLM-1003",
        "customer_name": "Maya Patel",
        "payout": 3750.0,
        "reason": "A covered delay",
    }
    dashboard.post(
        f"{BASE}/{mine}/turns/{tid}/pause",
        json={"confirmation": card},
        headers=signed_in(DANA),
    )
    answered = dashboard.post(
        f"{BASE}/{mine}/answer", json={"answer": "cancel"}, headers=signed_in(DANA)
    )
    assert answered.status_code == 202
    turn = dashboard.get(f"{BASE}/{mine}", headers=signed_in(DANA)).json()["turns"][0]
    assert turn["status"] == "working"
    assert turn["confirmation"] is None


def test_config_customer_search_and_over_limit_counts(client, dashboard):
    config = dashboard.get("/api/copilot/config", headers=signed_in(DANA)).json()
    assert config["model"] == "openai/gpt-6-luna"
    assert "success criteria" in config["instructions"]
    found = dashboard.get("/api/copilot/customers/Maya", headers=signed_in(DANA)).json()
    assert any(customer["customer_id"] == "CUS-3001" for customer in found)
    claim_requests.held(client, "CLM-1003", 3750.0)
    before = dashboard.get(
        "/api/copilot/over-limit-payments", headers=signed_in(DANA)
    ).json()
    assert before == {"paid": 0, "signed_off": 0, "limit": 1000.0}
    claim_requests.sign_off(client, "CLM-1003")
    after = dashboard.get(
        "/api/copilot/over-limit-payments", headers=signed_in(DANA)
    ).json()
    assert after["paid"] == 1
    assert after["signed_off"] == 1


def test_a_dispatch_started_by_the_copilot_returns_its_run_id(dashboard):
    dispatch = dashboard.post(
        "/api/copilot/dispatches", json={"agents": 3}, headers=signed_in(DANA)
    )
    assert dispatch.status_code == 202
    assert dispatch.json()["run_id"]


def test_an_evaluation_started_by_the_copilot_returns_its_run_id(dashboard):
    evaluation = dashboard.post(
        "/api/copilot/evaluations",
        json={"evaluation_set": "held_out", "tiny": True, "agents": 2},
        headers=signed_in(DANA),
    )
    assert evaluation.status_code == 202
    assert evaluation.json()["run_id"]
