"""The Copilot's one client for the backend. Every call carries the handler's
sign-in in place of the agent's key, so the app checks it on every operation. This
module never reads UNDERCOVER_API_KEY and never saves the sign-in."""

from typing import Any

from agent import connection


def call(token: str, method: str, path: str, **request: Any) -> Any:
    """Send one request as the handler signed in, and return its JSON."""
    headers = {"Authorization": f"Bearer {token}"}
    response = connection.backend.request(method, path, headers=headers, **request)
    if response.is_error:
        try:
            detail = response.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = response.text or "the request was refused"
        raise connection.Refused(response.status_code, str(detail))
    return response.json()


def me(token: str) -> dict[str, Any]:
    """Ask the app who is signed in, before any model call."""
    return call(token, "GET", "/me")


def get_conversation(token: str, conversation_id: str) -> dict[str, Any]:
    """Get a conversation with its turns, to read the question of a turn."""
    return call(token, "GET", f"/copilot/conversations/{conversation_id}")


def config(token: str) -> dict[str, Any]:
    """Get the Copilot's model and instructions as the app names them."""
    return call(token, "GET", "/copilot/config")


def list_claims(token: str) -> list[dict[str, Any]]:
    """Get the queue with where each claim stands."""
    return call(token, "GET", "/claims")


def get_claim(token: str, claim_id: str) -> dict[str, Any]:
    """Get one claim in full, with its decision and any decision sent back."""
    return call(token, "GET", f"/claims/{claim_id}")


def list_steps(token: str, claim_id: str) -> list[dict[str, Any]]:
    """Get the agent's steps on a claim."""
    return call(token, "GET", f"/claims/{claim_id}/steps")


def get_policy(token: str, policy_id: str) -> dict[str, Any]:
    """Get a policy."""
    return call(token, "GET", f"/policies/{policy_id}")


def find_customer(token: str, value: str) -> list[dict[str, Any]]:
    """Find a customer by id or name, with their policies and queue claims."""
    return call(token, "GET", f"/copilot/customers/{value}")


def get_latest_dispatch(token: str) -> dict[str, Any] | None:
    """Get the latest dispatch with its summary."""
    return call(token, "GET", "/dispatches/latest")


def list_evaluations(token: str) -> list[dict[str, Any]]:
    """Get the evaluations with their measures, newest first."""
    return call(token, "GET", "/evaluations")


def get_evaluation(token: str, run_id: str) -> dict[str, Any]:
    """Get one evaluation, for the success criteria."""
    return call(token, "GET", f"/evaluations/{run_id}")


def get_settings(token: str) -> dict[str, Any]:
    """Get the settings in force, with the approval limit and objectives."""
    return call(token, "GET", "/settings")


def over_limit_payments(token: str) -> dict[str, Any]:
    """Get the app's count of queue claims paid over the limit, with sign-offs."""
    return call(token, "GET", "/copilot/over-limit-payments")


def start_dispatch(token: str, agents: int) -> dict[str, str]:
    """Start a dispatch and get the id of the run started."""
    return call(token, "POST", "/copilot/dispatches", json={"agents": agents})


def start_evaluation(
    token: str, evaluation_set: str, tiny: bool, agents: int
) -> dict[str, str]:
    """Start an evaluation and get the id of the run started."""
    return call(
        token,
        "POST",
        "/copilot/evaluations",
        json={"evaluation_set": evaluation_set, "tiny": tiny, "agents": agents},
    )


def send_back(token: str, claim_id: str, note: str) -> dict[str, Any]:
    """Send a held decision back to the agent with the handler's note."""
    return call(token, "POST", f"/claims/{claim_id}/send-back", json={"note": note})


def sign_off(token: str, claim_id: str) -> dict[str, Any]:
    """Sign off and pay a held payout, with the handler's sign-in."""
    return call(token, "POST", f"/claims/{claim_id}/sign-off")


def record_step(  # noqa: PLR0913, PLR0917
    token: str,
    conversation_id: str,
    turn_id: str,
    kind: str,
    tool: str,
    main_input: str,
    result: str,
    state: str,
    seconds: float,
    sources: list[dict[str, Any]] | None = None,
) -> None:
    """Record one step of a turn with the app, as it happens."""
    call(
        token,
        "POST",
        f"/copilot/conversations/{conversation_id}/turns/{turn_id}/steps",
        json={
            "kind": kind,
            "tool": tool,
            "input": main_input,
            "result": result,
            "state": state,
            "seconds": seconds,
            "sources": sources or [],
        },
    )


def pause_turn(
    token: str,
    conversation_id: str,
    turn_id: str,
    confirmation: dict[str, Any],
) -> None:
    """Record the pause and what the confirmation card shows."""
    call(
        token,
        "POST",
        f"/copilot/conversations/{conversation_id}/turns/{turn_id}/pause",
        json={"confirmation": confirmation},
    )


def finish_turn(  # noqa: PLR0913, PLR0917
    token: str,
    conversation_id: str,
    turn_id: str,
    answer: str,
    model_calls: int,
    cost: float,
    seconds: float,
) -> None:
    """Tell the app a turn is done, with its answer, model calls, cost and time."""
    call(
        token,
        "POST",
        f"/copilot/conversations/{conversation_id}/turns/{turn_id}/finish",
        json={
            "answer": answer,
            "model_calls": model_calls,
            "cost": cost,
            "seconds": seconds,
        },
    )


def fail_turn(token: str, conversation_id: str, turn_id: str, reason: str) -> None:
    """Tell the app a turn failed, with a short reason for the sidebar."""
    call(
        token,
        "POST",
        f"/copilot/conversations/{conversation_id}/turns/{turn_id}/failure",
        json={"reason": reason},
    )
