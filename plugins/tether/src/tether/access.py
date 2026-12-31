"""The hub's one door check: every request must carry a genuine Cloudflare Access token.

Cloudflare Access signs a JWT for each request it lets through and sends it in the
`Cf-Access-Jwt-Assertion` header. Code behind this check trusts the claims it returns.
"""

from typing import Any, Protocol

import jwt

__all__ = ["AccessDenied", "AccessUncheckable", "AccessVerifier", "SigningKeys"]

SIGNING_ALGORITHM = "RS256"
KEY_FETCH_TIMEOUT_SECONDS = 5  # PyJWT waits 30 s for Cloudflare's keys by itself


class AccessDenied(Exception):
    """The request has no Access token, or the token failed a check."""


class AccessUncheckable(Exception):
    """Cloudflare's signing keys could not be fetched, so the token may well be genuine."""


class SigningKeys(Protocol):
    def get_signing_key_from_jwt(self, token: str) -> Any: ...


class AccessVerifier:
    """Checks an Access token's signature, audience, issuer and expiry.

    Claims returned for the owner signing in through `/mcp`:
        {"email": "owner@example.com", "aud": ["60e7..."], "iss": "https://team.cloudflareaccess.com"}
    Claims returned for a device's service token on `/agent` carry no email:
        {"common_name": "7d21....access", "aud": ["b293..."], "iss": "https://team.cloudflareaccess.com"}

    Leaves out who the caller is: the gate in `hub.py` matches the email or the
    service token, because only it knows which path the request came in on.
    """

    def __init__(self, team_domain: str, signing_keys: SigningKeys | None = None):
        self.issuer = f"https://{team_domain}"
        self.signing_keys = signing_keys or jwt.PyJWKClient(
            f"{self.issuer}/cdn-cgi/access/certs", timeout=KEY_FETCH_TIMEOUT_SECONDS
        )

    def verify(self, token: str | None, audience: str) -> dict[str, Any]:
        if not token:
            raise AccessDenied("no Access token")
        try:
            signing_key = self.signing_keys.get_signing_key_from_jwt(token).key
            return jwt.decode(
                token,
                signing_key,
                algorithms=[SIGNING_ALGORITHM],
                audience=audience,
                issuer=self.issuer,
                options={"require": ["exp"]},  # else a token without one never expires
            )
        except jwt.PyJWKClientConnectionError as error:
            raise AccessUncheckable(str(error)) from error
        except jwt.PyJWTError as error:
            raise AccessDenied(str(error)) from error
