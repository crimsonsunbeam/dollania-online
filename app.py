import os
import re
import hashlib
import secrets
import smtplib
import libsql
from email.message import EmailMessage
from io import BytesIO
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, g, jsonify, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-production")
TURSO_DATABASE_URL = os.environ.get("TURSO_DATABASE_URL")
TURSO_AUTH_TOKEN = os.environ.get("TURSO_AUTH_TOKEN")
if not TURSO_DATABASE_URL or not TURSO_AUTH_TOKEN:
    raise RuntimeError("TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are required.")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024 + 256 * 1024

_RU_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")


def format_dollania_date(value, include_time=False):
    if not value:
        return ""
    raw = str(value).strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        try:
            parsed = datetime.combine(datetime.strptime(raw[:10], "%Y-%m-%d").date(), datetime.min.time())
        except (TypeError, ValueError):
            return raw
    result = f"{parsed.day} {_RU_MONTHS[parsed.month - 1]} {parsed.year}"
    if include_time and len(raw) > 10:
        result += f", {parsed.hour:02d}:{parsed.minute:02d}"
    return result


app.add_template_filter(format_dollania_date, "dollania_date")

TRANSLATIONS = {
    "ГРАЖДАНИН ДОЛЛАНИИ": "CITIZEN OF DOLLANIA",
    "Мой профиль": "My profile",
    "Выйти": "Log out",
    "Граждане": "Citizens",
    "Государственная казна (DVCU)": "State treasury (DVCU)",
    "Ваш баланс (DVCU)": "Your balance (DVCU)",
    "ОБЩЕНИЕ ГРАЖДАН": "CITIZEN COMMUNITY",
    "Общий чат Доллании": "Dollania public chat",
    "Общайтесь с другими гражданами в реальном времени.": "Chat with other citizens in real time.",
    "Открыть чат →": "Open chat",
    "ГОСУДАРСТВО": "STATE",
    "Основы страны": "About the state",
    "Граждане могут участвовать в общественной жизни, развивать экономику и влиять на будущее страны.": "Citizens can participate in public life, develop the economy, and shape the country's future.",
    "Каждый зарегистрированный участник становится гражданином Доллании.": "Every registered participant becomes a citizen of Dollania.",
    "Зарегистрируйтесь, чтобы получить гражданство и участвовать в жизни страны.": "Register to become a citizen and take part in the country's life.",
    "● Действует": "● Active",
    "Ваш статус": "Your status",
    "Дата регистрации": "Registration date",
    "Дата рождения": "Date of birth",
    "Не указана": "Not provided",
    "Дата рождения не может быть в будущем.": "Date of birth cannot be in the future.",
    "Укажите корректную дату рождения.": "Enter a valid date of birth.",
    "ИНФОРМАЦИЯ": "INFORMATION",
    "Новости страны": "National news",
    "ЗАКОНОДАТЕЛЬСТВО": "LEGISLATION",
    "Законы Доллании": "Laws of Dollania",
    "ОБЩЕСТВО": "COMMUNITY",
    "Новые граждане": "New citizens",
    "Главная": "Home",
    "Чат": "Chat",
    "Профиль": "Profile",
    "Настройки": "Settings",
    "Основная навигация": "Main navigation",
    "← На главную": "← Home",
    "Здесь все граждане могут общаться друг с другом.": "All citizens can chat with each other here.",
    "● Общий чат": "● Public chat",
    "Пока сообщений нет. Начните разговор!": "No messages yet. Start a conversation!",
    "Напишите сообщение...": "Write a message...",
    "До 500 символов": "Up to 500 characters",
    "Отправить": "Send",
    "Статус": "Status",
    "На счету": "Balance",
    "Последняя активность": "Last active",
    "Неизвестно": "Unknown",
    "Редактировать профиль": "Edit profile",
    "Этот гражданин пока ничего не рассказал о себе.": "This citizen hasn't shared anything about themselves yet.",
    "ЛИЧНЫЙ КАБИНЕТ": "ACCOUNT",
    "Редактирование профиля": "Edit profile",
    "Измените логин, имя, описание и аватар.": "Change your username, name, bio, and avatar.",
    "Логин": "Username",
    "Имя": "Name",
    "О себе": "About me",
    "Аватар (PNG, JPG, WEBP или GIF, до 2 МБ)": "Avatar (PNG, JPG, WEBP, or GIF, up to 2 MB)",
    "Удалить текущий аватар": "Remove current avatar",
    "Сохранить профиль": "Save profile",
    "← Вернуться в профиль": "← Back to profile",
    "3–24 символа: латинские буквы, цифры и _.": "3–24 characters: Latin letters, numbers, and _.",
    "Расскажите о себе (до 300 символов)": "Tell us about yourself (up to 300 characters)",
    "Регистрация": "Register",
    "Вход": "Sign in",
    "Станьте гражданином": "Become a citizen",
    "С возвращением": "Welcome back",
    "Создайте аккаунт, чтобы начать свою историю в Доллании.": "Create an account to begin your story in Dollania.",
    "Войдите по логину или электронной почте.": "Sign in with your username or email.",
    "Ваше имя": "Your name",
    "Только латинские буквы, цифры и _": "Latin letters, numbers, and _ only",
    "Электронная почта": "Email address",
    "Пароль": "Password",
    "Повторите пароль": "Confirm password",
    "Как вас будут видеть граждане": "How other citizens will see you",
    "Например, citizen_01": "For example, citizen_01",
    "Не менее 8 символов": "At least 8 characters",
    "Введите пароль ещё раз": "Enter your password again",
    "Зарегистрироваться": "Create account",
    "Логин или электронная почта": "Username or email",
    "Ваш логин или name@example.com": "Your username or name@example.com",
    "Действует": "Active",
    "Общий чат": "Public chat",
    "На главную": "Home",
    "Язык интерфейса": "Interface language",
    "Русский язык": "Russian language",
    "Английский язык": "English language",
    "Настройте язык интерфейса Dollania Online.": "Choose the Dollania Online interface language.",
    "Сохранить настройки": "Save settings",
    "Язык сохранён.": "Language saved.",
    "Ваш пароль": "Your password",
    "Войти": "Sign in",
    "Проверка безопасности": "Security check",
    "Ответ на пример": "CAPTCHA answer",
    "Введите символы с картинки": "Enter the characters shown in the image",
    "Обновить изображение CAPTCHA": "Refresh CAPTCHA image",
    "Другая картинка": "New image",
    "Не удалось обновить изображение. Попробуйте ещё раз.": "Could not refresh the image. Please try again.",
    "Изображение проверки безопасности": "Security verification image",
    "Введите символы с изображения, чтобы подтвердить, что вы не робот.": "Enter the characters in the image to verify that you are human.",
    "Проверка не пройдена. Решите пример ещё раз.": "Verification failed. Please try the image again.",
    "Уже есть аккаунт?": "Already have an account?",
    "Ещё нет аккаунта?": "Don't have an account?",
    "Настройки": "Settings",
    "Настройте язык интерфейса Dollania Online.": "Choose the Dollania Online interface language.",
    "Язык интерфейса": "Interface language",
    "Русский язык": "Russian language",
    "Английский язык": "English language",
    "Сохранить настройки": "Save settings",
    "Язык сохранён.": "Language saved.",
    "Удалите текущий аватар": "Remove the current avatar",
    "Введите сообщение перед отправкой.": "Enter a message before sending.",
    "Сообщение не должно превышать 500 символов.": "Messages must be 500 characters or fewer.",
    "Имя обязательно и должно быть не длиннее 50 символов.": "Name is required and must be 50 characters or fewer.",
    "Логин должен содержать 3–24 символа: только латинские буквы, цифры и _.": "Username must be 3–24 characters and use only Latin letters, numbers, and _.",
    "Описание профиля не должно превышать 300 символов.": "Bio must be 300 characters or fewer.",
    "Этот логин уже занят. Выберите другой.": "That username is already taken. Choose another.",
    "Аватар должен быть не больше 2 МБ.": "Avatar must be no larger than 2 MB.",
    "Загрузите изображение в формате PNG, JPG, WEBP или GIF.": "Upload an image in PNG, JPG, WEBP, or GIF format.",
    "Профиль обновлён.": "Profile updated.",
    "Неверный логин или электронная почта либо пароль.": "Incorrect username/email or password.",
    "Напишите сообщение перед отправкой.": "Write a message before sending.",
    "Этот адрес электронной почты уже зарегистрирован.": "This email address is already registered.",
    "Гражданство Доллании успешно оформлено!": "Dollanian citizenship successfully granted!",
    "Пароль должен содержать не менее 8 символов.": "Password must contain at least 8 characters.",
    "Пароли не совпадают.": "Passwords do not match.",
    "Введите корректный адрес электронной почты.": "Enter a valid email address.",
    "Введите имя (не более 50 символов).": "Enter a name (50 characters maximum).",
    "Этот гражданин пока ничего не рассказал о себе.": "This citizen hasn't shared anything about themselves yet.",
    "Добро пожаловать в": "Welcome to",
    "Долланию": "Dollania",
    "Напишите сообщение...": "Write a message...",
    "Расскажите о себе (до 300 символов)": "Tell us about yourself (up to 300 characters)",
    "Как вас будут видеть граждане": "How other citizens will see you",
    "Только латинские буквы, цифры и _": "Latin letters, numbers, and _ only",
    "Например, citizen_01": "For example, citizen_01",
    "Не менее 8 символов": "At least 8 characters",
    "Введите пароль ещё раз": "Enter your password again",
    "Ваш логин или name@example.com": "Your username or name@example.com",
    "Настройки": "Settings",
    "Настройте язык интерфейса Dollania Online.": "Choose the Dollania Online interface language.",
    "Язык интерфейса": "Interface language",
    "Русский язык": "Russian language",
    "Английский язык": "English language",
    "Сохранить настройки": "Save settings",
    "Язык сохранён.": "Language saved.",
    "Удалите текущий аватар": "Remove the current avatar",
    "Введите сообщение перед отправкой.": "Enter a message before sending.",
    "Сообщение не должно превышать 500 символов.": "Messages must be 500 characters or fewer.",
    "Имя обязательно и должно быть не длиннее 50 символов.": "Name is required and must be 50 characters or fewer.",
    "Логин должен содержать 3–24 символа: только латинские буквы, цифры и _.": "Username must be 3–24 characters and contain only Latin letters, numbers, and underscores.",
    "Описание профиля не должно превышать 300 символов.": "Bio must be 300 characters or fewer.",
    "Этот логин уже занят. Выберите другой.": "That username is already taken. Choose another.",
    "Аватар должен быть не больше 2 МБ.": "Avatar must be no larger than 2 MB.",
    "Загрузите изображение в формате PNG, JPG, WEBP или GIF.": "Upload an image in PNG, JPG, WEBP, or GIF format.",
    "Профиль обновлён.": "Profile updated.",
    "Неверный логин или электронная почта либо пароль.": "Incorrect username/email or password.",
    "Напишите сообщение перед отправкой.": "Write a message before sending.",
    "Этот гражданин пока ничего не рассказал о себе.": "This citizen hasn't shared anything about themselves yet.",
    "Добро пожаловать в": "Welcome to",
    "Долланию": "Dollania",
    "Пока сообщений нет. Начните разговор!": "No messages yet. Start a conversation!",
    "Станьте гражданином": "Become a citizen",
    "С возвращением": "Welcome back",
    "Создайте аккаунт, чтобы начать свою историю в Доллании.": "Create an account to begin your story in Dollania.",
    "Войдите по логину или электронной почте.": "Sign in with your username or email.",
    "Уже есть аккаунт?": "Already have an account?",
    "Ещё нет аккаунта?": "Don't have an account?",
    "Удалить аккаунт": "Delete account",
    "Удаление аккаунта": "Delete account",
    "Это действие нельзя отменить. Ваш профиль и сообщения в общем чате будут удалены.": "This action cannot be undone. Your profile and public chat messages will be deleted.",
    "Введите пароль, чтобы подтвердить удаление аккаунта.": "Enter your password to confirm account deletion.",
    "Удалить мой аккаунт": "Delete my account",
    "Неверный пароль. Аккаунт не удалён.": "Incorrect password. Your account was not deleted.",
    "Выйти из аккаунта": "Sign out",
    "Опасная зона": "Danger zone",
    "Фамилия и имя": "Full name",
    "Забыли пароль?": "Forgot password?",
    "Восстановление пароля": "Password recovery",
    "Укажите электронную почту, привязанную к аккаунту.": "Enter the email address linked to your account.",
    "Отправить ссылку": "Send reset link",
    "Вернуться ко входу": "Back to sign in",
    "Если аккаунт с таким адресом существует, мы отправили письмо со ссылкой для восстановления пароля.": "If an account exists for that address, we have sent a password reset link.",
    "Ссылка недействительна или срок её действия истёк. Запросите восстановление ещё раз.": "This link is invalid or has expired. Request a new reset link.",
    "Новый пароль": "New password",
    "Повторите новый пароль": "Confirm new password",
    "Сохранить новый пароль": "Save new password",
    "Пароль успешно изменён. Теперь войдите с новым паролем.": "Your password has been changed. Sign in with your new password.",
    "Восстановление пароля временно недоступно. Попробуйте позже.": "Password recovery is temporarily unavailable. Please try again later."
}


