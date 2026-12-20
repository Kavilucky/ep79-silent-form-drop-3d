"""Подписанная метка контрольной заявки и проверка результата по уникальному ID."""
import hashlib
import hmac
import re
import time
import uuid
from http.cookies import SimpleCookie

COOKIE = "canary_session"
MODES = {"http", "browser"}
ID_RE = re.compile(r"[0-9a-f]{32}\Z")


def signature(secret, message):
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


def new_marker(secret, mode, now=None):
    if not secret or mode not in MODES:
        raise ValueError("Недопустимая конфигурация маркера")
    ident = uuid.uuid4().hex
    stamp = int(time.time() if now is None else now)
    payload = f"{ident}.{stamp}.{mode}"
    return ident, f"{payload}.{signature(secret, payload)}"


def parse_marker(secret, token, now=None, max_age=300):
    if not secret or not token:
        return None
    try:
        ident, stamp, mode, mac = token.split(".")
        current = int(time.time() if now is None else now)
        valid = ID_RE.fullmatch(ident) and mode in MODES and -10 <= current - int(stamp) <= max_age
        if valid and hmac.compare_digest(mac, signature(secret, f"{ident}.{stamp}.{mode}")):
            return ident, mode
    except (ValueError, TypeError):
        return None
    return None


def identify(secret, cookie_header, form_id=None, now=None):
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header or "")
    except Exception as exc:
        raise ValueError("Некорректная метка") from exc
    token = cookie[COOKIE].value if COOKIE in cookie else None
    if token is None:
        if form_id or re.search(r"(?:^|;\s*)canary_session\s*=", cookie_header or ""):
            raise ValueError("Тестовая заявка без подписанной сессии")
        return None
    result = parse_marker(secret, token, now)
    if not result or (form_id is not None and form_id != result[0]):
        raise ValueError("Подпись тестовой заявки недействительна")
    return result


def mail_matches(message, ident, recipient):
    return (message.get("Subject") == f"CANARY {ident}"
            and any(str(x.get("Address","")).casefold() == recipient.casefold() for x in (message.get("To") or [])))


def callback_signature(secret, ident, mode, code, stamp):
    return signature(secret, f"callback.v1.{ident}.{mode}.{code}.{stamp}")


def validate_callback(secret, data, now=None):
    try:
        ident, mode, code, stamp = data["id"], data["mode"], data["smtp_code"], data["timestamp"]
        current = int(time.time() if now is None else now)
        if (not secret or not ID_RE.fullmatch(ident) or mode not in MODES
                or type(code) is not int or not 200 <= code <= 599
                or type(stamp) is not int or not -10 <= current-stamp <= 300):
            return False
        return hmac.compare_digest(data["signature"], callback_signature(secret, ident, mode, code, stamp))
    except (ValueError,TypeError,KeyError):
        return False

