"""Entry point: `python -m ppa serve [--host 127.0.0.1] [--port 8000]`.

`python -m ppa run ...` (headless CLI run) is added in Sprint 1 Step 6.
"""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ppa")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="start the web UI")
    s.add_argument("--host", default="127.0.0.1")  # local only by default: client data stays on the laptop
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--reload", action="store_true")
    args = parser.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn
        print(f"PPA Workbench on http://{args.host}:{args.port}  (Ctrl+C to stop)")
        uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
