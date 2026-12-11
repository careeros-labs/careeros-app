"""How good is the free local model at tailoring? Run by hand after installing a model:

    CAREEROS_LOCAL_AI_MODEL=qwen3.5:9b make local-ai-quality     (CASES=10 by default)

It sends made-up resumes (the NFR-11 fabrication set, never real data) and one fixed job through
the same draft call the app uses, then through the same code gate. It prints:
- valid answers: how often the model gave usable JSON (after the one retry)
- kept: edits that passed the gate / all edits the model proposed (higher = more truthful)
- refused: edits the gate blocked as invented (lower = better model; the gate protects either way)
- hits: runs where the model wrote the one rewrite the job really asks for (Airflow bullet)
Compare the numbers with a Claude run (same script, CAREEROS_AI_PROVIDER=anthropic is not wired
here on purpose: Claude's numbers come from the app's own tests). Not part of `make check`.
"""

import asyncio
import os
import sys

from careeros_api.settings import Settings
from careeros_api.tailor import drafting
from careeros_api.tailor.ai import AiFailedError
from careeros_api.tailor.local_ai import LocalModel, reachable
from tests.eval.fabrication import generated

JOB = ("Data Engineer", "We need a data engineer who builds Airflow pipelines and writes SQL.")


async def main(count: int) -> int:
    settings = Settings()
    if not await reachable(settings.local_ai_url):
        print(f"No model server at {settings.local_ai_url}. Start Ollama first.")  # noqa: T201
        return 2
    model = LocalModel(settings.local_ai_url, settings.local_ai_model)
    valid = proposed = kept = refused = hits = 0
    for case in generated()[:count]:
        lines = case["lines"]
        call = drafting.draft_call("local", "honest", JOB[0], JOB[1], lines)
        try:
            edits = drafting.parse_draft(await model.ask(call))
        except AiFailedError as exc:
            print(f"{case['name']}: {exc.code}")  # noqa: T201
            continue
        valid += 1
        good, bad = drafting.code_check(edits, lines)
        proposed += len(edits)
        kept += len(good)
        refused += bad
        hits += any("airflow" in e.text.lower() for e in good)
    print(f"model: {settings.local_ai_model}, resumes: {count}")  # noqa: T201
    print(f"valid answers: {valid}/{count}")  # noqa: T201
    print(f"kept: {kept}/{proposed}   refused as invented: {refused}")  # noqa: T201
    print(f"hits (wrote the wanted Airflow line): {hits}/{valid}")  # noqa: T201
    return 0 if valid == count else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(int(os.environ.get("CASES", "10")))))
