# scripts/kald.py
"""Make one raw call to SBSYS through the client, and show what came back.

    uv run python scripts/kald.py GET /api/sag/149
    uv run python scripts/kald.py GET /bu_api/sag/149/sag_foranstaltninger --vaert bu
    uv run python scripts/kald.py POST /api/sag/search --json '{"Titel": "Test"}' --ja

For finding out what an endpoint actually does before wrapping it: status,
correlation id, duration and body, also for a ``4xx`` — SBSYS usually puts
the only useful explanation of a ``400`` in the body.

Runs through the real client, so token, TLS, rate limit and correlation id
are exactly as in your projects.

**Only GET runs without asking.** Anything else can change data — and the
environment in ``.env`` may well be production. Add ``--ja`` to send it.

The body is masked (CPR, CVR, e-mail) unless ``--umasket`` is given. Do not
paste unmasked output anywhere shared.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from typing import Any

from sbsys import CallRecord, SbsysClient, SbsysError, SbsysHost
from sbsys.logning import masker

_ALLE = tuple(range(100, 600))


def main() -> None:
    """Send the call and print the answer.

    Raises:
        SystemExit: On a refused write, bad JSON, or a call that got no answer.
    """
    parser = argparse.ArgumentParser(description="One raw call to SBSYS.")
    parser.add_argument("metode", help="GET, POST, PUT, DELETE ...")
    parser.add_argument("sti", help="Path, e.g. /api/sag/149")
    parser.add_argument("--json", help="Request body as JSON text.")
    parser.add_argument("--vaert", choices=("web", "bu", "sbsip"), default="web")
    parser.add_argument("--ja", action="store_true", help="Send a call that is not a GET.")
    parser.add_argument("--umasket", action="store_true", help="Do not mask the body.")
    args = parser.parse_args()

    metode = args.metode.upper()
    if metode != "GET" and not args.ja:
        raise SystemExit(
            f"{metode} can change data, and .env may point at production. Add --ja to send it."
        )
    krop: Any = None
    if args.json:
        try:
            krop = json.loads(args.json)
        except ValueError as exc:
            raise SystemExit(f"--json is not valid JSON: {exc}") from exc

    kald: list[CallRecord] = []
    with SbsysClient.from_env(on_call=kald.append) as sbsys:
        vaert: SbsysHost | None = None
        if args.vaert == "bu":
            vaert = sbsys.bu
        elif args.vaert == "sbsip":
            vaert = sbsys.sbsip
        kwargs: dict[str, Any] = {"accept": _ALLE, "retry": False}
        if krop is not None:
            kwargs["json"] = krop
        try:
            kilde = sbsys if vaert is None else vaert
            svar = kilde.response(metode, args.sti, **kwargs)
        except SbsysError as exc:
            raise SystemExit(f"No answer: {exc}") from exc

    sidste = kald[-1] if kald else None
    print(f"HTTP {svar.status_code}", file=sys.stderr)  # noqa: T201
    if sidste:
        print(f"correlation id {sidste.request_id}, {sidste.duration_ms} ms", file=sys.stderr)  # noqa: T201
    tekst = svar.text
    if "json" in svar.headers.get("content-type", ""):
        with contextlib.suppress(ValueError):
            tekst = json.dumps(svar.json(), indent=2, ensure_ascii=False)
    print(tekst if args.umasket else masker(tekst))  # noqa: T201


if __name__ == "__main__":
    main()
