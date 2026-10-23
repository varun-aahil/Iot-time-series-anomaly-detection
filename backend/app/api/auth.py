from fastapi import APIRouter, Depends, HTTPException, Request

from ..deps import get_current_user
from ..schemas import LoginRequest, TokenResponse, UserInfo
from ..security import create_token, hash_password, verify_password

router = APIRouter(tags=["auth"])

# checked when the username doesn't exist, so login takes the same time either way
_DUMMY_HASH = hash_password("not-a-real-password")


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request):
    settings = request.app.state.settings
    user = request.app.state.db.get_user(body.username)
    ok = verify_password(body.password, user["password_hash"] if user else _DUMMY_HASH)
    if not user or not ok or not user["is_active"]:
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    token, _ = create_token(settings, user["username"], user["role"])
    return TokenResponse(
        access_token=token,
        expires_in=settings.token_ttl_minutes * 60,
        username=user["username"],
        role=user["role"],
    )


@router.post("/logout")
def logout(request: Request, user: dict = Depends(get_current_user)):
    request.app.state.db.revoke_token(user["jti"], user["exp"])
    return {"detail": "Logged out"}


@router.get("/me", response_model=UserInfo)
def me(user: dict = Depends(get_current_user)):
    return UserInfo(username=user["username"], role=user["role"])
