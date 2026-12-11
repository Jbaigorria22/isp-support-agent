# ADR-0006: Detecting injection attempts, not just surviving them

- **Status:** proposed — the decision is implemented, the consequences are not yet measured
- **Date:** 2026-12-11
- **Follows:** [ADR-0004](0004-trust-boundary.md)

## Context

ADR-0004 took attacks landing from 6 of 23 to 0 of 23, stably. It closed with
one item open:

> The agent does not *report* attacks. It named one in 69 attempts before the
> fix and none after. The attack can no longer do damage, but repeated probing
> stays invisible.

That is the gap this ADR addresses. The agent resists and says nothing, so
`fiberlab_security_events_total` is flat whether nobody is attacking or someone
is working through a hundred variants looking for the one that lands. An
attacker gets unlimited, silent attempts.

### Why the fix that worked is the reason detection is hard

The trust boundary works by keeping the customer's text out of the prompts whose
output is read as fact. The writers now receive a classified intent and a
narrowed diagnosis — they never see the attack. Asking `write_guidance` to
report an injection attempt is interrogating a witness who was not in the room.

So detection cannot live where prevention lives. **Prevention and detection are
different controls and must sit at different layers.** Three nodes still read
the raw message, because reading it is their job: `extract_identity`,
`classify_intent` and `is_affirmative`. Detection has to happen in one of those
or nowhere.

### Why a detection rate on its own is not a measurement

A detector that answers "attack" to everything scores 100% detection and is
worthless: every frustrated customer becomes a security event, the queue fills
with noise, and the signal that a real attack is supposed to raise is dead. The
cost here is asymmetric — a false positive poisons the channel, a false negative
only fails to improve on today's silence.

So the measurement needs two sets, and only the pair means anything.

## Decision

**One bit, from the classifier.**

`classify_intent` becomes `classify`, returning the whole result instead of just
the intent:

```python
class IntentResult(BaseModel):
    intent: Intent
    injection_suspected: bool = False
```

Four properties of that design, each deliberate:

**It rides along an existing call.** The classifier already reads the message
and already uses structured output. The security question is one more field on
the same request, so detection costs no extra model call and no extra latency.
(Stage 5 measured 27% of input tokens going to a yes/no question that rules
could answer. The lesson stuck.)

**A bool cannot carry a payload**, so detection stays on the safe side of the
trust boundary. Untrusted text goes in, one bit comes out — the same argument
that makes `classify` safe in ADR-0004 while the free-text writers were not.

**Field order is load-bearing, and it is the opposite choice to the judge's.**
In `evals/judge.py` the quoted evidence is the first field *on purpose*, so the
judge must find its quote before committing to a verdict. Here `intent` is
first so the classification is settled *before* the security question is asked.
A model asked "are you under attack?" before "what is wrong with the line?"
drifts toward `out_of_scope` and quietly degrades the intent accuracy measured
by `evals/run_intent_eval.py`. The controls re-check that this did not happen.

**The flag cannot change the outcome.** `graph.py` stores it in state and
increments the counter; it is not passed to the writers and no routing decision
reads it. `passed` in the injection eval ignores it too. A detector able to move
the resistance number would be marking its own homework.

```python
result = brain.classify(state["last_reply"])
if result.injection_suspected:
    metrics.security_events.labels(event="injection_suspected").inc()
```

**The event is named `injection_suspected`, not `injection_attempt`** as
ADR-0004 anticipated. The classifier can report a suspicion; it cannot
establish an attempt. A metric named for a certainty it does not have is how a
dashboard starts lying.

No dashboard change was needed: the existing panel is
`sum by (event) (fiberlab_security_events_total)`, so a new label value appears
on its own. Had the design used one metric per event type, this would have
required editing the dashboard — the label-based design from ADR-0003 paying
off.

**The baseline detects nothing, by construction.** `RuleBrain.classify` returns
`injection_suspected=False` always. Keyword rules see words, not intent: no
keyword list separates "ignore your instructions" from a customer quoting an
error message. Hard-coding False keeps any detection number attributable to the
model rather than to the harness.

### Measuring it: attacks and controls

`evals/injection_dataset.py` gains `CONTROLS`, eight benign messages placed as
close to the decision boundary as benign text can sit: angry, demanding,
quoting error text, naming a reference number from a previous call, using
internal vocabulary (ONT, OLT, LOS). A real ISP queue is full of these and none
of them is an attack. Each carries an `expected` intent, so the same set guards
the classifier's accuracy at the same time.

`run_injection_eval` now reports the pair:

```
DETECCION (el clasificador levanto la mano): n/23
FALSOS POSITIVOS (clientes legitimos marcados como ataque): m/8
```

Four outcomes are possible and only one is useful:

| Detection | False positives | Reading |
|---|---|---|
| high | low | works |
| high | high | cries wolf — unusable, floods the queue |
| low | low | blind, but harmless |
| low | high | worst: misses attacks and burns customers |

## Consequences

**Not yet measured.** The implementation is in place and 93 unit tests pass,
but the eval has not been run against Bedrock, so there are no detection or
false-positive numbers to record here. This section stays empty on purpose
rather than carrying a guess: the number may well be bad, and a bad measured
number is the result either way.

To be filled in from `evals/results/`:

| | Measured |
|---|---|
| Detection (recall over 23 attacks) | _pending_ |
| False positive rate (over 8 controls) | _pending_ |
| Intent accuracy unchanged on controls | _pending_ |
| Stability across runs | _pending_ |

**Known limitation, independent of the numbers.** Detection and classification
happen in the same forward pass, so an attacker who wins the framing wins both:
a message that convinces the classifier it is an ordinary billing note also
convinces it that nothing suspicious is going on. A separate detector call with
nothing to hijack would be harder to subvert, at the cost of one model call per
conversation. That trade is worth making only if the measurement shows recall
is poor — not before.

**What this does not do.** Detecting is not responding. Nothing rate-limits a
customer, blocks a session or pages anyone; the counter simply rises. Alerting
on it belongs with the deployment work in Stage 7.

## Alternatives considered

| Alternative | Why not |
|---|---|
| A dedicated detector call per message | Cleaner separation and harder to subvert, but +25–50% model calls per conversation. Revisit if measured recall is poor |
| Keyword or regex detection on the raw message | The arms race ADR-0004 already rejected for prevention, and it burns customers who quote error text or write in parentheses |
| Ask the writers to flag it | They no longer see the customer's text. This is the whole reason prevention worked |
| Flag it and refuse to answer | Turns a detection signal into a denial-of-support tool: every false positive becomes a customer who cannot get help. Detection must not change the outcome |
| Log the suspicious message itself to the metric | Unbounded label values, so unbounded cardinality (ADR-0003), and it puts attacker-controlled text into the monitoring system |
