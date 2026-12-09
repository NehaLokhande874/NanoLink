# NanoLink — URL Shortener & Click Analytics Web Application

**Live App:** [https://nanolink-qod6.onrender.com](https://nanolink-qod6.onrender.com)

NanoLink is a full-stack URL shortener and real-time click analytics web application built with **Python (Flask)**, **PostgreSQL (Neon) / SQLite**, **Gunicorn**, and **HTML5/CSS3/JavaScript**.

## Features
- **Base62 Short-Code Generation & Custom Aliases:** Encodes link IDs into compact Base62 short codes or validates custom 1–15 character alphanumeric aliases.
- **URL Validation & HTTP 302 Redirects:** Validates destination URLs using `urllib.parse` and redirects valid short links with HTTP 302 while tracking clicks.
- **Persistent Storage & Analytics:** Uses Neon PostgreSQL in production (`DATABASE_URL`) with SQLite fallback locally, keeping link records and click counts intact across restarts and redeploys.
- **Access & Link History:** Supports admin authentication, hardened session cookies, session-scoped visitor link history, and dual copy-link / alias clipboard support.
- **RESTful JSON API:** Includes `POST /api/shorten` and `GET /api/stats/<short_code>` endpoints for programmatic link creation and stats lookup.

## Setup & Local Execution
```bash
git clone [https://github.com/NehaLokhande874/nanolink-url-shortener.git](https://github.com/NehaLokhande874/nanolink-url-shortener.git)
cd nanolink-url-shortener
pip install -r requirements.txt
python app.py