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
from sbsys.hosts import SbsysHost
from sbsys.models import (
    Delforloeb,
    Dokument,
    Erindring,
    Fil,
    Journalnotat,
    OprettetPerson,
    Part,
    PartType,
    Registrering,
    Sag,
    Sagsbehandler,
    Sagsstatus,
    dokument,
)

__version__ = "0.3.0"

__all__ = [
    "CallHook",
    "CallRecord",
    "Delforloeb",
    "Dokument",
    "Erindring",
    "Fil",
    "Journalnotat",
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
    "__version__",
    "dokument",
]
