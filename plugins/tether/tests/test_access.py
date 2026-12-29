import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from tests.conftest import MCP_AUD, OWNER, TEAM_DOMAIN
from tether.access import AccessDenied


def test_genuine_token_returns_its_claims(access):
    claims = access.verifier.verify(access.token(MCP_AUD, email=OWNER), MCP_AUD)
    assert claims["email"] == OWNER


@pytest.mark.parametrize("case", ["missing", "forged", "expired", "wrong_audience"])
def test_bad_tokens_are_denied(access, case):
    stranger_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    tokens = {
        "missing": None,
        "forged": access.token(MCP_AUD, signer=stranger_key, email=OWNER),
        "expired": access.token(MCP_AUD, expires_in=-60, email=OWNER),
        "wrong_audience": access.token("agent-aud", email=OWNER),
    }
    with pytest.raises(AccessDenied):
        access.verifier.verify(tokens[case], MCP_AUD)


def test_a_signed_token_that_never_expires_is_denied(access):
    payload = {"aud": [MCP_AUD], "iss": f"https://{TEAM_DOMAIN}", "email": OWNER}
    token = jwt.encode(payload, access.private_key, algorithm="RS256")

    with pytest.raises(AccessDenied):
        access.verifier.verify(token, MCP_AUD)
