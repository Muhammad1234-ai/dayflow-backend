import os
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Callable, Deque, Dict, Tuple

import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

load_dotenv(override=True)

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_DAYS = int(os.getenv("JWT_EXPIRE_DAYS", "30"))

_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)


def _get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip() or os.getenv("API_SECRET_KEY", "").strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Serverda JWT_SECRET sozlanmagan.",
        )
    return secret


def verify_pin(pin: str) -> bool:
    expected_pin = os.getenv("APP_PIN", "").strip()
    if not expected_pin:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Serverda APP_PIN sozlanmagan.",
        )
    return secrets.compare_digest(pin.strip(), expected_pin)


def create_access_token(subject: str = "owner") -> Tuple[str, int]:
    now = datetime.now(timezone.utc)
    expires_delta = timedelta(days=JWT_EXPIRE_DAYS)
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    token = jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)
    return token, int(expires_delta.total_seconds())


def verify_auth(
    credentials: HTTPAuthorizationCredentials = Security(bearer_scheme),
    api_key: str = Security(api_key_header),
) -> str:
    if credentials and credentials.credentials:
        try:
            payload = jwt.decode(
                credentials.credentials,
                _get_jwt_secret(),
                algorithms=[JWT_ALGORITHM],
            )
            return str(payload.get("sub", "owner"))
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sessiya muddati tugadi. Qaytadan PIN kiriting.",
            )
        except jwt.InvalidTokenError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token noto'g'ri. Qaytadan PIN kiriting.",
            )

    if api_key:
        expected_key = os.getenv("API_SECRET_KEY", "").strip()
        if expected_key and secrets.compare_digest(api_key, expected_key):
            return "api_key"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Noto'g'ri X-API-Key.",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Kirish uchun PIN orqali avtorizatsiyadan o'ting.",
    )


verify_api_key = verify_auth


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(max_requests: int, window_seconds: int, scope: str) -> Callable:
    def _limiter(request: Request) -> None:
        now = time.monotonic()
        client_ip = _get_client_ip(request)
        key = f"{scope}:{client_ip}"
        bucket = _rate_buckets[key]
        cutoff = now - window_seconds

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Juda ko'p so'rov yuborildi. {retry_after} soniyadan keyin urinib ko'ring.",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)

        if len(_rate_buckets) > 1000:
            stale = [k for k, q in _rate_buckets.items() if not q]
            for k in stale:
                _rate_buckets.pop(k, None)

    return _limiter
