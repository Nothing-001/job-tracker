from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import Db, Me
from ..config import get_settings
from ..models import User
from ..ratelimit import limiter
from ..schemas import Token, UserCreate, UserOut
from ..security import (
    create_access_token,
    hash_password,
    password_problem,
    verify_password,
)
from ..services import files

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def nobody_yet(db: Session) -> bool:
    return db.scalar(select(User.id).limit(1)) is None


def registration_open(db: Session) -> bool:
    """The first account can always be made (it becomes the owner); later ones only when sign-ups are on."""
    return get_settings().allow_registration or nobody_yet(db)


class AuthOptions(BaseModel):
    registration_open: bool
    first: bool  # nobody has an account here yet


@router.get("/options", response_model=AuthOptions)
def options(db: Db):
    return AuthOptions(registration_open=registration_open(db), first=nobody_yet(db))


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
def register(body: UserCreate, request: Request, db: Db):
    limiter.check(f"register:{_client_ip(request)}", 10, 3600)
    if not registration_open(db):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Sign-ups are closed: this Job Tracker already has its owner. Set ALLOW_REGISTRATION=true in "
            "backend/.env to let others create accounts.",
        )
    email = body.email.lower()
    problem = password_problem(body.password, email)
    if problem:
        raise HTTPException(422, f"Password {problem}.")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return Token(access_token=create_access_token(user))


@router.post("/login", response_model=Token)
def login(request: Request, db: Db, form: OAuth2PasswordRequestForm = Depends()):
    per_minute = get_settings().login_attempts_per_minute
    email = form.username.strip().lower()
    limiter.check(f"login-ip:{_client_ip(request)}", per_minute * 3, 60)
    limiter.check(f"login-email:{email}", per_minute, 60)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(form.password, user.password_hash if user else None) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return Token(access_token=create_access_token(user))


@router.get("/me", response_model=UserOut)
def me(user: Me):
    return user


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)  # security.password_problem has the rules


@router.post("/change-password", response_model=Token)
def change_password(body: PasswordChange, db: Db, user: Me):
    limiter.check(f"pwchange:{user.id}", 10, 3600)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(403, "Current password is incorrect")
    problem = password_problem(body.new_password, user.email)
    if problem:
        raise HTTPException(422, f"Password {problem}.")
    user.password_hash = hash_password(body.new_password)
    user.token_version = (user.token_version or 0) + 1  # every other session is logged out
    db.commit()
    return Token(access_token=create_access_token(user))


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(db: Db, user: Me):
    user.token_version = (user.token_version or 0) + 1
    db.commit()


class AccountDelete(BaseModel):
    password: str = Field(max_length=200)


@router.post("/delete-account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(body: AccountDelete, db: Db, user: Me):
    """Deletes the account and everything in it: applications, resumes, emails, contacts, uploaded PDFs."""
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Password is incorrect")
    db.delete(user)
    db.commit()
    files.delete_all(user.id)
