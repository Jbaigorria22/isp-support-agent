# ADR-0005: A new WiFi password never leaves the process

- **Status:** accepted
- **Date:** 2026-12-08
- **Closes a gap left open by:** [ADR-0002](0002-knowledge-base-and-line-health.md)

## Context

ADR-0002 recorded a known gap: with LangSmith tracing on, the new WiFi password
could appear in trace inputs. Looking at it properly, the gap was wider than the
note said. **Two secrets travelled, by two different paths:**

```python
result = await toolbox.call("change_wifi_password",
                            session_token=state["session_token"],   # a credential
                            new_password=state["last_reply"])       # the password
```

1. **As tool arguments.** `toolbox.call` invokes a LangChain tool, and LangChain
   reports its inputs to LangSmith. Both values would be stored in plain text on
   a third party's servers.
2. **As graph state.** LangGraph checkpoints the state after every node, and
   LangSmith records each node's input and output. The password sat in
   `last_reply` between `ask` and `wifi_apply`.

The existing test only looked at the final state, where `wifi_apply` had already
overwritten `last_reply`. It passed, and the secret leaked anyway: the exposure
was in the middle of the conversation, and the test only looked at the end.

## Decision

### 1. Secret arguments bypass the LangChain wrapper

`Toolbox.call_untraced()` calls the raw MCP session instead of the LangChain
tool. LangChain never sees the call, so there is nothing for LangSmith to
record — no dependence on a masking configuration holding.

The price is deliberate: that call does not appear in the trace. It still
increments `fiberlab_tool_calls_total` and `fiberlab_tool_duration_seconds`, so
the operation stays observable; only its arguments are gone.

Masking at the LangSmith end was the alternative. The documented control for
LangChain's automatic tracing is `LANGSMITH_HIDE_INPUTS=true`, which hides
everything and leaves no usable traces. Selective masking through a custom
`Client` is documented for the SDK but not for LangChain auto-tracing, so it
would have meant trusting behaviour we could not verify.

### 2. The password is never part of the graph state

First attempt: move it from `last_reply` to a dedicated `secret_reply` field,
cleared after use. That made the secret unambiguous — a field that is *always*
secret can be redacted by name, unlike one that is sometimes a message — but it
did not remove it. A test written against **every checkpoint** rather than the
final state caught it immediately:

```
password found in 1 of 12 checkpoints, under these keys: {1: ['secret_reply']}
```

The fix is `agent/secrets.py`: a process-memory vault keyed by `thread_id`,
written by `ask` and read by `wifi_apply` through a `pop()` that reads and
deletes in one step. The password crosses one hop without ever becoming state,
so no checkpoint contains it.

This matters more than it looks today. The checkpointer is currently
`InMemorySaver`, so a checkpoint is RAM. Stage 7 replaces it with a durable one,
and the same line of code would become a customer's WiFi password written to
disk in plain text.

### 3. Tests assert over the whole history

`test_the_wifi_password_never_reaches_any_checkpoint` walks
`graph.aget_state_history()` and fails if the password appears in any snapshot,
naming the offending key. That is the surface a tracing backend sees; a test
that inspects only the final state would have gone on passing through both the
original bug and the incomplete first fix.

## Consequences

**Good**
- The password exists in two places only: the customer's keyboard, and one
  function argument inside `tools.change_wifi_password`, which stores a hash.
- The session token no longer reaches LangSmith either, as a side effect of
  routing that call around the wrapper.
- The guarantee is pinned by a test that checks the right surface.

**Accepted costs**
- `change_wifi_password` is missing from LangSmith traces. Debugging that path
  relies on metrics and the tool's own return value.
- `call_untraced` is a second code path through the Toolbox, and `_parse` now
  normalises two result shapes: the LangChain wrapper's content blocks and the
  raw session's `CallToolResult`. The flow tests caught that difference.

**Known limitation (Stage 7)**
The vault is per process. If the web app runs several workers and the customer's
answer lands on a worker other than the one that stored the secret, the secret
is not there. The answer then is a short-TTL encrypted store shared between
workers — still not the checkpoint. A 10-minute TTL sweeps secrets from
abandoned conversations in the meantime.

## What this does not cover

Only the WiFi password and the session token were traced through. Any new tool
taking a secret argument must use `call_untraced`, and any new secret reply must
go to the vault rather than the state. Nothing enforces that automatically yet;
a test that fails when a known-secret parameter name appears in a traced call
would.
