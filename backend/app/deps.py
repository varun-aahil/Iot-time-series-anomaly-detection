from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail):
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(request: Request, creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    if creds is None:
        raise _unauthorized("Not authenticated")
    try:
        payload = decode_token(request.app.state.settings, creds.credentials)
    except jwt.PyJWTError:
        raise _unauthorized("Invalid or expired token")

    db = request.app.state.db
    if db.is_revoked(payload["jti"]):
        raise _unauthorized("Token has been revoked")
    user = db.get_user(payload["sub"])
    if not user or not user["is_active"]:
        raise _unauthorized("User is disabled or no longer exists")
    return {"username": user["username"], "role": user["role"], "jti": payload["jti"], "exp": payload["exp"]}

