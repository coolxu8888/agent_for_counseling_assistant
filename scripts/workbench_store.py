import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
from functools import wraps
from datetime import datetime, timedelta, timezone
from pathlib import Path


SESSION_DAYS = 7
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,31}$")
MIN_PASSWORD_LENGTH = 8
ALLOWED_ROLES = {"admin", "counselor"}
TOKEN_BYTES = 32


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        result = super().__exit__(exc_type, exc_value, traceback)
        self.close()
        return result


def utc_now():
    return datetime.now(timezone.utc)


def utc_iso():
    return utc_now().isoformat(timespec="seconds")


def parse_iso(value):
    return datetime.fromisoformat(value)


def hash_password(password, salt=None, iterations=200_000):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return {
        "salt": base64.b64encode(salt).decode("ascii"),
        "hash": base64.b64encode(digest).decode("ascii"),
        "iterations": iterations,
    }


def verify_password(password, stored):
    try:
        salt = base64.b64decode(stored["salt"])
        expected = base64.b64decode(stored["hash"])
        iterations = int(stored["iterations"])
    except Exception:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)


def row_to_dict(row):
    return dict(row) if row is not None else None


def normalize_username(username):
    return str(username or "").strip()


def validate_username(username):
    value = normalize_username(username)
    if not USERNAME_PATTERN.fullmatch(value):
        raise ValueError("Username must be 3-32 characters and use letters, numbers, dot, underscore, or dash.")
    return value


def validate_password(password):
    value = str(password or "")
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    return value


