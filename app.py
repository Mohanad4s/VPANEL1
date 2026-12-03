import os, sqlite3, secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash

APP = Flask(__name__)
APP.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
DB_PATH = os.environ.get("DB_PATH", "/data/vpanel.db")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

def db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            traffic_gb INTEGER NOT NULL,
            duration_days INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
        )""")

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

@APP.route("/health")
def health():
    return {"status": "ok"}

@APP.route("/login", methods=["GET", "POST"])
def login():
    if not ADMIN_PASSWORD:
        return render_template("setup.html"), 503
    if request.method == "POST":
        user = request.form.get("username", "")
        password = request.form.get("password", "")
        if secrets.compare_digest(user, ADMIN_USER) and secrets.compare_digest(password, ADMIN_PASSWORD):
            session.clear()
            session["logged_in"] = True
            return redirect(url_for("dashboard"))
        flash("نام کاربری یا رمز عبور اشتباه است.", "error")
    return render_template("login.html")

@APP.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))

@APP.route("/")
@login_required
def dashboard():
    with db() as con:
        clients = con.execute("SELECT * FROM clients ORDER BY id DESC").fetchall()
    active = sum(1 for c in clients if c["status"] == "active" and c["expires_at"] > datetime.now(timezone.utc).isoformat())
    expired = len(clients) - active
    return render_template("dashboard.html", clients=clients, active=active, expired=expired)

@APP.route("/clients", methods=["POST"])
@login_required
def add_client():
    username = request.form.get("username", "").strip()
    try:
        traffic = int(request.form.get("traffic_gb", ""))
        days = int(request.form.get("duration_days", ""))
        if not username or len(username) > 40 or traffic < 1 or days < 1 or traffic > 100000 or days > 3650:
            raise ValueError()
    except ValueError:
        flash("نام کاربری، حجم و مدت معتبر وارد کنید.", "error")
        return redirect(url_for("dashboard"))
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=days)
    try:
        with db() as con:
            con.execute("INSERT INTO clients(username, traffic_gb, duration_days, created_at, expires_at) VALUES(?,?,?,?,?)",
                (username, traffic, days, now.isoformat(), expires.isoformat()))
        flash("اشتراک ثبت شد.", "success")
    except sqlite3.IntegrityError:
        flash("این نام کاربری قبلاً ثبت شده است.", "error")
    return redirect(url_for("dashboard"))

@APP.route("/clients/<int:client_id>/toggle", methods=["POST"])
@login_required
def toggle_client(client_id):
    with db() as con:
        row = con.execute("SELECT status FROM clients WHERE id=?", (client_id,)).fetchone()
        if row:
            new_status = "disabled" if row["status"] == "active" else "active"
            con.execute("UPDATE clients SET status=? WHERE id=?", (new_status, client_id))
    return redirect(url_for("dashboard"))

@APP.route("/clients/<int:client_id>/delete", methods=["POST"])
@login_required
def delete_client(client_id):
    with db() as con:
        con.execute("DELETE FROM clients WHERE id=?", (client_id,))
    flash("کاربر حذف شد.", "success")
    return redirect(url_for("dashboard"))

if __name__ == "__main__":
    init_db()
    APP.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
