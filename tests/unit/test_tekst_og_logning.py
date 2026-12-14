"""Text helpers and log masking."""

from __future__ import annotations

import logging

import pytest

from sbsys.logning import MaskerendeFilter, masker
from sbsys.tekst import az_identer, find_az, normaliser_logon, samme_navn, uden_parentes


@pytest.mark.parametrize(
    ("tekst", "forventet"),
    [
        ("Anne Andersen (AZ12345)", "az12345"),
        ("az123456", "az123456"),
        ("Systemkonto (Inaktiv)", None),
        ("xaz12345", None),
        (None, None),
    ],
)
def test_find_az(tekst, forventet):
    """Five- and six-character idents, as a word of their own."""
    assert find_az(tekst) == forventet


def test_az_identer_finder_alle():
    """Every ident in the text, lower case."""
    assert az_identer("A (az11111), B (AZ22222)") == {"az11111", "az22222"}


@pytest.mark.parametrize("logon", ["AAK\\AZ12345", "az12345@aarhus.dk", " AZ12345 "])
def test_normaliser_logon(logon):
    """Domain, mail suffix and case go."""
    assert normaliser_logon(logon) == "az12345"


def test_uden_parentes_og_samme_navn():
    """A login in brackets after a known name does not make it another name."""
    assert uden_parentes("MBU Systemkonto (svr_rpa_sbsysp01)") == "MBU Systemkonto"
    assert samme_navn("MBU  systemkonto", "MBU Systemkonto (svr_rpa_sbsysp01)")
    assert not samme_navn("", "")
    assert not samme_navn("A", "B")


def test_masker_tager_cpr_cvr_og_email():
    """CPR keeps its birth date; CVR and e-mail go entirely."""
    ud = masker("CPR 010101-1234, CVR 12345678, mail a.b@aarhus.dk, token Bearer abc.def")

    assert "010101-XXXX" in ud
    assert "1234," not in ud
    assert "12345678" not in ud and "<cvr>" in ud
    assert "a.b@aarhus.dk" not in ud and "<email>" in ud
    assert "abc.def" not in ud


def test_masker_none():
    """Nothing in, nothing out."""
    assert masker(None) == ""


def test_filter_maskerer_besked_og_argumenter(caplog):
    """Message and string arguments are masked; the record is kept."""
    logger = logging.getLogger("test.maskering")
    logger.addFilter(MaskerendeFilter())
    with caplog.at_level(logging.INFO, logger="test.maskering"):
        logger.info("Sag for 010101-1234 og %s (%d)", "0202021234", 7)

    [record] = caplog.records
    assert record.getMessage() == "Sag for 010101-XXXX og 020202-XXXX (7)"
