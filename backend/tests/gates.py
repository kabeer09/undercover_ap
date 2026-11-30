"""Who may call each of the backend's operations: anyone, the agent with its key, a
signed-in handler or the agent, or a signed-in handler alone."""

from backend.tests.settings_requests import STARTING

ROUND = "/api/improvement/rounds/round-1"
PROPOSAL = f"{ROUND}/proposals/proposal-1"

OPEN = {"health"}

# Every operation only the agent's side calls.
AGENT_OPERATIONS = {
    "start_claim",
    "record_step",
    "record_model_call",
    "record_work_time",
    "record_decision",
    "calculate_payout",
    "pay_claim",
    "hold_payment",
    "fail_claim",
    "take_claim",
    "record_claim_heartbeat",
    "get_version",
    "get_current_version",
    "get_screening",
    "get_run",
    "record_run_heartbeat",
    "fail_run",
    "create_round_evaluation",
    "record_run_claims",
    "finish_run",
    "get_round",
    "get_proposal",
    "record_round_heartbeat",
    "fail_round",
    "get_improver_view",
    "record_change_proposal",
    "record_recipe_proposal",
    "create_version",
    "create_recipe",
    "record_verdict",
    "record_improver_call",
    "finish_round",
}

# The reads both the dashboard and the agent use, with a path each answers.
SHARED_READS = {
    "list_claims": "/api/claims",
    "get_claim": "/api/claims/CLM-1001",
    "get_policy": "/api/policies/POL-2001",
    "get_claim_history": "/api/customers/CUS-3001/claims",
    "get_agent_api": "/api/agent/openapi.json",
}

# Every operation only a signed-in handler may use, with a body it would accept.
HANDLER_OPERATIONS = {
    "get_signed_in_handler": ("GET", "/api/me", None),
    "list_steps": ("GET", "/api/claims/CLM-1002/steps", None),
    "get_configuration": ("GET", "/api/configuration", None),
    "get_version_details": ("GET", "/api/configuration/versions/1", None),
    "get_settings": ("GET", "/api/settings", None),
    "change_settings": ("PUT", "/api/settings", STARTING),
    "get_latest_dispatch": ("GET", "/api/dispatches/latest", None),
    "start_dispatch": ("POST", "/api/dispatches", {"agents": 3}),
    "list_evaluations": ("GET", "/api/evaluations", None),
    "get_evaluation": ("GET", "/api/evaluations/run-1", None),
    "start_evaluation": (
        "POST",
        "/api/evaluations",
        {"evaluation_set": "held_out", "tiny": True, "agents": 5},
    ),
    "sign_off_claim": ("POST", "/api/claims/CLM-1002/sign-off", None),
    "send_back_claim": (
        "POST",
        "/api/claims/CLM-1002/send-back",
        {"note": "Check the receipts again."},
    ),
    "get_improvement": ("GET", "/api/improvement", None),
    "get_recipe": ("GET", "/api/improvement/recipes/1", None),
    "start_round": ("POST", "/api/improvement/rounds", None),
    "stop_round": ("POST", f"{ROUND}/stop", None),
    "approve_proposal": ("POST", f"{PROPOSAL}/approval", None),
    "reject_proposal": ("POST", f"{PROPOSAL}/rejection", {"reason": "Too broad"}),
    "create_copilot_conversation": ("POST", "/api/copilot/conversations", None),
    "list_copilot_conversations": ("GET", "/api/copilot/conversations", None),
    "get_copilot_conversation": (
        "GET",
        "/api/copilot/conversations/conversation-1",
        None,
    ),
    "post_copilot_message": (
        "POST",
        "/api/copilot/conversations/conversation-1/messages",
        {"message": "What needs me today?"},
    ),
    "answer_copilot_confirmation": (
        "POST",
        "/api/copilot/conversations/conversation-1/answer",
        {"answer": "sign_off"},
    ),
    "record_copilot_step": (
        "POST",
        "/api/copilot/conversations/conversation-1/turns/turn-1/steps",
        {
            "kind": "claims",
            "tool": "get_claim",
            "input": "CLM-1001",
            "result": "ok",
            "state": "done",
            "seconds": 1.0,
            "sources": [],
        },
    ),
    "pause_copilot_turn": (
        "POST",
        "/api/copilot/conversations/conversation-1/turns/turn-1/pause",
        {
            "confirmation": {
                "claim_id": "CLM-1001",
                "customer_name": "Maya Patel",
                "payout": 1350.0,
                "reason": "Delay",
            }
        },
    ),
    "finish_copilot_turn": (
        "POST",
        "/api/copilot/conversations/conversation-1/turns/turn-1/finish",
        {"answer": "Done.", "model_calls": 2, "cost": 0.01, "seconds": 3.0},
    ),
    "fail_copilot_turn": (
        "POST",
        "/api/copilot/conversations/conversation-1/turns/turn-1/failure",
        {"reason": "It went wrong"},
    ),
    "get_copilot_config": ("GET", "/api/copilot/config", None),
    "find_copilot_customer": ("GET", "/api/copilot/customers/Maya", None),
    "get_over_limit_payments": ("GET", "/api/copilot/over-limit-payments", None),
    "start_copilot_dispatch": ("POST", "/api/copilot/dispatches", {"agents": 3}),
    "start_copilot_evaluation": (
        "POST",
        "/api/copilot/evaluations",
        {"evaluation_set": "held_out", "tiny": False, "agents": 5},
    ),
}
