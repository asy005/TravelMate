import re
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.models.user import User
from app.models.partner import Partner, PARTNER_TYPES
from app.schemas.user_schema import (
    UserCreate,
    UserLogin,
    RefreshTokenIn,
    PasswordResetRequestIn,
    PasswordResetConfirmIn,
)
from app.schemas.partner_schema import PartnerSignupIn
from app.services.auth_utils import (
    hash_password,
    verify_password,
    create_token,
    create_refresh_token,
    verify_and_rotate_refresh_token,
    revoke_refresh_token,
    create_password_reset_token,
    consume_password_reset_token,
    get_current_user,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _generate_partner_username(business_name: str, db: Session) -> str:
    """Generate a clean, unique username for a partner's underlying User account."""
    base = re.sub(r"[^a-zA-Z0-9_]", "_", business_name.strip().lower())
    base = re.sub(r"_+", "_", base).strip("_")
    if not base:
        base = "partner"
    base = base[:24]

    candidate = base
    counter = 1
    while db.query(User).filter(func.lower(User.username) == candidate.lower()).first():
        candidate = f"{base}_{counter}"
        counter += 1
    return candidate


# -----------------------
# TRAVELER SIGNUP
# -----------------------
@router.post("/signup")
def signup(user: UserCreate, db: Session = Depends(get_db)):
    clean_email = user.email.strip().lower()
    clean_username = user.username.strip()

    # 1. Check duplicate email in users table
    existing_user_email = (
        db.query(User).filter(func.lower(User.email) == clean_email).first()
    )
    if existing_user_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    # 2. Check duplicate email in partner contacts
    existing_partner_email = (
        db.query(Partner).filter(func.lower(Partner.contact_email) == clean_email).first()
    )
    if existing_partner_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered as a travel partner",
        )

    # 3. Check duplicate username in users table
    existing_user_name = (
        db.query(User).filter(func.lower(User.username) == clean_username.lower()).first()
    )
    if existing_user_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already taken. Please choose another username.",
        )

    # Create new traveler user
    try:
        new_user = User(
            username=clean_username,
            email=clean_email,
            password=hash_password(user.password),
            role="customer",
        )
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email or username already exists.",
        )
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not complete registration. Please try again later.",
        )

    # Create access + refresh tokens
    token = create_token({"user_id": new_user.id, "role": new_user.role})
    refresh_token = create_refresh_token(db, new_user.id)

    return {
        "token": token,
        "refresh_token": refresh_token,
        "username": new_user.username,
        "email": new_user.email,
        "role": new_user.role,
    }


# -----------------------
# TRAVEL PARTNER SIGNUP (DIRECT REGISTRATION)
# -----------------------
@router.post("/partner/signup")
def partner_signup(payload: PartnerSignupIn, db: Session = Depends(get_db)):
    clean_email = payload.email.strip().lower()
    clean_business_name = payload.business_name.strip()

    if payload.partner_type not in PARTNER_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"partner_type must be one of: {', '.join(PARTNER_TYPES)}",
        )

    # 1. Check duplicate email across User and Partner
    if db.query(User).filter(func.lower(User.email) == clean_email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This email is already registered. Please sign in or use another email.",
        )
    if db.query(Partner).filter(func.lower(Partner.contact_email) == clean_email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A partner with this contact email already exists.",
        )

    # 2. Generate a unique username for the underlying user record
    username = _generate_partner_username(clean_business_name, db)

    try:
        # Create user account with role='partner'
        partner_user = User(
            username=username,
            email=clean_email,
            password=hash_password(payload.password),
            role="partner",
            full_name=clean_business_name,
            phone=payload.contact_phone.strip() if payload.contact_phone else None,
        )
        db.add(partner_user)
        db.flush()

        # Create partner record linked to user
        partner_record = Partner(
            owner_user_id=partner_user.id,
            business_name=clean_business_name,
            partner_type=payload.partner_type,
            contact_email=clean_email,
            contact_phone=payload.contact_phone.strip() if payload.contact_phone else None,
            description=payload.description.strip() if payload.description else None,
            address=payload.address.strip() if payload.address else None,
            city=payload.city.strip() if payload.city else None,
            state=payload.state.strip() if payload.state else None,
            postal_code=payload.postal_code.strip() if payload.postal_code else None,
            photos=payload.photos or [],
            status="approved",
        )
        db.add(partner_record)
        db.commit()
        db.refresh(partner_user)
        db.refresh(partner_record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A partner account with these credentials already exists.",
        )
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not complete partner registration. Please try again later.",
        )

    token = create_token({"user_id": partner_user.id, "role": partner_user.role})
    refresh_token = create_refresh_token(db, partner_user.id)

    return {
        "token": token,
        "refresh_token": refresh_token,
        "username": partner_user.username,
        "email": partner_user.email,
        "role": partner_user.role,
        "business_name": partner_record.business_name,
        "partner_id": partner_record.id,
        "partner_type": partner_record.partner_type,
    }


