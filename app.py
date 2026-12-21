import os
import re
import sqlite3
from io import BytesIO
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, g, jsonify, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
from PIL import Image, UnidentifiedImageError

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-production")
DB_PATH = os.environ.get("DB_PATH", "dollania.db")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024 + 256 * 1024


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
      email TEXT COLLATE NOCASE,
      bio TEXT NOT NULL DEFAULT '',
      avatar_data BLOB,
      avatar_mime TEXT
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
    if "bio" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN bio TEXT NOT NULL DEFAULT ''")
    if "avatar_data" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN avatar_data BLOB")
    if "avatar_mime" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN avatar_mime TEXT")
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
            "SELECT id, username, name, email, bio, avatar_mime, role, balance, happiness, created_at FROM users WHERE id=?",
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


@app.get("/profile/<username>")
@login_required
def profile(username):
    person = get_db().execute(
        "SELECT id, username, name, bio, avatar_mime, role, created_at, balance, happiness FROM users WHERE username=? COLLATE NOCASE",
        (username,)
    ).fetchone()
    if person is None:
        abort(404)
    return render_template("profile.html", person=person, is_owner=(person["id"] == session["user_id"]))


@app.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    db = get_db()
    person = db.execute("SELECT id, username, name, bio FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        bio = request.form.get("bio", "").strip()
        avatar = request.files.get("avatar")
        remove_avatar = request.form.get("remove_avatar") == "1"
        if not name or len(name) > 50:
            flash("Имя обязательно и должно быть не длиннее 50 символов.")
        elif len(bio) > 300:
            flash("Описание профиля не должно превышать 300 символов.")
        else:
            avatar_data = None
            avatar_mime = None
            if avatar and avatar.filename:
                raw = avatar.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    flash("Аватар должен быть не больше 2 МБ.")
                    return render_template("edit_profile.html", person=person)
                try:
                    image = Image.open(BytesIO(raw))
                    image.verify()
                    if image.format not in ("PNG", "JPEG", "WEBP", "GIF"):
                        raise ValueError("unsupported image")
                    avatar_mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}[image.format]
                    avatar_data = raw
                except (UnidentifiedImageError, OSError, ValueError):
                    flash("Загрузите изображение в формате PNG, JPG, WEBP или GIF.")
                    return render_template("edit_profile.html", person=person)
            if avatar_data is not None:
                db.execute("UPDATE users SET name=?, bio=?, avatar_data=?, avatar_mime=? WHERE id=?", (name, bio, avatar_data, avatar_mime, session["user_id"]))
            elif remove_avatar:
                db.execute("UPDATE users SET name=?, bio=?, avatar_data=NULL, avatar_mime=NULL WHERE id=?", (name, bio, session["user_id"]))
            else:
                db.execute("UPDATE users SET name=?, bio=? WHERE id=?", (name, bio, session["user_id"]))
            db.commit()
            flash("Профиль обновлён.")
            return redirect(url_for("profile", username=person["username"]))
    return render_template("edit_profile.html", person=person)


@app.get("/avatar/<username>")
def avatar(username):
    person = get_db().execute("SELECT avatar_data, avatar_mime FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if person is None or not person["avatar_data"]:
        abort(404)
    response = send_file(BytesIO(person["avatar_data"]), mimetype=person["avatar_mime"] or "application/octet-stream", max_age=300)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health")
def health():
    return jsonify({"status": "ok", "app": "Dollania Online"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
