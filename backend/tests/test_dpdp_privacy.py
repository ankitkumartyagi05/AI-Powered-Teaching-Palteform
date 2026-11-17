import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_dpdp.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"

from app.main import app
from app.core.rate_limit import limiter


@pytest.fixture(scope="module")
def client():
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass
    with TestClient(app) as c:
        yield c
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass


@pytest.fixture(autouse=True)
def reset_rate_limits():
    limiter.reset()


def test_statutory_policy_info(client: TestClient):
    """Verify DPDP Act, 2023 statutory policy metadata and Grievance Officer details."""
    res = client.get("/api/v1/privacy/policy-info")
    assert res.status_code == 200
    data = res.json()
    assert data["platform_name"] == "PathZeo Learning"
    assert "Digital Personal Data Protection Act, 2023" in str(data["applicable_regulations"])
    assert "grievance_officer" in data
    assert data["grievance_officer"]["email"] == "privacy@pathzeo.com"
    assert "rights_supported" in data


def test_dpdp_consent_lifecycle(client: TestClient):
    """Verify granular consent recording, retrieval, and withdrawal under DPDP Act."""
    # Register adult user
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "dpdp_learner@example.com",
            "password": "ValidPassword123!",
            "display_name": "DPDP Student",
            "date_of_birth": "2000-01-15",
            "agree_terms": True,
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # 1. Verify automatic terms_and_privacy consent recorded on signup
    list_res = client.get("/api/v1/privacy/consent", headers=auth_headers)
    assert list_res.status_code == 200
    consents = list_res.json()
    assert any(c["consent_type"] == "terms_and_privacy" and c["is_given"] for c in consents)

    # 2. Add optional analytics cookie consent
    add_consent = client.post(
        "/api/v1/privacy/consent",
        headers=auth_headers,
        json={"consent_type": "analytics_cookies", "is_given": True, "policy_version": "2026.1"},
    )
    assert add_consent.status_code == 200
    assert add_consent.json()["consent_type"] == "analytics_cookies"
    assert add_consent.json()["is_given"] is True

    # 3. Withdraw consent
    withdraw = client.post(
        "/api/v1/privacy/consent/withdraw",
        headers=auth_headers,
        json={"consent_type": "analytics_cookies"},
    )
    assert withdraw.status_code == 200
    assert "withdrawn" in withdraw.json()["message"]


def test_minor_parental_guardian_consent_recording(client: TestClient):
    """Verify verifiable parental/guardian consent is captured for learners under 18."""
    minor_email = "minor_student@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": minor_email,
            "password": "ValidPassword123!",
            "display_name": "Young Learner",
            "date_of_birth": "2010-06-20",  # Age ~16
            "guardian_name": "Priya Sharma",
            "guardian_relationship": "Mother",
            "guardian_phone": "+91 98765 43210",
            "guardian_email": "priya.sharma@example.com",
            "agree_terms": True,
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    list_res = client.get("/api/v1/privacy/consent", headers=auth_headers)
    assert list_res.status_code == 200
    consents = list_res.json()
    # Must have both terms_and_privacy and parental_guardian_consent
    types = [c["consent_type"] for c in consents]
    assert "terms_and_privacy" in types
    assert "parental_guardian_consent" in types


def test_dpdp_right_to_access_data_export(client: TestClient):
    """Verify Section 11 Right of Access data export archive."""
    email = "export_target@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "ValidPassword123!",
            "display_name": "Export User",
        },
    )
    token = reg.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    export_res = client.get("/api/v1/privacy/export-data", headers=auth_headers)
    assert export_res.status_code == 200
    export_data = export_res.json()
    assert "export_timestamp" in export_data
    assert export_data["platform"] == "PathZeo Learning"
    assert export_data["profile"]["email"] == email
    assert "consents" in export_data
    assert "learning_videos" in export_data
    assert "exam_attempts" in export_data
    assert "Section 11" in export_data["privacy_notice"]


def test_dpdp_statutory_grievance_filing_and_lookup(client: TestClient):
    """Verify Section 13 Grievance Redressal mechanism: ticket issuance and lookup."""
    grv_payload = {
        "complainant_name": "Rajesh Kumar",
        "complainant_email": "rajesh.kumar@example.com",
        "category": "data_access",
        "subject": "Request for comprehensive summary of processed personal data",
        "description": "Please provide an audited summary of all personal data held and third-party processors utilized.",
    }
    submit_res = client.post("/api/v1/privacy/grievance", json=grv_payload)
    assert submit_res.status_code == 200
    grv_data = submit_res.json()
    assert "ticket_number" in grv_data
    assert grv_data["ticket_number"].startswith("PZ-GRV-")
    assert grv_data["status"] == "submitted"

    # Status Lookup
    ticket_num = grv_data["ticket_number"]
    lookup_res = client.get(f"/api/v1/privacy/grievance/{ticket_num}")
    assert lookup_res.status_code == 200
    lookup_data = lookup_res.json()
    assert lookup_data["ticket_number"] == ticket_num
    assert lookup_data["category"] == "data_access"
    assert lookup_data["status"] == "submitted"

