# src/sbsys/__init__.py
"""Delt Python-klient til SBSYS ESDH REST API."""

from sbsys.client import SbsysClient
from sbsys.config import SbsysSettings
from sbsys.errors import (
    SbsysAPIError,
    SbsysAuthError,
    SbsysCertificateError,
    SbsysConflictError,
    SbsysConnectionError,
    SbsysDNSError,
    SbsysEncryptedMailError,
    SbsysError,
    SbsysNotFoundError,
    SbsysRateLimitError,
    SbsysServerError,
    SbsysUnavailableError,
    SbsysValidationError,
)
from sbsys.hooks import CallHook, CallRecord
from sbsys.hosts import BoernOgUnge, SbsysHost
from sbsys.models import (
    ENHEDSTYPER,
    Delforloeb,
    Dokument,
    Erindring,
    Fil,
    Indsats,
    Journalnotat,
    KatalogSti,
    OprettetPerson,
    Part,
    PartType,
    Registrering,
    Sag,
    Sagsbehandler,
    Sagsstatus,
    Tilbudsfelt,
    dokument,
)

__version__ = "0.5.0"

__all__ = [
    "ENHEDSTYPER",
    "BoernOgUnge",
    "CallHook",
    "CallRecord",
    "Delforloeb",
    "Dokument",
    "Erindring",
    "Fil",
    "Indsats",
    "Journalnotat",
    "KatalogSti",
    "OprettetPerson",
    "Part",
    "PartType",
    "Registrering",
    "Sag",
    "Sagsbehandler",
    "Sagsstatus",
    "SbsysAPIError",
    "SbsysAuthError",
    "SbsysCertificateError",
    "SbsysClient",
    "SbsysConflictError",
    "SbsysConnectionError",
    "SbsysDNSError",
    "SbsysEncryptedMailError",
    "SbsysError",
    "SbsysHost",
    "SbsysNotFoundError",
    "SbsysRateLimitError",
    "SbsysServerError",
    "SbsysSettings",
    "SbsysUnavailableError",
    "SbsysValidationError",
    "Tilbudsfelt",
    "__version__",
    "dokument",
]
