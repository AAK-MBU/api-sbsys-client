"""Information about an SBSYS user, including the security groups they belong to."""

from __future__ import annotations

from pydantic import Field

from sbsys.models._base import SbsysModel


class BrugerInformation(SbsysModel):
    """A user as ``GET /api/bruger/information`` returns them.

    The security groups are what decide which protected cases the user can
    open: a case is open to a user who is on its security set directly, is in
    one of the set's groups, or is the case's caseworker. The ids are the same
    as the ``Sikkerhedsgrupper[].Id`` in a case's access list.

    Attributes:
        id: SBSYS user id.
        uuid: The user's UUID.
        logon_id: The user's login, as SBSYS stores it.
        navn: Full name.
        er_aktiv: Whether the user is active.
        er_system_bruger: Whether this is a system (service) account.
        ansaettelsessted_id: Id of the user's employment unit.
        sikkerhedsgruppe_ids: Ids of the security groups the user is in.
    """

    id: int
    uuid: str | None = None
    logon_id: str | None = None
    navn: str | None = None
    er_aktiv: bool | None = None
    er_system_bruger: bool | None = None
    ansaettelsessted_id: int | None = Field(default=None, alias="AnsaettelsesstedID")
    sikkerhedsgruppe_ids: list[int] = Field(default_factory=list)
