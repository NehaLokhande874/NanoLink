<<<<<<< HEAD
# NanoLink
Compact URL shortener and real-time click analytics web app built with Flask, SQLite, and Base62 encoding.
=======
# NanoLink — URL Shortener & Click Analytics Web Application

NanoLink is a lightweight, full-stack URL shortener and real-time click analytics web application built with **Python (Flask)**, **SQLite/SQL**, and **HTML5/CSS3/JavaScript**.

## Features
- **Base62 Short-Code Generation & Custom Aliases:** Generates unique 6-character codes or validates custom 3–15 character alphanumeric aliases.
- **URL Validation & HTTP 302 Redirects:** Validates destination URLs using `urllib.parse` and handles invalid codes cleanly with HTTP `404` responses.
- **Indexed Relational Storage & Click Tracking:** Uses an indexed SQLite table (`idx_short_code`) for fast lookups and atomic click counter increments.
- **RESTful JSON API:** Includes `POST /api/shorten` and `GET /api/stats/<short_code>` endpoints for programmatic integration.

## Setup & Local Execution
```bash
git clone [https://github.com/NehaLokhande874/nanolink-url-shortener.git](https://github.com/NehaLokhande874/nanolink-url-shortener.git)
cd nanolink-url-shortener
pip install -r requirements.txt
python app.py
>>>>>>> bb4441c (Initial commit: NanoLink URL shortener and click analytics)
