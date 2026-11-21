from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class CaptchaResponse(BaseModel):
    captcha_id: str
    captcha_svg: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=120)
    date_of_birth: Optional[date] = None
    guardian_name: Optional[str] = Field(default=None, max_length=120)
    guardian_relationship: Optional[str] = Field(default=None, max_length=60)
    guardian_phone: Optional[str] = Field(default=None, max_length=32)
    guardian_email: Optional[EmailStr] = None
    agree_terms: bool = Field(default=True)
    guardian_consent_confirmed: Optional[bool] = None
    captcha_id: Optional[str] = None
    captcha_code: Optional[str] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    totp_code: Optional[str] = Field(default=None, max_length=10)
    otp: Optional[str] = Field(default=None, max_length=10)
    captcha_id: Optional[str] = None
    captcha_code: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class VerifyPasswordResetOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(pattern=r"^\d{6}$")


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)


class RequestEmailChange(BaseModel):
    current_password: str = Field(min_length=1)
    new_email: EmailStr


class ConfirmEmailChange(BaseModel):
    email: EmailStr
    token: str = Field(pattern=r"^\d{6}$")


class VerifyRegistrationOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(pattern=r"^\d{6}$")


class ResendOtpRequest(BaseModel):
    email: EmailStr


class TotpSetupResponse(BaseModel):
    secret: str
    provisioning_uri: str
    qr_code_base64: str


class TotpVerifyRequest(BaseModel):
    totp_code: str = Field(min_length=6, max_length=8)


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    date_of_birth: Optional[date] = None
    phone: Optional[str] = Field(default=None, max_length=32)
    institution: Optional[str] = Field(default=None, max_length=200)
    grade_or_course: Optional[str] = Field(default=None, max_length=160)
    learning_goal: Optional[str] = Field(default=None, max_length=300)
    bio: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=120)
    preferred_theme: Optional[str] = Field(default=None, pattern="^(light|dark)$")
    guardian_name: Optional[str] = Field(default=None, max_length=120)
    guardian_relationship: Optional[str] = Field(default=None, max_length=60)
    guardian_phone: Optional[str] = Field(default=None, max_length=32)
    guardian_email: Optional[EmailStr] = None


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1)


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str
    role: str
    is_active: bool
    is_verified: bool = True
    totp_enabled: bool = False
    avatar_url: Optional[str] = None
    date_of_birth: Optional[date] = None
    age: Optional[int] = None
    is_minor: bool = False
    phone: Optional[str] = None
    institution: Optional[str] = None
    grade_or_course: Optional[str] = None
    learning_goal: Optional[str] = None
    bio: Optional[str] = None
    city: Optional[str] = None
    preferred_theme: str = "light"
    guardian_name: Optional[str] = None
    guardian_relationship: Optional[str] = None
    guardian_phone: Optional[str] = None
    guardian_email: Optional[str] = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


class RegistrationResponse(BaseModel):
    message: str
    email: EmailStr
    verification_required: bool
