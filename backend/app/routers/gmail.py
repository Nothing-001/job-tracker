from datetime import datetime
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import public_link
from ..config import get_settings
from ..crypto import decrypt, encrypt
from ..db import get_db, must_get
from ..llm import LLM, get_llm
from ..models import Application, EmailMessage, GmailAccount, User
from ..ratelimit import limiter
from ..security import create_signed_state, get_current_user, read_signed_claims
from ..services import gmail as G
from ..services.email_sync import sync_account
from .ai import use_ai

router = APIRouter(prefix="/api", tags=["gmail"])


class AccountOut(BaseModel):
    id: int
    email: str
    status: str
    last_error: str | None
    is_default_sender: bool
    last_synced_at: datetime | None


class GmailStatus(BaseModel):
    configured: bool
    redirect_uri: str  # GOOGLE_REDIRECT_URI: the laptop's callback
    redirect_uris: list[str]  # every callback a connection can use now, the Tailscale address's included
    accounts: list[AccountOut]


def _accounts(db: Session, user: User) -> list[GmailAccount]:
    return list(db.scalars(select(GmailAccount).where(GmailAccount.user_id == user.id).order_by(GmailAccount.id)))


def _owned_account(db: Session, user: User, account_id: int) -> GmailAccount:
    a = db.get(GmailAccount, account_id)
    if a is None or a.user_id != user.id:
        raise HTTPException(404, "Account not found")
    return a


@router.get("/gmail/status", response_model=GmailStatus)
def gmail_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = get_settings()
    return GmailStatus(
        configured=s.gmail_configured,
        redirect_uri=s.google_redirect_uri,
        redirect_uris=G.redirect_uris(),
        accounts=[AccountOut.model_validate(a, from_attributes=True) for a in _accounts(db, user)],
    )


def _return_origin(value: str | None) -> str | None:
    """The website address to send the browser back to: this computer (localhost), a configured frontend, or Job
    Tracker's own Tailscale address. Never anywhere else."""
    if not value:
        return None
    u = urlsplit(value.strip())
    origin = f"{u.scheme}://{u.netloc}"
    if u.scheme not in ("http", "https") or not u.hostname or u.path not in ("", "/") or u.query or u.username:
        return None
    s = get_settings()
    allowed = {o.rstrip("/") for o in s.cors_origin_list} | {s.frontend_url.rstrip("/")}
    tailscale, _ = public_link.link()
    if tailscale:
        allowed.add(tailscale.rstrip("/"))
    return origin if u.hostname in ("localhost", "127.0.0.1", "::1") or origin in allowed else None


@router.get("/gmail/connect")
def gmail_connect(return_to: str | None = Query(None, max_length=200), user: User = Depends(get_current_user)):
    if not get_settings().gmail_configured:
        raise HTTPException(422, "Gmail isn't set up yet: add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to backend/.env.")
    ret = _return_origin(return_to)
    # Google must send the browser back to the site you started on (the laptop or its Tailscale address); the code
    # is later exchanged with that same address, so it travels in the signed state.
    callback = G.redirect_uri_for(ret)
    extra = {"ru": callback} | ({"ret": ret} if ret else {})
    return {"url": G.auth_url(create_signed_state(user.id, "gmail", extra=extra), callback)}


@router.get("/gmail/callback", include_in_schema=False)
def gmail_callback(
    state: str = "", code: str | None = None, error: str | None = None, db: Session = Depends(get_db)
):
    """Google redirects the browser here; we store the tokens and send the browser back to Settings, at the
    address the connection was started from (the app on port 8000, or the dev server)."""
    claims = read_signed_claims(state, "gmail") or {}
    origin = _return_origin(claims.get("ret")) or get_settings().frontend_url
    front = origin.rstrip("/") + "/settings?tab=connections"

    def back(result: str, msg: str = "") -> RedirectResponse:
        from urllib.parse import quote

        return RedirectResponse(f"{front}&gmail={result}" + (f"&msg={quote(msg[:200])}" if msg else ""), status_code=302)

    user_id = claims.get("sub")
    user = db.get(User, user_id) if user_id else None
    if user is None:
        return back("error", "The sign-in link expired. Try connecting again.")
    if error or not code:
        return back("error", "Google sign-in was cancelled." if error == "access_denied" else (error or "No code returned."))
    callback = claims.get("ru")
    try:
        tokens = G.exchange_code(code, callback if callback in G.redirect_uris() else None)
        email = G.fetch_profile_email(tokens["access_token"])
    except G.GmailError as e:
        return back("error", str(e))
    scopes = set((tokens.get("scope") or "").split())
    if scopes and not set(G.SCOPES) <= scopes:
        return back("error", "Both Gmail permissions (read and send) are needed. Please connect again and allow both.")
    account = db.scalar(select(GmailAccount).where(GmailAccount.user_id == user.id, GmailAccount.email == email))
    if account is None:
        if not tokens.get("refresh_token"):
            return back("error", "Google didn't return a refresh token. Remove the app's access in your Google account and connect again.")
        first = not _accounts(db, user)
        account = GmailAccount(user_id=user.id, email=email, refresh_token_enc=encrypt(tokens["refresh_token"]), is_default_sender=first)
        db.add(account)
    G.store_tokens(account, tokens)
    db.commit()
    return back("connected", email)


