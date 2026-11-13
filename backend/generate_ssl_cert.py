"""Generate self-signed SSL certificate for local HTTPS testing."""
import datetime
import ipaddress
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def generate_self_signed_cert(output_dir: Path = None):
    if output_dir is None:
        output_dir = Path(__file__).resolve().parent / "certs"
    output_dir.mkdir(parents=True, exist_ok=True)
    key_path = output_dir / "key.pem"
    cert_path = output_dir / "cert.pem"

    if key_path.exists() and cert_path.exists():
        print(f"SSL certificates already exist in {output_dir}")
        return key_path, cert_path

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "PathZeo Development"),
    ])

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName("localhost"),
                x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
            ]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )

    with open(key_path, "wb") as f:
        f.write(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )

    with open(cert_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))

    print(f"Self-signed SSL certificate generated:\n  Cert: {cert_path}\n  Key:  {key_path}")
    print("\nTo run backend with HTTPS:\n  cd backend && uvicorn app.main:app --ssl-keyfile certs/key.pem --ssl-certfile certs/cert.pem --reload")
    return key_path, cert_path


if __name__ == "__main__":
    generate_self_signed_cert()

