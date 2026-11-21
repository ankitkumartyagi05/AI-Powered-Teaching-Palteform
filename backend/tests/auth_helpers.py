import re

from app.services.email_service import get_mock_sent_emails


def latest_otp(email: str, purpose: str) -> str:
    messages = [
        message
        for message in get_mock_sent_emails()
        if message["to"] == email.strip().lower() and purpose.lower() in message["text"].lower()
    ]
    if not messages:
        raise AssertionError(f"No mocked {purpose} email for {email}")
    match = re.search(r"code is: (\d{6})", messages[-1]["text"])
    if not match:
        raise AssertionError(f"No six-digit code in mocked {purpose} email")
    return match.group(1)


def verify_registration(client, email: str):
    response = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": latest_otp(email, "registration")},
    )
    if response.status_code != 200:
        raise AssertionError(f"Registration verification failed: {response.text}")
    return response


def register_verified(client, email: str, **payload):
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Test Learner",
            **payload,
        },
    )
    if registration.status_code != 201:
        raise AssertionError(f"Registration failed: {registration.text}")
    return verify_registration(client, email)
