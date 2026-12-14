"""The spec lookup script's pure functions."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from spec import _type, find_skema, rolle, skemaer

DOKUMENT = {
    "definitions": {
        "Dto.Sag.CreateSagFromSkabelonDto": {
            "required": ["SagsTitel"],
            "properties": {
                "SagsTitel": {"type": "string"},
                "Parts": {"type": "array", "items": {"$ref": "#/definitions/PartDto"}},
            },
        },
        "SagSearchQueryV29": {"properties": {"Titel": {"type": "string"}}},
    }
}


def test_skemaer_swagger_og_openapi():
    """Swagger 2.0 and OpenAPI 3 both give their models."""
    assert set(skemaer(DOKUMENT)) == set(DOKUMENT["definitions"])
    assert skemaer({"components": {"schemas": {"A": {}}}}) == {"A": {}}


def test_find_skema_paa_kort_navn():
    """The last part of a dotted name is enough."""
    fundet = find_skema(DOKUMENT, "createsagfromskabelondto")
    assert fundet is not None
    navn, skema = fundet
    assert navn == "Dto.Sag.CreateSagFromSkabelonDto"
    assert skema["required"] == ["SagsTitel"]


def test_rolle_og_type():
    """Search and write models are told apart; types read compactly."""
    assert rolle("SagSearchQueryV29") == "search"
    assert rolle("CreateSagFromSkabelonDto") == "write"
    assert rolle("SagDto") == "read"
    assert _type({"type": "array", "items": {"$ref": "#/definitions/PartDto"}}) == "array<PartDto>"
