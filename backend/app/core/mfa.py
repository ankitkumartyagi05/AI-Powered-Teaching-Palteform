import pyotp
import qrcode
import io
import base64
from typing import Tuple


def generate_totp_secret() -> str:
    """Generates a cryptographically random RFC 6238 Base32 secret for TOTP."""
    return pyotp.random_base32()


def get_totp_provisioning_uri(secret: str, account_name: str, issuer_name: str = "PathZeo Learning") -> str:
    """Returns the otpauth:// URI to configure authenticator apps."""
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=account_name, issuer_name=issuer_name)


def generate_totp_qr_png_base64(provisioning_uri: str) -> str:
    """Generates a PNG QR code encoded as base64 string for easy display without disk writes."""
    qr = qrcode.QRCode(box_size=4, border=2)
    qr.add_data(provisioning_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def verify_totp_code(secret: str, code: str, valid_window: int = 1) -> bool:
    """
    Verifies a 6-digit TOTP code against the secret with +/- 1 time step tolerance (30s window).
    """
    if not secret or not code:
        return False
    clean_code = str(code).strip().replace(" ", "")
    totp = pyotp.TOTP(secret)
    return bool(totp.verify(clean_code, valid_window=valid_window))

