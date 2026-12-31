import logging
from functools import lru_cache

import jwt
from django.conf import settings
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import APIException, AuthenticationFailed

logger = logging.getLogger(__name__)


class AuthServiceUnavailable(APIException):
    status_code = 503
    default_detail = "Sign-in could not be verified right now. Please try again."
    default_code = "auth_unavailable"


@lru_cache(maxsize=1)
def get_jwks_client():
    # Shared so that Clerk's keys are cached between requests.
    return PyJWKClient(f"{settings.CLERK_ISSUER}/.well-known/jwks.json")


class ClerkUser:
    def __init__(self, payload):
        self.payload = payload
        self.is_authenticated = True

    @property
    def id(self):
        return self.payload.get("sub")

    # DRF's per-user throttle identifies users by pk.
    pk = id

    @property
    def email(self):
        return self.payload.get("email")


class ClerkJWTAuthentication(BaseAuthentication):

    def authenticate_header(self, request):
        # Without this header DRF answers 403 instead of 401.
        return "Bearer"

    def authenticate(self, request):
        auth_header = request.headers.get("Authorization")

        if not auth_header or not auth_header.startswith("Bearer "):
            return None

        token = auth_header.removeprefix("Bearer ").strip()

        try:
            signing_key = get_jwks_client().get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                issuer=settings.CLERK_ISSUER,
                options={"require": ["exp", "sub"]},
            )
        except PyJWKClientConnectionError as exc:
            logger.exception("Could not fetch Clerk signing keys")
            raise AuthServiceUnavailable() from exc
        except jwt.PyJWTError as exc:
            logger.info("Rejected Clerk token: %s", exc)
            raise AuthenticationFailed("Your sign-in is invalid or has expired.") from exc

        # `azp` is the site the token was made for. Refuse tokens that another site got hold of.
        if payload.get("azp") and payload["azp"] not in settings.CORS_ALLOWED_ORIGINS:
            logger.warning("Rejected a Clerk token made for another site")
            raise AuthenticationFailed("Your sign-in is not valid for this site.")

        return (ClerkUser(payload), token)
