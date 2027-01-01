import time
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.integrations.providers.base import Provider, ProviderOut, Use
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.providers.vendors import VENDORS
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import actions, batch, codes, from_cc_switch, offers, service, sign_ins, using_resets
from .schemas import (
    AccountBatch,
    AccountBatchResult,
    AccountImport,
    AccountImportResult,
    AccountIn,
    AccountModels,
    AccountOut,
    AccountSettingsIO,
    AccountUpdate,
    ActionIn,
    ActionOut,
    ActionRun,
    CcSwitchFound,
    CcSwitchTake,
    CcSwitchTaken,
    ExistingSignInOut,
    KeyOfferIn,
    KeyOfferOut,
    OtpCode,
    OtpIn,
    ResetUseOut,
    SignInCreate,
    SignInOut,
    SignInPaste,
    VendorOut,
)

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}",
    tags=["accounts"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("accounts.read"))]
User = Annotated[WorkspaceContext, Depends(require_permission("accounts.use"))]
Manager = Annotated[WorkspaceContext, Depends(require_permission("accounts.manage"))]
"""What the workspace has. Routes about one account take ``User``: the service asks whose account it is
(``require_change``)."""


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


Box = Annotated[SecretBox, Depends(_box)]


@router.get("/providers", operation_id="listProviders")
def list_providers(ctx: Reader, session: DB) -> list[ProviderOut]:
    """Everything an account can be made for, and what each of them can do, with the tools somebody added
    to a computer this member may use. One that failed to load is left out; the diagnostics say why."""
    return [p.describe() for p in _providers(session, ctx)]


def _providers(session: Session, ctx: WorkspaceContext) -> list[Provider]:
    return [*registry.all(), *devices.custom_providers(session, ctx)]


@router.get("/vendors", operation_id="listVendors")
def list_vendors(ctx: Reader, session: DB) -> list[VendorOut]:
    """The companies behind the providers, in the order they are shown."""
    found = {p.descriptor.vendor_id for p in _providers(session, ctx)}
    vendors = sorted((v for v in VENDORS.values() if v.id in found), key=lambda v: v.order)
    return [VendorOut(id=v.id, name=v.name, icon=v.icon, region=v.region, order=v.order) for v in vendors]


# ---------------------------------------------------------------- the list


@router.get("/accounts", operation_id="listAccounts")
def list_accounts(ctx: Reader, session: DB, use: Use | None = None) -> list[AccountOut]:
    """One entry per account, with all of its logins. ``use`` keeps those that have a login for it."""
    return service.list_accounts(session, ctx, use=use)


@router.post("/accounts", status_code=status.HTTP_201_CREATED, operation_id="createAccount")
def create_account(data: AccountIn, ctx: Manager, session: DB, box: Box, request: Request) -> AccountOut:
    """Add an API key. It is tried first; one that does not work is refused with the reason."""
    return sign_ins.add_key(session, ctx, data, box, outbound=request.app.state.outbound)


@router.post("/accounts/offer", operation_id="readKeyOffer")
def read_key_offer(data: KeyOfferIn, ctx: Manager, session: DB, box: Box) -> KeyOfferOut:
    """What adding a key from a link would mean. Nothing is kept, and nobody is asked."""
    return offers.read(session, ctx, data, box)


@router.post("/accounts/batch", operation_id="batchAccounts")
def batch_accounts(
    data: AccountBatch, ctx: User, session: DB, box: Box, request: Request
) -> AccountBatchResult:
    """The same change for many accounts. Each stands for itself: what cannot be done is listed."""
    return batch.run(session, ctx, data, box, outbound=request.app.state.outbound)


@router.post("/accounts/import", operation_id="importAccounts")
def import_accounts(data: AccountImport, ctx: Manager, session: DB, box: Box) -> AccountImportResult:
    """Accounts with API keys from pasted text or a CSV. They are tried afterwards, in the background."""
    return batch.import_text(session, ctx, data.text, box)


