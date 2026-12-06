"""Confirm Bedrock credentials, model access and the right model ID.

Run:  python -m fiberlab.agent.check_bedrock          (tests BEDROCK_MODEL_ID through the agent)
      python -m fiberlab.agent.check_bedrock --scan   (finds which models this account can call)
"""

import os
import sys

from dotenv import load_dotenv

# Candidates, cheapest first. "us."/"global." IDs are inference profiles, not base
# model IDs. The agent model should stay at the top of this list: scan() suggests
# CANDIDATES[0] that works, and the agent wants the cheap fast one.
# The non-Anthropic entries at the bottom are judge candidates (evals/judge.py):
# judging a model with itself is biased, so the judge wants a DIFFERENT family.
CANDIDATES = [
    "anthropic.claude-haiku-5-5",
    "us.anthropic.claude-haiku-5-5",
    "global.anthropic.claude-haiku-5-5",
    "us.anthropic.claude-haiku-4-5-20251001-v1:0",
    "global.anthropic.claude-haiku-4-5-20251001-v1:0",
    "anthropic.claude-haiku-4-5-20251001-v1:0",
    "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
    # Amazon Ergo (GA Dec 2026): open-weight reasoning model, another family.
    # Routing prefixes differ per model; the console shows In-Region / Geo / Global
    # for this one, so try the base ID and all three shapes.
    "amazon.ergo-1.0",
    "global.amazon.ergo-1.0",
    "geo-us.amazon.ergo-1.0",
    "us.amazon.ergo-1.0",
]


def scan(region: str) -> None:
    """One short call per candidate. Costs fractions of a cent."""
    import boto3

    client = boto3.client("bedrock-runtime", region_name=region)
    working = []
    for model_id in CANDIDATES:
        try:
            client.converse(
                modelId=model_id,
                messages=[{"role": "user", "content": [{"text": "Reply with OK"}]}],
                # 512, not 5: a reasoning model bills its thinking as output and
                # can refuse a budget too small to think in.
                inferenceConfig={"maxTokens": 512},
            )
            print(f"  OK      {model_id}")
            working.append(model_id)
        except Exception as exc:
            error = getattr(exc, "response", {}).get("Error", {})
            code = error.get("Code", type(exc).__name__)
            # The message is where the actual reason lives: a code alone cannot
            # tell "no access" from "this model rejects these parameters".
            message = error.get("Message", str(exc))[:160]
            print(f"  FAIL    {model_id}  ({code})")
            print(f"            {message}")

    if working:
        print(f"\nUse this in your .env:\n  BEDROCK_MODEL_ID={working[0]}")
        judges = [m for m in working if "anthropic" not in m]
        if judges:
            print(f"  JUDGE_MODEL_ID={judges[0]}      # different family: unbiased judge")
    else:
        print("\nNo model worked. In the AWS console: Bedrock > Model catalog > pick an Anthropic model\n"
              "and complete the 'use case details' form if it asks for it. Then run --scan again.")


def check(model_id: str) -> None:
    from fiberlab.agent.brain import BedrockBrain

    print(f"Testing {model_id} ...")
    try:
        intent = BedrockBrain().classify_intent("Hola, no tengo internet desde esta mañana")
        print(f"OK: Bedrock answered, intent = {intent}")
    except Exception as exc:
        print(f"ERROR: {str(exc)[:300]}")
        print("\nRun with --scan to find which models this account can use.")


def main() -> None:
    load_dotenv()
    region = os.environ.get("AWS_REGION", "us-east-1")
    if "--scan" in sys.argv:
        print(f"Scanning Bedrock models in {region} ...")
        scan(region)
    else:
        check(os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0"))


if __name__ == "__main__":
    main()
