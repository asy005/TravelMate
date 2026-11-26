import re
from typing import Annotated, Optional
from pydantic import BaseModel, BeforeValidator, field_validator
from email_validator import validate_email, EmailNotValidError

LOCAL_EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.local$", re.IGNORECASE)

def validate_custom_email(v: str) -> str:
    if not isinstance(v, str):
        raise ValueError("Invalid email format")
    v = v.strip()
    if not v:
        raise ValueError("Email cannot be empty")
    if LOCAL_EMAIL_REGEX.match(v):
        return v.lower()
    try:
        valid = validate_email(v, check_deliverability=False)
        return valid.normalized
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid email format: {exc}")

def clean_login_identifier(v: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ValueError("Email or username is required")
    return v.strip()

CompatibleEmail = Annotated[str, BeforeValidator(validate_custom_email)]
LoginIdentifier = Annotated[str, BeforeValidator(clean_login_identifier)]

class UserCreate(BaseModel):
    username: str
    email: CompatibleEmail
    password: str

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        v = v.strip() if isinstance(v, str) else ""
        if len(v) < 3:
            raise ValueError("Username must be at least 3 characters")
        if len(v) > 64:
            raise ValueError("Username cannot exceed 64 characters")
        if not re.match(r"^[a-zA-Z0-9_.\-]+$", v):
            raise ValueError("Username may only contain letters, numbers, underscores, periods, and hyphens")
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if not v or len(v.strip()) < 6:
            raise ValueError("Password must be at least 6 characters")
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password cannot exceed 72 bytes")
        return v

class UserLogin(BaseModel):
    email: LoginIdentifier
    password: str

class RefreshTokenIn(BaseModel):
    refresh_token: str

class PasswordResetRequestIn(BaseModel):
    email: CompatibleEmail

class PasswordResetConfirmIn(BaseModel):
    token: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        if not v or len(v.strip()) < 6:
            raise ValueError("Password must be at least 6 characters")
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password cannot exceed 72 bytes")
        return v