def serialized_store(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self.lifecycle_lock:
            return method(self, *args, **kwargs)
    return wrapped


class WorkbenchStore:
    def __init__(self, db_path, upload_root):
        self.db_path = Path(db_path)
        self.upload_root = Path(upload_root)
        self.lifecycle_lock = threading.RLock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_root.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def connect(self):
        conn = sqlite3.connect(self.db_path, factory=ClosingConnection)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    password_iterations INTEGER NOT NULL,
                    role TEXT NOT NULL DEFAULT 'counselor',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS cases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    client_code TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS uploads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    case_id INTEGER,
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    content_type TEXT NOT NULL DEFAULT '',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(case_id) REFERENCES cases(id)
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    case_id INTEGER,
                    action TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(case_id) REFERENCES cases(id)
                );

                CREATE TABLE IF NOT EXISTS run_artifacts (
                    run_dir TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    case_id INTEGER,
                    workflow TEXT NOT NULL DEFAULT '',
                    source_action TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(case_id) REFERENCES cases(id)
                );

                CREATE TABLE IF NOT EXISTS invitations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    token_hash TEXT NOT NULL UNIQUE,
                    username TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'counselor',
                    created_by INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    consumed_at TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(created_by) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS recovery_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    token_hash TEXT NOT NULL UNIQUE,
                    user_id INTEGER NOT NULL,
                    issued_by INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    consumed_at TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(issued_by) REFERENCES users(id)
                );
                """
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(uploads)")}
            for name, declaration in (("purpose", "TEXT NOT NULL DEFAULT 'template'"),
                                      ("confirmed_text", "TEXT"), ("image_sha256", "TEXT"), ("confirmation_id", "TEXT"),
                                      ("source_sha256", "TEXT"), ("source_manifest", "TEXT")):
                if name not in columns:
                    conn.execute(f"ALTER TABLE uploads ADD COLUMN {name} {declaration}")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uploads_confirmation_owner ON uploads(user_id, confirmation_id) WHERE confirmation_id IS NOT NULL")
        self.ensure_default_user()

    def ensure_default_user(self):
        username = os.environ.get("WORKBENCH_USER", "demo")
        password = os.environ.get("WORKBENCH_PASSWORD", "demo123")
        configured_admin = normalize_username(os.environ.get("WORKBENCH_ADMIN_USER", ""))
        with self.connect() as conn:
            exists = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
            if exists:
                if configured_admin and exists["id"] and username.lower() == configured_admin.lower():
                    conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (exists["id"],))
                return
            hashed = hash_password(password)
            conn.execute(
                """
                INSERT INTO users (
                    username, password_salt, password_hash, password_iterations, role, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    username,
                    hashed["salt"],
                    hashed["hash"],
                    hashed["iterations"],
                    "admin" if configured_admin and username.lower() == configured_admin.lower() else "counselor",
                    utc_iso(),
                ),
            )

    def authenticate(self, username, password):
        username = normalize_username(username)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if not row:
                return None
            stored = {
                "salt": row["password_salt"],
                "hash": row["password_hash"],
                "iterations": row["password_iterations"],
            }
            if not verify_password(password, stored):
                return None
            token = secrets.token_urlsafe(32)
            expires_at = (utc_now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (token, row["id"], expires_at, utc_iso()),
            )
            return {"token": token, "user": self.public_user(row), "expires_at": expires_at}

    def create_user(self, username, password, role="counselor"):
        normalized_username = validate_username(username)
        validated_password = validate_password(password)
        role = str(role or "counselor").strip().lower()
        if role not in ALLOWED_ROLES:
            raise ValueError("Unsupported user role.")
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE lower(username) = lower(?)",
                (normalized_username,),
            ).fetchone()
            if existing:
                raise ValueError("Username is already in use.")
            hashed = hash_password(validated_password)
            cursor = conn.execute(
                """
                INSERT INTO users (
                    username, password_salt, password_hash, password_iterations, role, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    normalized_username,
                    hashed["salt"],
                    hashed["hash"],
                    hashed["iterations"],
                    role,
                    utc_iso(),
                ),
            )
            user_id = cursor.lastrowid
        return {"id": user_id, "username": normalized_username, "role": role}

    @staticmethod
    def _token_hash(token):
        return hashlib.sha256(str(token).encode("utf-8")).hexdigest()

    def get_user(self, user_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
            return row_to_dict(row)

    def get_user_by_username(self, username):
        normalized_username = normalize_username(username)
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE lower(username) = lower(?)",
                (normalized_username,),
            ).fetchone()
            return row_to_dict(row)

    def list_users(self):
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, username, role, created_at FROM users ORDER BY id ASC"
            ).fetchall()
        return [row_to_dict(row) for row in rows]

    def _require_admin(self, actor_id):
        actor = self.get_user(actor_id)
        if not actor or actor.get("role") != "admin":
            raise PermissionError("Administrator access is required.")
        return actor

    @staticmethod
    def _expiry(expires_in_hours, default_hours, max_hours=24 * 30):
        try:
            hours = int(default_hours if expires_in_hours is None else expires_in_hours)
        except (TypeError, ValueError) as exc:
            raise ValueError("Token expiry must be an integer number of hours.") from exc
        if hours < 1 or hours > max_hours:
            raise ValueError(f"Token expiry must be between 1 and {max_hours} hours.")
        return utc_now() + timedelta(hours=hours)

    def create_invitation(self, actor_id, username, role="counselor", expires_in_hours=72):
        self._require_admin(actor_id)
        normalized_username = validate_username(username)
        role = str(role or "counselor").strip().lower()
        if role != "counselor":
            raise ValueError("Invitations may only create counselor accounts.")
        if self.get_user_by_username(normalized_username):
            raise ValueError("Username is already in use.")
        expires_at = self._expiry(expires_in_hours, 72)
        token = secrets.token_urlsafe(TOKEN_BYTES)
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO invitations (
                    token_hash, username, role, created_by, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (self._token_hash(token), normalized_username, role, int(actor_id), expires_at.isoformat(timespec="seconds"), utc_iso()),
            )
        return {
            "username": normalized_username,
            "role": role,
            "invite_token": token,
            "expires_at": expires_at.isoformat(timespec="seconds"),
        }

    def consume_invitation(self, token, username):
        token_hash = self._token_hash(token)
        normalized_username = normalize_username(username)
        now = utc_iso()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id, username, role
                FROM invitations
                WHERE token_hash = ?
                  AND consumed_at IS NULL
                  AND expires_at > ?
                  AND lower(username) = lower(?)
                """,
                (token_hash, now, normalized_username),
            ).fetchone()
            if not row:
                return None
            updated = conn.execute(
                "UPDATE invitations SET consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
                (now, row["id"]),
            )
            if updated.rowcount != 1:
                return None
            return {"username": row["username"], "role": row["role"]}

    def accept_invitation(self, token, username, password):
        """Validate and create an invited account in the token-consumption transaction."""
        normalized_username = validate_username(username)
        validated_password = validate_password(password)
        hashed = hash_password(validated_password)
        token_hash = self._token_hash(token)
        now = utc_iso()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            invitation = conn.execute(
                """
                SELECT id, username, role
                FROM invitations
                WHERE token_hash = ?
                  AND consumed_at IS NULL
                  AND expires_at > ?
                  AND lower(username) = lower(?)
                """,
                (token_hash, now, normalized_username),
            ).fetchone()
            if not invitation:
                return None
            existing = conn.execute(
                "SELECT id FROM users WHERE lower(username) = lower(?)",
                (normalized_username,),
            ).fetchone()
            if existing:
                raise ValueError("Username is already in use.")
            cursor = conn.execute(
                """
                INSERT INTO users (
                    username, password_salt, password_hash, password_iterations, role, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    invitation["username"],
                    hashed["salt"],
                    hashed["hash"],
                    hashed["iterations"],
                    invitation["role"],
                    now,
                ),
            )
            consumed = conn.execute(
                "UPDATE invitations SET consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
                (now, invitation["id"]),
            )
            if consumed.rowcount != 1:
                raise RuntimeError("Invitation consumption lost its transaction lock.")
            return {
                "id": cursor.lastrowid,
                "username": invitation["username"],
                "role": invitation["role"],
            }

    def issue_recovery_token(self, actor_id, user_id, expires_in_hours=24):
        self._require_admin(actor_id)
        target = self.get_user(user_id)
        if not target:
            raise ValueError("User not found.")
        if target.get("role") != "counselor":
            raise ValueError("Recovery tokens may only target counselor accounts.")
        expires_at = self._expiry(expires_in_hours, 24)
        token = secrets.token_urlsafe(TOKEN_BYTES)
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO recovery_tokens (
                    token_hash, user_id, issued_by, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (self._token_hash(token), int(user_id), int(actor_id), expires_at.isoformat(timespec="seconds"), utc_iso()),
            )
        return {
            "username": target["username"],
            "recovery_token": token,
            "expires_at": expires_at.isoformat(timespec="seconds"),
        }

    def consume_recovery_token(self, token):
        token_hash = self._token_hash(token)
        now = utc_iso()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT recovery_tokens.id, recovery_tokens.user_id, users.username
                FROM recovery_tokens
                JOIN users ON users.id = recovery_tokens.user_id
                WHERE recovery_tokens.token_hash = ?
                  AND recovery_tokens.consumed_at IS NULL
                  AND recovery_tokens.expires_at > ?
                """,
                (token_hash, now),
            ).fetchone()
            if not row:
                return None
            updated = conn.execute(
                "UPDATE recovery_tokens SET consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
                (now, row["id"]),
            )
            if updated.rowcount != 1:
                return None
            return {"user_id": row["user_id"], "username": row["username"]}

    def recover_password(self, token, new_password):
        """Validate and rotate a password atomically with one-time token consumption."""
        validated_password = validate_password(new_password)
        hashed = hash_password(validated_password)
        token_hash = self._token_hash(token)
        now = utc_iso()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            target = conn.execute(
                """
                SELECT recovery_tokens.id, recovery_tokens.user_id, users.username, users.role
                FROM recovery_tokens
                JOIN users ON users.id = recovery_tokens.user_id
                WHERE recovery_tokens.token_hash = ?
                  AND recovery_tokens.consumed_at IS NULL
                  AND recovery_tokens.expires_at > ?
                """,
                (token_hash, now),
            ).fetchone()
            if not target:
                return None
            conn.execute(
                """
                UPDATE users
                SET password_salt = ?, password_hash = ?, password_iterations = ?
                WHERE id = ?
                """,
                (
                    hashed["salt"],
                    hashed["hash"],
                    hashed["iterations"],
                    target["user_id"],
                ),
            )
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (target["user_id"],))
            consumed = conn.execute(
                "UPDATE recovery_tokens SET consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
                (now, target["id"]),
            )
            if consumed.rowcount != 1:
                raise RuntimeError("Recovery-token consumption lost its transaction lock.")
            return {
                "user_id": target["user_id"],
                "username": target["username"],
                "role": target["role"],
            }

    def reset_user_password(self, actor_id, user_id, new_password):
        self._require_admin(actor_id)
        target = self.get_user(user_id)
        if not target:
            raise ValueError("User not found.")
        if target.get("role") != "counselor":
            raise ValueError("Only counselor passwords may be reset by this operation.")
        self.set_user_password(user_id, new_password)
        return {"id": target["id"], "username": target["username"], "role": target["role"]}

    def set_user_password(self, user_id, new_password):
        """Set a password after an already-authorized admin/recovery exchange."""
        validated_password = validate_password(new_password)
        target = self.get_user(user_id)
        if not target:
            raise ValueError("User not found.")
        hashed = hash_password(validated_password)
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET password_salt = ?, password_hash = ?, password_iterations = ?
                WHERE id = ?
                """,
                (hashed["salt"], hashed["hash"], hashed["iterations"], int(user_id)),
            )
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (int(user_id),))
        return self.public_user(target)

    def update_user_password(self, user_id, current_password, new_password):
        validated_password = validate_password(new_password)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                raise ValueError("User not found.")
            stored = {
                "salt": row["password_salt"],
                "hash": row["password_hash"],
                "iterations": row["password_iterations"],
            }
            if not verify_password(str(current_password or ""), stored):
                raise ValueError("Current password is incorrect.")
            hashed = hash_password(validated_password)
            conn.execute(
                """
                UPDATE users
                SET password_salt = ?, password_hash = ?, password_iterations = ?
                WHERE id = ?
                """,
                (hashed["salt"], hashed["hash"], hashed["iterations"], user_id),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self.public_user(updated)

    def public_user(self, row):
        return {"id": row["id"], "username": row["username"], "role": row["role"]}

    def session_user(self, token):
        if not token:
            return None
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT users.*
                FROM sessions
                JOIN users ON users.id = sessions.user_id
                WHERE sessions.token = ? AND sessions.expires_at > ?
                """,
                (token, utc_iso()),
            ).fetchone()
            return self.public_user(row) if row else None

    def logout(self, token):
        with self.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def create_case(self, user_id, title, client_code="", notes=""):
        now = utc_iso()
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO cases (user_id, title, client_code, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, title.strip() or "Untitled case", client_code.strip(), notes.strip(), now, now),
            )
            case_id = cursor.lastrowid
        self.audit(user_id, case_id, "case.create", {"title": title})
        return self.get_case(user_id, case_id)

    def list_cases(self, user_id):
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, client_code, notes, created_at, updated_at
                FROM cases
                WHERE user_id = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (user_id,),
            ).fetchall()
            return [row_to_dict(row) for row in rows]

    def get_case(self, user_id, case_id):
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id, title, client_code, notes, created_at, updated_at
                FROM cases
                WHERE user_id = ? AND id = ?
                """,
                (user_id, case_id),
            ).fetchone()
            return row_to_dict(row)

    def get_case_by_id(self, case_id):
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id, user_id, title, client_code, notes, created_at, updated_at
                FROM cases
                WHERE id = ?
                """,
                (int(case_id),),
            ).fetchone()
            return row_to_dict(row)

    def update_case(self, user_id, case_id, title=None, client_code=None, notes=None):
        current = self.get_case(user_id, case_id)
        if not current:
            return None
        next_title = current["title"] if title is None else title.strip() or current["title"]
        next_client_code = current["client_code"] if client_code is None else client_code.strip()
        next_notes = current["notes"] if notes is None else notes.strip()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE cases
                SET title = ?, client_code = ?, notes = ?, updated_at = ?
                WHERE user_id = ? AND id = ?
                """,
                (next_title, next_client_code, next_notes, utc_iso(), user_id, case_id),
            )
        self.audit(user_id, case_id, "case.update", {"title": next_title})
        return self.get_case(user_id, case_id)

    @serialized_store
    def delete_case(self, user_id, case_id):
        case_record = self.get_case(user_id, case_id)
        if not case_record:
            return None

        uploads = self.list_uploads(user_id, case_id=case_id)
        run_artifacts = self.list_run_artifacts(user_id, case_id=case_id, limit=1000)
        audit_logs = self.list_audit_logs(user_id, case_id=case_id, limit=1000)

        for upload in uploads:
            stored_path = Path(str(upload.get("stored_path") or ""))
            if stored_path.is_file():
                stored_path.unlink()

        for record in run_artifacts:
            run_dir = Path(str(record.get("run_dir") or ""))
            if run_dir.is_dir():
                shutil.rmtree(run_dir)

        with self.connect() as conn:
            conn.execute("DELETE FROM uploads WHERE user_id = ? AND case_id = ?", (user_id, case_id))
            conn.execute("DELETE FROM audit_logs WHERE user_id = ? AND case_id = ?", (user_id, case_id))
            conn.execute("DELETE FROM run_artifacts WHERE user_id = ? AND case_id = ?", (user_id, case_id))
            conn.execute("DELETE FROM cases WHERE user_id = ? AND id = ?", (user_id, case_id))

        return {
            "case": case_record,
            "counts": {
                "uploads": len(uploads),
                "run_artifacts": len(run_artifacts),
                "audit_logs": len(audit_logs),
            },
        }

    @serialized_store
    def store_upload(self, user_id, original_name, content_b64, content_type="", case_id=None):
        if case_id is not None and not self.get_case(user_id, int(case_id)):
            raise ValueError("Case does not belong to this account.")
        binary = base64.b64decode(content_b64)
        safe_name = "".join(ch if ch.isalnum() or ch in ".-_ " else "_" for ch in original_name).strip()
        safe_name = safe_name or "upload.bin"
        case_part = f"case-{case_id}" if case_id else "unassigned"
        folder = self.upload_root / f"user-{user_id}" / case_part
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{utc_now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}-{safe_name}"
        target.write_bytes(binary)
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO uploads (
                    user_id, case_id, original_name, stored_path, content_type, size_bytes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, case_id, original_name, str(target), content_type, len(binary), utc_iso()),
            )
            upload_id = cursor.lastrowid
        self.audit(user_id, case_id, "file.upload", {"name": original_name, "size_bytes": len(binary)})
        return self.get_upload(user_id, upload_id)

    @serialized_store
    def store_ocr_upload(self, user_id, case_id, filename, binary, text, sha256, confirmation_id):
        from workbench_ocr import OcrError
        target = None
        created = False
        try:
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if not conn.execute("SELECT id FROM cases WHERE user_id = ? AND id = ?", (user_id, case_id)).fetchone():
                    raise OcrError("case_not_found", "个案不存在或无法访问。", 404)
                existing = conn.execute("SELECT * FROM uploads WHERE user_id = ? AND confirmation_id = ?", (user_id, confirmation_id)).fetchone()
                if existing:
                    if existing["case_id"] != case_id or existing["confirmed_text"] != text or existing["image_sha256"] != sha256:
                        raise OcrError("confirmation_conflict", "该预览已保存，内容不一致。", 409)
                    return dict(existing)
                folder = self.upload_root / f"user-{user_id}" / f"case-{case_id}"
                folder.mkdir(parents=True, exist_ok=True)
                target = folder / f"ocr-{confirmation_id}.webp"
                with target.open("xb") as handle:
                    created = True
                    handle.write(binary)
                    handle.flush()
                    os.fsync(handle.fileno())
                cursor = conn.execute("""INSERT INTO uploads
                    (user_id, case_id, original_name, stored_path, content_type, size_bytes, created_at,
                     purpose, confirmed_text, image_sha256, confirmation_id)
                    VALUES (?, ?, ?, ?, 'image/webp', ?, ?, 'ocr_source', ?, ?, ?)""",
                    (user_id, case_id, filename, str(target), len(binary), utc_iso(), text, sha256, confirmation_id))
                row = conn.execute("SELECT * FROM uploads WHERE id = ?", (cursor.lastrowid,)).fetchone()
            return dict(row)
        except Exception:
            if created:
                target.unlink(missing_ok=True)
            raise

    @serialized_store
    def store_document_upload(self, user_id, case_id, filename, binary, content_type, text, sha256, confirmation_id, manifest):
        from workbench_document_parser import DocumentError
        manifest_json = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        target = None
        created = False
        try:
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if not conn.execute("SELECT id FROM cases WHERE user_id = ? AND id = ?", (user_id, case_id)).fetchone():
                    raise DocumentError("case_not_found", "个案不存在或无法访问。", 404)
                existing = conn.execute("SELECT * FROM uploads WHERE user_id = ? AND confirmation_id = ?", (user_id, confirmation_id)).fetchone()
                if existing:
                    if (existing["purpose"] != "document_source" or existing["case_id"] != case_id
                            or existing["original_name"] != filename or existing["content_type"] != content_type
                            or existing["size_bytes"] != len(binary) or existing["source_sha256"] != sha256
                            or existing["confirmed_text"] != text or existing["source_manifest"] != manifest_json):
                        raise DocumentError("confirmation_conflict", "该预览已保存，内容不一致。", 409)
                    return dict(existing)
                folder = self.upload_root / f"user-{user_id}" / f"case-{case_id}"
                folder.mkdir(parents=True, exist_ok=True)
                suffix = Path(filename).suffix.lower()
                target = folder / f"document-{confirmation_id}{suffix}"
                with target.open("xb") as handle:
                    created = True
                    handle.write(binary)
                    handle.flush()
                    os.fsync(handle.fileno())
                cursor = conn.execute("""INSERT INTO uploads
                    (user_id, case_id, original_name, stored_path, content_type, size_bytes, created_at,
                     purpose, confirmed_text, source_sha256, confirmation_id, source_manifest)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'document_source', ?, ?, ?, ?)""",
                    (user_id, case_id, filename, str(target), content_type, len(binary), utc_iso(), text,
                     sha256, confirmation_id, manifest_json))
                row = conn.execute("SELECT * FROM uploads WHERE id = ?", (cursor.lastrowid,)).fetchone()
            return dict(row)
        except Exception:
            if created:
                target.unlink(missing_ok=True)
            raise

    def workspace_summary(self, user_id):
        with self.connect() as conn:
            counts = {
                "cases": conn.execute("SELECT COUNT(*) FROM cases WHERE user_id = ?", (user_id,)).fetchone()[0],
                "uploads": conn.execute("SELECT COUNT(*) FROM uploads WHERE user_id = ?", (user_id,)).fetchone()[0],
                "audit_logs": conn.execute("SELECT COUNT(*) FROM audit_logs WHERE user_id = ?", (user_id,)).fetchone()[0],
                "run_artifacts": conn.execute("SELECT COUNT(*) FROM run_artifacts WHERE user_id = ?", (user_id,)).fetchone()[0],
            }
            upload_bytes = conn.execute(
                "SELECT COALESCE(SUM(size_bytes), 0) FROM uploads WHERE user_id = ?",
                (user_id,),
            ).fetchone()[0]
        return {
            "counts": counts,
            "upload_bytes": int(upload_bytes or 0),
        }

    def get_upload(self, user_id, upload_id):
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id, case_id, original_name, stored_path, content_type, size_bytes, created_at,
                       purpose, confirmed_text, image_sha256, confirmation_id, source_sha256, source_manifest
                FROM uploads
                WHERE user_id = ? AND id = ?
                """,
                (user_id, upload_id),
            ).fetchone()
            return row_to_dict(row)

    def list_uploads(self, user_id, case_id=None):
        with self.connect() as conn:
            if case_id:
                rows = conn.execute(
                    """
                    SELECT id, case_id, original_name, stored_path, content_type, size_bytes, created_at,
                           purpose, confirmed_text, image_sha256, confirmation_id, source_sha256, source_manifest
                    FROM uploads
                    WHERE user_id = ? AND case_id = ?
                    ORDER BY created_at DESC
                    """,
                    (user_id, case_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, case_id, original_name, stored_path, content_type, size_bytes, created_at,
                           purpose, confirmed_text, image_sha256, confirmation_id, source_sha256, source_manifest
                    FROM uploads
                    WHERE user_id = ?
                    ORDER BY created_at DESC
                    """,
                    (user_id,),
                ).fetchall()
            return [row_to_dict(row) for row in rows]

    def audit(self, user_id, case_id, action, details=None):
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (user_id, case_id, action, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, case_id, action, json_dumps(details or {}), utc_iso()),
            )

    def list_audit_logs(self, user_id, limit=50, case_id=None):
        with self.connect() as conn:
            if case_id is not None:
                rows = conn.execute(
                    """
                    SELECT id, case_id, action, details, created_at
                    FROM audit_logs
                    WHERE user_id = ? AND case_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (user_id, case_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, case_id, action, details, created_at
                    FROM audit_logs
                    WHERE user_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
            return [row_to_dict(row) for row in rows]

    def register_run_artifact(self, user_id, run_dir, workflow="", case_id=None, source_action="", created_at=None):
        if case_id is not None and not self.get_case(user_id, int(case_id)):
            raise ValueError("Case does not belong to this account.")
        resolved_run_dir = str(Path(run_dir).resolve())
        created_at = created_at or utc_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO run_artifacts (run_dir, user_id, case_id, workflow, source_action, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_dir) DO UPDATE SET
                    user_id = excluded.user_id,
                    case_id = excluded.case_id,
                    workflow = excluded.workflow,
                    source_action = excluded.source_action,
                    created_at = excluded.created_at
                """,
                (resolved_run_dir, user_id, case_id, workflow, source_action, created_at),
            )

    def import_case(self, user_id, title, client_code="", notes="", created_at=None, updated_at=None):
        created_at = created_at or utc_iso()
        updated_at = updated_at or created_at
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO cases (user_id, title, client_code, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, title.strip() or "Untitled case", client_code.strip(), notes.strip(), created_at, updated_at),
            )
            case_id = cursor.lastrowid
        return self.get_case(user_id, case_id)

    def import_upload_record(
        self,
        user_id,
        case_id,
        original_name,
        stored_path,
        content_type="",
        size_bytes=0,
        created_at=None,
        purpose="template",
        confirmed_text=None,
        image_sha256=None,
        confirmation_id=None,
        source_sha256=None,
        source_manifest=None,
    ):
        created_at = created_at or utc_iso()
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO uploads (
                    user_id, case_id, original_name, stored_path, content_type, size_bytes, created_at,
                    purpose, confirmed_text, image_sha256, confirmation_id, source_sha256, source_manifest
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, case_id, original_name, str(Path(stored_path).resolve()), content_type, int(size_bytes), created_at,
                 purpose, confirmed_text, image_sha256, confirmation_id, source_sha256, source_manifest),
            )
            upload_id = cursor.lastrowid
        return self.get_upload(user_id, upload_id)

    def import_audit_log(self, user_id, case_id, action, details=None, created_at=None):
        created_at = created_at or utc_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (user_id, case_id, action, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, case_id, action, json_dumps(details or {}), created_at),
            )

    @serialized_store
    def clear_workspace(self, user_id):
        with self.connect() as conn:
            conn.execute("DELETE FROM uploads WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM audit_logs WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM run_artifacts WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM cases WHERE user_id = ?", (user_id,))

    @serialized_store
    def prune_workspace_data(self, user_id, before):
        cutoff = before.isoformat(timespec="seconds") if hasattr(before, "isoformat") else str(before)
        uploads = []
        run_artifacts = []
        with self.connect() as conn:
            uploads = [
                row_to_dict(row)
                for row in conn.execute(
                    """
                    SELECT id, case_id, original_name, stored_path, content_type, size_bytes, created_at
                    FROM uploads
                    WHERE user_id = ? AND created_at < ?
                    ORDER BY created_at ASC, id ASC
                    """,
                    (user_id, cutoff),
                ).fetchall()
            ]
            run_artifacts = [
                row_to_dict(row)
                for row in conn.execute(
                    """
                    SELECT run_dir, user_id, case_id, workflow, source_action, created_at
                    FROM run_artifacts
                    WHERE user_id = ? AND created_at < ?
                    ORDER BY created_at ASC, run_dir ASC
                    """,
                    (user_id, cutoff),
                ).fetchall()
            ]
            audit_count = conn.execute(
                "SELECT COUNT(*) FROM audit_logs WHERE user_id = ? AND created_at < ?",
                (user_id, cutoff),
            ).fetchone()[0]

        removed_upload_bytes = 0
        for upload in uploads:
            stored_path = Path(str(upload.get("stored_path") or ""))
            removed_upload_bytes += int(upload.get("size_bytes") or 0)
            if stored_path.is_file():
                stored_path.unlink()

        for record in run_artifacts:
            run_dir = Path(str(record.get("run_dir") or ""))
            if run_dir.is_dir():
                shutil.rmtree(run_dir)

        with self.connect() as conn:
            conn.execute("DELETE FROM uploads WHERE user_id = ? AND created_at < ?", (user_id, cutoff))
            conn.execute("DELETE FROM audit_logs WHERE user_id = ? AND created_at < ?", (user_id, cutoff))
            conn.execute("DELETE FROM run_artifacts WHERE user_id = ? AND created_at < ?", (user_id, cutoff))

        return {
            "cutoff": cutoff,
            "counts": {
                "uploads": len(uploads),
                "run_artifacts": len(run_artifacts),
                "audit_logs": int(audit_count or 0),
            },
            "bytes_removed": {
                "uploads": removed_upload_bytes,
            },
        }

    def get_run_artifact(self, user_id, run_dir):
        resolved_run_dir = str(Path(run_dir).resolve())
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT run_dir, user_id, case_id, workflow, source_action, created_at
                FROM run_artifacts
                WHERE user_id = ? AND run_dir = ?
                """,
                (user_id, resolved_run_dir),
            ).fetchone()
            return row_to_dict(row)

    def list_run_artifacts(self, user_id, case_id=None, limit=100):
        with self.connect() as conn:
            if case_id is not None:
                rows = conn.execute(
                    """
                    SELECT run_dir, user_id, case_id, workflow, source_action, created_at
                    FROM run_artifacts
                    WHERE user_id = ? AND case_id = ?
                    ORDER BY created_at DESC, run_dir DESC
                    LIMIT ?
                    """,
                    (user_id, case_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT run_dir, user_id, case_id, workflow, source_action, created_at
                    FROM run_artifacts
                    WHERE user_id = ?
                    ORDER BY created_at DESC, run_dir DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
            return [row_to_dict(row) for row in rows]

    def list_run_artifacts_for_case(self, case_id, limit=100):
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT run_dir, user_id, case_id, workflow, source_action, created_at
                FROM run_artifacts
                WHERE case_id = ?
                ORDER BY created_at DESC, run_dir DESC
                LIMIT ?
                """,
                (int(case_id), limit),
            ).fetchall()
            return [row_to_dict(row) for row in rows]


def json_dumps(value):
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True)
