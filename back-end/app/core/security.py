# app/core/security.py
# Access tokens: short-lived, signed, and tied to one session (`sid`), so signing out
# or revoking the session stops them at once instead of when they expire.
import time

from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import OctKey

from app.core.config import ACCESS_COOKIE_MAX_AGE, JWT_KEY

ALGORITHM = "HS256"
_KEY = OctKey.import_key(JWT_KEY)
_CLAIMS = jwt.JWTClaimsRegistry(exp={"essential": True}, sub={"essential": True}, sid={"essential": True})


class InvalidToken(Exception):
    pass


def create_access_token(user_id: str, session_id: str) -> str:
    now = int(time.time())
    # same life as its cookie; the browser renews it with the refresh token
    claims = {"sub": str(user_id), "sid": str(session_id), "iat": now, "exp": now + ACCESS_COOKIE_MAX_AGE}
    return jwt.encode({"alg": ALGORITHM}, claims, _KEY)


def read_access_token(token: str) -> dict:
    try:
        claims = jwt.decode(token, _KEY, algorithms=[ALGORITHM]).claims
        _CLAIMS.validate(claims)
        return claims
    except (JoseError, ValueError, TypeError) as e:
        raise InvalidToken from e