class DBRow(dict):
    pass


class DBCursor:
    def __init__(self, cursor):
        self.cursor = cursor
        self.columns = [column[0] for column in (cursor.description or [])]

    def _convert(self, row):
        return DBRow(zip(self.columns, row)) if row is not None else None

    def fetchone(self):
        return self._convert(self.cursor.fetchone())

    def fetchall(self):
        return [self._convert(row) for row in self.cursor.fetchall()]

    def __getattr__(self, name):
        return getattr(self.cursor, name)


class DBConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, parameters=()):
        return DBCursor(self.connection.execute(sql, parameters))

    def commit(self):
        return self.connection.commit()

    def rollback(self):
        return self.connection.rollback()

    def close(self):
        return self.connection.close()


def get_db():
    if "db" not in g:
        connection = libsql.connect(database=TURSO_DATABASE_URL, auth_token=TURSO_AUTH_TOKEN)
        g.db = DBConnection(connection)
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()




def issue_captcha():
    """Create a one-use image CAPTCHA; only a digest of its answer is stored."""
    import hashlib
    import secrets

    previous_token = session.get("captcha_token")
    if previous_token:
        get_db().execute("DELETE FROM captcha_challenges WHERE token=?", (previous_token,))

    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    answer = "".join(secrets.choice(alphabet) for _ in range(5))
    token = secrets.token_urlsafe(24)
    digest = hashlib.sha256((token + ":" + answer).encode("utf-8")).hexdigest()
    get_db().execute(
        "INSERT INTO captcha_challenges (token, answer_hash, display_text, expires_at) VALUES (?,?,?,?)",
        (token, digest, answer, datetime.now(timezone.utc).timestamp() + 600)
    )
    get_db().commit()
    session["captcha_token"] = token
    return answer


