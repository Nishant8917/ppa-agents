"""One tiny model call to prove model access works on this machine.

    python -m ppa.llm.selftest                 (uses LLM_PROVIDER from local/.env; default claude_code)
    python -m ppa.llm.selftest --provider anthropic

Windows (Command Prompt):  .venv\\Scripts\\python.exe -m ppa.llm.selftest
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from pydantic import BaseModel

from ppa import config
from ppa.llm.provider import LLMError, LLMRequest, PolicyDenied, get_client


class Ping(BaseModel):
    ok: bool
    echo: str


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ppa.llm.selftest")
    ap.add_argument("--provider", default=None)
    ap.add_argument("--model", default=None, help="alias or model id; default = mapping model")
    args = ap.parse_args(argv)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cwd = config.DATA_DIR / "runs" / "_selftest" / ts / "llm"
    try:
        client = get_client(args.provider)
    except LLMError as exc:
        print(f"FAIL  provider setup: {exc}")
        return 2
    print("provider:", client.provider.describe())
    req = LLMRequest(agent="selftest", purpose="ping", role="mapping", model=args.model, cwd=cwd,
                     system_prompt="You are a connectivity check. Follow the user's instruction exactly.",
                     user_content='Return ok=true and echo="PPA selftest".', schema=Ping,
                     max_budget_usd=0.25)
    try:
        res = client.complete(req)
    except PolicyDenied as exc:
        print(f"FAIL  blocked by policy (not retried): {exc}")
        return 3
    except LLMError as exc:
        print(f"FAIL  {exc}")
        return 1
    r = res.raw
    print(f"OK    reply={res.data.model_dump()}  attempts={res.attempts}")
    print(f"      model={r.model or '?'}  cost=${(r.cost_usd or 0):.4f}  latency={r.duration_ms} ms  "
          f"tokens in/out={r.input_tokens}/{r.output_tokens}  cache_read={r.cache_read_tokens}")
    print(f"      call folder: {cwd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
