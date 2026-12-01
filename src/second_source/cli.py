"""Second Source command line: demo, investigate, serve, mcp, export.

Quickstart:
    second-source demo
    second-source investigate http://127.0.0.1:8000 --paths "/notes/**" --out ./reconstructed
    second-source serve          # local engine API for the web workspace
    second-source mcp            # stdio MCP server for coding agents
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__, providers
from .generic.scope import GenericScope
from .generic.service import InvestigationService, default_runs_root


def _print_report(report: dict[str, Any]) -> None:
    print(f"investigation: {report.get('id')}  state={report.get('state')}")
    if report.get("error"):
        print(f"  error: {report['error']}")
    ver = report.get("verification") or {}
    if ver:
        print(f"  held-out verification: {ver.get('score')} "
              f"({ver.get('verdict')}, origin={report.get('origin')})")
    for item in report.get("hypotheses", []):
        print(f"  proven : {item}")
    for item in report.get("unknowns", []):
        print(f"  unknown: {item}")


def _start_demo_server() -> tuple[str, Any]:
    import uvicorn

    from .demo_api import app as demo_app

    config = uvicorn.Config(demo_app, host="127.0.0.1", port=0, log_level="error")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with urllib.request.urlopen(url + "/health", timeout=2) as resp:
                if resp.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    return url, server


def cmd_demo(args: argparse.Namespace) -> int:
    print("Second Source demo: reconstructing the bundled Notes API")
    print("(hidden quirks: trimming, case-insensitive unique titles,")
    print(" priority 1..5 default 3, unknown fields rejected)\n")
    url, server = _start_demo_server()
    try:
        service = InvestigationService()
        scope = GenericScope(name="demo-notes", base_url=url,
                             reset_path="/__reset__")
        created = service.create(scope)
        report = service.run(created["id"], model_patch=args.model_patch,
                             provider=args.provider)
        _print_report(report)
        if report.get("state") != "completed":
            return 1
        exported = service.export_project(created["id"], args.out,
                                          overwrite=True)
        print(f"\nrunnable reconstruction written to: {exported['out_dir']}")
        print("try it:  cd " + args.out +
              " && pip install -r requirements.txt && uvicorn app:app --port 8001")
        print(f"full evidence: {default_runs_root() / created['id']}")
        return 0 if (report.get("verification") or {}).get("failed") == 0 else 2
    finally:
        server.should_exit = True


def cmd_investigate(args: argparse.Namespace) -> int:
    steps = None
    if args.steps:
        steps = json.loads(Path(args.steps).read_text(encoding="utf-8"))
    service = InvestigationService()
    scope = GenericScope(
        name=args.name, base_url=args.url,
        allowed_paths=tuple(args.paths or ["/**"]),
        reset_path=args.reset_path, auth_header_env=args.auth_env,
        allow_remote=args.allow_remote, authorization=args.authorization,
        max_requests=args.max_requests)
    created = service.create(scope)
    print(f"investigation {created['id']} created; probing {args.url} ...")
    report = service.run(created["id"], seed=args.seed,
                         model_patch=args.model_patch,
                         provider=args.provider, custom_steps=steps)
    _print_report(report)
    if report.get("state") == "completed" and args.out:
        exported = service.export_project(created["id"], args.out,
                                          overwrite=args.force)
        print(f"runnable reconstruction: {exported['out_dir']}")
    print(f"evidence: {default_runs_root() / created['id']} "
          "(report.md, spec.json, observations.json)")
    return 0 if report.get("state") == "completed" else 1


def cmd_list(args: argparse.Namespace) -> int:
    rows = InvestigationService().list()
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    for row in rows:
        print(f"{row['id']}  {row.get('state'):<10} {row.get('score') or '-':<8} "
              f"{row.get('target')}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    service = InvestigationService()
    try:
        report = service.get(args.id)
    except FileNotFoundError:
        print(f"no such investigation: {args.id}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_report(report)
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    result = InvestigationService().export_project(
        args.id, args.out, overwrite=args.force)
    print(json.dumps(result, indent=2))
    return 0


def cmd_providers(args: argparse.Namespace) -> int:
    for row in providers.available_providers():
        state = "ready" if row["has_key"] else f"set {row['key_env']}"
        print(f"{row['name']:<10} model={row['model']:<18} {state}")
    print("\nNo key needed for the default NON_AI compiler.")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .generic.http_api import create_app

    print(f"Second Source engine API on http://127.0.0.1:{args.port} "
          "(loopback only)")
    import os as _os
    if not _os.environ.get("SECOND_SOURCE_ENGINE_TOKEN"):
        print("note: no SECOND_SOURCE_ENGINE_TOKEN set - any local "
              "process can drive this engine. Set it to require a "
              "Bearer token.")
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port)
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import main as mcp_main

    return mcp_main()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="second-source",
        description="Rebuild the behavior of an authorized API. "
                    "Prove the match on held-out cases.")
    parser.add_argument("--version", action="version",
                        version=f"second-source {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="60-second end-to-end demo (no key)")
    demo.add_argument("--out", default="second-source-demo")
    demo.add_argument("--model-patch", action="store_true",
                      help="allow one BYOK model patch attempt")
    demo.add_argument("--provider", default=None)
    demo.set_defaults(fn=cmd_demo)

    inv = sub.add_parser("investigate",
                         help="reconstruct an authorized local HTTP API")
    inv.add_argument("url", help="base URL, e.g. http://127.0.0.1:8000")
    inv.add_argument("--name", default="custom-api")
    inv.add_argument("--paths", action="append", metavar="PATTERN",
                     help="allowed path pattern (repeatable); default /**")
    inv.add_argument("--reset-path", default=None,
                     help="POSTed before each scenario to reset state")
    inv.add_argument("--auth-env", default=None, metavar="VAR",
                     help="env var holding the Authorization header value")
    inv.add_argument("--allow-remote", action="store_true",
                     help="allow non-loopback (requires --authorization)")
    inv.add_argument("--authorization", default="",
                     help="recorded statement that you own/are authorized "
                          "to test the remote target")
    inv.add_argument("--max-requests", type=int, default=300)
    inv.add_argument("--seed", type=int, default=7)
    inv.add_argument("--steps", default=None,
                     help="JSON file of custom scenario steps")
    inv.add_argument("--out", default=None,
                     help="also emit the runnable project here")
    inv.add_argument("--force", action="store_true",
                     help="with --out, overwrite existing emitted files")
    inv.add_argument("--model-patch", action="store_true")
    inv.add_argument("--provider", default=None,
                     choices=sorted(providers.PROVIDERS))
    inv.set_defaults(fn=cmd_investigate)

    lst = sub.add_parser("list", help="list investigations")
    lst.add_argument("--json", action="store_true")
    lst.set_defaults(fn=cmd_list)

    show = sub.add_parser("show", help="show one investigation")
    show.add_argument("id")
    show.add_argument("--json", action="store_true")
    show.set_defaults(fn=cmd_show)

    exp = sub.add_parser("export", help="emit the runnable project")
    exp.add_argument("id")
    exp.add_argument("--out", required=True)
    exp.add_argument("--force", action="store_true",
                     help="overwrite existing emitted files in --out")
    exp.set_defaults(fn=cmd_export)

    prov = sub.add_parser("providers", help="BYOK provider readiness")
    prov.set_defaults(fn=cmd_providers)

    serve = sub.add_parser("serve", help="local engine HTTP API (loopback)")
    serve.add_argument("--port", type=int, default=8765)
    serve.set_defaults(fn=cmd_serve)

    mcp = sub.add_parser("mcp", help="stdio MCP server for coding agents")
    mcp.set_defaults(fn=cmd_mcp)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

