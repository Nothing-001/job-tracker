import shutil

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import User
from ..ratelimit import limiter
from ..schemas import MAX_PASSWORD_BYTES, Token, UserCreate, UserOut
from ..security import (
    create_access_token,
    get_current_user,
    hash_password,
    password_problem,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def registration_open(db: Session) -> bool:
    """The first account can always be made (it becomes the owner); later ones only when sign-ups are on."""
    return get_settings().allow_registration or db.scalar(select(User.id).limit(1)) is None


class AuthOptions(BaseModel):
    registration_open: bool


@router.get("/options", response_model=AuthOptions)
def options(db: Session = Depends(get_db)):
    return AuthOptions(registration_open=registration_open(db))


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
def register(body: UserCreate, request: Request, db: Session = Depends(get_db)):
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
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    per_minute = get_settings().login_attempts_per_minute
    email = form.username.strip().lower()
    limiter.check(f"login-ip:{_client_ip(request)}", per_minute * 3, 60)
    limiter.check(f"login-email:{email}", per_minute, 60)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(form.password, user.password_hash if user else None) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return Token(access_token=create_access_token(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


@router.post("/change-password", response_model=Token)
def change_password(body: PasswordChange, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    limiter.check(f"pwchange:{user.id}", 10, 3600)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(403, "Current password is incorrect")
    if len(body.new_password.encode()) > MAX_PASSWORD_BYTES:
        raise HTTPException(422, f"Password must be at most {MAX_PASSWORD_BYTES} bytes.")
    problem = password_problem(body.new_password, user.email)
    if problem:
        raise HTTPException(422, f"Password {problem}.")
    user.password_hash = hash_password(body.new_password)
    user.token_version = (user.token_version or 0) + 1  # every other session is logged out
    db.commit()
    return Token(access_token=create_access_token(user))


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user.token_version = (user.token_version or 0) + 1
    db.commit()


class AccountDelete(BaseModel):
    password: str = Field(max_length=200)


@router.post("/delete-account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(body: AccountDelete, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Deletes the account and everything in it: applications, resumes, emails, contacts, uploaded PDFs."""
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Password is incorrect")
    user_dir = get_settings().data_path / "users" / str(user.id)
    db.delete(user)
    db.commit()
    shutil.rmtree(user_dir, ignore_errors=True)
