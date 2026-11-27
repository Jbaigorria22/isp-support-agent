"""Chat with the FiberLab support agent in the console.

Run:  python -m fiberlab.agent.cli            (Amazon Bedrock)
      python -m fiberlab.agent.cli --offline  (rule-based brain, no AWS needed)

Metrics are exposed on http://localhost:8000/metrics while this runs.
"""

import asyncio
import sys
import time
import uuid

from dotenv import load_dotenv
from langgraph.types import Command

from fiberlab import metrics
from fiberlab.agent.brain import BedrockBrain, RuleBrain
from fiberlab.agent.graph import build_graph
from fiberlab.agent.retrieval import build_retriever
from fiberlab.agent.toolbox import Toolbox


async def chat(offline: bool) -> None:
    brain = RuleBrain() if offline else BedrockBrain()
    async with Toolbox.open() as toolbox:
        graph = build_graph(brain, toolbox, build_retriever(offline))
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}

        started = time.perf_counter()
        result = await graph.ainvoke({}, config)
        while "__interrupt__" in result:
            print(f"\n🤖 FiberLab: {result['__interrupt__'][0].value['say']}")
            reply = input("\n🙂 Vos: ").strip()
            result = await graph.ainvoke(Command(resume=reply), config)

        metrics.record_conversation(result.get("outcome"), time.perf_counter() - started)

        print(f"\n🤖 FiberLab: {result['final_message']}")
        print(f"\n[outcome={result.get('outcome')} ticket={result.get('ticket_id', '-')} "
              f"guides={result.get('guides_used', [])} tools={toolbox.calls}]")

        # The metrics endpoint dies with this process (ADR-0003, known limitation),
        # so hold it open long enough to look at it.
        input(f"\n[Enter para cerrar — métricas en http://localhost:{metrics.METRICS_PORT}/metrics]")


def main() -> None:
    load_dotenv()
    metrics.start_metrics_server()
    print(f"[métricas: http://localhost:{metrics.METRICS_PORT}/metrics]")
    asyncio.run(chat(offline="--offline" in sys.argv))


if __name__ == "__main__":
    main()