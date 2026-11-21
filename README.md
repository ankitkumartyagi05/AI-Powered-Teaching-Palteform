<div align="center">

  <img src="frontend/assets/logo.svg" alt="PathZeo Learning Logo" width="120" style="margin-bottom: 12px;" />

  # 🎓 PathZeo Learning

  <a href="https://git.io/typing-svg">
    <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=22&pause=1200&color=38BDF8&center=true&vCenter=true&width=640&lines=Learn+smarter.+Understand+deeper.+Move+forward.;AI-Powered+Teaching+%26+Deep+Comprehension+Platform;1-Hour+Locked+Study+Blocks+%2B+AI+Quizzes;End-to-End+Enterprise+Security+%2B+Direct+SMTP" alt="Typing SVG" />
  </a>

  <p align="center">
    <strong>Transforming complex lectures into structured, grounded, and engaging mastery blocks.</strong>
  </p>

  <!-- Colorful Badges -->
  <p align="center">
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" /></a>
    <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" /></a>
    <a href="https://supabase.com/"><img src="https://img.shields.io/badge/Supabase-PostgreSQL-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white" alt="Supabase" /></a>
    <a href="https://ai.google.dev/"><img src="https://img.shields.io/badge/Google%20Gemini-3.8--Flash-8E75B2?style=for-the-badge&logo=google&logoColor=white" alt="Gemini" /></a>
    <img src="https://img.shields.io/badge/Email-SMTP%20%2B%20HTTPS%20API-0284c7?style=for-the-badge&logo=gmail&logoColor=white" alt="SMTP and HTTPS email API" />
  </p>

  <p align="center">
    <img src="https://img.shields.io/badge/Tests-25%20Passed%20(100%25)-brightgreen?style=flat-square&logo=pytest&logoColor=white" alt="Pytest" />
    <img src="https://img.shields.io/badge/Security-OWASP%20Audited-blue?style=flat-square&logo=shield&logoColor=white" alt="Security" />
    <img src="https://img.shields.io/badge/HTTPS-Enforced%20%2F%20HSTS-success?style=flat-square&logo=letsencrypt&logoColor=white" alt="HTTPS" />
    <img src="https://img.shields.io/badge/License-MIT-orange?style=flat-square" alt="License" />
  </p>

</div>

---

## 📑 Table of Contents

