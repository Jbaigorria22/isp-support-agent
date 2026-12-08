"""Short-lived in-memory holder for secrets that must not be checkpointed.

A new WiFi password has to survive exactly one hop: the node that receives it
from the customer, and the node that passes it to the tool. The obvious place
is the graph state - and that is the wrong place, because LangGraph checkpoints
state. Today the checkpointer is InMemorySaver, so a checkpoint is RAM; in
Stage 7 it becomes a database, and the same line of code turns into a customer's
WiFi password written to disk in plain text.

So the secret never enters the state. It lives here, in process memory, keyed by
the conversation's thread_id, and pop() both reads and deletes it: a secret that
can only be read once cannot be left behind by a forgotten cleanup.

Known limitation (Stage 7): this is per process. If the web app runs several
workers and the customer's answer lands on a different worker than the one that
stored it, the secret is not there. The fix then is a short-TTL encrypted store
shared by the workers - still not the checkpoint.
"""

import time

# thread_id -> (value, stored_at)
_VAULT: dict[str, tuple[str, float]] = {}

TTL_SECONDS = 600


def put(thread_id: str, value: str) -> None:
    _expire()
    _VAULT[thread_id] = (value, time.monotonic())


def pop(thread_id: str) -> str:
    """Read the secret and forget it. Returns "" if there is nothing to read."""
    _expire()
    entry = _VAULT.pop(thread_id, None)
    return entry[0] if entry else ""


def discard(thread_id: str) -> None:
    """Forget a secret that was never used - an abandoned conversation."""
    _VAULT.pop(thread_id, None)


def _expire() -> None:
    """Drop anything older than the TTL, so an abandoned conversation does not
    leave a password in memory for the lifetime of the process."""
    cutoff = time.monotonic() - TTL_SECONDS
    for thread_id in [k for k, (_, stored) in _VAULT.items() if stored < cutoff]:
        del _VAULT[thread_id]
