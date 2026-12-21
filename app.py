import os
import re
import sqlite3
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, g, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-production")
DB_PATH = os.environ.get("DB_PATH", "dollania.db")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      username TEXT NOT NULL COLLATE NOCASE UNIQUE,
      password_hash TEXT NOT NULL,
      created_at TEXT NOT NULL,
      role TEXT NOT NULL DEFAULT 'citizen',
      balance INTEGER NOT NULL DEFAULT 100,
      happiness INTEGER NOT NULL DEFAULT 50,
      name TEXT NOT NULL DEFAULT '',
      email TEXT COLLATE NOCASE
    );
    CREATE TABLE IF NOT EXISTS state (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      treasury INTEGER NOT NULL DEFAULT 10000,
      population INTEGER NOT NULL DEFAULT 0,
      name TEXT NOT NULL DEFAULT 'Доллания',
      motto TEXT NOT NULL DEFAULT 'Государство, которое мы строим вместе'
    );
    CREATE TABLE IF NOT EXISTS laws (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      title TEXT NOT NULL,
      body TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'active',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS news (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      title TEXT NOT NULL,
      body TEXT NOT NULL,
      created_at TEXT NOT NULL
    );
    """)
    # Migrate databases created by earlier versions without deleting citizens.
    user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
    if "name" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN name TEXT NOT NULL DEFAULT ''")
    if "email" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN email TEXT COLLATE NOCASE")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique ON users(email COLLATE NOCASE) WHERE email IS NOT NULL AND email != ''")
    db.execute("INSERT OR IGNORE INTO state (id, treasury, population, name, motto) VALUES (1, 10000, 0, 'Доллания', 'Государство, которое мы строим вместе')")
    db.execute("INSERT OR IGNORE INTO laws (id,title,body,status,created_at) VALUES (1,'Основы Доллании','Доллания — единое виртуальное государство. Каждый зарегистрированный участник становится гражданином.','active',?)", (datetime.now(timezone.utc).isoformat(),))
    db.execute("INSERT OR IGNORE INTO news (id,title,body,created_at) VALUES (1,'Добро пожаловать в Долланию','Начинается создание единого виртуального государства. Зарегистрируйтесь, чтобы получить гражданство и участвовать в жизни страны.',?)", (datetime.now(timezone.utc).isoformat(),))
    db.commit()


@app.before_request
def ensure_db():
    init_db()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("register"))
        return view(*args, **kwargs)
    return wrapped


def current_user():
    if session.get("user_id"):
        return get_db().execute(
            "SELECT id, username, name, email, role, balance, happiness, created_at FROM users WHERE id=?",
            (session["user_id"],)
        ).fetchone()
    return None


@app.context_processor
def inject_user():
    return {"current_user": current_user()}


@app.get("/")
def index():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    return redirect(url_for("register"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")

        if not name or len(name) > 50:
            flash("Введите имя (не более 50 символов).")
        elif not re.fullmatch(r"[A-Za-z0-9_]{3,24}", username):
            flash("Логин должен содержать 3–24 символа: только латинские буквы, цифры и _.")
        elif not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            flash("Введите корректный адрес электронной почты.")
        elif len(password) < 8:
            flash("Пароль должен содержать не менее 8 символов.")
        elif password != password_confirm:
            flash("Пароли не совпадают.")
        else:
            db = get_db()
            try:
                cur = db.execute(
                    "INSERT INTO users (name, username, email, password_hash, created_at) VALUES (?,?,?,?,?)",
                    (name, username, email, generate_password_hash(password), datetime.now(timezone.utc).isoformat())
                )
                db.execute("UPDATE state SET population = population + 1 WHERE id=1")
                db.commit()
                session.clear()
                session["user_id"] = cur.lastrowid
                flash("Гражданство Доллании успешно оформлено!")
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                db.rollback()
                existing = db.execute(
                    "SELECT username, email FROM users WHERE username=? COLLATE NOCASE OR email=? COLLATE NOCASE",
                    (username, email)
                ).fetchone()
                if existing and existing["username"].lower() == username.lower():
                    flash("Этот логин уже занят. Выберите другой.")
                else:
                    flash("Этот адрес электронной почты уже зарегистрирован.")
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE username=? COLLATE NOCASE OR email=? COLLATE NOCASE",
            (identifier, identifier)
        ).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("dashboard"))
        flash("Неверный логин или электронная почта либо пароль.")
    return render_template("auth.html", mode="login")


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("register"))


@app.get("/dashboard")
@login_required
def dashboard():
    db = get_db()
    state = db.execute("SELECT * FROM state WHERE id=1").fetchone()
    laws = db.execute("SELECT * FROM laws ORDER BY id DESC").fetchall()
    news = db.execute("SELECT * FROM news ORDER BY id DESC LIMIT 5").fetchall()
    citizens = db.execute("SELECT username, name, role, balance, happiness, created_at FROM users ORDER BY id DESC LIMIT 10").fetchall()
    return render_template("dashboard.html", state=state, laws=laws, news=news, citizens=citizens)


@app.get("/health")
def health():
    return jsonify({"status": "ok", "app": "Dollania Online"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
