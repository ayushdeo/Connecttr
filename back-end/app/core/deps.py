from typing import List

from bson import ObjectId
from fastapi import Depends, HTTPException, Request, status

from app.core import config
from app.core.security import InvalidToken, read_access_token
from app.db import get_users_collection
from app.models.user_model import UserInDB
from app.services import sessions


async def get_current_user(request: Request) -> UserInDB:
    token = request.cookies.get(config.ACCESS_COOKIE)
    if not token:
        auth_header = request.headers.get("Authorization") or ""
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        claims = read_access_token(token)
    except InvalidToken:
        raise HTTPException(status_code=401, detail="Invalid token")
    user_id, session_id = str(claims["sub"]), str(claims["sid"])
    # signing out, or being removed from the organization, ends access right away
    if not ObjectId.is_valid(user_id) or not sessions.is_live(session_id, user_id):
        raise HTTPException(status_code=401, detail="Session ended")

    user = get_users_collection().find_one({"_id": ObjectId(user_id)})
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    user["id"] = str(user.pop("_id"))
    request.state.session_id = session_id
    return UserInDB(**user)


async def get_current_active_user(current_user: UserInDB = Depends(get_current_user)) -> UserInDB:
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user

async def get_current_user_with_org(current_user: UserInDB = Depends(get_current_active_user)) -> UserInDB:
    if not current_user.org_id:
        # Initial migration case or error state. 
        # In a strict SaaS, this shouldn't happen after migration.
        # But for now, we might want to allow it or raise.
        # Prompt says: "org_id is required for all authenticated users"
        raise HTTPException(status_code=403, detail="User has no organization assigned.")
    return current_user

class RoleChecker:
    def __init__(self, allowed_roles: List[str]):
        self.allowed_roles = allowed_roles

    def __call__(self, user: UserInDB = Depends(get_current_user_with_org)):
        if user.role not in self.allowed_roles:
            raise HTTPException(status_code=403, detail=f"Operation not permitted for role {user.role}")
        return user
