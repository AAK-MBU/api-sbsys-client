# api-sbsys-client

Delt Python-klient til **SBSYS** ESDH REST API. Én fælles indgang til søgning,
sager, parter, dokumenter, journalnotater og erindringer, så de enkelte
projekter ikke hver især skal håndtere OAuth2-tokens, PascalCase-JSON og
SBSYS' særheder.

```python
from sbsys import SbsysClient

with SbsysClient.from_env() as sbsys:
    borger = sbsys.parter.hent_person("010101-1234")

    sag = sbsys.sager.opret_fra_skabelon(
        titel="Underretning",
        skabelon_id=332,
        sagsbehandler_id=sbsys.opslag.bruger_id_for_initialer("roboa"),
        part_id=borger.id,
    )

    sbsys.journalnotater.opret(sag.id, "Modtaget", "<p>Underretning modtaget.</p>")

    for sag in sbsys.sager.soeg_paa_cpr("010101-1234", max_antal=10):
        print(sag.nummer, sag.visningstitel)
```

---

## Status

Klienten er under opbygning, og **endpoint-stierne er endnu ikke verificeret**
mod et rigtigt miljø. De er udledt af mønstre og skal rettes ét område ad
gangen. Revider dem mod jeres egen specifikation, før I bygger noget ovenpå:

```bash
uv run python scripts/endpoints.py --check
```

| Område | Status |
| --- | --- |
| Konfiguration, token, TLS, genforsøg, fejlmapning | virker |
| `sager.hent`, `sager.soeg` | verificeret mod testmiljø |
| `sager.opret_fra_skabelon` (titel, skabelon, behandler, part), `saet_status`, `saet_kommentar`, `tilfoej_til_adgangsliste` | brugt i produktion (GO-konverteringen) |
| `parter.find_person`, `opret_person_via_sbsip`, `dokumenter.journaliser`, `opslag.bruger_for_logon`, `afdelinger` | brugt i produktion (GO-konverteringen) |
| `kladder.opret`, `sager.hent_delforloeb` | verificeret mod testmiljø |
| `sager.hent`/`soeg` med `PrimaryPart.PartId`, `Behandler` og `Ansaettelsessted`, `sager.hent_adgangsliste`, `opslag.brugerinformation` (`GET /api/bruger/information`) | svarformer verificeret mod testmiljø 14-12-2026 |
| `opret_fra_skabelon(ansaettelsessted_id, emneplan_nummer, facet)`, `journaliser(delforloeb_id=…)`, `kladder.tilknyt_delforloeb`, `kladder.soeg`, `parter.find_firma`, `opslag.dokumentarter` | står i SBSYS' specifikation, ikke prøvet |
| `bu.indsatser.opret`, `hent_paa_sag`, `find_ens`, `bu.tilbudsfelter.*`, `bu.katalog.foranstaltningskatalog`, `stier`, `tilbud`, `udslagsgivende_forhold` | brugt i produktion (GO-konverteringen) |
| `bu.indsatser.opdater`, `soeg`, `tilfoej_feltvaerdi`, `hent_for_part`, `bu.katalog.paragraffer`, `health` | står i tjenestens specifikation, ikke prøvet |
| `opslag.mig` | svarede 500 i produktion 07-12-2026 — `egen_bruger` går uden om |
| Øvrige ressourcer | stier ikke verificeret |
| Modeller | dækker de felter vi kender; `raw()` er en dump af modellen (modelfelter altid med, ukendte felter bevaret) — brug `request(...)` for SBSYS' præcise svar |