# -----------------------
# UNIFIED LOGIN (TRAVELER & PARTNER)
# -----------------------
@router.post("/login")
def login(user: UserLogin, db: Session = Depends(get_db)):
    identifier = user.email.strip()

    # Step 1: Look up user by User.email (case-insensitive)
    found_user = (
        db.query(User)
        .filter(func.lower(User.email) == identifier.lower())
        .first()
    )

    # Step 2: If not found, look up user by User.username (case-insensitive)
    if not found_user:
        found_user = (
            db.query(User)
            .filter(func.lower(User.username) == identifier.lower())
            .first()
        )

    # Step 3: If still not found, check if identifier matches Partner.contact_email
    partner_record = None
    if not found_user:
        partner_match = (
            db.query(Partner)
            .filter(func.lower(Partner.contact_email) == identifier.lower())
            .first()
        )
        if partner_match:
            found_user = (
                db.query(User).filter(User.id == partner_match.owner_user_id).first()
            )
            partner_record = partner_match

    # Reject if no user or password mismatch
    if not found_user or not verify_password(user.password, found_user.password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid credentials",
        )

    # If user is a partner and we haven't loaded the partner record yet, query it
    if found_user.role == "partner" and not partner_record:
        partner_record = (
            db.query(Partner).filter(Partner.owner_user_id == found_user.id).first()
        )

    token = create_token({"user_id": found_user.id, "role": found_user.role})
    refresh_token = create_refresh_token(db, found_user.id)

    response_data = {
        "token": token,
        "refresh_token": refresh_token,
        "username": found_user.username,
        "email": found_user.email,
        "role": found_user.role,
    }

    if partner_record:
        response_data["business_name"] = partner_record.business_name
        response_data["partner_id"] = partner_record.id
        response_data["partner_type"] = partner_record.partner_type

    return response_data


# -----------------------
# CURRENT USER INFO (/auth/me)
# -----------------------
@router.get("/me")
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    partner_record = None
    if user.role == "partner":
        partner_record = (
            db.query(Partner).filter(Partner.owner_user_id == user.id).first()
        )

    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "full_name": user.full_name,
        "phone": user.phone,
        "business_name": partner_record.business_name if partner_record else None,
        "partner_id": partner_record.id if partner_record else None,
        "partner_type": partner_record.partner_type if partner_record else None,
    }


# -----------------------
# REFRESH ACCESS TOKEN
# -----------------------
@router.post("/refresh")
def refresh(payload: RefreshTokenIn, db: Session = Depends(get_db)):
    user = verify_and_rotate_refresh_token(db, payload.refresh_token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    new_access_token = create_token({"user_id": user.id, "role": user.role})
    return {"token": new_access_token}


# -----------------------
# LOGOUT (revoke refresh token)
# -----------------------
@router.post("/logout")
def logout(payload: RefreshTokenIn, db: Session = Depends(get_db)):
    revoke_refresh_token(db, payload.refresh_token)
    return {"msg": "Logged out"}


# -----------------------
# PASSWORD RESET -- REQUEST
# -----------------------
@router.post("/password-reset/request")
def request_password_reset(
    payload: PasswordResetRequestIn, db: Session = Depends(get_db)
):
    clean_email = payload.email.strip().lower()
    user = db.query(User).filter(func.lower(User.email) == clean_email).first()

    # Always return a generic success message, whether or not the email
    # exists, so this endpoint can't be used to enumerate registered emails.
    if user:
        reset_token = create_password_reset_token(db, user.id)
        print(
            f"[password-reset] reset link for {user.email}: "
            f"/reset-password?token={reset_token}"
        )

    return {"msg": "If that email is registered, a reset link has been sent."}


# -----------------------
# PASSWORD RESET -- CONFIRM
# -----------------------
@router.post("/password-reset/confirm")
def confirm_password_reset(
    payload: PasswordResetConfirmIn, db: Session = Depends(get_db)
):
    user = consume_password_reset_token(db, payload.token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    user.password = hash_password(payload.new_password)
    db.add(user)
    db.commit()

    return {"msg": "Password updated successfully"}