- [🌟 Key Highlights](#-key-highlights)
- [🧩 Core Modules & Capabilities](#-core-modules--capabilities)
- [🏗️ System Architecture](#️-system-architecture)
- [⚡ Quick Start Guide (Run Locally)](#-quick-start-guide-run-locally)
- [🔐 Authentication & Security Suite](#-authentication--security-suite)
- [🌐 HTTPS & SSL Setup](#-https--ssl-setup)
- [⚙️ Environment Configuration](#️-environment-configuration)
- [🧪 Testing & Verification](#-testing--verification)
- [🚀 Production Deployment (Render)](#-production-deployment-render)
- [🤝 Contributing & Community](#-contributing--community)

---

## 🌟 Key Highlights

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🧠 AI-Assisted Deep Learning</h3>
      <ul>
        <li><strong>1-Hour Locked Study Blocks:</strong> Prevents lecture fatigue and cognitive overload by segmenting lengthy videos into focused study milestones.</li>
        <li><strong>Automated AI Notes:</strong> Grounded timestamp-linked explanations powered by <code>Google Gemini 3.8-Flash</code>.</li>
        <li><strong>Interactive Quizzes:</strong> Auto-generated comprehension checks and conceptual flashcards.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🛡️ Enterprise-Grade Security</h3>
      <ul>
        <li><strong>Password Recovery Emails:</strong> Token/OTP delivery via SMTP or an HTTPS email API, with single-use SHA-256 tokens.</li>
        <li><strong>Two-Factor Authentication (MFA):</strong> TOTP Authenticator support with automatic prompt for 2FA-enabled accounts.</li>
        <li><strong>Under-18 Learner Protection:</strong> Native DOB calendar integration with automatic guardian consent enforcement.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🗄️ Robust Dual-Database Architecture</h3>
      <ul>
        <li><strong>Supabase PostgreSQL:</strong> Cloud-native production engine utilizing native PostgreSQL UUID primary and foreign keys.</li>
        <li><strong>Self-Healing Schema:</strong> Automatic table creation and column migrations at boot time.</li>
        <li><strong>Local SQLite Fallback:</strong> Frictionless zero-setup offline development mode.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🚀 Modern High-Performance Stack</h3>
      <ul>
        <li><strong>Asynchronous Core:</strong> Full <code>async/await</code> pipeline using FastAPI, SQLAlchemy AsyncEngine, and httpx.</li>
        <li><strong>Strict OWASP Headers:</strong> HSTS, nosniff, frame denial, XSS protection, and restrictive CORS policies.</li>
        <li><strong>Session Integrity:</strong> Refresh token family rotation with automatic reuse detection & compromise revocation.</li>
      </ul>
    </td>
  </tr>
</table>

---

## 🧩 Core Modules & Capabilities

```
   ┌─────────────────────────────────────────────────────────────────┐
   │                       PATHZEO ECOSYSTEM                         │
   └─────────────────────────────────────────────────────────────────┘
           │                                          │
           ▼                                          ▼
   ┌───────────────────┐                      ┌───────────────────┐
   │  STUDENT / LEARNER│                      │ TEACHER / ADMIN   │
   ├───────────────────┤                      ├───────────────────┤
   │ 🔒 1-Hour Blocks  │                      │ 📊 Course Builder │
   │ 📝 AI Transcripts │                      │ 👥 User Directory │
   │ 🎯 Topic Mastery  │                      │ 📢 Announcements  │
   │ ❓ Self-Assessments│                     │ 🛡️ Audit Logs     │
   └───────────────────┘                      └───────────────────┘
```

| Domain | Status | Description |
| :--- | :---: | :--- |
| **Authentication** | 🟢 Complete | Multi-tenant auth with JWT, HttpOnly cookies, token rotation, and TOTP 2FA. |
| **Password Recovery** | 🟢 Complete | Integrated with SMTP and Resend HTTPS API for automated OTP & recovery links. |
| **Guardian Gate** | 🟢 Complete | DOB calendar widget dynamically checks age; enforces guardian details for &lt;18. |
| **Video Processing** | 🟢 Complete | Ingestion pipeline with YouTube transcripts, Whisper, and chunked study topics. |
| **AI Study Assets** | 🟢 Complete | Structured study notes, key concept diagrams, and targeted exam questions. |
| **Platform Messaging** | 🟢 Complete | Community forum, student reviews, feedback loops, and announcements. |

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    User([👤 Learner / Instructor]) -->|HTTPS / REST API| Frontend[💻 Modern Responsive Web UI]
    Frontend -->|Async Requests + Secure Cookies| API[⚡ FastAPI Application Gateway]
    
    subgraph Security Layer
        API --> Guard[🛡️ Rate Limiter & Security Headers]
        Guard --> AuthServ[🔐 Auth & Session Service]
        AuthServ --> SMTP[📧 SMTP or HTTPS Email API]
    end

    subgraph Data & AI Infrastructure
        API --> AIServ[🧠 Gemini 3.8-Flash AI Engine]
        API --> MediaServ[🎥 Video & Transcript Ingestion]
        API --> DB[(🗄️ Supabase PostgreSQL / SQLite)]
    end
```

---

## ⚡ Quick Start Guide (Run Locally)

### 1️⃣ Clone the Repository
```bash
git clone https://github.com/your-username/AI-Powered-Teaching-Palteform.git
cd AI-Powered-Teaching-Palteform
```

### 2️⃣ Configure Environment
The application reads configuration from the project root `.env`:
```bash
# Copy example template
copy .env.example .env     # Windows
cp .env.example .env       # macOS / Linux
```

> [!TIP]
> Configure your SMTP host, port, verified sender and (if required) username/password in `.env`, as well as `GEMINI_API_KEY`, to use email delivery and AI study features.

### 3️⃣ Set Up Python Environment
```bash
# Create virtual environment
python -m venv .venv

# Activate virtual environment
.venv\Scripts\activate      # Windows PowerShell
source .venv/bin/activate    # macOS / Linux

# Install dependencies
pip install -r backend/requirements.txt
```

### 4️⃣ Launch the Application
```bash
# Start FastAPI backend with automatic hot-reload
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

🎉 **Access the Platform:**
* 🌐 **Web App:** Open [http://127.0.0.1:8000](http://127.0.0.1:8000) (or via static preview)
* 📖 **Interactive Swagger Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
* 📑 **ReDoc Documentation:** [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

---

## 🔐 Authentication & Security Suite

```
  ┌──────────────┐     1. Request Token      ┌──────────────────┐
  │   Frontend   │ ────────────────────────> │ /forgot-password │
  │  (Auth Page) │                           └─────────┬────────┘
  └──────────────┘                                     │ 2. Generate Opaque Token
                                                       ▼
  ┌──────────────┐    4. Send Email & OTP    ┌──────────────────┐
  │ User's Inbox │ <──────────────────────── │ Email Provider  │
  └──────┬───────┘                           └──────────────────┘
         │
         │ 5. Paste Token & New Password
         ▼
  ┌──────────────┐     6. Reset & Revoke     ┌──────────────────┐
  │   Frontend   │ ────────────────────────> │ /reset-password  │
  └──────────────┘                           └──────────────────┘
```

> [!IMPORTANT]
> **Anti-Enumeration Guard:** The `/forgot-password` endpoint always returns identical response timing and a constant message whether an email exists or not, preventing attacker reconnaissance.

* **Single-Use Tokens:** Tokens are stored as one-way SHA-256 hashes in `password_reset_tokens`. Once consumed, they cannot be replayed.
* **Session Invalidation:** Completing a password reset instantly terminates all existing active refresh token sessions for the account.
* **Brute-Force Lockout:** Automatically throttles repeated invalid login attempts and enforces incremental lockouts.

---

## 🌐 HTTPS & SSL Setup

PathZeo Learning comes with full native HTTPS support, including HSTS preload headers and a built-in certificate generator.

### 🛠️ Generate Local SSL Certificates
Run the certificate generation utility to create private keys and certificates:
```bash
python backend/generate_ssl_cert.py
```
*Output: `backend/certs/key.pem` & `backend/certs/cert.pem`*

### 🔒 Run Backend Over HTTPS
```bash
cd backend
uvicorn app.main:app --ssl-keyfile certs/key.pem --ssl-certfile certs/cert.pem --reload --port 8000
```
Browse to **`https://localhost:8000`** — Cookies will be automatically secured with `SameSite=Lax` and `Secure=true`.

---

## ⚙️ Environment Configuration

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Set to `production` for production mode |
| `DATABASE_URL` | SQLite / PostgreSQL | Async database connection string |
| `SECRET_KEY` | `dev-secret...` | Cryptographic secret for signing JWT tokens (min 32 chars in prod) |
| `EMAIL_PROVIDER` | `smtp` | `smtp` or `resend` (HTTPS API, useful when SMTP egress is blocked) |
| `RESEND_API_KEY` | — | Resend API key when `EMAIL_PROVIDER=resend` |
| `SMTP_USER` | `user@gmail.com` | SMTP username for automated password recovery and OTP emails |
| `SMTP_PASSWORD` | `app-password` | SMTP app password for authentication |
| `SMTP_HOST` / `SMTP_PORT` | `smtp.gmail.com` / `587` | SMTP server and port provided by your mail provider |
| `SMTP_FROM_EMAIL` | `SMTP_USER` | Verified sender address shown to recipients |
| `GEMINI_API_KEY` | `...` | Google Gemini API key for lecture comprehension & quiz generation |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Selected Gemini model |
| `COOKIE_SECURE` | `false` | Set to `true` when running over HTTPS |
| `ENFORCE_HTTPS` | `false` | Automatically redirects all HTTP traffic to HTTPS |
| `ALLOWED_ORIGINS`| `localhost, 127.0.0.1` | Whitelist of allowed frontend origins for CORS |

<details>
<summary><strong>🔍 Click to view full <code>.env.example</code> file</strong></summary>

```ini
APP_ENV=development
APP_NAME="PathZeo Learning"
API_V1_PREFIX=/api/v1
LOG_LEVEL=INFO

SECRET_KEY=replace-with-at-least-32-random-bytes-secure-hex-or-base64
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=14
ALLOWED_ORIGINS=http://localhost:8000,http://127.0.0.1:8000,https://localhost:8000

DATABASE_URL=postgresql://postgres.xxx:password@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres

AI_PROVIDER=gemini
GEMINI_API_KEY=your-gemini-key
GEMINI_MODEL=gemini-3.8-flash

# Email Service (SMTP or Resend HTTPS API)
EMAIL_PROVIDER=smtp
SMTP_HOST=smtp.your-provider.com
SMTP_PORT=587
SMTP_USE_TLS=true
SMTP_USE_SSL=false
SMTP_USER=your-smtp-username
SMTP_PASSWORD=your-smtp-password
SMTP_FROM_NAME="PathZeo Learning"
SMTP_FROM_EMAIL=verified-sender@your-domain.com

COOKIE_SECURE=false
ENFORCE_HTTPS=false
```
</details>

---

## 🧪 Testing & Verification

The project includes a comprehensive test suite covering OWASP security, authentication edge cases, race conditions, and video ingestion workflows.

```bash
# Run complete test suite
python -m pytest backend -v
```

```text
============================= test session starts =============================
collected 25 items

backend/tests/test_app.py::test_health_and_frontend_pages PASSED         [  4%]
backend/tests/test_app.py::test_auth_dob_minor_validation_and_reset PASSED [ 24%]
backend/tests/test_security_audit.py::test_1_prevent_email_enumeration PASSED [ 32%]
backend/tests/test_security_audit.py::test_4_login_brute_force PASSED    [ 36%]
backend/tests/test_security_audit.py::test_8_token_rotation PASSED       [ 44%]
backend/tests/test_security_audit.py::test_17_administrator_mfa PASSED   [ 72%]
backend/tests/test_stage2_security.py::test_sql_injection PASSED         [ 80%]
backend/tests/test_stage2_security.py::test_concurrent_refresh PASSED    [ 92%]

====================== 25 passed in 8.91s (100% SUCCESS) ======================
```

---

## 🚀 Production Deployment (Render)

PathZeo Learning is configured for zero-friction deployment on platforms like **Render**, **Railway**, or **Fly.io**.

### Render Settings:
* **Environment:** `Python 3`
* **Root Directory:** `.`
* **Build Command:** `pip install -r backend/requirements.txt`
* **Start Command:** `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
* **Health Check Path:** `/health`

> [!NOTE]
> In production, provide all sensitive variables (`DATABASE_URL`, `SECRET_KEY`, `SMTP_PASSWORD` or `RESEND_API_KEY`, `GEMINI_API_KEY`) through the cloud provider's encrypted dashboard. Never check `.env` into Git!

### Email delivery setup

1. Copy `.env.example` to `.env` for local development. For deployment, set the values as encrypted environment variables in the backend hosting provider.
2. Use `EMAIL_PROVIDER=smtp` only when the host permits outbound SMTP. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM_EMAIL`, and, for authenticated SMTP, both `SMTP_USER` and `SMTP_PASSWORD`.
3. If SMTP fails with a network error such as `Network is unreachable`, use the HTTPS API instead: set `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, and `SMTP_FROM_EMAIL` to a sender address on a domain verified in Resend. HTTPS avoids SMTP ports; a verified sender/domain and Resend account are required.
4. Restart/redeploy the backend after changing environment variables. Keep credentials out of Git and do not put them in frontend configuration.

The app sends registration/resend OTPs, password-reset instructions, and email-change verification to the individual account's address. It does not broadcast private authentication messages to every account. Delivery depends on provider credentials, policy/quotas, and a verified sender; production startup validates the selected provider's required configuration.

---

## 🤝 Contributing & Community

Contributions are what make the open-source community an incredible place to learn, inspire, and create!

1. **Fork the Project**
2. **Create your Feature Branch** (`git checkout -b feature/AmazingFeature`)
3. **Commit your Changes** (`git commit -m 'feat: Add AmazingFeature'`)
4. **Push to the Branch** (`git push origin feature/AmazingFeature`)
5. **Open a Pull Request**

---

<div align="center">
  <sub>Built with ❤️ by the <strong>PathZeo Learning Team</strong>. Designed for deep understanding, lifelong mastery, and accessible education.</sub>
</div>
