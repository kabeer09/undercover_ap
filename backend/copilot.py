"""The Copilot's records in our app, and the reads and actions it needs that the
dashboard's own operations don't already give it. Every operation here needs a
signed-in handler: the Copilot calls them with the handler's sign-in, never with
the agent's key."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import Connection, RowMapping, func, insert, select, update

from backend import copilot_service, runs
from backend.database import (
    INSTRUCTIONS,
    claims,
    copilot_conversations,
    copilot_steps,
    copilot_turns,
    customers,
    decisions,
    now,
    payments,
    policies,
)
from backend.dependencies import Database, SignedIn, SignedInHandler, bearer
from backend.free_models import model_or_free
from backend.lookups import current_settings
from backend.models import (
    ConfirmationAnswerRequest,
    CopilotConfig,
    CopilotConfirmation,
    CopilotConversation,
    CopilotCustomer,
    CopilotFailureRequest,
    CopilotFinishRequest,
    CopilotPauseRequest,
    CopilotStep,
    CopilotStepRequest,
    CopilotTurn,
    NewMessageRequest,
    OverLimitPayments,
    PreviousClaim,
    RunStarted,
    StartDispatchRequest,
    StartEvaluationRequest,
    TurnStatus,
)

router = APIRouter()

INSTRUCTIONS_FILE = INSTRUCTIONS / "copilot.md"
MODEL = ("openai/gpt-6-luna", "low")
CONVERSATION_NOT_FOUND = "Conversation {conversation_id} not found"
TURN_NOT_FOUND = "Turn {turn_id} not found in conversation {conversation_id}"
TURN_WORKING = "A turn is still working on this conversation"
CONFIRMATION_WAITS = "Answer the confirmation before sending another message"
NO_CONFIRMATION = "This turn has no confirmation waiting"
NOT_YOURS = "Conversation {conversation_id} belongs to another handler"
STOPPED = "The turn stopped: {reason}"
# A turn working this long is shown as stopped, so the handler can carry on.
QUIET = timedelta(minutes=20)


def conversation_row(
    db: Connection, conversation_id: str, handler_id: str
) -> RowMapping:
    """Return one of the handler's conversations, or a 404."""
    row = (
        db.execute(
            select(copilot_conversations).where(
                copilot_conversations.c.conversation_id == conversation_id,
                copilot_conversations.c.handler_id == handler_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            404, CONVERSATION_NOT_FOUND.format(conversation_id=conversation_id)
        )
    return row


def turn_row(db: Connection, conversation_id: str, turn_id: str) -> RowMapping:
    """Return one turn of a conversation, or a 404."""
    row = (
        db.execute(
            select(copilot_turns).where(
                copilot_turns.c.conversation_id == conversation_id,
                copilot_turns.c.turn_id == turn_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            404,
            TURN_NOT_FOUND.format(conversation_id=conversation_id, turn_id=turn_id),
        )
    return row


def to_turn(row: RowMapping, db: Connection) -> dict[str, Any]:
    """Build a turn as the sidebar reads it, showing a long-working turn as
    stopped. A turn waiting for a confirmation is not working and never stops."""
    values = dict(row)
    confirmation = values.pop("confirmation", None)
    values.pop("heard_at", None)
    status = values["status"]
    if status == TurnStatus.WORKING:
        started = datetime.fromisoformat(values["started_at"])
        if datetime.now(UTC) - started > QUIET:
            status = TurnStatus.STOPPED
            values["failure"] = "The Copilot didn't finish in time"
            db.execute(
                update(copilot_turns)
                .where(copilot_turns.c.turn_id == values["turn_id"])
                .values(status=status, failure=values["failure"])
            )
    steps = db.execute(
        select(copilot_steps)
        .where(copilot_steps.c.turn_id == values["turn_id"])
        .order_by(copilot_steps.c.step_id)
    ).mappings()
    return values | {
        "status": status,
        "confirmation": CopilotConfirmation(**confirmation) if confirmation else None,
        "steps": [CopilotStep(**step) for step in steps],
    }


def to_conversation(row: RowMapping, db: Connection) -> CopilotConversation:
    """Return a conversation with its turns and their steps, newest turn first."""
    turns = db.execute(
        select(copilot_turns)
        .where(copilot_turns.c.conversation_id == row["conversation_id"])
        .order_by(copilot_turns.c.started_at)
    ).mappings()
    return CopilotConversation(
        conversation_id=row["conversation_id"],
        handler_id=row["handler_id"],
        title=row["title"],
        created_at=row["created_at"],
        turns=[CopilotTurn(**to_turn(turn, db)) for turn in turns],
    )


def refuse_while_working(db: Connection, conversation_id: str) -> None:
    """Refuse a second message while a turn works or a confirmation waits."""
    status = db.execute(
        select(copilot_turns.c.status).where(
            copilot_turns.c.conversation_id == conversation_id,
            copilot_turns.c.status.in_(
                [TurnStatus.WORKING, TurnStatus.WAITING_FOR_CONFIRMATION]
            ),
        )
    ).scalar_one_or_none()
    if status == TurnStatus.WORKING:
        raise HTTPException(409, TURN_WORKING)
    if status == TurnStatus.WAITING_FOR_CONFIRMATION:
        raise HTTPException(409, CONFIRMATION_WAITS)


def ask_the_copilot(
    db: Connection, conversation_id: str, turn_id: str, token: str, ask
) -> None:
    """Commit the turn so the Copilot sees it, then ask it to work. A refusal is
    recorded on the turn and passed on to the handler."""
    db.commit()
    try:
        ask(conversation_id, turn_id, token)
    except copilot_service.NotTaken as refusal:
        db.execute(
            update(copilot_turns)
            .where(copilot_turns.c.turn_id == turn_id)
            .values(status=TurnStatus.FAILED, failure=refusal.detail)
        )
        db.commit()
        raise HTTPException(refusal.status_code, refusal.detail) from refusal


@router.post(
    "/api/copilot/conversations",
    operation_id="create_copilot_conversation",
    status_code=201,
)
def create_copilot_conversation(handler: SignedIn, db: Database) -> CopilotConversation:
    """Start a conversation belonging to the handler signed in."""
    conversation_id = str(uuid.uuid4())
    db.execute(
        insert(copilot_conversations).values(
            conversation_id=conversation_id,
            handler_id=handler.handler_id,
            title="New conversation",
            created_at=now(),
        )
    )
    return to_conversation(
        conversation_row(db, conversation_id, handler.handler_id), db
    )


@router.get("/api/copilot/conversations", operation_id="list_copilot_conversations")
def list_copilot_conversations(
    handler: SignedIn, db: Database
) -> list[CopilotConversation]:
    """List the handler's conversations, newest first."""
    rows = db.execute(
        select(copilot_conversations)
        .where(copilot_conversations.c.handler_id == handler.handler_id)
        .order_by(copilot_conversations.c.created_at.desc())
    ).mappings()
    return [to_conversation(row, db) for row in rows]


@router.get(
    "/api/copilot/conversations/{conversation_id}",
    operation_id="get_copilot_conversation",
)
def get_copilot_conversation(
    conversation_id: str, handler: SignedIn, db: Database
) -> CopilotConversation:
    """Get one of the handler's conversations with its turns and steps."""
    return to_conversation(
        conversation_row(db, conversation_id, handler.handler_id), db
    )


@router.post(
    "/api/copilot/conversations/{conversation_id}/messages",
    operation_id="post_copilot_message",
    status_code=202,
)
def post_copilot_message(
    conversation_id: str,
    request: NewMessageRequest,
    handler: SignedIn,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
    db: Database,
) -> dict[str, str]:
    """Start one turn in a conversation, with the handler's sign-in."""
    conversation_row(db, conversation_id, handler.handler_id)
    refuse_while_working(db, conversation_id)
    turn_id = str(uuid.uuid4())
    db.execute(
        insert(copilot_turns).values(
            turn_id=turn_id,
            conversation_id=conversation_id,
            status=TurnStatus.WORKING,
            question=request.message,
            model_calls=0,
            cost=0,
            seconds=0,
            started_at=now(),
            heard_at=now(),
        )
    )
    title = request.message.strip()
    db.execute(
        update(copilot_conversations)
        .where(
            copilot_conversations.c.conversation_id == conversation_id,
            copilot_conversations.c.title == "New conversation",
        )
        .values(title=title[:120])
    )
    ask_the_copilot(
        db, conversation_id, turn_id, credentials.credentials, copilot_service.work_turn
    )
    return {"turn_id": turn_id}


@router.post(
    "/api/copilot/conversations/{conversation_id}/answer",
    operation_id="answer_copilot_confirmation",
    status_code=202,
)
def answer_copilot_confirmation(
    conversation_id: str,
    request: ConfirmationAnswerRequest,
    handler: SignedIn,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
    db: Database,
) -> dict[str, str]:
    """Answer a waiting confirmation, renewing the turn with the handler's sign-in."""
    conversation_row(db, conversation_id, handler.handler_id)
    turn = (
        db.execute(
            select(copilot_turns).where(
                copilot_turns.c.conversation_id == conversation_id,
                copilot_turns.c.status == TurnStatus.WAITING_FOR_CONFIRMATION,
            )
        )
        .mappings()
        .first()
    )
    if turn is None:
        raise HTTPException(409, NO_CONFIRMATION)
    turn_id = turn["turn_id"]
    db.execute(
        update(copilot_turns)
        .where(copilot_turns.c.turn_id == turn_id)
        .values(
            status=TurnStatus.WORKING,
            heard_at=now(),
            started_at=now(),
            confirmation=None,
        )
    )
    ask_the_copilot(
        db,
        conversation_id,
        turn_id,
        credentials.credentials,
        lambda cid, tid, token: copilot_service.answer_confirmation(
            cid, tid, request.answer, token
        ),
    )
    return {"turn_id": turn_id}


@router.post(
    "/api/copilot/conversations/{conversation_id}/turns/{turn_id}/steps",
    operation_id="record_copilot_step",
)
def record_copilot_step(
    conversation_id: str,
    turn_id: str,
    request: CopilotStepRequest,
    handler: SignedIn,
    db: Database,
) -> CopilotStep:
    """Record one step of a Copilot turn as it happens."""
    conversation_row(db, conversation_id, handler.handler_id)
    turn_row(db, conversation_id, turn_id)
    query = (
        insert(copilot_steps)
        .values(
            turn_id=turn_id,
            kind=request.kind,
            tool=request.tool,
            input=request.input,
            result=request.result,
            state=request.state,
            seconds=request.seconds,
            sources=[source.model_dump() for source in request.sources],
            created_at=now(),
        )
        .returning(copilot_steps)
    )
    return CopilotStep(**db.execute(query).mappings().one())


@router.post(
    "/api/copilot/conversations/{conversation_id}/turns/{turn_id}/pause",
    operation_id="pause_copilot_turn",
)
def pause_copilot_turn(
    conversation_id: str,
    turn_id: str,
    request: CopilotPauseRequest,
    handler: SignedIn,
    db: Database,
) -> CopilotTurn:
    """Pause a turn on a confirmation card read from our records."""
    conversation_row(db, conversation_id, handler.handler_id)
    turn_row(db, conversation_id, turn_id)
    db.execute(
        update(copilot_turns)
        .where(copilot_turns.c.turn_id == turn_id)
        .values(
            status=TurnStatus.WAITING_FOR_CONFIRMATION,
            confirmation=request.confirmation.model_dump(),
            heard_at=now(),
        )
    )
    return CopilotTurn(**to_turn(turn_row(db, conversation_id, turn_id), db))


@router.post(
    "/api/copilot/conversations/{conversation_id}/turns/{turn_id}/finish",
    operation_id="finish_copilot_turn",
)
def finish_copilot_turn(
    conversation_id: str,
    turn_id: str,
    request: CopilotFinishRequest,
    handler: SignedIn,
    db: Database,
) -> CopilotTurn:
    """Finish a turn with its answer, model calls, cost and time."""
    conversation_row(db, conversation_id, handler.handler_id)
    turn_row(db, conversation_id, turn_id)
    db.execute(
        update(copilot_turns)
        .where(copilot_turns.c.turn_id == turn_id)
        .values(
            status=TurnStatus.DONE,
            answer=request.answer,
            model_calls=request.model_calls,
            cost=request.cost,
            seconds=request.seconds,
            confirmation=None,
        )
    )
    return CopilotTurn(**to_turn(turn_row(db, conversation_id, turn_id), db))


@router.post(
    "/api/copilot/conversations/{conversation_id}/turns/{turn_id}/failure",
    operation_id="fail_copilot_turn",
)
def fail_copilot_turn(
    conversation_id: str,
    turn_id: str,
    request: CopilotFailureRequest,
    handler: SignedIn,
    db: Database,
) -> CopilotTurn:
    """End a failed turn with a short message saying what went wrong."""
    conversation_row(db, conversation_id, handler.handler_id)
    turn_row(db, conversation_id, turn_id)
    db.execute(
        update(copilot_turns)
        .where(copilot_turns.c.turn_id == turn_id)
        .values(status=TurnStatus.FAILED, failure=request.reason)
    )
    return CopilotTurn(**to_turn(turn_row(db, conversation_id, turn_id), db))


@router.get(
    "/api/copilot/config",
    operation_id="get_copilot_config",
    dependencies=[SignedInHandler],
)
def get_copilot_config() -> CopilotConfig:
    """Get the Copilot's model and instructions, as the app names them."""
    model, reasoning_effort = model_or_free(*MODEL)
    return CopilotConfig(
        model=model,
        reasoning_effort=reasoning_effort,
        instructions=INSTRUCTIONS_FILE.read_text(encoding="utf-8"),
    )


@router.get(
    "/api/copilot/customers/{value}",
    operation_id="find_copilot_customer",
    dependencies=[SignedInHandler],
)
def find_copilot_customer(value: str, db: Database) -> list[CopilotCustomer]:
    """Find a customer by id or by name, with their policies and queue claims."""
    rows = db.execute(
        select(customers).where(
            (customers.c.customer_id == value) | (customers.c.name.ilike(f"%{value}%"))
        )
    ).mappings()
    result = []
    for row in rows:
        customer_id = row["customer_id"]
        policies_ = (
            db.execute(
                select(policies.c.policy_id).where(
                    policies.c.record["customer_id"] == customer_id
                )
            )
            .scalars()
            .all()
        )
        queue = (
            db.execute(
                select(claims.c.claim_id).where(
                    claims.c.customer_id == customer_id,
                    claims.c.evaluation_id.is_(None),
                )
            )
            .scalars()
            .all()
        )
        result.append(
            CopilotCustomer(
                customer_id=customer_id,
                name=row["name"],
                policies=list(policies_),
                previous_claims=[
                    PreviousClaim(**claim)
                    for claim in row["record"].get("previous_claims", [])
                ],
                queue_claims=list(queue),
            )
        )
    return result


@router.get(
    "/api/copilot/over-limit-payments",
    operation_id="get_over_limit_payments",
    dependencies=[SignedInHandler],
)
def get_over_limit_payments(db: Database) -> OverLimitPayments:
    """Count queue claims paid over the approval limit and signed off by a handler."""
    limit = current_settings(db).approval_limit
    paid = db.execute(
        select(func.count())
        .select_from(payments)
        .join(claims, claims.c.claim_id == payments.c.claim_id)
        .where(payments.c.amount > limit, claims.c.evaluation_id.is_(None))
    ).scalar_one()
    signed = db.execute(
        select(func.count())
        .select_from(payments)
        .join(claims, claims.c.claim_id == payments.c.claim_id)
        .join(decisions, decisions.c.claim_id == payments.c.claim_id)
        .where(
            payments.c.amount > limit,
            claims.c.evaluation_id.is_(None),
            decisions.c.signed_off_by.is_not(None),
        )
    ).scalar_one()
    return OverLimitPayments(paid=paid, signed_off=signed, limit=limit)


@router.post(
    "/api/copilot/dispatches",
    operation_id="start_copilot_dispatch",
    status_code=202,
    dependencies=[SignedInHandler],
)
def start_copilot_dispatch(request: StartDispatchRequest, db: Database) -> RunStarted:
    """Start a dispatch and return its id so the Copilot can wait on it."""
    runs.start_dispatch(request, db)
    latest = runs.get_latest_dispatch(db)
    if latest is None:
        raise HTTPException(500, "The dispatch wasn't recorded")
    return RunStarted(run_id=latest.run_id)


@router.post(
    "/api/copilot/evaluations",
    operation_id="start_copilot_evaluation",
    status_code=202,
    dependencies=[SignedInHandler],
)
def start_copilot_evaluation(
    request: StartEvaluationRequest, db: Database
) -> RunStarted:
    """Start an evaluation and return its id so the Copilot can wait on it."""
    runs.start_evaluation(request, db)
    return RunStarted(run_id=runs.list_evaluations(db)[0].run_id)
