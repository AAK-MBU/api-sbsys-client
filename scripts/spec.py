# scripts/spec.py
"""Look up models and fields in the SBSYS specification.

    uv run python scripts/spec.py modeller sag             # model names containing "sag"
    uv run python scripts/spec.py felter CreateSagFromSkabelonDto
    uv run python scripts/spec.py paakraevet CreateSagFromSkabelonDto
    uv run python scripts/spec.py felt EksternId           # where a field name occurs
    uv run python scripts/spec.py soegemodeller

Use it before guessing a payload. A field you can write but not search on is
useless for finding the object again; ``felt`` shows each occurrence's role
(write, search, read) so you can see both sides at once. SBSYS is not
consistent about case — ``EksternId`` on one model is ``Eksternid`` on the
next — so names are matched case-insensitively.

The Børn og Unge API is a separate service with its own document. Point at it
with ``--base`` (its host, plus any prefix the document lives under) or save
it and pass ``--spec``.

Like the other scripts, this does not import the ``sbsys`` package.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import httpx

from generate_models import Fetcher, _load_env, _verify

_SOEGBAR = re.compile(r"search|soeg|søg|criteria|query", re.IGNORECASE)
_SKRIVBAR = re.compile(r"opret|create|input|update|rediger|post|journaliser", re.IGNORECASE)


def hent_dokument(spec: Path | None, version: str, base: str | None) -> dict[str, Any]:
    """Load the specification, from a file or from the server.

    Args:
        spec: A local file, or ``None`` to fetch.
        version: Document name, e.g. ``default`` or ``v10``.
        base: Host to fetch from instead of ``SBSYS_BASE_URL``.

    Returns:
        The decoded document.

    Raises:
        SystemExit: If the document cannot be loaded or read.
    """
    if spec:
        if not spec.is_file():
            raise SystemExit(f"No such file: {spec}")
        content = spec.read_bytes()
    else:
        values = _load_env()
        if base:
            values["BASE_URL"] = base
        if not values.get("BASE_URL"):
            raise SystemExit("Set SBSYS_BASE_URL, or pass --base or --spec.")
        with httpx.Client(timeout=120.0, verify=_verify(values), follow_redirects=True) as client:
            fetched, note = Fetcher(values, client).hent(version)
        if fetched is None:
            raise SystemExit(f"Could not retrieve document {version!r}: {note}")
        content = fetched
    try:
        document = json.loads(content)
    except ValueError as exc:
        raise SystemExit("The document is not JSON. Save it and inspect it manually.") from exc
    if not isinstance(document, dict):
        raise SystemExit("Unexpected document shape.")
    return document


def skemaer(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The models, whether the document is Swagger 2.0 or OpenAPI 3.

    Args:
        document: The specification.

    Returns:
        Model name → schema.
    """
    if "definitions" in document:
        return dict(document["definitions"] or {})
    return dict((document.get("components") or {}).get("schemas") or {})


def rolle(model: str) -> str:
    """Guess whether a model is written, searched with, or only read.

    Args:
        model: The model's name.

    Returns:
        ``"search"``, ``"write"`` or ``"read"``.
    """
    if _SOEGBAR.search(model):
        return "search"
    if _SKRIVBAR.search(model):
        return "write"
    return "read"


def find_skema(document: dict[str, Any], model: str) -> tuple[str, dict[str, Any]] | None:
    """Find a model by its full name or the last part of a dotted name.

    Args:
        document: The specification.
        model: E.g. ``SagDto`` or ``Dto.Sag.SagDto``.

    Returns:
        The full name and the schema, or ``None``.
    """
    noegle = model.lower()
    for navn, skema in skemaer(document).items():
        if navn.lower() == noegle or navn.lower().endswith(f".{noegle}"):
            return navn, skema
    return None


def _type(beskrivelse: Any) -> str:
    """Describe a property's type in a few characters.

    Args:
        beskrivelse: The property's schema.

    Returns:
        E.g. ``string``, ``integer``, ``array<SagDto>`` or the referenced model.
    """
    if not isinstance(beskrivelse, dict):
        return "?"
    if "$ref" in beskrivelse:
        return str(beskrivelse["$ref"]).rsplit("/", 1)[-1]
    if beskrivelse.get("type") == "array":
        return f"array<{_type(beskrivelse.get('items'))}>"
    return str(beskrivelse.get("type") or "?")


def main() -> None:
    """Run one lookup and print the answer.

    Raises:
        SystemExit: On a missing model or an unreadable document.
    """
    parser = argparse.ArgumentParser(description="Look up SBSYS models and fields.")
    parser.add_argument("--spec", type=Path, help="Read a local file instead of fetching.")
    parser.add_argument("--version", default="default", help="Document to read.")
    parser.add_argument("--base", help="Fetch from this host instead of SBSYS_BASE_URL.")
    under = parser.add_subparsers(dest="kommando", required=True)
    under.add_parser("modeller", help="Model names containing a text.").add_argument("tekst")
    under.add_parser("felter", help="A model's fields and types.").add_argument("model")
    under.add_parser("paakraevet", help="A model's required fields.").add_argument("model")
    under.add_parser("felt", help="Where a field name occurs, and in what role.").add_argument(
        "navn"
    )
    under.add_parser("soegemodeller", help="Models that look like search criteria.")
    args = parser.parse_args()

    document = hent_dokument(args.spec, args.version, args.base)
    alle = skemaer(document)

    if args.kommando == "modeller":
        for navn in sorted(n for n in alle if args.tekst.lower() in n.lower()):
            print(f"{rolle(navn):<7} {navn}")  # noqa: T201
    elif args.kommando == "soegemodeller":
        for navn in sorted(n for n in alle if rolle(n) == "search"):
            print(navn)  # noqa: T201
    elif args.kommando in ("felter", "paakraevet"):
        fundet = find_skema(document, args.model)
        if fundet is None:
            raise SystemExit(f"No model {args.model!r}. Try: spec.py modeller <part of name>")
        navn, skema = fundet
        paakraevede = set(skema.get("required") or [])
        print(navn)  # noqa: T201
        for felt, beskrivelse in sorted((skema.get("properties") or {}).items()):
            if args.kommando == "paakraevet" and felt not in paakraevede:
                continue
            maerke = "*" if felt in paakraevede else " "
            print(f"  {maerke} {felt:<32} {_type(beskrivelse)}")  # noqa: T201
    elif args.kommando == "felt":
        orden = {"write": 0, "search": 1, "read": 2}
        fundne = sorted(
            {
                (rolle(model), model, felt, _type(beskrivelse))
                for model, skema in alle.items()
                for felt, beskrivelse in (skema.get("properties") or {}).items()
                if args.navn.lower() in felt.lower()
            },
            key=lambda r: (orden[r[0]], r[1]),
        )
        for r in fundne:
            print(f"{r[0]:<7} {r[1]:<48} {r[2]:<28} {r[3]}")  # noqa: T201
        print(f"\n{len(fundne)} occurrences")  # noqa: T201


if __name__ == "__main__":
    main()
