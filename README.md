<div align="center">

# ✉️ AutoMail

**An intelligent, policy-controlled cold outreach and recruiter communication engine.**  
_AI drafts personalized, tailored emails grounded in your verified experience — with deterministic safety gates, anti-hallucination checks, and human-in-the-loop review._

[![Python](https://img.shields.io/badge/Python-3.12+-blue.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16.3+-black.svg?style=flat-square&logo=next.js&logoColor=white)](https://nextjs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791.svg?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Ruff](https://img.shields.io/badge/Linter-Ruff-orange.svg?style=flat-square)](https://github.com/astral-sh/ruff)
[![Mypy](https://img.shields.io/badge/Type%20Check-Mypy%20Strict-blue.svg?style=flat-square)](https://mypy-lang.org/)
[![Tests](https://img.shields.io/badge/Tests-147%20Passing-brightgreen.svg?style=flat-square)]()

[Features](#-key-features) • [Workflow](#-end-to-end-workflow) • [Quickstart](#-quickstart) • [Resume & Links](#-resume--link-whitelisting) • [Architecture](#-architecture) • [Contributing](#-contributing--community)

</div>

---

## 🌟 Overview

**AutoMail** is a privacy-first, single-user email outreach system tailored for high-conviction job searches and recruiter outreach.

Unlike generic mass-email tools or unconstrained AI spammers, AutoMail enforces a **strict transactional pre-send gate**:

- **Zero Hallucination**: AI agents (Gemini / Ollama / OpenAI / Claude) compose messages strictly constrained to your **verified claim registry** and **allowlisted resume/portfolio URLs**.
- **Human-in-the-Loop Review**: Every single draft is held for operator approval before entering the send queue.
- **$0 Infrastructure Cost**: Operates on local PostgreSQL (Docker), your personal Gmail API connection, and optional free-tier LLMs (Gemini / Ollama) — zero external SaaS dependencies.
- **Developer-Friendly Dev Mode**: In development mode, all background jobs execute inline automatically inside the request — **no separate terminal worker commands needed**.

---

## 🚀 Key Features

- **🛡️ Policy-Gated Send Orchestration**: Transactional check of approval hash, tamper detection, suppression list, daily sending rate limits, and safety halts before dispatch.
- **📄 Resume PDF & Portfolio Allowlist**: Seamlessly link your Google Drive PDF resume, portfolio, GitHub, and LinkedIn directly in emails with automatic URL validation.
- **🤖 Deterministic & Agentic Drafting**: Flexible dual drafting modes:
  - _Deterministic_: Jinja2 template rendering using verified facts.
  - _Agentic_: LLM-driven personalized layout with anti-hallucination verification.
- **📊 Multi-Source Contact Ingestion**: Upload CSV/Excel contact sheets or establish bi-directional live synchronization with **Google Sheets** (with conflict quarantine).
- **⚡ Dual Frontend Surfaces**:
  - **Modern Next.js 16 UI** (`/web`): React 19, Tailwind CSS, Turbopack, and server actions.
  - **Lightweight Jinja2 + HTMX UI**: Fast server-rendered alternative with zero JavaScript dependencies.
- **🔐 Enterprise-Grade Privacy & Encryption**:
  - Tokens and OAuth credentials stored in native **macOS Keychain**.
  - PII (emails, addresses, phone numbers) encrypted in PostgreSQL using **Fernet (AES-128-CBC + HMAC-SHA256)**.
- **🔄 Auto-Reconciliation & Recovery**: Automatic DSN bounce classification, follow-up scheduling, dead-letter queue (DLQ) replay, and encrypted backup/restore drills.

---

## 🔄 End-to-End Workflow

```mermaid
flowchart LR
    A["1. Connect (/settings)<br/>Gmail & Sheets OAuth"] --> B["2. Ingest (/import or /sync)<br/>Upload CSV or Sync Sheet"]
    B --> C["3. Registry (/claims)<br/>Verify Claims & Resume Links"]
    C --> D["4. Campaign (/campaigns)<br/>Create Campaign"]
    D --> E["5. Lifecycle<br/>Validate ➔ Approve ➔ Start"]
    E --> F["6. Human Review (/drafts)<br/>Approve or Edit Drafts"]
    F --> G["7. Enqueue & Send<br/>Dispatch via Gmail"]
```

---

## ⚡ Quickstart

### Prerequisites

- **Python 3.12+**
- **Node.js 18+** & `npm`
- **Docker** & Docker Compose (for PostgreSQL)
- macOS (recommended for Keychain integration) or Linux

---

### 1. Clone & Bootstrap

```bash
# Clone the repository
git clone https://github.com/your-username/automail.git
cd automail

# Run one-time bootstrap (virtualenv, dependencies, Docker DB, Keychain keys, migrations)
make bootstrap
```

### 2. Reset Database with Your Details

Wipe dummy test data and configure your personal sending identity and resume URL:

```bash
.venv/bin/python scripts/clean_data.py \
  --email "your_email@gmail.com" \
  --name "Your Full Name" \
  --address "City, Country" \
  --headline "Software Engineer | Backend & AI" \
  --links "https://drive.google.com/file/d/YOUR_RESUME_ID/view,https://linkedin.com/in/yourprofile"
```

### 3. Start Application

Open two terminal tabs:

```bash
# Terminal 1: Backend API (FastAPI)
make dev

# Terminal 2: Modern Web UI (Next.js)
make web
```

Open **[http://localhost:3000](http://localhost:3000)** in your browser!

---

## 📄 Resume & Link Whitelisting

When reaching out to hiring managers and recruiters, linking your resume via cloud storage (e.g. Google Drive, Notion, GitHub) is the highest-deliverability approach.

AutoMail provides first-class URL validation:

1. Open the UI at **[`/claims`](http://localhost:3000/claims)**.
2. Under **"Allowed Resume & Profile Links"**, paste your Google Drive Resume PDF view link, portfolio, and LinkedIn.
3. Click **"Save Allowed Links"**.
4. The AI drafting and QA engine will allow these links to be embedded into outreach templates while blocking unverified external URLs.

---

## 📁 Repository Layout

```text
automail/
├── app/
│   ├── agents/          # AI drafting agent, LLM gateway & QA rule engine
│   ├── api/             # FastAPI endpoints (REST /api/v1 + Jinja2 UI)
│   ├── core/            # Configuration, cryptography, OAuth & security
│   ├── db/              # SQLAlchemy async models, session & Alembic migrations
│   ├── domain/          # State machines, compliance policies & template linter
│   ├── observability/   # Metrics, system health alerts & audit logging
│   ├── providers/       # Transport adapters (Gmail API, Fake dev provider, MIME)
│   ├── services/        # Orchestrators (campaigns, drafts, sends, sync, recovery)
│   ├── sync/            # Google Sheets 2-way sync engine
│   └── workers/         # Runner, queue handlers & dev inline executor
├── web/                 # Next.js 16 + Tailwind CSS control plane
├── docs/                # Architecture records (ADRs), data models & setup guides
├── scripts/             # Backup, clean_data, seeds & restore drills
└── tests/               # Unit, integration, security & regression test suites
```

---

## 🛡️ Security & Compliance Invariants

- **The Send Invariant**: No email can ever be dispatched unless:
  1. The contact is verified as eligible and not on the suppression list.
  2. The draft content hash matches its approved state exactly (anti-tampering).
  3. All referenced claims and URLs are verified in the claim registry.
  4. Sending identity has available rate limit tokens and no active safety halts.
  5. The email contains a compliant CAN-SPAM physical address and opt-out footer.
- **Encrypted Local Storage**: Sensitive data in the database is encrypted at rest using Fernet encryption derived from a master key in macOS Keychain.
- **Safety Tripwires**: Live Gmail auth errors automatically trigger a safety halt on the affected identity.

---

## 🛠️ Development & Quality Commands

```bash
# Run test suite
make test

# Code formatting and autofix
make fmt

# Static analysis and lint check
make lint

# Strict typechecking with mypy
make typecheck

# Encrypted backup creation
make backup

# Test recovery and restore drill
make restore-drill
```

---

## 🤝 Contributing & Community

We welcome contributions, bug reports, and suggestions from developers, career advisors, and AI practitioners!

- **🐛 Found a bug?** Open an issue with reproduction steps and environment details.
- **💡 Feature ideas?** Start a discussion or submit an Architecture Decision Record (ADR) draft in [`docs/adr/`](docs/adr/).
- **🛠️ Pull Requests**:
  1. Fork and create your branch from `main`.
  2. Ensure all quality gates pass: `make fmt && make lint && make typecheck && make test`.
  3. Submit your PR with a clear summary of changes.

---

## 💡 Guiding Philosophy

> *"High-conviction job outreach is not a numbers game of mass AI spam — it is about delivering truthful, personalized, and respectful communication to teams where you can make a real impact."*

AutoMail was engineered to bring **privacy, compliance, and zero-hallucination guarantees** to individual job seekers. If you find this project valuable for your search, please consider giving it a ⭐️ on GitHub!
