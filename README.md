<div align="center">

  <img src="frontend/assets/logo.svg" alt="PathZeo Learning Logo" width="120" style="margin-bottom: 12px;" />

  # 🎓 PathZeo Learning

  <a href="https://git.io/typing-svg">
    <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=22&pause=1200&color=38BDF8&center=true&vCenter=true&width=640&lines=Learn+smarter.+Understand+deeper.+Move+forward.;AI-Powered+Teaching+%26+Deep+Comprehension+Platform;1-Hour+Locked+Study+Blocks+%2B+AI+Quizzes;End-to-End+Enterprise+Security+%2B+Brevo+Transactional+Email" alt="Typing SVG" />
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
    <img src="https://img.shields.io/badge/Email-Brevo%20Transactional%20API-0284c7?style=for-the-badge&logo=brevo&logoColor=white" alt="Brevo Transactional Email API" />
  </p>

  <p align="center">
    <img src="https://img.shields.io/badge/Tests-45%20Passed-brightgreen?style=flat-square&logo=pytest&logoColor=white" alt="Pytest" />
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
        <li><strong>Topic-Based Study Workspace:</strong> Multi-topic selection scopes notes, explanations, diagrams, and quizzes to selected lecture sections.</li>
        <li><strong>30-Minute Study Sessions:</strong> Transcript-timestamped study blocks track topic completion and unlock subsequent sessions.</li>
        <li><strong>Transcript-Optional YouTube Imports:</strong> Chapter metadata provides topics when captions are unavailable; captions are used as optional supporting source material.</li>
        <li><strong>Grounded AI Study Tools:</strong> Existing transcript-backed lectures remain supported; topic summaries and available metadata provide source context for chapter-only videos.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🛡️ Enterprise-Grade Security</h3>
      <ul>
        <li><strong>Email Verification &amp; Password Recovery:</strong> Brevo-delivered single-use OTPs stored as HMAC-SHA256 hashes.</li>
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
| **Email Verification & Recovery** | 🟢 Complete | Brevo Transactional Email API with persisted, single-use OTPs. |
| **Guardian Gate** | 🟢 Complete | DOB calendar widget dynamically checks age; enforces guardian details for &lt;18. |
| **Video Processing** | 🟢 Complete | Single-video and playlist imports, YouTube transcripts, Whisper, and duration-aware study sessions. |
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
        AuthServ --> Brevo[📧 Brevo Transactional Email API]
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
> Configure the Brevo API key, verified sender and OTP hashing secret in `.env`, as well as `GEMINI_API_KEY`, to use email delivery and Gemini topic extraction/study tools. YouTube imports analyze available chapters first and captions optionally; they do not automatically run Whisper. Uploaded-video transcription settings remain unchanged.
> For chapter-only videos, topic AI uses the chapter titles/summaries and video description; captions enable richer AI extraction when available. If neither chapters nor captions are accessible, the import fails explicitly rather than inventing topics.
+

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
Run this command from the `backend` directory (open a terminal there first):
```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
9+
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
| `BREVO_API_KEY` | — | Private Brevo API key used only by the backend |
| `BREVO_SENDER_EMAIL` | — | Sender address verified in Brevo |
| `BREVO_SENDER_NAME` | `AI Teaching Platform` | Sender name shown to recipients |
| `BREVO_API_URL` | Brevo v3 email endpoint | HTTPS Transactional Email API URL |
| `OTP_HASH_SECRET` | — | Dedicated random secret (at least 32 characters), different from `SECRET_KEY` |
| `OTP_EXPIRE_MINUTES` | `5` | OTP validity duration |
| `OTP_COOLDOWN_SECONDS` | `60` | Minimum time between OTP sends to an address |
| `GEMINI_API_KEY` | `...` | Google Gemini API key for caption-based topic extraction, source-grounded study tools, quizzes, and optional uploaded-video transcription |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Selected Gemini model |
| `TRANSCRIPTION_PROVIDER` | `auto` | Uploaded-video transcription provider; YouTube topic extraction does not invoke Whisper |
| `OPENAI_API_KEY` | — | Optional Whisper transcription key for uploaded-video processing |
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
GEMINI_MODEL=gemini-2.5-flash

# Brevo Transactional Email API
BREVO_API_KEY=your-private-brevo-api-key
BREVO_SENDER_EMAIL=verified-sender@your-domain.com
BREVO_SENDER_NAME="AI Teaching Platform"
BREVO_API_URL=https://api.brevo.com/v3/smtp/email
OTP_HASH_SECRET=generate-a-separate-random-secret-at-least-32-characters-long
OTP_EXPIRE_MINUTES=5
OTP_COOLDOWN_SECONDS=60
MAX_OTP_ATTEMPTS=5

COOKIE_SECURE=false
ENFORCE_HTTPS=false
```
</details>

---

## 🧪 Testing & Verification

The test suite includes mocked Brevo API delivery, persisted OTP lifecycle and authentication integration, security controls, and video workflows. Unit tests never make real email requests.

```bash
# Focused transactional email and OTP coverage
python -m pytest backend/tests/test_email_service.py backend/tests/test_otp_flows.py -q

# Complete backend suite
python -m pytest backend -v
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
> Set production values through Render's encrypted environment settings; never check `.env` or provider credentials into Git.

### Email delivery setup

1. Copy `.env.example` to `.env` for local development. Set the Brevo API key and a sender address verified in the Brevo dashboard.
2. Set `OTP_HASH_SECRET` to a cryptographically random secret of at least 32 characters. Keep it separate from `SECRET_KEY`; changing it invalidates outstanding OTPs.
3. Keep the Brevo key exclusively in backend environment settings; never put it in frontend configuration.
4. Apply database migrations from the backend directory with `alembic -c alembic.ini upgrade head`. The latest migration adds YouTube metadata/provenance fields and persistent per-user topic selections without deleting historical transcript, progress, or study-asset records.
5. Restart/redeploy the backend after changing environment variables. Transactional mail is sent over HTTPS to Brevo.

Configure these values in Render (keep the existing PostgreSQL `DATABASE_URL` unchanged):

| Variable | Production value |
| :--- | :--- |
| `APP_ENV` | `production` |
| `DATABASE_URL` | Existing Render PostgreSQL connection |
| `SECRET_KEY` | Random secret, at least 32 characters |
| `OTP_HASH_SECRET` | Different random secret, at least 32 characters |
| `BREVO_API_KEY` | Private Brevo API key |
| `BREVO_SENDER_EMAIL` | Sender address verified in Brevo |
| `BREVO_SENDER_NAME` | `AI Teaching Platform` |
| `BREVO_API_URL` | `https://api.brevo.com/v3/smtp/email` |
| `FRONTEND_URL` | `https://ai-powered-teaching-palteform.onrender.com` |
| `ALLOWED_ORIGINS` | `https://ai-powered-teaching-palteform.onrender.com` |
| `ENFORCE_HTTPS` | `true` |

Use Render's Pre-Deploy Command for `cd backend && alembic -c alembic.ini upgrade head` if enabled for the service. Render terminates TLS and forwards HTTPS to the application; production cookies are marked secure automatically.

The app sends registration/resend OTPs, password-reset codes, and email-change verification to the individual account's address. Codes expire after five minutes, have a 60-second resend cooldown and five incorrect attempts, and are stored as HMAC-SHA256 hashes in PostgreSQL. Delivery depends on valid Brevo credentials, account limits and a verified sender.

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
