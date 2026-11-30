"""The Copilot's route to the context layer: the Gateway when it is set, the
context layer's MCP server otherwise. On the Gateway only the context target is
used: the app's tools there act as the agent, never as a handler."""

from agent import direct, gateway
from agent.routes import Route, Target


def route() -> Route:
    """The one route the Copilot's context tools take."""
    return gateway.from_environment() or direct.from_environment()


def on_context(route_: Route, operation: str, **inputs: object) -> object:
    """Call one of the context layer's seven lookups."""
    return route_.call(Target.CONTEXT, operation, dict(inputs))
