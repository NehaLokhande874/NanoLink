import sqlite3
from datetime import datetime
from urllib.parse import urlparse
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify

app = Flask(__name__)
app.secret_key = "nanolink-dev-secret-key"
DB_NAME = "nanolink.db"

# Base62 alphabet: 62 characters -> IDs 1..61 are 1 char, 62..3843 are 2 chars
BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
BASE = len(BASE62)


def encode_base62(num: int) -> str:
    if num <= 0:
        return BASE62[0]
    chars = []
    while num > 0:
        num, rem = divmod(num, BASE)
        chars.append(BASE62[rem])
    return "".join(reversed(chars))


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_url TEXT NOT NULL,
            short_code TEXT UNIQUE NOT NULL,
            clicks INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_short_code ON links(short_code)")
    conn.commit()
    conn.close()


init_db()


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


def create_short_link(conn, raw_url: str, custom_alias: str = ""):
    original_url = raw_url.strip()
    if not original_url.startswith(("http://", "https://")):
        original_url = "https://" + original_url

    if not is_valid_url(original_url):
        return None, "Please enter a valid URL."

    alias = custom_alias.strip()
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    if alias:
        if not alias.isalnum() or not (1 <= len(alias) <= 15):
            return None, "Custom alias must be 1–15 alphanumeric characters."
        if conn.execute("SELECT 1 FROM links WHERE short_code = ?", (alias,)).fetchone():
            return None, "That custom alias is already taken. Try another."

        cursor = conn.execute(
            "INSERT INTO links (original_url, short_code, created_at) VALUES (?, ?, ?)",
            (original_url, f"tmp_{datetime.now().timestamp()}", created_at),
        )
        row_id = cursor.lastrowid
        conn.execute(
            "UPDATE links SET short_code = ? WHERE id = ?",
            (alias, row_id),
        )
        conn.commit()
        return alias, None

    # Insert first to obtain unique auto-increment ID, then encode as compact Base62
    cursor = conn.execute(
        "INSERT INTO links (original_url, short_code, created_at) VALUES (?, ?, ?)",
        (original_url, "pending", created_at),
    )
    row_id = cursor.lastrowid
    short_code = encode_base62(row_id)

    # Fallback if an earlier custom alias already claimed this Base62 string
    while conn.execute("SELECT 1 FROM links WHERE short_code = ?", (short_code,)).fetchone():
        row_id += 1
        short_code = encode_base62(row_id)

    conn.execute(
        "UPDATE links SET short_code = ? WHERE id = ?",
        (short_code, row_id),
    )
    conn.commit()
    return short_code, None


@app.route("/", methods=["GET", "POST"])
def index():
    conn = get_db()

    if request.method == "POST":
        raw_url = request.form.get("original_url", "")
        custom_alias = request.form.get("custom_alias", "")

        short_code, error = create_short_link(conn, raw_url, custom_alias)
        conn.close()

        if error:
            flash(error, "error")
        else:
            flash(f"Short link created: {request.host_url}{short_code}", "success")

        return redirect(url_for("index"))

    links = conn.execute("SELECT * FROM links ORDER BY id DESC").fetchall()
    total_links = len(links)
    total_clicks = sum(link["clicks"] for link in links)
    conn.close()

    return render_template(
        "index.html",
        links=links,
        total_links=total_links,
        total_clicks=total_clicks,
        host_url=request.host_url,
    )


@app.route("/<short_code>")
def redirect_short_url(short_code):
    conn = get_db()
    link = conn.execute(
        "SELECT * FROM links WHERE short_code = ?", (short_code,)
    ).fetchone()

    if link is None:
        conn.close()
        return (
            render_template(
                "index.html",
                not_found=short_code,
                links=[],
                total_links=0,
                total_clicks=0,
                host_url=request.host_url,
            ),
            404,
        )

    conn.execute("UPDATE links SET clicks = clicks + 1 WHERE id = ?", (link["id"],))
    conn.commit()
    conn.close()
    return redirect(link["original_url"], code=302)


@app.route("/delete/<int:link_id>", methods=["POST"])
def delete_link(link_id):
    conn = get_db()
    conn.execute("DELETE FROM links WHERE id = ?", (link_id,))
    conn.commit()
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
    short_code, error = create_short_link(conn, raw_url, custom_alias)
    conn.close()

    if error:
        return jsonify({"error": error}), 400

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
    link = conn.execute(
        "SELECT * FROM links WHERE short_code = ?", (short_code,)
    ).fetchone()
    conn.close()

    if not link:
        return jsonify({"error": "Short code not found"}), 404

    return jsonify(dict(link)), 200


if __name__ == "__main__":
    app.run(debug=True)