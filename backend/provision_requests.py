# SPDX-License-Identifier: AGPL-3.0-or-later
"""Request bodies of router_provision (Workspace > Users). Plain str + explicit validation
in the endpoints; no EmailStr -> no email-validator dependency.

T83-S5: ProvisionTenantRequest left with the operator's /tenant endpoint. The Customers tab
carries its own AddCustomerRequest (router_customers) -- notably WITHOUT an owner_password
field, so no caller can seed a password it knows."""
from pydantic import BaseModel, Field


class OwnerProof(BaseModel):
    """T2674: the CALLER's own password and code, read only when the action needs them."""
    own_password: str = Field(default="", max_length=500, repr=False)
    own_code: str = Field(default="", max_length=40, repr=False)


class ProvisionUserRequest(OwnerProof):
    tenant_id: str
    email: str
    password: str = ""          # ignored: account is activated via the invite link
    role: str = "biuro"         # legacy single-role (back-compat); superseded by roles
    roles: list[str] | None = None   # T56 composable roles; falls back to [role]
    name: str = ""
    designer: bool = False      # T63 capability: may design the interface
    developer: bool = False     # T63 capability: code + deploy (dev tenant only)
    lang: str | None = None     # T2559: the inviter's panel language, for the mail


class CloneDatabaseRequest(BaseModel):
    source_app_id: int


class PasswordChangeRequest(OwnerProof):
    new_password: str
    old_password: str = ""   # required for self-change
    email: str = ""          # target for owner-reset; empty => change own
    revoke_tokens: bool = False   # T2703: the account's access tokens end too


# -- per-user management (T13): owner edits role / email / active state --
class UserRoleRequest(OwnerProof):
    email: str               # locator (current email of the target user)
    role: str = ""           # legacy single-role (back-compat); superseded by roles
    roles: list[str] | None = None   # T56 composable roles; falls back to [role]


class UserEmailRequest(OwnerProof):
    email: str               # locator (current email)
    new_email: str


class UserActiveRequest(BaseModel):
    email: str               # locator (current email)
    active: bool


class UserCapabilitiesRequest(OwnerProof):
    email: str                # locator (current email of the target user)
    designer: bool = False    # T63: may design the interface (page/record layouts, sidebar)
    developer: bool = False   # T63: code + deploy + publish (active only in the dev tenant)


class UserNameRequest(BaseModel):
    email: str
    name: str = ""


class UserDeleteRequest(BaseModel):
    email: str


class UserAccessRequest(OwnerProof):
    """New invite link, 2FA reset."""
    email: str
    lang: str | None = None     # T2559: new-invite only, the inviter's panel language