Mangler et endpoint, eller er stien forkert, så brug
[escape hatchen](#endpoints-vi-ikke-har-wrappet-endnu) frem for at vente.

---

## Installation

```bash
uv add "sbsys-client @ git+https://github.com/AAK-MBU/api-sbsys-client.git@v0.5.0"
```

Pin altid et tag. Installation fra `main` betyder, at et andet teams commit kan
brække jeres produktion.

## Konfiguration

Kopiér `.env.example` til `.env`, eller sæt miljøvariablerne direkte.

| Variabel | Påkrævet | Beskrivelse |
| --- | --- | --- |
| `SBSYS_BASE_URL` | ja | Fx `https://webapi.sbsys-test.<kommune>.dk` |
| `SBSYS_TOKEN_URL` | ja¹ | OAuth2 token-endpoint |
| `SBSYS_CLIENT_ID` | ja¹ | |
| `SBSYS_CLIENT_SECRET` | se ² | |
| `SBSYS_USERNAME` | se ² | Servicekonto |
| `SBSYS_PASSWORD` | se ² | |
| `SBSYS_TOKEN` | nej | Fast bearer-token. Springer token-endpointet over (mock, lokal test) |
| `SBSYS_SCOPE` | nej | OAuth2-scope, hvis identitetsudbyderen kræver et |
| `SBSYS_BU_BASE_URL` | nej | Børn og Unge-API'ets vært, uden `/bu_api` (fjernes, hvis det står der) |
| `SBSYS_SBSIP_BASE_URL` | nej | SBSIP-gatewayens vært |
| `SBSYS_TIMEOUT` | nej | Sekunder, standard `30` |
| `SBSYS_MAX_RETRIES` | nej | Standard `3` |
| `SBSYS_VERIFY` | nej | `true`, `false`, `system` eller sti til CA-bundle |
| `SBSYS_RATE_LIMIT` | nej | Maks. kald pr. sekund pr. vært. `0` (standard) = ingen grænse |
| `SBSYS_MAX_CONSECUTIVE_FAILURES` | nej | Stop efter så mange fejlede kald i træk. `0` (standard) = fra |
| `SBSYS_CORRELATION_PREFIX` | nej | Præfiks på korrelations-id'et, standard `sbsys-client` |
| `SBSYS_USER_AGENT` | nej | Standard `sbsys-client` |
| `SBSYS_ENV_FILE` | nej | Absolut sti til `.env` |

¹ Ikke med `SBSYS_TOKEN`.
² Login vælges ud fra hvad der er sat: `USERNAME` + `PASSWORD` giver password grant
(API'et handler som den navngivne servicekonto — det SBSYS' web-API kræver);
kun `CLIENT_SECRET` giver client credentials. Ufuldstændige oplysninger afvises,
når indstillingerne bygges, ikke ved første kald.

### Certifikater

Bruger jeres SBSYS et internt certifikat, fejler kald med
`SbsysCertificateError`, og beskeden siger hvad I skal gøre. Oftest:

```
SBSYS_VERIFY=system
```

Så bruges maskinens eget certifikatlager (via `truststore`), og på en kommunal
pc ligger kommunens rod-CA der i forvejen. Alternativt en sti til CA-kæden:

```
SBSYS_VERIFY=C:\sbsys\kommune-ca.pem
```

`SBSYS_VERIFY=false` slår valideringen fra for al trafik med personoplysninger
i. Brug det højst til en enkelt lokal kørsel, aldrig i `.env` og aldrig i drift.

### Flere miljøer i samme proces

```python
from sbsys import SbsysClient, SbsysSettings

test = SbsysClient(SbsysSettings(base_url=..., token_url=..., ...))
```

---

## Brug

Operationerne er grupperet i ressourcer på klienten.

| Ressource | Metoder |
| --- | --- |
| `sbsys.sager` | `hent`, `soeg`, `soeg_paa_cpr`, `opret_fra_skabelon`, `opdater`, `tilfoej_part`, `saet_status`, `saet_kommentar`, `hent_adgangsliste`, `opdater_adgangsliste`, `tilfoej_til_adgangsliste`, `hent_delforloeb` |
| `sbsys.parter` | `hent_person`, `hent_firma`, `find_person`, `find_firma`, `opret_person_via_sbsip` |
| `sbsys.dokumenter` | `hent`, `hent_paa_sag`, `download`, `download_til`, `upload`, `journaliser` |
| `sbsys.kladder` | `opret`, `soeg`, `tilknyt_delforloeb` |
| `sbsys.journalnotater` | `hent_paa_sag`, `opret` |
| `sbsys.erindringer` | `hent_paa_sag`, `opret` |
| `sbsys.opslag` | `sagsskabeloner`, `sagsskabelon`, `statusser`, `find_brugere`, `bruger_id_for_initialer`, `bruger_for_logon`, `brugerinformation`, `mig`, `egen_bruger`, `afdelinger`, `dokumentarter` |

SBSYS kan kun opdatere en sag ved at erstatte hele sagen. `sager.opdater` henter
derfor sagen, lægger ændringerne ovenpå og sender den hele tilbage med `PUT`. En
ændring, som en anden laver mellem hentningen og `PUT`, bliver overskrevet.

`opslag.bruger_id_for_initialer` matcher initialerne præcist mod brugerens
`LogonId` i SBSYS. `opslag.bruger_for_logon` gør det samme, men normaliserer
først (`DOMÆNE\az12345`, `az12345@…` og `AZ12345` er samme bruger), giver
`None` i stedet for en fejl, og husker svaret.

### Ting SBSYS ikke fortæller jer

- **Status kan ikke sættes ved oprettelse.** Opret sagen, sæt kommentar og
  adgang, og sæt status til sidst med `sager.saet_status` — en lukket status
  kan spærre for ændringer.
- **Adgangslistens `PUT` erstatter hele listen.** Brug
  `sager.tilfoej_til_adgangsliste`, der henter, fletter og kun sender, når der
  er noget nyt. `Brugere` er det SBSYS-klienten kalder *Personer*.
- **Opret aldrig en person med `POST /api/person`** — den hedder så
  "Unavngivet". Brug `parter.opret_person_via_sbsip` (kræver
  `SBSYS_SBSIP_BASE_URL`). Den kan svare med et **nyt CPR-nummer**, hvis
  personen har fået et; se `OprettetPerson.cpr_skiftet`.
- **Dokumenter og kladder har to id'er.** Brug `Registrering.id`
  (registreringen). `DokumentID`/`KladdeID` virker næsten ingen steder.
- **Journalisering kan ikke fortrydes.** Et dokument der stadig er under
  arbejde, skal være en kladde (`kladder.opret`).
- **Krypterede mails kan ikke journaliseres.** De giver
  `SbsysEncryptedMailError`.

Søgninger returnerer en iterator, der henter sider løbende. Stopper du efter tre
resultater, hentes kun første side:

```python
for sag in sbsys.sager.soeg({"SagsTitel": "Underretning"}, max_antal=50):
    ...
```

Alle fejl nedarver fra `SbsysError`, så `httpx` aldrig slipper ud:

```python
from sbsys import SbsysNotFoundError

try:
    sag = sbsys.sager.hent(149)
except SbsysNotFoundError:
    ...
```

Genforsøg sker automatisk ved 429, 5xx og netværksfejl, men kun på idempotente
kald. Oprettelser gentages aldrig — en gentagelse ville give dubletsager. Sender
SBSYS `Retry-After`, venter klienten så længe (højst 120 sekunder) i stedet for
sin egen backoff. Et værtsnavn der ikke kan slås op (`SbsysDNSError`) og et
certifikat der ikke kan verificeres (`SbsysCertificateError`) genforsøges ikke:
svaret bliver det samme, bare et halvt minut senere.

### Korrelations-id og kaldelog

Hvert kald sender headeren `X-Correlation-Id`, fx `sbsys-client-3f9a…`. Alle
forsøg på samme kald har samme id, og det står på fejlen som `request_id`. Giv
SBSYS-driften id'et, så kan de finde kaldet i deres egne logs. Sæt
`SBSYS_CORRELATION_PREFIX` pr. projekt, så de kan se hvis kald det er.

Vil I selv logge kaldene — varighed, status, forsøg — så giv klienten en hook.
Den kaldes én gang pr. forsøg, på alle værter:

```python
from sbsys import CallRecord, SbsysClient


def gem(kald: CallRecord) -> None:
    db.indsaet(
        "api_kald",
        kald.request_id,
        kald.method,
        kald.path,
        kald.status_code,
        kald.duration_ms,
        kald.attempt,
    )


sbsys = SbsysClient.from_env(on_call=gem)
```

En hook der fejler, logges og ignoreres. Den vælter aldrig selve kaldet.

### Hastighed og nedbrud

SBSYS er et driftssystem med sagsbehandlere på. Kører I en batch med flere
workers, så aftal en hastighed med driften og sæt `SBSYS_RATE_LIMIT`.

Er SBSYS nede, fejler hvert kald først efter alle sine genforsøg. En batch der
bare fortsætter, bruger så timer på at fejle ét emne ad gangen. Med
`SBSYS_MAX_CONSECUTIVE_FAILURES=20` rejser klienten `SbsysUnavailableError`,
når 20 kald i træk er fejlet med 5xx, 429 eller netværksfejl. Fang den og stop
batchen. Den er bevidst ikke en `SbsysServerError`, så en `except` der springer
ét fejlet emne over, ikke sluger den. Ethvert svar fra SBSYS — også en 4xx —
nulstiller tælleren.

### Børn og Unge-API'et og SBSIP-gatewayen

To andre værter, der tager samme token. Sæt `SBSYS_BU_BASE_URL` og/eller
`SBSYS_SBSIP_BASE_URL`. SBSIP bruges af `parter.opret_person_via_sbsip`.

Børn og Unge-API'et har sine egne ressourcer på `sbsys.bu`:

| Ressource | Metoder |
| --- | --- |
| `sbsys.bu.indsatser` | `opret`, `hent_paa_sag`, `find_ens`, `hent_for_part`, `opdater`, `soeg`, `tilfoej_feltvaerdi` |
| `sbsys.bu.katalog` | `foranstaltningskatalog`, `stier`, `paragraffer`, `tilbud`, `udslagsgivende_forhold`, `health` |
| `sbsys.bu.tilbudsfelter` | `felttyper`, `felter`, `felt`, `muligheder`, `find_mulighed`, `eksterne_noegler`, `vaerdi` |

```python
sti = next(s for s in sbsys.bu.katalog.stier() if s.tilbud_navn == "Psykolog")
felt = sbsys.bu.tilbudsfelter.felt(sti.tilbud_id, "Visiteret")

sbsys.bu.indsatser.opret(
    sags_id,
    paragraf_id=sti.paragraf_id,
    foranstaltning_id=sti.foranstaltning_id,
    tilbud_id=sti.tilbud_id,
    periode_start=date(2024, 5, 20),
    felt_vaerdier=[sbsys.bu.tilbudsfelter.vaerdi(felt, date(2024, 5, 1))],
)
```

Det SBSYS ikke fortæller jer her:

- **Tilbudsfelter sendes i oprettelsen.** Et obligatorisk felt kan ikke
  udfyldes bagefter — oprettelsen afvises.
- **Find felterne på navn.** Id'erne er forskellige i test og produktion, og
  kun aktive felter af aktive typer tæller (en deaktiveret type ligger der
  stadig).
- **Et listefelt tager valgmulighedens id**, aldrig tekst. Fri tekst giver
  HTTP 500.
- **`GET /bu_api/sag_foranstaltning/{id}` er ikke "hent én indsats"**, men alle
  indsatser for en *part*. Brug `hent_paa_sag`.
- **Health ligger under `/api/health`**, ikke `/bu_api/`.
- **Opret gentages aldrig.** Efter en timeout: `find_ens` før et nyt forsøg.

Rå kald virker stadig, for alt der ikke er pakket ind:

```python
svar = sbsys.sbsip.response("PUT", "/resources/person/sbsys", json=..., accept=(404, 406))
```

Hver vært har sin egen forbindelsespulje, hastighedsgrænse og fejltæller.

### Endpoints vi ikke har wrappet endnu

```python
kladder = sbsys.request("GET", f"/api/sag/{sags_id}/kladder")

# En 404 der er et svar, ikke en fejl:
traef = sbsys.request("POST", "/api/person/search", json=..., accept=(404,))
```

Understøttet og forventet brug. Sig til bagefter, så promoverer vi endpointet
til en rigtig metode med modeller og tests.

---

## Test i jeres eget projekt

Brug den medfølgende fake i stedet for at mocke pakken:

```python
from sbsys.testing import FakeSbsysClient


def test_min_proces():
    sbsys = FakeSbsysClient(sager={1: {"Id": 1, "SagsTitel": "Test"}})
    min_proces(sbsys)
    assert sbsys.journalnotater.oprettede
```

Fake'en dækker sager (status, kommentar, adgangsliste, delforløb), parter
(også SBSIP, med `nye_cpr` til at simulere et nyt CPR-nummer), journalisering
(`krypterede_filnavne` simulerer en krypteret mail), kladder, journalnotater,
brugeropslag, og på `bu` indsatser, tilbudsfelter og katalogets stier. Hver
del registrerer hvad den fik (`oprettede`, `journaliserede`, `statusser` …),
så testen kan spørge bagefter:

```python
sbsys = FakeSbsysClient(
    personer={"010101-1234": {"Id": 8, "CprNummer": "010101-1234"}},
    brugere={"az12345": 7},
)
min_proces(sbsys)
assert sbsys.sager.statusser == [(1, 9, None)]
```

Rå kald og alt andet rejser `NotImplementedError` frem for at returnere noget
forkert — udvid den, eller brug `respx` i den test.

## Hjælpere

| Modul | Indhold |
| --- | --- |
| `sbsys.tekst` | `normaliser_cpr`, `cifre`, `normaliser_logon`, `find_az`, `az_identer`, `uden_parentes`, `samme_navn` |
| `sbsys.logning` | `masker` (CPR, CVR, e-mail, tokens) og `MaskerendeFilter` til logging-handlers |

Sammenlign CPR-numre, logins og navne gennem dem i stedet for som rå tekst:
de kommer fra andre systemer i flere stavemåder.

---

## Arkitektur

```
sbsys/
├── client.py       # SbsysClient — det eneste offentlige indgangspunkt
├── config.py       # SbsysSettings
├── errors.py       # exception-hierarki
├── hooks.py        # CallRecord til on_call
├── tekst.py        # CPR, login, AZ-ident og navne
├── logning.py      # maskering og logfilter
├── hosts.py        # SbsysHost og BoernOgUnge: de andre værter
├── _transport/     # httpx, OAuth2, retry, throttling, fejlmapning, maskering  (internt)
├── models/         # Pydantic-modeller, PascalCase-aliaser
│   └── generated/  # autogenereret fra OpenAPI — rør ikke
├── resources/      # ét modul pr. domæneområde (sager, parter, dokumenter, kladder, …)
└── testing/        # FakeSbsysClient til forbrugernes tests
```

Afhængigheder peger kun nedad: ressourcer kender modeller og transport,
transport kender intet til domænet.

**Klienten indeholder ikke forretningslogik.** "Opret sag, tilføj part,
journalisér kvittering, sæt erindring" er et arbejdsgangsflow og hører til i
det projekt, der ejer processen — ellers kan pakken ikke genbruges på tværs.

Metodenavnene er danske, fordi `sag`, `journalnotat` og `erindring` ikke har
gode engelske ækvivalenter og er de ord, SBSYS og sagsbehandlerne bruger.
Dokumentationen i koden er engelsk.

---

## Udvikling

```bash
uv sync --dev
uv run pytest                    # unit-tests, ingen credentials nødvendige
uv run pytest -m integration     # mod testmiljø, kræver .env
uv run ruff check . && uv run ruff format .
uv run mypy
```

Integrationstests er slået fra som standard. Kontrakttestene fanger, at SBSYS
har ændret svarformat, før produktionen gør det — kør dem gerne natligt.

### Værktøjer

| Kommando | Formål |
| --- | --- |
| `python scripts/endpoints.py --check` | Revider alle stier i `resources/` mod specifikationen |
| `python scripts/endpoints.py --check --bu --spec bu.json` | Det samme for `resources/bu/` mod Børn og Unge-API'ets specifikation |
| `python scripts/endpoints.py sag` | Slå rigtige stier op, filtreret |
| `python scripts/spec.py modeller sag` | Find modeller; `felter`, `paakraevet`, `felt <navn>`, `soegemodeller` |
| `python scripts/kald.py GET /api/sag/149` | Ét råt kald gennem klienten: status, korrelations-id, tid og (maskeret) svar |
| `python scripts/generate_models.py --list` | Hvilke API-versioner udstiller instansen |
| `python scripts/generate_models.py default` | Generér modeller for én version |

Alle scripts læser `.env` som klienten. `endpoints.py`, `spec.py` og
`generate_models.py` importerer bevidst ikke `sbsys`, så de virker, også når
pakken er i stykker. `kald.py` går gennem klienten, så token, TLS og
korrelations-id er som i jeres projekter.

`kald.py` sender kun `GET` uden videre. Alt andet kan ændre data — og `.env`
kan pege på produktion — så det kræver `--ja`. Svaret maskeres (CPR, CVR,
e-mail), medmindre `--umasket` gives.

### Modelgenerering

SBSYS udstiller ét dokument pr. API-version under `{base_url}/docs/{version}` —
`default` og `v1` til `v31`. Scriptet opdager, hvilke der findes:

```bash
uv run python scripts/generate_models.py --list      # inventar
uv run python scripts/generate_models.py             # alle fundne
uv run python scripts/generate_models.py default     # kun denne
uv run python scripts/generate_models.py default --dump specs\   # gem dokumentet
```

Tre dokumentformer håndteres automatisk:

| Form | Hvad der sker |
| --- | --- |
| Swagger 2.0 (`definitions`) | Kun `definitions` læses som JSON Schema. Giver de pæneste navne: `SagDto`. |
| OpenAPI 3 (`components/schemas`) | Læses direkte. |
| OpenAPI 3 med inline modeller | Læses med `--openapi-scopes`. Navngivning bliver maskinel. |

Output lander i `src/sbsys/models/generated/` som enten `<version>.py` eller
`<version>/`, hvis definitionsnavnene indeholder punktummer — SBSYS bruger
navne som `Dto.Sag.SagDto`, der bliver til et modulhierarki:

```python
from sbsys.models.generated.default.Dto.Sag import SagDto
```

Mappen er ekskluderet fra ruff, mypy og coverage, og genereret kode formateres
med generatorens indbyggede formatter, så projektets egne lint-regler ikke
håndhæves på maskingenereret kode.

**Brug ikke de genererede typer direkte i jeres projekter.** De skifter navn og
form med specifikationen, og navngivningen er maskinel — `CPRnummer` bliver til
`cp_rnummer`. De er opslagsværk, når vi bygger de kuraterede modeller i
`sbsys/models/`.

---

## Sikkerhed og persondata

- CPR-numre, tokens og kodeord maskeres før logning (`_transport/redact.py`).
  Al logning i pakken går gennem den funktion.
- Brug `sbsys.logning.masker` på det I selv sender ud af processen, og sæt
  `MaskerendeFilter` på de handlers, der skriver til delte logs. Den tager
  også CVR-numre og e-mailadresser.
- `SbsysAPIError.body` kan indeholde personoplysninger fra det afviste request.
  Log den kun til fejlsøgning, ikke til et delt logindeks.
- Hemmeligheder i `SbsysSettings` er `SecretStr` og maskeres i tracebacks.
- Journalnotater renderes som HTML. Escape alt, I interpolerer ind i dem.

## Versionering

SemVer. `SbsysClient`, ressourcemetoder og modeller er offentligt API. Alt
under `_transport/` er internt og kan ændre sig i en patch-udgivelse.