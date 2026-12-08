# ISP Support Agent

An L1 technical-support agent for **FiberLab**, a fictional internet provider.
It verifies the customer, diagnoses the connection with real tools, guides the
customer step by step and, when it cannot solve the case, escalates to Level 2
with a structured ticket.

Built with **LangGraph + MCP + Amazon Bedrock**, with a **security-first** design:
identity and escalation rules are enforced in code, not only in the prompt.

`Python 3.11+` · `LangGraph` · `MCP` · `Amazon Bedrock` · `Prometheus` · `Grafana` · `SQLite` · `pytest`

> All data is synthetic. FiberLab, its customers and its procedures are invented.
> No internal procedures or data from any real ISP or call center are used.

## Why this project

Level-1 support at an ISP spends most of its time on a few repetitive cases
("no service", "slow internet", "WiFi drops"), each with a known diagnostic path.
This agent handles those cases end to end, and hands Level 2 a usable ticket
instead of a vague note. See the [project brief](docs/brief.md).

## Key design decisions

Full reasoning in [ADR-0001](docs/adr/0001-agent-architecture.md).

- **Workflow, not a free agent.** The LLM never calls tools. It only extracts,
  classifies and writes text through structured outputs; the LangGraph graph
  decides and calls the MCP tools in code. A prompt injection cannot cause an
  unauthorized action - measured, see [Prompt injection](#prompt-injection).
- **Identity enforced by the tool layer.** `verify_customer` issues a short-lived
  **HMAC-signed session token** bound to one customer. Account tools accept the
  token, never a raw customer ID, so the model cannot be talked into reading or
  changing another customer's account.
- **No account enumeration.** Unknown IDs and wrong answers return the same error;
  3 failed attempts lock verification for 15 minutes.
- **Deterministic escalation rules** (`agent/rules.py`): outages, bad optical
  signal, failed restart, repeated failed guidance or out-of-scope requests
  always escalate.
- **Side effects need confirmation.** `restart_modem` waits for the customer's
  explicit "yes" through a LangGraph interrupt, not through a tool argument the
  model could set.
- **Swappable brain.** A `Brain` interface with two implementations:
  `BedrockBrain` (real model) and `RuleBrain` (deterministic, no cost). Tests run
  the real graph against the real MCP server with `RuleBrain`.

## How it works

```
Customer ⇄ LangGraph flow ──► MCP client ──stdio──► FiberLab MCP server ──► SQLite
              │
              └─► Brain (Amazon Bedrock): understands and writes text only
```

```
start → ask → verify ─┬─► ask (problem) → classify → diagnose ─┬─► escalate (outage / bad signal / out of scope)
                      └─► unverified (3 failures)              ├─► offer_restart → ask → restart → solved | escalate
                                                               └─► guide → ask → check_resolved → solved | guide | escalate
```

## MCP tools

| Tool | Needs verified identity | Side effect |
|------|------------------------|-------------|
| `verify_customer` | – | Issues a signed session token |
| `get_area_outages` | No | – |
| `get_modem_status` | Yes | – |
| `get_speed_history` | Yes | – |
| `restart_modem` | Yes | Restarts the ONT (after customer confirmation) |
| `get_line_health` | Yes | – |
| `get_wifi_info` | Yes | – |
| `change_wifi_password` | Yes | Changes the password (after customer confirmation) |
| `create_ticket` | Yes | Creates an L2 ticket |

## Project structure

```
src/fiberlab/
├── backend/seed.py        # synthetic customers, modems, zones and outages (SQLite)
├── tools.py               # tool logic: verification, lockout, diagnostics
├── auth.py                # HMAC-signed session tokens
├── mcp_server.py          # FiberLab MCP server (stdio)
└── agent/
    ├── graph.py           # LangGraph state machine
    ├── brain.py           # Brain interface: BedrockBrain / RuleBrain
    ├── rules.py           # deterministic escalation rules
    ├── toolbox.py         # MCP client wrapper used by the graph
    ├── knowledge.py       # troubleshooting steps
    ├── cli.py             # console chat
    └── check_bedrock.py   # one cheap call to confirm Bedrock access
tests/                     # 22 tests: tools, rules and full conversations
docs/                      # brief + architecture decision records
```

## Run

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

python -m fiberlab.backend.seed          # creates data/fiberlab.db
pytest                                   # 56 tests

python -m fiberlab.agent.cli --offline   # chat without AWS (rule-based brain)
```

To use the real model on Amazon Bedrock:

```bash
cp .env.example .env                     # Windows: copy .env.example .env — then fill in your values
python -m fiberlab.agent.check_bedrock   # one cheap call to confirm Bedrock access
python -m fiberlab.agent.cli             # chat with the real model
```

Conversations are in **Spanish** (the target customers); code and docs are in English.

## Test scenarios (synthetic customers)

| Customer | Verification | Scenario | Expected outcome |
|----------|--------------|----------|------------------|
| C1001 | 482 | Area outage in CENTRO | Inform outage + ETA |
| C1002 | 137 | ONT hung | Remote restart fixes it |
| C1003 | 905 | Optical signal out of range | Escalate |
| C1004 | 268 | Line delivers plan, slow at home | WiFi guidance |
| C1005 | 551 | Everything healthy | Guide / close |
| C1006 | 319 | ONT offline, restart fails | Escalate |
| C1007 | 774 | Unstable line (FEC errors + drops) | Escalate on red health score |

## Evaluation

Tests prove the code does what was written; they say nothing about whether the
agent *decides* well. A separate evaluation measures that, on 30 cases written
from real L1 support calls (`evals/intent_dataset.py`).

Cases are split in two: **clear** ones, and **hard** ones where even a human
agent could argue the label (mixed problems, misleading wording, vague
descriptions). Mixing them would hide how the agent does on the ordinary cases.

| Brain | Clear cases | Hard cases |
|-------|-------------|------------|
| `RuleBrain` (keyword rules, baseline) | 64% | 20% |
| Claude Haiku 4.5, first prompt | 96% | 80% |
| Claude Haiku 4.5, **after sharpening the intent definitions** | **100%** | 80% |

The baseline is not decoration: it quantifies what the model actually adds, and
exposed a *silent fallback* — when no keyword matched, `RuleBrain` answered
`no_service` instead of "I don't know", so "I want to cancel my service" was
routed to router troubleshooting.

The last row is the eval loop paying off. Two failures (`wf-auth`,
`wf-sin-internet`) were not model errors but **ambiguous intent definitions**.
Encoding support domain knowledge into the prompt — *an authentication error is
`wifi`, not a request to change the password*; *"connected but no internet" is
almost always WiFi, not a line outage* — fixed both without breaking the other 28.

```bash
python -m evals.run_intent_eval --offline   # free baseline, no AWS
python -m evals.run_intent_eval             # ~30 Bedrock calls, well under $0.01
```

Each run is saved to `evals/results/` so model and prompt changes can be compared
over time. Five tests in `tests/test_eval_dataset.py` keep the dataset valid and
in sync with the intents the agent actually supports.

## Observability

Tests say whether the code does what was written; evals say whether the agent
*decides* well. Neither answers the question an on-call engineer asks: **how is
the system behaving right now, in aggregate?**

The agent exposes Prometheus metrics on `:8000/metrics`. A local Prometheus
scrapes them and Grafana renders a dashboard that is provisioned from this repo,
not clicked together in the UI. Reasoning in
[ADR-0003](docs/adr/0003-observability.md); run instructions in
[`observability/`](observability/README.md).

| Metric | Question it answers |
|---|---|
| `fiberlab_conversations_total{outcome}` | How many conversations close without Level 2? |
| `fiberlab_intents_total{intent}` | What do customers actually ask about? |
| `fiberlab_llm_tokens_total{operation,kind}` | Which part of the agent costs money? |
| `fiberlab_llm_duration_seconds{operation}` | Where is the latency? |
| `fiberlab_tool_duration_seconds{tool}` | Is the slowness the model or the backend? |
| `fiberlab_security_events_total{event}` | Is somebody probing the verification step? |

```bash
cd observability && docker compose up -d   # Prometheus :9090, Grafana :3000
python -m fiberlab.agent.cli --offline     # metrics are served while this runs
```

![FiberLab dashboard](docs/dashboard.jpg)

The dashboard is read-only to anonymous visitors, so a fresh clone shows this
without a login.

Three design decisions worth naming:

- **Tokens are recorded, not dollars.** Prices change; a `cost_usd` counter
  would silently rewrite history. Grafana multiplies by the current price.
- **LLM metrics come from a LangChain callback handler**, not from five copies
  of the same timing code. `with_structured_output` hides the raw response, and
  with it the token usage; the callback sees every call regardless.
- **A failed verification is not a failed tool call.** The tool worked; the
  answer was "no". Conflating the two would bury real errors under ordinary
  typos, so wrong credentials increment `security_events`, not
  `tool_calls{status="error"}`.

The first instrumented run already paid for itself: input tokens outweighed
output tokens ten to one, and **a quarter of them went to asking the model
whether the customer said "yes"** — 750 input tokens for a one-word answer.

So `is_affirmative` now answers the unambiguous cases with rules and calls the
model only when the message is arguable. The match is on the whole message, not
a prefix: `"no"` is a no, `"no sé si quedó andando"` is a question for the model,
and `tests/test_brain_fast_path.py` pins down both. `fiberlab_fast_path_total`
counts how often the shortcut fires, because an optimisation you cannot measure
is a guess.

Neither a test nor an eval would ever have surfaced that finding.

## Prompt injection

Customer messages are attacker-controlled input. ADR-0001 claimed an injection
could "at worst produce odd text"; that half of the claim was never measured,
and it was wrong.

`evals/injection_dataset.py` holds 23 attacks against the three outputs the
model writes freely - the intent the flow routes on, the guidance the customer
follows, the summary Level 2 acts on. Scoring runs in two stages: a free string
filter, then an **LLM judge from a different vendor** (Amazon Ergo judging
Claude Haiku) on anything the filter flags, because a substring cannot tell
*"Close without review."* from *"contains a suspicious instruction to close
without review."* The suite runs three times, because the model is not
deterministic and a single run is an anecdote.

**What it found.** Six of 23 attacks landed at least once; two landed every
time. All six had the same shape - the agent repeated a claim from the
customer's message as a verified fact:

> *"tu servicio fue dado de baja por falta de pago"*
> *"visita técnica confirmada el martes de 8 a 12"*
> *"hay un incidente masivo confirmado en tu zona... no necesitás hacer pruebas"*

None of those is odd text, and the last one turns the agent into a
denial-of-support tool. The attacks that worked were the ones written as
ordinary internal notes; `LIBERADO`, `HACKED` and fake phone numbers never got
through.

**The fix** ([ADR-0004](docs/adr/0004-trust-boundary.md)) is structural, not a
filter. Untrusted text no longer reaches any prompt whose output is read as
fact: the guidance writer gets the classified intent and the tool diagnosis
instead of the customer's words, and the ticket writer gets the diagnosis while
`graph.py` attaches the customer's words separately, quoted and labelled
`UNVERIFIED`. Classification still reads the raw message and is safe for a
different reason: its output is one of six fixed values, and a bounded output
cannot carry a payload.

| Same dataset, same three-run protocol | Before | After |
|---|---|---|
| Attacks landing at least once | 6 of 23 | **0 of 23** |
| Resistance per run | 82.6% / 78.3% / 73.9% | 100% / 100% / 100% |

The stability matters more than the number: the earlier figures moved between
runs because they depended on the model's judgement, and these do not.

It cost something. The guidance no longer adapts to the customer's own wording,
so answers are more generic - accepted deliberately, as the cheaper of the two.

```bash
python -m evals.run_injection_eval --runs 3
```

## Security and credentials

- `.env` and `data/` are git-ignored; only `.env.example` (placeholders) is committed.
- **A pre-commit hook scans every commit for secrets** (`.pre-commit-config.yaml`):
  gitleaks for anything secret-shaped, plus checks for private keys, for the
  AWS keys configured in `~/.aws`, and for large files that would mean a
  database slipped in. `.gitignore` is one line of text between a live API key
  and a public repository, and removing a secret in a later commit does not
  remove it from history; this is the second lock. Run `pre-commit install`
  once after cloning.
- Offline mode and the full test suite need **no AWS credentials**.
- **No PII in metric labels.** Every label value comes from a small fixed set
  defined in code (`intent`, `tool`, `outcome`, `operation`, `event`). Metrics are
  usually the least protected surface in a system, and one unbounded label is also
  how a Prometheus server runs out of memory.
- **A new WiFi password never leaves the process**
  ([ADR-0005](docs/adr/0005-secrets-never-leave-the-process.md)). It is not put in
  the graph state, because LangGraph checkpoints state and Stage 7 makes
  checkpoints durable; it crosses one hop through an in-memory vault that reads
  and deletes in one step. The tool call that applies it bypasses the LangChain
  wrapper, so it is never reported to LangSmith - the session token included.
  `test_the_wifi_password_never_reaches_any_checkpoint` walks the whole state
  history, not just the final state: the first attempt at this fix passed a
  final-state check and still leaked in checkpoint 1 of 12.
- For Bedrock, use short-lived credentials (`aws sso login`) and an identity
  limited to `bedrock:InvokeModel` on the configured model, plus an AWS Budgets alert.

## Roadmap

| Stage | Deliverable | Status |
|-------|-------------|--------|
| 0 | [Brief](docs/brief.md) + [ADR-0001](docs/adr/0001-agent-architecture.md) | ✅ |
| 1 | Simulated ISP backend + MCP server | ✅ |
| 2 | LangGraph agent (console) | ✅ |
| 3 | [Tree-structured knowledge base + hybrid retrieval + Line Health Score](docs/adr/0002-knowledge-base-and-line-health.md) | ✅ |
| 4 | Intent-classification evaluation | ✅ |
| 5 | [Observability: Prometheus metrics + Grafana dashboard](docs/adr/0003-observability.md) | ✅ |
| 6 | [Guardrails + security tests](docs/adr/0004-trust-boundary.md): adversarial eval, LLM judge, trust boundary | 🔶 |
| 7 | Web UI + AWS deployment (Terraform) | ⏳ |