@router.get("/accounts/cc-switch/{device_id}", operation_id="lookIntoCcSwitch")
def look_into_cc_switch(device_id: uuid.UUID, ctx: Manager, session: DB, box: Box) -> CcSwitchFound:
    """The services with an API key that CC Switch has on a computer of this member. No key is sent."""
    return from_cc_switch.look(session, ctx, device_id, box)


@router.post("/accounts/cc-switch/{device_id}", operation_id="takeFromCcSwitch")
def take_from_cc_switch(
    device_id: uuid.UUID, data: CcSwitchTake, ctx: Manager, session: DB, box: Box
) -> CcSwitchTaken:
    """Add the chosen ones. CC Switch keeps its own as they are."""
    return from_cc_switch.take(session, ctx, device_id, data.rows, box)


@router.get(
    "/accounts/export",
    operation_id="exportAccounts",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "The list, without any secret"}},
)
def export_accounts(ctx: Manager, session: DB) -> Response:
    """The list as a CSV: no keys, no one-time code secrets, no sign-ins."""
    return Response(
        batch.export(session, ctx),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="thingprism-accounts.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/accounts/{account_id}", operation_id="getAccount")
def get_account(account_id: uuid.UUID, ctx: Reader, session: DB) -> AccountOut:
    return service.account_out(session, ctx, service.get(session, ctx, account_id))


@router.get("/accounts/{account_id}/models", operation_id="getAccountModels")
def get_account_models(account_id: uuid.UUID, ctx: Reader, session: DB) -> AccountModels:
    """Whether the service of an API key lists its models, and the names somebody has typed instead."""
    return service.models_of(session, ctx, account_id)


@router.patch("/accounts/{account_id}", operation_id="updateAccount")
def update_account(
    account_id: uuid.UUID, data: AccountUpdate, ctx: User, session: DB, box: Box
) -> AccountOut:
    return service.update(session, ctx, account_id, data, box)


@router.delete("/accounts/{account_id}", status_code=204, operation_id="deleteAccount")
def delete_account(account_id: uuid.UUID, ctx: User, session: DB) -> None:
    """The whole account with all of its logins, here and on its computer. Cannot be undone."""
    service.delete(session, ctx, account_id)


@router.delete("/accounts/{account_id}/login", status_code=204, operation_id="deleteLogin")
def delete_login(account_id: uuid.UUID, ctx: User, session: DB) -> None:
    """Only this login of the account."""
    service.delete_login(session, ctx, account_id)


@router.post("/accounts/{account_id}/refresh", operation_id="refreshAccount")
def refresh_account(account_id: uuid.UUID, ctx: User, session: DB, box: Box, request: Request) -> AccountOut:
    """Read the quota again, or try the API key again. A computer answers in its own time: the new
    numbers are there when ``quota.observed_at`` has changed."""
    row = service.get(session, ctx, account_id)
    batch.refresh(session, ctx, row, box, outbound=request.app.state.outbound)
    return service.account_out(session, ctx, row)


@router.post("/accounts/{account_id}/use-reset", operation_id="useQuotaReset")
def use_quota_reset(account_id: uuid.UUID, ctx: User, session: DB, box: Box) -> ResetUseOut:
    """Fill up the quota at once with one of the resets the vendor has given. It cannot be undone, so ask
    first. Only the owner of the account may. The computer answers in its own time: see ``reset_use``."""
    return using_resets.start(session, ctx, account_id, box)


@router.post("/accounts/{account_id}/wake", operation_id="wakeAccount")
def wake_account(account_id: uuid.UUID, ctx: User, session: DB, model: str | None = None) -> AccountOut:
    """Clear active cooldown(s) immediately so the account or a single model can be tried again."""
    return service.wake(session, ctx, account_id, model=model)


@router.post("/accounts/{account_id}/default", operation_id="setDefaultAccount")
def set_default_account(account_id: uuid.UUID, ctx: Manager, session: DB) -> AccountOut:
    """The one of its provider that is used when nothing else is said."""
    return service.make_default(session, ctx, account_id)


