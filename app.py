import os
import sqlite3
import uuid
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse

import psycopg2
from psycopg2.extras import RealDictCursor
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    session,
)
from werkzeug.security import check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "nanolink-dev-secret-key")

# Session cookie hardening
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("RENDER") == "true"

DB_NAME = "nanolink.db"
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

# Admin credentials read strictly from environment variables
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "")
ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")

# Base62 alphabet: 62 characters -> IDs 1..61 are 1 char, 62..3843 are 2 chars
BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
BASE = len(BASE62)


def use_postgres() -> bool:
    return bool(DATABASE_URL)


def ph() -> str:
    return "%s" if use_postgres() else "?"


def get_db():
    if use_postgres():
        db_url = DATABASE_URL
        if db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql://", 1)
        return psycopg2.connect(db_url, cursor_factory=RealDictCursor)

    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    if use_postgres():
        cur.execute("""
            CREATE TABLE IF NOT EXISTS links (
                id SERIAL PRIMARY KEY,
                original_url TEXT NOT NULL,
                short_code TEXT UNIQUE NOT NULL,
                clicks INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_url TEXT NOT NULL,
                short_code TEXT UNIQUE NOT NULL,
                clicks INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_short_code ON links(short_code)")
    conn.commit()
    cur.close()
    conn.close()


init_db()


def encode_base62(num: int) -> str:
    if num <= 0:
        return BASE62[0]
    chars = []
    while num > 0:
        num, rem = divmod(num, BASE)
        chars.append(BASE62[rem])
    return "".join(reversed(chars))


def is_admin() -> bool:
    return bool(session.get("is_admin"))


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not is_admin():
            flash("Only admin can perform this action.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)

    return decorated


def record_user_link(link_id: int):
    if isinstance(link_id, bool) or not isinstance(link_id, int):
        return
    owned = get_owned_link_ids()
    if link_id not in owned:
        owned.append(link_id)
        session["my_link_ids"] = owned


def get_owned_link_ids() -> list[int]:
    owned = session.get("my_link_ids", [])
    if not isinstance(owned, list):
        return []
    result = []
    for item in owned:
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            result.append(item)
        elif isinstance(item, str) and item.isdigit():
            result.append(int(item))
    return result


def is_valid_url(url: str) -> bool:
    if not url or "[" in url or "]" in url:
        return False
    try:
        parsed = urlparse(url)
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.netloc)
            and "." in parsed.netloc
        )
    except ValueError:
        return False


def insert_link_and_get_id(cur, original_url: str, temp_code: str, created_at: str) -> int:
    p = ph()
    if use_postgres():
        cur.execute(
            f"INSERT INTO links (original_url, short_code, created_at) VALUES ({p}, {p}, {p}) RETURNING id",
            (original_url, temp_code, created_at),
        )
        return int(cur.fetchone()["id"])

    cur.execute(
        f"INSERT INTO links (original_url, short_code, created_at) VALUES ({p}, {p}, {p})",
        (original_url, temp_code, created_at),
    )
    return int(cur.lastrowid)


def create_short_link(conn, raw_url: str, custom_alias: str = ""):
    original_url = raw_url.strip()
    if not original_url.startswith(("http://", "https://")):
        original_url = "https://" + original_url

    if not is_valid_url(original_url):
        return None, None, "Please enter a valid URL."

    alias = custom_alias.strip()
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    cur = conn.cursor()
    p = ph()

    try:
        if alias:
            if not alias.isalnum() or not (1 <= len(alias) <= 15):
                return None, None, "Custom alias must be 1–15 alphanumeric characters."
            cur.execute(f"SELECT 1 FROM links WHERE short_code = {p}", (alias,))
            if cur.fetchone():
                return None, None, "That custom alias is already taken. Try another."

            temp_code = f"tmp_{uuid.uuid4().hex[:12]}"
            row_id = insert_link_and_get_id(cur, original_url, temp_code, created_at)
            cur.execute(
                f"UPDATE links SET short_code = {p} WHERE id = {p}",
                (alias, row_id),
            )
            conn.commit()
            return alias, row_id, None

        # Insert first to obtain unique auto-increment ID, then encode as compact Base62
        row_id = insert_link_and_get_id(cur, original_url, "pending", created_at)
        short_code = encode_base62(row_id)

        # Fallback if an earlier custom alias already claimed this Base62 string
        cur.execute(f"SELECT 1 FROM links WHERE short_code = {p}", (short_code,))
        while cur.fetchone():
            row_id += 1
            short_code = encode_base62(row_id)
            cur.execute(f"SELECT 1 FROM links WHERE short_code = {p}", (short_code,))

        cur.execute(
            f"UPDATE links SET short_code = {p} WHERE id = {p}",
            (short_code, row_id),
        )
        conn.commit()
        return short_code, row_id, None
    finally:
        cur.close()


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        credentials_configured = bool(ADMIN_USERNAME and ADMIN_PASSWORD_HASH)
        if (
            credentials_configured
            and username == ADMIN_USERNAME
            and check_password_hash(ADMIN_PASSWORD_HASH, password)
        ):
            session["is_admin"] = True
            flash("Logged in as Admin.", "success")
            return redirect(url_for("index"))

        flash("Invalid admin credentials.", "error")

    return render_template("login.html", is_admin=is_admin())


@app.route("/logout", methods=["POST"])
def logout():
    session.pop("is_admin", None)
    flash("Logged out of Admin mode.", "success")
    return redirect(url_for("index"))


@app.route("/", methods=["GET", "POST"])
def index():
    conn = get_db()

    if request.method == "POST":
        raw_url = request.form.get("original_url", "")
        custom_alias = request.form.get("custom_alias", "")

        short_code, link_id, error = create_short_link(conn, raw_url, custom_alias)
        conn.close()

        if error:
            flash(error, "error")
        else:
            record_user_link(link_id)
            flash(f"Short link created: {request.host_url}{short_code}", "success")

        return redirect(url_for("index"))

    admin_mode = is_admin()
    cur = conn.cursor()
    p = ph()

    if admin_mode:
        cur.execute("SELECT * FROM links ORDER BY id DESC")
        links = cur.fetchall()
    else:
        owned_ids = get_owned_link_ids()
        if owned_ids:
            placeholders = ",".join(p for _ in owned_ids)
            cur.execute(
                f"SELECT * FROM links WHERE id IN ({placeholders}) ORDER BY id DESC",
                owned_ids,
            )
            links = cur.fetchall()
        else:
            links = []

    cur.close()
    total_links = len(links)
    total_clicks = sum(link["clicks"] for link in links)
    conn.close()

    return render_template(
        "index.html",
        links=links,
        total_links=total_links,
        total_clicks=total_clicks,
        host_url=request.host_url,
        is_admin=admin_mode,
    )


@app.route("/<short_code>")
def redirect_short_url(short_code):
    conn = get_db()
    cur = conn.cursor()
    p = ph()

    cur.execute(f"SELECT * FROM links WHERE short_code = {p}", (short_code,))
    link = cur.fetchone()

    if link is None:
        cur.close()
        conn.close()
        return (
            render_template(
                "index.html",
                not_found=short_code,
                links=[],
                total_links=0,
                total_clicks=0,
                host_url=request.host_url,
                is_admin=is_admin(),
            ),
            404,
        )

    cur.execute(f"UPDATE links SET clicks = clicks + 1 WHERE id = {p}", (link["id"],))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(link["original_url"], code=302)


@app.route("/delete/<int:link_id>", methods=["POST"])
@admin_required
def delete_link(link_id):
    conn = get_db()
    cur = conn.cursor()
    p = ph()
    cur.execute(f"DELETE FROM links WHERE id = {p}", (link_id,))
    conn.commit()
    cur.close()
    conn.close()
    flash("Link deleted.", "success")
    return redirect(url_for("index"))


# RESTful JSON API Endpoints
@app.route("/api/shorten", methods=["POST"])
def api_shorten():
    data = request.get_json(silent=True) or {}
    raw_url = data.get("original_url") or ""
    custom_alias = data.get("custom_alias") or ""

    conn = get_db()
    short_code, link_id, error = create_short_link(conn, raw_url, custom_alias)
    conn.close()

    if error:
        return jsonify({"error": error}), 400

    record_user_link(link_id)
    return (
        jsonify(
            {
                "short_url": f"{request.host_url}{short_code}",
                "short_code": short_code,
            }
        ),
        201,
    )


@app.route("/api/stats/<short_code>", methods=["GET"])
def api_stats(short_code):
    conn = get_db()
    cur = conn.cursor()
    p = ph()
    cur.execute(f"SELECT * FROM links WHERE short_code = {p}", (short_code,))
    link = cur.fetchone()
    cur.close()
    conn.close()

    if not link:
        return jsonify({"error": "Short code not found"}), 404

    if not is_admin() and link["id"] not in get_owned_link_ids():
        return jsonify({"error": "Forbidden"}), 403

    return jsonify(dict(link)), 200


if __name__ == "__main__":
    app.run(debug=True)