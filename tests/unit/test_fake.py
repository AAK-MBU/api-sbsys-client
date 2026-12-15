# tests/unit/test_fake.py
"""The fake must behave like the real client for what it covers."""

from __future__ import annotations

import pytest

from sbsys import SbsysNotFoundError
from sbsys.testing import FakeSbsysClient


def test_hent_kendt_sag():
    """A seeded case can be fetched from the fake."""
    sbsys = FakeSbsysClient(sager={1: {"Id": 1, "SagsTitel": "Test"}})
    assert sbsys.sager.hent(1).visningstitel == "Test"


def test_ukendt_sag_giver_samme_fejl_som_rigtig_klient():
    """An unseeded case raises the same error the real client would."""
    sbsys = FakeSbsysClient()
    with pytest.raises(SbsysNotFoundError):
        sbsys.sager.hent(99)


def test_oprettelse_registreres():
    """A case created through the fake is recorded for assertion."""
    sbsys = FakeSbsysClient()
    sag = sbsys.sager.opret_fra_skabelon(
        titel="Ny sag", skabelon_id=1, sagsbehandler_id=2, part_id=3
    )
    assert sag.visningstitel == "Ny sag"
    assert len(sbsys.sager.oprettede) == 1


def test_fake_daekker_sagsflowet():
    """Status, comment and access list behave like the real client."""
    sbsys = FakeSbsysClient(sager={1: {"Id": 1, "SagsTitel": "T"}})

    assert sbsys.sager.saet_kommentar(1, "GO 1") is True
    assert sbsys.sager.saet_kommentar(1, " GO  1") is False
    sbsys.sager.saet_status(1, 9, "lukket")
    assert sbsys.sager.tilfoej_til_adgangsliste(1, [5, 5, 6]) == [5, 6]
    assert sbsys.sager.tilfoej_til_adgangsliste(1, [5]) == []

    assert sbsys.sager.statusser == [(1, 9, "lukket")]
    assert sbsys.sager.hent(1).kommentar == "GO 1"


def test_fake_parter_og_sbsip_med_nyt_cpr():
    """A seeded new CPR number comes back flagged, and the person is then findable."""
    sbsys = FakeSbsysClient(nye_cpr={"010101-1234": "010101-9999"})

    assert sbsys.parter.find_person("0101011234") is None
    person = sbsys.parter.opret_person_via_sbsip("010101-1234", afsender="test")

    assert person.cpr_skiftet and person.cpr_nummer == "010101-9999"
    ny, gammel = sbsys.parter.find_person("010101-9999"), sbsys.parter.find_person("010101-1234")
    assert ny is not None and gammel is not None
    assert ny.id == gammel.id == person.part_id


def test_fake_journalisering_og_krypteret_mail():
    """Uploads are recorded; a seeded encrypted mail is refused like in SBSYS."""
    from sbsys import SbsysEncryptedMailError

    sbsys = FakeSbsysClient(krypterede_filnavne={"hemmelig.msg"})

    reg = sbsys.dokumenter.journaliser(1, b"x", navn="N", filnavn="n.pdf", dokumentart_id=3)
    with pytest.raises(SbsysEncryptedMailError):
        sbsys.dokumenter.journaliser(1, b"x", navn="M", filnavn="hemmelig.msg")

    [upload] = sbsys.dokumenter.journaliserede
    assert (upload.id, upload.filnavn, upload.metadata) == (reg.id, "n.pdf", {"dokumentart_id": 3})


def test_fake_opslag_normaliserer():
    """Logins are normalised as in the real client."""
    sbsys = FakeSbsysClient(brugere={"az12345": 7}, egen_bruger_id=99)

    bruger = sbsys.opslag.bruger_for_logon("AAK\\AZ12345")
    assert bruger is not None and bruger.id == 7
    assert sbsys.opslag.bruger_for_logon("az00000") is None
    assert sbsys.opslag.egen_bruger().id == 99


def test_fake_brugerinformation():
    """Seeded users answer with their seeded security groups; others are None."""
    sbsys = FakeSbsysClient(brugere={"az12345": 7}, sikkerhedsgrupper={"AZ12345": [11]})

    info = sbsys.opslag.brugerinformation("AAK\\az12345")
    assert info is not None
    assert (info.id, info.sikkerhedsgruppe_ids) == (7, [11])
    assert sbsys.opslag.brugerinformation("az00000") is None


def test_fake_indsatser_og_tilbudsfelter():
    """Indsatser are found again on their natural key; values use the real builder."""
    from datetime import date

    from sbsys import Tilbudsfelt

    felt = Tilbudsfelt(id=100, navn="Timer", vaerdi_type="Decimal")
    sbsys = FakeSbsysClient(tilbudsfelter={3: [felt]})

    fundet = sbsys.bu.tilbudsfelter.felt(3, "timer")
    assert fundet is not None
    vaerdi = sbsys.bu.tilbudsfelter.vaerdi(fundet, "7,5")
    sbsys.bu.indsatser.opret(
        1,
        paragraf_id=1,
        foranstaltning_id=2,
        tilbud_id=3,
        periode_start=date(2024, 5, 20),
        felt_vaerdier=[vaerdi],
    )

    assert vaerdi == {"tilbudFeltId": 100, "vaerdi": "7.5"}
    assert [
        i.id
        for i in sbsys.bu.indsatser.find_ens(
            1, tilbud_id=3, paragraf_id=1, periode_start="2024-05-20"
        )
    ] == [1]
    assert (
        sbsys.bu.indsatser.find_ens(1, tilbud_id=3, paragraf_id=1, periode_start="2024-05-21") == []
    )


def test_fake_raa_kald_afvises():
    """Raw calls on bu raise, like on the client."""
    with pytest.raises(NotImplementedError):
        FakeSbsysClient().bu.request("GET", "/bu_api/x")
