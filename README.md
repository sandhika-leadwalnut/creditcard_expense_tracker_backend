# Expense Tracker API (LW / CW)

Backend for the LeadWalnut and CodeWalnut credit card expense tracker. Finance uploads the monthly card statement PDF, the API extracts every transaction, tags vendor and category, assigns LW / CW, flags rows that need an invoice and tracks TDS.

**Stack:** Python 3.11+, FastAPI, MongoDB (Atlas), pdfplumber

## What it does

- Sign-in with JWT and roles (admin, finance, viewer)
- Statement upload: reads Kotak Corporate and Kotak Solitaire Business Credit Card PDFs, checks the total against the statement and blocks duplicate uploads
- Auto-tagging from vendor rules (vendor, category, subscription)
- Company from the card (Settings → Cards), with LW / CW / % split per row
- Invoice rules: vendor payments always; other non-subscription rows above ₹10,000
- Invoices, statement PDFs and supporting files stored in MongoDB (GridFS)
- TDS per row: section, rate or manual amount, deposit status, challan
- Month lock, audit log, reports and CSV export

## Run locally

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # Mac/Linux: cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs

### .env settings

| Key | Meaning |
|---|---|
| `MONGO_URI` | Atlas connection string. `mongomock://localhost` runs in memory for a quick demo (data is lost on restart) |
| `MONGO_DB` | Database name, e.g. `expense_tracker` |
| `JWT_SECRET` | Long random string (`openssl rand -hex 32`) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | First admin, created only when the database is empty |
| `ALLOWED_EMAIL_DOMAINS` | Domains allowed for users |
| `INVOICE_THRESHOLD` | Amount above which an invoice is required (default 10000) |
| `CORS_ORIGINS` | Frontend URLs allowed to call the API, comma separated |

Your IP must be in Atlas → Network Access → IP Access List, or startup fails with an SSL handshake error.

## Tests

```bash
set SAMPLE_STATEMENT=C:\path\to\statement.pdf     # optional, enables the upload tests
pytest -q
```

## Deployment (current)

Runs on the LW server at `https://expense-api.leadwalnut.com` (nginx + Let's Encrypt → uvicorn on port 8010, systemd service `expense-api`).

Update after pushing to GitHub:

```bash
cd ~/credit-card-expense-backend
git pull
.venv/bin/pip install -r requirements.txt     # only if requirements.txt changed
systemctl restart expense-api
```

Logs: `journalctl -u expense-api -f`

## Project layout

```
app/
  main.py            app setup, CORS, routers
  config.py, db.py   settings and MongoDB connection
  security.py        password hashing, JWT, roles
  parsers/           one parser per statement format (kotak_corporate.py, kotak_solitaire.py) + registry.py
  services/          rules.py (tagging, invoice, TDS, allocation), storage.py (GridFS), seed.py
  routers/           auth, statements, transactions, masterdata, reports
tests/               API tests (in-memory MongoDB)
```

To support a new bank, add a parser in `app/parsers/` and register it in `registry.py`.

Never commit `.env`, statements or invoices.