class AccountUpdate(BaseModel):
    is_default_sender: bool


@router.patch("/gmail/accounts/{account_id}", response_model=AccountOut)
def update_account(account_id: int, body: AccountUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    a = _owned_account(db, user, account_id)
    if body.is_default_sender:
        for other in _accounts(db, user):
            other.is_default_sender = other.id == a.id
    else:
        a.is_default_sender = False
    db.commit()
    return AccountOut.model_validate(a, from_attributes=True)


@router.delete("/gmail/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_account(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Disconnect: revoke Google's grant and delete the stored tokens and that inbox's synced emails."""
    a = _owned_account(db, user, account_id)
    G.revoke(decrypt(a.refresh_token_enc))
    db.delete(a)
    db.commit()


@router.post("/gmail/accounts/{account_id}/sync")
def sync_now(
    account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user), llm: LLM = Depends(get_llm)
):
    a = _owned_account(db, user, account_id)
    limiter.check(f"sync:{a.id}", 2, 30)
    # 60 full emails fit in one minute of Gmail's quota, so the button answers without waiting; the scheduled
    # sync (every 15 minutes) reads bigger backlogs at Gmail's pace.
    r = sync_account(db, a, use_ai(db, user, llm), limit=60)
    return r.__dict__


# ------------------------------------------------------------------ inbox
class EmailOut(BaseModel):
    id: int
    account_email: str
    from_email: str
    from_name: str
    subject: str
    snippet: str
    received_at: datetime
    category: str
    company: str | None
    role: str | None
    application_id: int | None
    application_label: str | None
    action: str | None
    details: dict
    processed_by: str
    ignored: bool


@router.get("/emails", response_model=list[EmailOut])
def list_emails(
    category: str | None = None,
    include_other: bool = False,
    application_id: int | None = None,
    limit: int = Query(100, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = (
        select(EmailMessage, GmailAccount.email, Application.company, Application.role)
        .join(GmailAccount, GmailAccount.id == EmailMessage.account_id)
        .outerjoin(Application, Application.id == EmailMessage.application_id)
        .where(EmailMessage.user_id == user.id)
        .order_by(EmailMessage.received_at.desc())
        .limit(limit)
    )
    if category:
        stmt = stmt.where(EmailMessage.category == category)
    elif not include_other:
        stmt = stmt.where(EmailMessage.category != "other")
    if application_id is not None:
        stmt = stmt.where(EmailMessage.application_id == application_id)
    out = []
    for em, acct, company, role in db.execute(stmt).all():
        d = EmailOut.model_validate(
            {**{c: getattr(em, c) for c in EmailOut.model_fields if hasattr(em, c)}, "account_email": acct,
             "application_label": f"{company} — {role}" if company else None}
        )
        out.append(d)
    return out


class EmailUpdate(BaseModel):
    application_id: int | None = None
    ignored: bool | None = None


@router.patch("/emails/{email_id}", response_model=EmailOut)
def update_email(email_id: int, body: EmailUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    em = db.get(EmailMessage, email_id)
    if em is None or em.user_id != user.id:
        raise HTTPException(404, "Email not found")
    changes = body.model_dump(exclude_unset=True)
    if "application_id" in changes:
        app_id = changes["application_id"]
        if app_id is not None:
            app = db.get(Application, app_id)
            if app is None or app.user_id != user.id:
                raise HTTPException(422, "application_id does not belong to you")
        em.application_id = app_id
        em.action = "Linked by you" if app_id else "Unlinked by you"
    if changes.get("ignored") is not None:
        em.ignored = changes["ignored"]
    db.commit()
    acct = must_get(db, GmailAccount, em.account_id)
    app = db.get(Application, em.application_id) if em.application_id else None
    return EmailOut.model_validate(
        {**{c: getattr(em, c) for c in EmailOut.model_fields if hasattr(em, c)}, "account_email": acct.email,
         "application_label": f"{app.company} — {app.role}" if app else None}
    )
