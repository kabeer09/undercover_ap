"""The Copilot, as the app calls it: one JSON payload for each turn or answer, posted
to its AgentCore app's /invocations on the laptop, or sent to its runtime when
UNDERCOVER_COPILOT_RUNTIME names one. A conversation's id is the Runtime session id.
Nothing here reads or sends the agent's key: every payload carries the handler's
sign-in, which the Copilot sends back on every call to the app."""

import json
import logging
import os
from functools import cache
from http import HTTPStatus
from time import sleep
from typing import Any

import boto3
import httpx
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, HTTPClientError
from botocore.exceptions import ConnectionError as NeverConnected
from fastapi import HTTPException

COPILOT = "UNDERCOVER_COPILOT"
LOCAL_COPILOT = "http://127.0.0.1:8081"
INVOCATIONS = "/invocations"
TIMEOUT = 10
RUNTIME = "UNDERCOVER_COPILOT_RUNTIME"
NOT_RUNNING = "The Copilot's service isn't running"
NO_ANSWER = (
    "The Copilot's service didn't answer in time. Reload the page to see whether "
    "it went through."
)
COULDNT_TAKE = "The Copilot couldn't take the work: {reason}"
NOT_READY = "The Copilot's service is still starting. Try again in a moment."
ACCEPTED = {"accepted": True}
# While a Runtime session starts or stops, the call hasn't reached the Copilot, so
# it is safe to try again.
RETRIES = (0, 1, 2, 4)
# A free service asleep on Render answers 502 from its edge before the request gets
# to the Copilot, so the work wasn't started: it's safe to ask again while it wakes.
WAKE_UP_RETRIES = (0, 2, 4, 8, 16)

Payload = dict[str, Any]

log = logging.getLogger(__name__)
copilot = httpx.Client()


class NotTaken(HTTPException):
    """The Copilot didn't take the work, with the status and reason for the handler."""


class MayHaveStarted(HTTPException):
    """The request reached the Copilot, then its answer was lost or timed out."""

    def __init__(self) -> None:
        super().__init__(HTTPStatus.SERVICE_UNAVAILABLE, NO_ANSWER)


@cache
def runtime_client() -> Any:
    """The client for AgentCore Runtime, with one attempt at each call, five seconds
    to connect and twenty to read."""
    config = Config(
        retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=20
    )
    return boto3.client("bedrock-agentcore", config=config)


def error_in(body: bytes) -> str:
    """The reason in an error answer, or the refusal the Copilot gave."""
    try:
        answer = json.loads(body)
    except ValueError:
        return body.decode(errors="replace") or "it gave no answer"
    if isinstance(answer, dict):
        for key in ("error", "refused", "detail"):
            if isinstance(answer.get(key), str):
                return answer[key]
    return json.dumps(answer)


def take_answer(status: int, body: bytes) -> None:
    """Return when the Copilot took the work, or raise with its refusal or error."""
    if status >= HTTPStatus.BAD_REQUEST:
        raise NotTaken(status, error_in(body))
    try:
        answer = json.loads(body)
    except ValueError as error:
        raise NotTaken(
            HTTPStatus.BAD_GATEWAY, f"its answer isn't JSON: {body[:200]!r}"
        ) from error
    if answer == ACCEPTED:
        return
    if isinstance(answer, dict) and isinstance(answer.get("refused"), str):
        raise NotTaken(HTTPStatus.CONFLICT, answer["refused"])
    raise NotTaken(
        HTTPStatus.BAD_GATEWAY,
        COULDNT_TAKE.format(reason=json.dumps(answer)),
    )


def a_conflict(error: ClientError) -> bool:
    """Say whether a Runtime error is one of the safe-to-retry conflicts."""
    code = error.response.get("Error", {}).get("Code", "")
    return status_of(error) == HTTPStatus.CONFLICT or "Conflict" in code


def status_of(error: ClientError) -> int:
    """Read a response status from a botocore error, when it has one."""
    response = error.response.get("ResponseMetadata", {})
    return int(response.get("HTTPStatusCode", 0))


def post_to_the_laptop(payload: Payload) -> None:
    """Post a payload to the Copilot's AgentCore app on the laptop, with no key. A
    502 from a sleeping free service is answered before the request arrives, so try
    again as it starts, then give the handler a reason without the platform's HTML."""
    url = os.getenv(COPILOT, LOCAL_COPILOT) + INVOCATIONS
    for wait in WAKE_UP_RETRIES:
        try:
            response = copilot.post(url, json=payload, timeout=TIMEOUT)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            raise NotTaken(HTTPStatus.SERVICE_UNAVAILABLE, NOT_RUNNING) from error
        except httpx.TransportError as error:
            raise MayHaveStarted() from error
        if response.status_code != HTTPStatus.BAD_GATEWAY:
            take_answer(response.status_code, response.content)
            return
        if wait != WAKE_UP_RETRIES[-1]:
            log.info("The Copilot's service is starting; asking again in %ss", wait)
            sleep(wait)
    raise NotTaken(HTTPStatus.SERVICE_UNAVAILABLE, NOT_READY)


def invoke_on_runtime(arn: str, session_id: str, payload: Payload) -> None:
    """Send a payload to the Copilot's runtime in the conversation's session."""
    for wait in RETRIES:
        try:
            response = runtime_client().invoke_agent_runtime(
                agentRuntimeArn=arn,
                runtimeSessionId=session_id,
                payload=json.dumps(payload),
            )
            take_answer(response["statusCode"], response["response"].read())
            return
        except ClientError as error:
            if a_conflict(error) and wait != RETRIES[-1]:
                sleep(wait)
                continue
            raise NotTaken(
                HTTPStatus.BAD_GATEWAY, error.response["Error"]["Message"]
            ) from error
        except NeverConnected as error:
            raise NotTaken(HTTPStatus.SERVICE_UNAVAILABLE, NOT_RUNNING) from error
        except HTTPClientError as error:
            raise MayHaveStarted() from error
        except BotoCoreError as error:
            log.warning("The Copilot's runtime wasn't asked: %s", error)
            raise NotTaken(HTTPStatus.SERVICE_UNAVAILABLE, NOT_RUNNING) from error


def ask(conversation_id: str, payload: Payload) -> None:
    """Ask the Copilot to take work in a conversation's session, on Runtime when
    UNDERCOVER_COPILOT_RUNTIME names it, else on the laptop."""
    if arn := os.getenv(RUNTIME):
        invoke_on_runtime(arn, conversation_id, payload)
    else:
        post_to_the_laptop(payload)


def work_turn(conversation_id: str, turn_id: str, token: str) -> None:
    """Ask the Copilot to work a turn the app created."""
    ask(
        conversation_id,
        {
            "operation": "work_turn",
            "conversation_id": conversation_id,
            "turn_id": turn_id,
            "token": token,
        },
    )


def answer_confirmation(
    conversation_id: str, turn_id: str, answer: str, token: str
) -> None:
    """Ask the Copilot to carry a paused turn on after the handler's answer."""
    ask(
        conversation_id,
        {
            "operation": "answer_confirmation",
            "conversation_id": conversation_id,
            "turn_id": turn_id,
            "answer": answer,
            "token": token,
        },
    )
