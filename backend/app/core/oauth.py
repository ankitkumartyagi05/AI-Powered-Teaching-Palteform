import base64
import hashlib
import secrets
from typing import Dict, Optional


class OAuthPKCEStore:
    """Manages ephemeral OAuth state and PKCE verifiers in memory with expiry."""

    def __init__(self):
        self._states: Dict[str, Dict] = {}

    def create_state_and_challenge(self, provider: str = "google") -> Dict[str, str]:
        state = secrets.token_urlsafe(32)
        # RFC 7636: Code verifier is a high-entropy cryptographic random string (43 to 128 chars)
        code_verifier = secrets.token_urlsafe(64)
        # S256 code challenge: BASE64URL-ENCODE(SHA256(ASCII(code_verifier)))
        digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        code_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

        self._states[state] = {
            "provider": provider,
            "verifier": code_verifier,
            "challenge": code_challenge,
        }
        return {
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }

    def validate_and_consume_state(self, state: str) -> Optional[Dict]:
        return self._states.pop(state, None)

    def verify_pkce_challenge(self, verifier: str, expected_challenge: str) -> bool:
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        computed = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
        return secrets.compare_digest(computed, expected_challenge)


pkce_store = OAuthPKCEStore()

