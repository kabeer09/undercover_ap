"""The Copilot's own AgentCore app. One entrypoint with payloads naming each
operation, nothing happening at import, readiness on the first request, and each
turn answered at once while the work goes on as an async task. On Runtime it serves
port 8080; on the laptop npm run dev serves it on 127.0.0.1:8081 with no key."""

import random
import threading
from collections.abc import Callable
from typing import Annotated, Any, Literal

from bedrock_agentcore.runtime import BedrockAgentCoreApp, RequestContext
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from starlette.exceptions import HTTPException

from agent import connection, identity
from agent.copilot import api, work
from agent.copilot.graph import checkpoint_pool

app = BedrockAgentCoreApp()
ACCEPTED = {"accepted": True}
HEALTHY = {"healthy": True}
NOT_READY = "The Copilot couldn't get ready: {reason}"
NOT_AN_OBJECT = "Send one JSON object"
NO_OPERATION = "Name an operation"
UNKNOWN_OPERATION = "Unknown operation: {operation}"
CREDENTIALS = ("OPENROUTER_API_KEY", "DATABASE_URL")


class Operation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Health(Operation):
    operation: Literal["health"]


class WorkTurn(Operation):
    operation: Literal["work_turn"]
    conversation_id: str
    turn_id: str
    token: str


class AnswerConfirmation(Operation):
    operation: Literal["answer_confirmation"]
    conversation_id: str
    turn_id: str
    answer: Literal["sign_off", "cancel"]
    token: str


Payload = Annotated[
    Health | WorkTurn | AnswerConfirmation, Field(discriminator="operation")
]
PAYLOADS: TypeAdapter[Payload] = TypeAdapter(Payload)


def read(payload: Any) -> Payload:
    """Read one payload, refusing anything else with a 400 saying what is wrong."""
    if not isinstance(payload, dict):
        raise HTTPException(400, NOT_AN_OBJECT)
    if "operation" not in payload:
        raise HTTPException(400, NO_OPERATION)
    try:
        return PAYLOADS.validate_python(payload)
    except Exception as error:
        first = getattr(error, "errors", lambda: [{}])()[0]
        where = ".".join(str(part) for part in first.get("loc", []))
        raise HTTPException(400, f"{where}: {first.get('msg', str(error))}") from error


def get_ready() -> None:
    """Open the checkpoint pool on the first request. On Runtime, fetch only the
    two credentials the Copilot needs, never the agent's API key."""
    try:
        if identity.on_runtime():
            random.seed()
            identity.fetch_credentials(CREDENTIALS)
        with checkpoint_pool():
            pass
    except Exception as error:
        raise HTTPException(503, NOT_READY.format(reason=error)) from error


class Ready:
    """Make the Copilot ready once, however many requests arrive at once."""

    def __init__(self) -> None:
        self.guard = threading.Lock()
        self.done = False

    def get(self) -> None:
        with self.guard:
            if not self.done:
                get_ready()
                self.done = True


ready = Ready()


def in_background(name: str, work_: Callable[[], object]) -> None:
    """Register one turn as an async task and run it on a thread of its own, so the
    Runtime session lasts while the turn does and /ping says HealthyBusy."""
    task = app.add_async_task(name)

    def run() -> None:
        try:
            work_()
        finally:
            app.complete_async_task(task)

    threading.Thread(target=run, name=name, daemon=True).start()


def start(request: Payload) -> dict[str, Any]:
    """Answer a health check, or accept a turn and work it in the background."""
    if isinstance(request, Health):
        return HEALTHY
    if isinstance(request, WorkTurn):
        api.me(request.token)  # a refused sign-in ends here, before any model call
        in_background(
            "copilot-turn",
            lambda: work.work_turn(
                request.conversation_id, request.turn_id, request.token
            ),
        )
        return ACCEPTED
    api.me(request.token)
    in_background(
        "copilot-answer",
        lambda: work.answer_confirmation(
            request.conversation_id, request.turn_id, request.answer, request.token
        ),
    )
    return ACCEPTED


@app.entrypoint
def invoke(payload: Any, context: RequestContext) -> dict[str, Any]:
    """One entrypoint for every Copilot operation."""
    ready.get()
    request = read(payload)
    try:
        return start(request)
    except connection.Refused as refused:
        return {"refused": refused.detail}
    except HTTPException as error:
        return {"refused": str(error.detail)}


if __name__ == "__main__":
    app.run()