@router.get("/account-settings", operation_id="getAccountSettings")
def get_account_settings(ctx: Reader, session: DB) -> AccountSettingsIO:
    return service.get_settings(session, ctx)


@router.put("/account-settings", operation_id="putAccountSettings")
def put_account_settings(data: AccountSettingsIO, ctx: Manager, session: DB) -> AccountSettingsIO:
    return service.save_settings(session, ctx, data)


# ---------------------------------------------------------------- signing in


@router.post("/sign-ins", status_code=status.HTTP_201_CREATED, operation_id="startSignIn")
def start_sign_in(data: SignInCreate, ctx: User, session: DB, box: Box, request: Request) -> SignInOut:
    """Start signing in. The official program does it, on the chosen computer; ask for the state with
    ``GET /sign-ins/{id}``. Signing an account in again needs ``accounts.use``; a new account, another
    login of one and another API key need ``accounts.manage``."""
    return sign_ins.start(session, ctx, data, box, outbound=request.app.state.outbound)


@router.get("/sign-ins/existing", operation_id="listExistingSignIns")
def list_existing_sign_ins(
    ctx: User, session: DB, device_id: uuid.UUID | None = None
) -> list[ExistingSignInOut]:
    """Sign-ins the official programs already have on this member's computers."""
    return sign_ins.existing(session, ctx, device_id)


@router.get("/sign-ins/{sign_in_id}", operation_id="getSignIn")
def get_sign_in(sign_in_id: uuid.UUID, ctx: User, session: DB) -> SignInOut:
    return sign_ins.read(session, ctx, sign_in_id)


@router.post("/sign-ins/{sign_in_id}/paste", operation_id="pasteSignIn")
def paste_sign_in(sign_in_id: uuid.UUID, data: SignInPaste, ctx: User, session: DB) -> SignInOut:
    """The address or code the official page showed after signing in somewhere else."""
    return sign_ins.paste(session, ctx, sign_in_id, data.text)


@router.delete("/sign-ins/{sign_in_id}", status_code=204, operation_id="cancelSignIn")
def cancel_sign_in(sign_in_id: uuid.UUID, ctx: User, session: DB) -> None:
    """Give up. An account that was only made for this sign-in is removed with it."""
    sign_ins.cancel(session, ctx, sign_in_id)


# ---------------------------------------------------------------- one-time codes


@router.put("/accounts/{account_id}/otp", operation_id="saveOtp")
def save_otp(account_id: uuid.UUID, data: OtpIn, ctx: User, session: DB, box: Box) -> AccountOut:
    return codes.save(session, ctx, account_id, data.secret, box)


@router.delete("/accounts/{account_id}/otp", operation_id="deleteOtp")
def delete_otp(account_id: uuid.UUID, ctx: User, session: DB) -> AccountOut:
    return codes.remove(session, ctx, account_id)


@router.post("/accounts/{account_id}/otp/code", operation_id="readOtpCode")
def read_otp_code(account_id: uuid.UUID, ctx: User, session: DB, box: Box, response: Response) -> OtpCode:
    """The code of this moment. The secret itself is never returned."""
    response.headers["Cache-Control"] = "no-store"
    return codes.read(session, ctx, account_id, box, time.time())


# ---------------------------------------------------------------- what only one provider can do


@router.get("/accounts/{account_id}/actions", operation_id="listAccountActions")
def list_account_actions(account_id: uuid.UUID, ctx: Reader, session: DB) -> list[ActionOut]:
    return actions.offered(session, ctx, account_id)


@router.post("/accounts/{account_id}/actions/{name}", operation_id="runAccountAction")
def run_account_action(
    account_id: uuid.UUID, name: str, data: ActionIn, ctx: User, session: DB, box: Box
) -> ActionRun:
    return actions.run(session, ctx, account_id, name, data.arguments, box)
