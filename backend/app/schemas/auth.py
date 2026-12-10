from pydantic import BaseModel, EmailStr, Field

from app.schemas.validators import OptionalPhoneNumber


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=2, max_length=120)
    phone: OptionalPhoneNumber = Field(default=None, description="Optional contact phone number (7-15 digits)")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class ConfirmationPending(BaseModel):
    confirmation_required: bool = True
    message: str = "Check your email to confirm registration before signing in."
    user_id: str | None = None
    email: str | None = None


class AuthSession(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_in: int | None = None
    user_id: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=1, description="Valid Supabase refresh token")


class LogoutResponse(BaseModel):
    message: str = "Logged out successfully"


class SessionUserResponse(BaseModel):
    user_id: str
    role: str
    email: str | None = None
    expires_at: int | None = None