@app.get("/captcha.png")
def captcha_image():
    """Render the current session's CAPTCHA as a noisy PNG image."""
    import random

    token = session.get("captcha_token")
    if not token:
        abort(404)
    challenge = get_db().execute(
        "SELECT display_text, expires_at FROM captcha_challenges WHERE token=?", (token,)
    ).fetchone()
    if not challenge or not challenge["display_text"] or challenge["expires_at"] < datetime.now(timezone.utc).timestamp():
        abort(404)
    code = challenge["display_text"]

    width, height = 220, 76
    image = Image.new("RGB", (width, height), (239, 242, 238))
    draw = ImageDraw.Draw(image)

    for _ in range(8):
        points = [(random.randint(0, width), random.randint(0, height)) for _ in range(4)]
        draw.line(points, fill=(random.randint(95, 175), random.randint(105, 175), random.randint(115, 185)), width=random.randint(1, 2))
    for _ in range(95):
        x, y = random.randrange(width), random.randrange(height)
        shade = random.randint(120, 205)
        draw.ellipse((x, y, x + 1, y + 1), fill=(shade, shade, shade))

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 35)
    except OSError:
        font = ImageFont.load_default(size=35)

    x = 20
    for character in code:
        glyph = Image.new("RGBA", (48, 54), (0, 0, 0, 0))
        glyph_draw = ImageDraw.Draw(glyph)
        glyph_draw.text((5, 3), character, font=font, fill=(random.randint(15, 65), random.randint(25, 80), random.randint(45, 100), 255), stroke_width=1)
        glyph = glyph.rotate(random.randint(-19, 19), resample=Image.Resampling.BICUBIC, expand=False)
        image.paste(glyph, (x, random.randint(7, 15)), glyph)
        x += 38

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)
    response = send_file(output, mimetype="image/png", max_age=0)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.post("/captcha/refresh")
