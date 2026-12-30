"""A client may close its session while its last message, often a cancel, is still on its way in.

The MCP library then fails to hand that message on, and answers a request it has already answered.
Nothing is lost, since the client has left, so the servers log one line in place of two tracebacks.
"""

import logging

import anyio
from starlette.types import ASGIApp, Receive, Scope, Send

__all__ = ["serve_leaving_clients"]

logger = logging.getLogger("tether.sessions")
LIBRARY_LOGGER = logging.getLogger("mcp.server.streamable_http")


async def serve_leaving_clients(app: ASGIApp, scope: Scope, receive: Receive, send: Send) -> None:
    """Runs one request, and takes a session closed under it as the client leaving."""
    LIBRARY_LOGGER.addFilter(_is_not_a_closed_session)  # adding it again changes nothing
    try:
        await app(scope, receive, send)
    except Exception as error:
        if not _comes_from_a_closed_session(error):
            raise
        logger.info("a client closed its session before its last message was taken in")


def _is_not_a_closed_session(record: logging.LogRecord) -> bool:
    error = record.exc_info[1] if record.exc_info else None
    return error is None or not _comes_from_a_closed_session(error)


def _comes_from_a_closed_session(error: BaseException) -> bool:
    """True for the closed stream itself, and for what failed while handling it."""
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, anyio.ClosedResourceError):
            return True
        cause = cause.__cause__ or cause.__context__
    return False
