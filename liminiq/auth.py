"""Admin authentication, bcrypt hashing, lockout, session timeouts, and require_login()."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import time

import bcrypt
from sqlalchemy.orm import Session
import streamlit as st

from liminiq.audit import write_audit
from liminiq.config import get_env
from liminiq.database import get_db
from liminiq.models import LoginAttempt, User

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
IDLE_TIMEOUT_SECONDS = 60 * 60       # 60 minutes
ABSOLUTE_TIMEOUT_SECONDS = 8 * 3600  # 8 hours
MIN_PASSWORD_LENGTH = 12


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("ascii"),
        )
    except Exception:
        return False


def ensure_initial_admin(db: Session) -> User | None:
    """Create the initial admin user from .env on first run, forcing a password change."""
    if db.query(User).count() > 0:
        return db.query(User).order_by(User.id.asc()).first()

    username = get_env("ADMIN_USERNAME", "admin").lower()
    initial_password = get_env("ADMIN_INITIAL_PASSWORD", "")
    if not initial_password:
        # Fallback warning handled on login screen so no secret is hardcoded.
        return None

    user = User(
        username=username,
        password_hash=hash_password(initial_password),
        is_admin=True,
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    write_audit(db, "admin_created", f"Initial admin '{username}' created from .env.", actor="system")
    return user


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def authenticate_user(db: Session, username: str, password: str) -> tuple[bool, str, User | None]:
    """Verify credentials with 5-attempt / 15-minute lockout and login audit logging."""
    clean_user = (username or "").strip().lower()
    now = datetime.now(timezone.utc)

    user = db.query(User).filter(User.username == clean_user, User.is_active.is_(True)).first()
    if not user:
        db.add(LoginAttempt(username=clean_user or "unknown", success=False, reason="Unknown user"))
        write_audit(db, "login_failed", f"Unknown username '{clean_user}'", actor=clean_user or "unknown")
        return False, "Invalid username or password.", None

    locked_until = _as_utc(user.locked_until)
    if locked_until and locked_until > now:
        mins_left = max(1, int((locked_until - now).total_seconds() // 60) + 1)
        db.add(LoginAttempt(username=clean_user, success=False, reason="Account locked"))
        write_audit(db, "login_locked", f"Blocked login for locked account '{clean_user}'", actor=clean_user)
        return False, f"Account is temporarily locked. Try again in {mins_left} minute(s).", None

    if not verify_password(password or "", user.password_hash):
        user.failed_attempts += 1
        reason = "Wrong password"
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            reason = f"Locked for {LOCKOUT_MINUTES} minutes after {MAX_FAILED_ATTEMPTS} failures"
        db.add(LoginAttempt(username=clean_user, success=False, reason=reason))
        write_audit(db, "login_failed", f"Failed login for '{clean_user}' ({reason})", actor=clean_user)
        msg = (
            f"Too many failed attempts. Account locked for {LOCKOUT_MINUTES} minutes."
            if user.failed_attempts >= MAX_FAILED_ATTEMPTS
            else "Invalid username or password."
        )
        return False, msg, None

    user.failed_attempts = 0
    user.locked_until = None
    db.add(LoginAttempt(username=clean_user, success=True, reason="OK"))
    write_audit(db, "login_success", f"Admin '{clean_user}' logged in.", actor=clean_user)
    return True, "Signed in.", user


def change_user_password(
    db: Session,
    username: str,
    current_password: str,
    new_password: str,
) -> tuple[bool, str]:
    if len(new_password or "") < MIN_PASSWORD_LENGTH:
        return False, f"New password must be at least {MIN_PASSWORD_LENGTH} characters long."
    user = db.query(User).filter(User.username == username).first()
    if not user:
        return False, "User not found."
    if not verify_password(current_password or "", user.password_hash):
        return False, "Current password is incorrect."
    if verify_password(new_password, user.password_hash):
        return False, "New password must be different from the current password."

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    write_audit(db, "password_changed", f"Password updated for '{username}'.", actor=username)
    return True, "Password updated successfully."


def logout_user() -> None:
    for key in ("auth_user", "auth_login_ts", "auth_last_active_ts", "auth_must_change"):
        st.session_state.pop(key, None)


def _check_session_timeouts() -> bool:
    """Return True if session is still valid; clear and return False on timeout."""
    now = time.time()
    login_ts = st.session_state.get("auth_login_ts", 0.0)
    last_ts = st.session_state.get("auth_last_active_ts", 0.0)
    if (now - login_ts) > ABSOLUTE_TIMEOUT_SECONDS or (now - last_ts) > IDLE_TIMEOUT_SECONDS:
        logout_user()
        return False
    st.session_state["auth_last_active_ts"] = now
    return True


def require_login() -> str:
    """Mandatory login gate called at the top of every Streamlit page."""
    if st.session_state.get("auth_user") and _check_session_timeouts():
        if st.session_state.get("auth_must_change"):
            _render_force_password_change(st.session_state["auth_user"])
            st.stop()
        return st.session_state["auth_user"]

    _render_login_form()
    st.stop()


def _render_login_form() -> None:
    st.title("Liminiq Lead Engine")
    st.caption("Admin sign-in required. All dashboard data stays hidden until authenticated.")

    with get_db() as db:
        has_admin = db.query(User).count() > 0

    if not has_admin:
        st.error(
            "No admin account exists yet. Open `.env` in the project folder, set "
            "`ADMIN_INITIAL_PASSWORD` (12+ characters recommended), then restart `start.bat`."
        )
        return

    with st.form("login_form", clear_on_submit=False):
        username = st.text_input("Username", value="admin")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)

    if submitted:
        auth_username = ""
        must_change = False
        with get_db() as db:
            ok, msg, user = authenticate_user(db, username, password)
            if ok and user:
                auth_username = user.username
                must_change = bool(user.must_change_password)
        if ok and auth_username:
            now = time.time()
            st.session_state["auth_user"] = auth_username
            st.session_state["auth_login_ts"] = now
            st.session_state["auth_last_active_ts"] = now
            st.session_state["auth_must_change"] = must_change
            st.rerun()
        else:
            st.error(msg)


def _render_force_password_change(username: str) -> None:
    st.title("Change Your Temporary Password")
    st.warning(
        "For security, you must replace your initial `.env` password before accessing the dashboard. "
        "Minimum 12 characters. Remember to delete `ADMIN_INITIAL_PASSWORD` from `.env` afterwards."
    )
    with st.form("force_pw_change"):
        cur = st.text_input("Current temporary password", type="password")
        new_pw = st.text_input("New password (min 12 chars)", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        submit = st.form_submit_button("Update Password", type="primary")

    if submit:
        if new_pw != confirm:
            st.error("New password and confirmation do not match.")
            return
        with get_db() as db:
            ok, msg = change_user_password(db, username, cur, new_pw)
        if ok:
            st.session_state["auth_must_change"] = False
            st.success(msg)
            st.rerun()
        else:
            st.error(msg)
