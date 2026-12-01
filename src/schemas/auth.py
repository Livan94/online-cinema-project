from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr

from src.models import User, UserGroupEnum
from src.security.passwords import validate_password_strength

NormalizedEmail = Annotated[EmailStr, AfterValidator(str.lower)]
StrongPassword = Annotated[str, AfterValidator(validate_password_strength)]


class LoginRequest(BaseModel):
    email: NormalizedEmail
    password: str


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: StrongPassword


class ForgotPasswordRequest(BaseModel):
    email: NormalizedEmail


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: StrongPassword


class GroupUpdateRequest(BaseModel):
    group: UserGroupEnum


class UserDetailResponse(BaseModel):
    id: int
    email: str
    is_active: bool
    group: UserGroupEnum

    @classmethod
    def from_user(cls, user: User) -> "UserDetailResponse":
        return cls(id=user.id, email=user.email, is_active=user.is_active, group=user.group.name)