def refresh_captcha():
    """Issue a fresh CAPTCHA for the current session."""
    import secrets

    issue_captcha()
    return jsonify({
        "image_url": url_for("captcha_image") + "?v=" + secrets.token_urlsafe(8),
        "expires_in": 600
    })


def verify_captcha(submitted_answer):
    import hashlib
    import hmac

    token = session.pop("captcha_token", None)
    if not token:
        return False

    row = get_db().execute(
        "SELECT answer_hash, expires_at FROM captcha_challenges WHERE token=?", (token,)
    ).fetchone()
    get_db().execute("DELETE FROM captcha_challenges WHERE token=?", (token,))
    get_db().commit()
    if not row or row["expires_at"] < datetime.now(timezone.utc).timestamp():
        return False

    answer = (submitted_answer or "").strip().upper()
    digest = hashlib.sha256((token + ":" + answer).encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, row["answer_hash"])


def init_db():
    db = get_db()
    db.execute("""
    CREATE TABLE IF NOT EXISTS users (
      id INTEGER PRIMARY KEY,
      username TEXT NOT NULL,
      password_hash TEXT NOT NULL,
      created_at TEXT NOT NULL,
      role TEXT NOT NULL DEFAULT 'citizen',
      balance INTEGER NOT NULL DEFAULT 100,
      happiness INTEGER NOT NULL DEFAULT 50,
      name TEXT NOT NULL DEFAULT '',
      email TEXT,
      bio TEXT NOT NULL DEFAULT '',
      avatar_data BLOB,
      avatar_mime TEXT
    )
    """)
    user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()}
    if "last_activity" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN last_activity TEXT")
    if "language" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN language TEXT NOT NULL DEFAULT 'ru'")
    if "date_of_birth" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN date_of_birth TEXT")

    db.execute("""
    CREATE TABLE IF NOT EXISTS state (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      treasury INTEGER NOT NULL DEFAULT 10000,
      population INTEGER NOT NULL DEFAULT 0,
      name TEXT NOT NULL DEFAULT 'Доллания',
      motto TEXT NOT NULL DEFAULT 'Государство, которое мы строим вместе'
    )
    """)
    db.execute("""
    CREATE TABLE IF NOT EXISTS laws (
      id INTEGER PRIMARY KEY,
      title TEXT NOT NULL,
      body TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'active',
      created_at TEXT NOT NULL
    )
    """)
    db.execute("""
    CREATE TABLE IF NOT EXISTS news (
      id INTEGER PRIMARY KEY,
      title TEXT NOT NULL,
      body TEXT NOT NULL,
      created_at TEXT NOT NULL
    )
    """)
    db.execute("""
    CREATE TABLE IF NOT EXISTS captcha_challenges (
      token TEXT PRIMARY KEY,
      answer_hash TEXT NOT NULL,
      display_text TEXT,
      expires_at REAL NOT NULL
    )
    """)
    captcha_columns = {row["name"] for row in db.execute("PRAGMA table_info(captcha_challenges)").fetchall()}
    if "display_text" not in captcha_columns:
        db.execute("ALTER TABLE captcha_challenges ADD COLUMN display_text TEXT")
    db.execute("""
    CREATE TABLE IF NOT EXISTS password_reset_tokens (
      token_hash TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL,
      expires_at REAL NOT NULL,
      used_at REAL
    )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS idx_password_reset_user ON password_reset_tokens (user_id)")
    db.execute("""
    CREATE TABLE IF NOT EXISTS chat_messages (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      message TEXT NOT NULL,
      created_at TEXT NOT NULL
    )
    """)
    chat_columns = {row["name"] for row in db.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "image_data" not in chat_columns:
        db.execute("ALTER TABLE chat_messages ADD COLUMN image_data BLOB")
    if "image_mime" not in chat_columns:
        db.execute("ALTER TABLE chat_messages ADD COLUMN image_mime TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS idx_chat_messages_created ON chat_messages (id DESC)")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower ON users (LOWER(username))")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users (LOWER(email)) WHERE email IS NOT NULL AND email <> ''")
    db.execute("INSERT INTO state (id, treasury, population, name, motto) VALUES (1, 10000, 0, 'Доллания', 'Государство, которое мы строим вместе') ON CONFLICT (id) DO NOTHING")
    db.execute("INSERT INTO laws (id,title,body,status,created_at) VALUES (1,'Основы Доллании','Каждый зарегистрированный участник становится гражданином Доллании.','active',?) ON CONFLICT (id) DO NOTHING", (datetime.now(timezone.utc).isoformat(),))
    db.execute("UPDATE laws SET body='Каждый зарегистрированный участник становится гражданином Доллании.' WHERE id=1 AND body LIKE '%единое виртуальное государство%'")
    db.execute("INSERT INTO news (id,title,body,created_at) VALUES (1,'Добро пожаловать в Долланию','Зарегистрируйтесь, чтобы получить гражданство и участвовать в жизни страны.',?) ON CONFLICT (id) DO NOTHING", (datetime.now(timezone.utc).isoformat(),))
    db.execute("UPDATE news SET body='Зарегистрируйтесь, чтобы получить гражданство и участвовать в жизни страны.' WHERE id=1 AND body LIKE '%единое виртуальное государство%'")
    db.commit()

@app.before_request
def ensure_db():
    init_db()


@app.before_request
def update_last_activity():
    user_id = session.get("user_id")
    if user_id and request.endpoint not in ("static", "health"):
        get_db().execute(
            "UPDATE users SET last_activity=? WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), user_id)
        )
        get_db().commit()


def has_valid_session():
    """Return whether the session points to an existing user in the active database."""
    if not session.get("user_id"):
        return False
    if current_user() is None:
        # A cookie may outlive a database migration or refer to a deleted user.
        session.clear()
        return False
    return True


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not has_valid_session():
            return redirect(url_for("register"))
        return view(*args, **kwargs)
    return wrapped


def current_user():
    if session.get("user_id"):
        return get_db().execute(
            "SELECT id, username, name, email, bio, avatar_mime, role, balance, happiness, created_at, language, date_of_birth FROM users WHERE id=?",
            (session["user_id"],)
        ).fetchone()
    return None


@app.context_processor
def inject_user():
    user = current_user()
    language = user["language"] if user and user.get("language") in ("ru", "en") else "ru"
    def translate(value):
        return TRANSLATIONS.get(value, value) if language == "en" else value
    return {"current_user": user, "language": language, "tr": translate}


@app.get("/")
def index():
    if has_valid_session():
        return redirect(url_for("dashboard"))
    return redirect(url_for("register"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if has_valid_session():
        return redirect(url_for("dashboard"))
    if request.method == "POST" and not verify_captcha(request.form.get("captcha_answer")):
        flash("Проверка не пройдена. Решите пример ещё раз.")
        issue_captcha()
        return render_template("auth.html", mode="register")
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
                    "INSERT INTO users (name, username, email, password_hash, created_at, last_activity) VALUES (?,?,?,?,?,?) RETURNING id",
                    (name, username, email, generate_password_hash(password), datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat())
                )
                db.execute("UPDATE state SET population = population + 1 WHERE id=1")
                db.commit()
                session.clear()
                session["user_id"] = cur.fetchone()["id"]
                flash("Гражданство Доллании успешно оформлено!")
                return redirect(url_for("dashboard"))
            except Exception:
                db.rollback()
                existing = db.execute(
                    "SELECT username, email FROM users WHERE LOWER(username)=LOWER(?) OR LOWER(email)=LOWER(?)",
                    (username, email)
                ).fetchone()
                if existing and existing["username"].lower() == username.lower():
                    flash("Этот логин уже занят. Выберите другой.")
                else:
                    flash("Этот адрес электронной почты уже зарегистрирован.")
    issue_captcha()
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if has_valid_session():
        return redirect(url_for("dashboard"))
    if request.method == "POST" and not verify_captcha(request.form.get("captcha_answer")):
        flash("Проверка не пройдена. Решите пример ещё раз.")
        issue_captcha()
        return render_template("auth.html", mode="login")
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE LOWER(username)=LOWER(?) OR LOWER(email)=LOWER(?)",
            (identifier, identifier)
        ).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("dashboard"))
        flash("Неверный логин или электронная почта либо пароль.")
    issue_captcha()
    return render_template("auth.html", mode="login")


def send_password_reset_email(recipient, reset_url):
    host = os.environ.get("SMTP_HOST")
    username = os.environ.get("SMTP_USERNAME")
    password = os.environ.get("SMTP_PASSWORD")
    sender = os.environ.get("SMTP_FROM_EMAIL") or username
    if not all((host, username, password, sender)):
        raise RuntimeError("SMTP settings are incomplete")

    message = EmailMessage()
    message["Subject"] = "Восстановление пароля — Dollania Online"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        "Здравствуйте!\n\n"
        "Чтобы задать новый пароль для Dollania Online, перейдите по ссылке:\n"
        f"{reset_url}\n\n"
        "Ссылка действует 30 минут и может быть использована только один раз. "
        "Если вы не запрашивали восстановление, просто проигнорируйте это письмо."
    )
    port = int(os.environ.get("SMTP_PORT", "587"))
    if os.environ.get("SMTP_USE_SSL", "").lower() in ("1", "true", "yes") or port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            server.login(username, password)
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(username, password)
            server.send_message(message)


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = None
        if email and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            user = get_db().execute(
                "SELECT id, email FROM users WHERE LOWER(email)=LOWER(?)",
                (email,)
            ).fetchone()

        if user:
            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            now = datetime.now(timezone.utc).timestamp()
            db = get_db()
            db.execute("DELETE FROM password_reset_tokens WHERE user_id=?", (user["id"],))
            db.execute(
                "INSERT INTO password_reset_tokens (token_hash, user_id, expires_at) VALUES (?,?,?)",
                (token_hash, user["id"], now + 1800)
            )
            db.commit()
            base_url = os.environ.get("APP_BASE_URL", request.url_root).rstrip("/")
            reset_url = base_url + url_for("reset_password", token=token)
            try:
                send_password_reset_email(user["email"], reset_url)
            except Exception:
                db.execute("DELETE FROM password_reset_tokens WHERE token_hash=?", (token_hash,))
                db.commit()
                app.logger.exception("Could not send password reset email")
                flash("Восстановление пароля временно недоступно. Попробуйте позже.")
                return render_template("forgot_password.html")
        flash("Если аккаунт с таким адресом существует, мы отправили письмо со ссылкой для восстановления пароля.")
        return render_template("forgot_password.html")
    return render_template("forgot_password.html")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).timestamp()
    db = get_db()
    reset = db.execute(
        "SELECT user_id FROM password_reset_tokens WHERE token_hash=? AND used_at IS NULL AND expires_at>?",
        (token_hash, now)
    ).fetchone()
    if not reset:
        flash("Ссылка недействительна или срок её действия истёк. Запросите восстановление ещё раз.")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        if len(password) < 8:
            flash("Пароль должен содержать не менее 8 символов.")
        elif password != password_confirm:
            flash("Пароли не совпадают.")
        else:
            db.execute(
                "UPDATE users SET password_hash=? WHERE id=?",
                (generate_password_hash(password), reset["user_id"])
            )
            db.execute("DELETE FROM password_reset_tokens WHERE user_id=?", (reset["user_id"],))
            db.commit()
            session.clear()
            flash("Пароль успешно изменён. Теперь войдите с новым паролем.")
            return redirect(url_for("login"))
    return render_template("reset_password.html")


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("register"))


@app.post("/profile/delete")
@login_required
def delete_account():
    db = get_db()
    account = db.execute(
        "SELECT password_hash FROM users WHERE id=?",
        (session["user_id"],)
    ).fetchone()
    password = request.form.get("password", "")
    if not account or not check_password_hash(account["password_hash"], password):
        flash("Неверный пароль. Аккаунт не удалён.")
        user = current_user()
        return redirect(url_for("profile", username=user["username"] if user else ""))

    user_id = session["user_id"]
    db.execute("DELETE FROM chat_messages WHERE user_id=?", (user_id,))
    db.execute("DELETE FROM users WHERE id=?", (user_id,))
    db.execute("UPDATE state SET population=CASE WHEN population>0 THEN population-1 ELSE 0 END WHERE id=1")
    db.commit()
    session.clear()
    return redirect(url_for("register"))


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        language = request.form.get("language", "ru")
        if language not in ("ru", "en"):
            language = "ru"
        get_db().execute("UPDATE users SET language=? WHERE id=?", (language, session["user_id"]))
        get_db().commit()
        flash("Язык сохранён." if language == "ru" else "Language saved.")
        return redirect(url_for("settings"))
    return render_template("settings.html")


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
        "SELECT id, username, name, bio, avatar_mime, role, created_at, last_activity, balance, happiness, date_of_birth FROM users WHERE LOWER(username)=LOWER(?)",
        (username,)
    ).fetchone()
    if person is None:
        abort(404)
    is_online = False
    if person["last_activity"]:
        try:
            last_seen = datetime.fromisoformat(str(person["last_activity"]).replace("Z", "+00:00"))
            if last_seen.tzinfo is None:
                last_seen = last_seen.replace(tzinfo=timezone.utc)
            age_seconds = (datetime.now(timezone.utc) - last_seen).total_seconds()
            is_online = 0 <= age_seconds <= 300
        except (TypeError, ValueError):
            is_online = False
    return render_template("profile.html", person=person, is_owner=(person["id"] == session["user_id"]), is_online=is_online)


@app.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    db = get_db()
    person = db.execute("SELECT id, username, name, bio, date_of_birth FROM users WHERE id=?", (session["user_id"],)).fetchone()
    today = datetime.now(timezone.utc).date()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        bio = request.form.get("bio", "").strip()
        date_of_birth = request.form.get("date_of_birth", "").strip() or None
        avatar = request.files.get("avatar")
        remove_avatar = request.form.get("remove_avatar") == "1"
        birth_date = None
        if date_of_birth:
            try:
                birth_date = datetime.strptime(date_of_birth, "%Y-%m-%d").date()
            except ValueError:
                flash("Укажите корректную дату рождения.")
        if not name or len(name) > 50:
            flash("Имя обязательно и должно быть не длиннее 50 символов.")
        elif not re.fullmatch(r"[A-Za-z0-9_]{3,24}", username):
            flash("Логин должен содержать 3–24 символа: латинские буквы, цифры и _.")
        elif len(bio) > 300:
            flash("Описание профиля не должно превышать 300 символов.")
        elif date_of_birth and birth_date is None:
            pass
        elif birth_date and birth_date > today:
            flash("Дата рождения не может быть в будущем.")
        elif db.execute("SELECT id FROM users WHERE LOWER(username)=LOWER(?) AND id<>?", (username, session["user_id"])).fetchone():
            flash("Этот логин уже занят. Выберите другой.")
        else:
            avatar_data = None
            avatar_mime = None
            if avatar and avatar.filename:
                raw = avatar.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    flash("Аватар должен быть не больше 2 МБ.")
                    return render_template("edit_profile.html", person=person, today=today.isoformat())
                try:
                    image = Image.open(BytesIO(raw))
                    image.verify()
                    if image.format not in ("PNG", "JPEG", "WEBP", "GIF"):
                        raise ValueError("unsupported image")
                    avatar_mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}[image.format]
                    avatar_data = raw
                except (UnidentifiedImageError, OSError, ValueError):
                    flash("Загрузите изображение в формате PNG, JPG, WEBP или GIF.")
                    return render_template("edit_profile.html", person=person, today=today.isoformat())
            if avatar_data is not None:
                db.execute("UPDATE users SET name=?, username=?, bio=?, date_of_birth=?, avatar_data=?, avatar_mime=? WHERE id=?", (name, username, bio, date_of_birth, avatar_data, avatar_mime, session["user_id"]))
            elif remove_avatar:
                db.execute("UPDATE users SET name=?, username=?, bio=?, date_of_birth=?, avatar_data=NULL, avatar_mime=NULL WHERE id=?", (name, username, bio, date_of_birth, session["user_id"]))
            else:
                db.execute("UPDATE users SET name=?, username=?, bio=?, date_of_birth=? WHERE id=?", (name, username, bio, date_of_birth, session["user_id"]))
            db.commit()
            flash("Профиль обновлён.")
            return redirect(url_for("profile", username=username))
    return render_template("edit_profile.html", person=person, today=today.isoformat())


@app.route("/chat", methods=["GET", "POST"])
@login_required
def chat():
    db = get_db()
    if request.method == "POST":
        message = request.form.get("message", "").strip()
        upload = request.files.get("image")
        image_data = None
        image_mime = None

        if upload and upload.filename:
            raw = upload.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                flash("Изображение должно быть не больше 2 МБ.")
                return redirect(url_for("chat"))
            try:
                image = Image.open(BytesIO(raw))
                image.verify()
                if image.format not in ("PNG", "JPEG", "WEBP", "GIF"):
                    raise ValueError("unsupported image")
                image_mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}[image.format]
                image_data = raw
            except (UnidentifiedImageError, OSError, ValueError):
                flash("Загрузите изображение в формате PNG, JPG, WEBP или GIF.")
                return redirect(url_for("chat"))

        if not message and image_data is None:
            flash("Напишите сообщение или прикрепите изображение.")
        elif len(message) > 500:
            flash("Сообщение не должно превышать 500 символов.")
        else:
            db.execute(
                "INSERT INTO chat_messages (user_id, message, image_data, image_mime, created_at) VALUES (?,?,?,?,?)",
                (session["user_id"], message, image_data, image_mime, datetime.now(timezone.utc).isoformat())
            )
            db.commit()
            return redirect(url_for("chat"))

    messages = db.execute("""
        SELECT chat_messages.id, chat_messages.message, chat_messages.image_mime, chat_messages.created_at,
               users.username, users.name, users.avatar_mime
        FROM chat_messages JOIN users ON users.id = chat_messages.user_id
        ORDER BY chat_messages.id DESC LIMIT 100
    """).fetchall()
    messages.reverse()
    return render_template("chat.html", messages=messages)


@app.get("/chat/messages")
@login_required
def chat_messages():
    after_id = request.args.get("after", "0")
    try:
        after_id = max(0, int(after_id))
    except (TypeError, ValueError):
        after_id = 0
    messages = get_db().execute("""
        SELECT chat_messages.id, chat_messages.message, chat_messages.image_mime, chat_messages.created_at,
               users.username, users.name, users.avatar_mime
        FROM chat_messages JOIN users ON users.id = chat_messages.user_id
        WHERE chat_messages.id > ? ORDER BY chat_messages.id ASC LIMIT 100
    """, (after_id,)).fetchall()
    result = []
    for row in messages:
        item = dict(row)
        item["avatar_url"] = url_for("avatar", username=item["username"]) if item.get("avatar_mime") else None
        item["created_at_display"] = format_dollania_date(item.get("created_at"), include_time=True)
        item["image_url"] = url_for("chat_image", message_id=item["id"]) if item.get("image_mime") else None
        result.append(item)
    return jsonify(result)


@app.get("/chat/image/<int:message_id>")
@login_required
def chat_image(message_id):
    item = get_db().execute(
        "SELECT image_data, image_mime FROM chat_messages WHERE id=?",
        (message_id,)
    ).fetchone()
    if item is None or not item["image_data"]:
        abort(404)
    response = send_file(BytesIO(item["image_data"]), mimetype=item["image_mime"] or "application/octet-stream", max_age=300)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/avatar/<username>")
def avatar(username):
    person = get_db().execute("SELECT avatar_data, avatar_mime FROM users WHERE username=?", (username,)).fetchone()
    if person is None or not person["avatar_data"]:
        abort(404)
    response = send_file(BytesIO(person["avatar_data"]), mimetype=person["avatar_mime"] or "application/octet-stream", max_age=300)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/favicon.ico")
def favicon():
    return redirect(url_for("static", filename="icons/dollania.svg"))


@app.get("/sw.js")
def service_worker():
    response = app.send_static_file("sw.js")
    response.headers["Content-Type"] = "application/javascript; charset=utf-8"
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/pwa-icon/<int:size>.png")
def pwa_icon(size):
    if size not in (180, 192, 512):
        abort(404)

    # Render the supplied Dollania emblem: three blue/black bands and a white D.
    base = Image.new("RGBA", (512, 512), (11, 16, 24, 255))
    draw = ImageDraw.Draw(base)
    draw.rectangle((0, 0, 511, 170), fill="#000000")
    draw.rectangle((0, 171, 511, 340), fill="#1b1b70")
    draw.rectangle((0, 341, 511, 511), fill="#4169e1")

    emblem_mask = Image.new("L", (512, 512), 0)
    mask_draw = ImageDraw.Draw(emblem_mask)
    mask_draw.polygon([
        (126,104),(264,104),(310,109),(352,126),(386,155),(410,195),
        (421,256),(410,317),(386,357),(352,386),(310,403),(264,408),
        (126,408),(119,400),(119,112)
    ], fill=255)
    mask_draw.polygon([
        (198,176),(260,176),(291,182),(317,197),(337,221),(350,256),
        (337,291),(317,315),(291,330),(260,336),(198,336)
    ], fill=0)

    white = Image.new("RGBA", (512, 512), (255, 255, 255, 255))
    base.alpha_composite(Image.composite(white, Image.new("RGBA", (512, 512)), emblem_mask))

    rounded = Image.new("L", (512, 512), 0)
    ImageDraw.Draw(rounded).rounded_rectangle((0, 0, 511, 511), radius=72, fill=255)
    base.putalpha(rounded)
    image = base.resize((size, size), Image.Resampling.LANCZOS).convert("RGB")

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)
    response = send_file(output, mimetype="image/png", max_age=86400)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response

@app.get("/health")
def health():
    return jsonify({"status": "ok", "app": "Dollania Online"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
