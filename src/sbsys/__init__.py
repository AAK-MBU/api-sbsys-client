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
    Dokument,
    Erindring,
    Fil,
    Journalnotat,
    Part,
    PartType,
    Sag,
    Sagsbehandler,
    Sagsstatus,
    dokument,
)

__version__ = "0.2.0"

__all__ = [
    "CallHook",
    "CallRecord",
    "Dokument",
    "Erindring",
    "Fil",
    "Journalnotat",
    "Part",
    "PartType",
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
