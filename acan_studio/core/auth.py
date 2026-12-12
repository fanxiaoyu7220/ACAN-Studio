"""Client authentication, subscription state, and daily quota management.

Supports both:
1. ``RemoteAuthProvider``: standard HTTPS JSON API client for production servers.
2. ``LocalMockAuthProvider``: local persistent test environment when no server
   URL is configured yet.

Primary identity is Mainland China mobile phone number (11 digits), supporting
both SMS verification code login (auto-register on first login) and password
login/registration.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

from acan_studio.core.network import create_https_opener
from acan_studio.core.redeem import compute_new_expiry, normalize_redeem_code, verify_redeem_code


DEFAULT_FREE_DAILY_LIMIT = 5
SMS_CODE_TTL_SECONDS = 300
_CN_PHONE_RE = re.compile(r"^1[3-9]\d{9}$")


def normalize_phone(phone: str) -> str:
    """Normalize a user-entered phone number to 11 digits if possible."""
    digits = re.sub(r"[\s\-()+]+", "", (phone or "").strip())
    if len(digits) == 13 and digits.startswith("86") and digits[2] == "1":
        digits = digits[2:]
    return digits


def is_valid_cn_phone(phone: str) -> bool:
    """Return True when ``phone`` is a valid 11-digit Mainland China mobile number."""
    return bool(_CN_PHONE_RE.match(normalize_phone(phone)))


def mask_phone(phone: str) -> str:
    """Mask middle 4 digits of an 11-digit phone number (e.g. ``138****8000``)."""
    norm = normalize_phone(phone)
    if len(norm) == 11:
        return f"{norm[:3]}****{norm[7:]}"
    return norm


@dataclass
class AuthUser:
    user_id: str
    phone: str = ""
    email: str = ""
    nickname: str = ""
    plan: str = "free"  # "free" or "pro"
    plan_expires_at: str | None = None
    daily_limit: int = DEFAULT_FREE_DAILY_LIMIT
    daily_used: int = 0
    quota_date: str = ""
    access_token: str = ""

    def display_account(self) -> str:
        if self.phone:
            return mask_phone(self.phone)
        return self.email

    def remaining_quota(self, today: str | None = None) -> int | None:
        """Return remaining daily uses for free users, or None for unlimited Pro."""
        if self.plan == "pro":
            return None
        current_day = today or date.today().isoformat()
        used = self.daily_used if self.quota_date == current_day else 0
        return max(0, int(self.daily_limit) - used)

    def public_dict(self, today: str | None = None) -> dict:
        current_day = today or date.today().isoformat()
        used = self.daily_used if self.quota_date == current_day else 0
        default_nick = (
            f"用户{self.phone[-4:]}"
            if len(self.phone) >= 4
            else (self.email.split("@", 1)[0] if self.email else "创作者")
        )
        return {
            "userId": self.user_id,
            "phone": self.phone,
            "maskedPhone": mask_phone(self.phone) if self.phone else "",
            "email": self.email,
            "displayAccount": self.display_account(),
            "nickname": self.nickname or default_nick,
            "plan": self.plan,
            "planExpiresAt": self.plan_expires_at,
            "dailyLimit": self.daily_limit,
            "dailyUsed": used,
            "remainingQuota": self.remaining_quota(current_day),
            "quotaDate": current_day,
        }


@dataclass(frozen=True)
class AuthResult:
    ok: bool
    message: str = ""
    user: AuthUser | None = None
    debug_code: str = ""


def _write_secure_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return salt.hex(), digest.hex()


class LocalMockAuthProvider:
    """Local file-backed auth & quota provider for offline/pre-backend testing."""

    def __init__(self, store_path: Path) -> None:
        self.store_path = store_path

    def _load_db(self) -> dict:
        if not self.store_path.exists():
            return {"users": {}, "sms_codes": {}, "redeemed_codes": {}}
        try:
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                users = data.get("users") if isinstance(data.get("users"), dict) else {}
                sms_codes = data.get("sms_codes") if isinstance(data.get("sms_codes"), dict) else {}
                redeemed = data.get("redeemed_codes") if isinstance(data.get("redeemed_codes"), dict) else {}
                return {"users": users, "sms_codes": sms_codes, "redeemed_codes": redeemed}
        except Exception:
            pass
        return {"users": {}, "sms_codes": {}, "redeemed_codes": {}}

    def _save_db(self, db: dict) -> None:
        _write_secure_json(self.store_path, db)

    @staticmethod
    def _lookup_key(user: AuthUser) -> str:
        if user.phone:
            return normalize_phone(user.phone)
        return (user.email or "").strip().lower()

    def send_sms_code(self, phone: str) -> AuthResult:
        norm_phone = normalize_phone(phone)
        if not is_valid_cn_phone(norm_phone):
            return AuthResult(ok=False, message="请输入有效的 11 位中国大陆手机号。")

        code = f"{secrets.randbelow(1_000_000):06d}"
        db = self._load_db()
        db["sms_codes"][norm_phone] = {
            "code": code,
            "expires_at": time.time() + SMS_CODE_TTL_SECONDS,
        }
        self._save_db(db)
        return AuthResult(
            ok=True,
            message=f"本地测试验证码：{code}（5 分钟内有效）",
            debug_code=code,
        )

    def login_with_sms(self, phone: str, code: str, nickname: str = "") -> AuthResult:
        norm_phone = normalize_phone(phone)
        if not is_valid_cn_phone(norm_phone):
            return AuthResult(ok=False, message="请输入有效的 11 位中国大陆手机号。")

        clean_code = (code or "").strip()
        if not clean_code or len(clean_code) != 6 or not clean_code.isdigit():
            return AuthResult(ok=False, message="请输入 6 位数字验证码。")

        db = self._load_db()
        entry = db["sms_codes"].get(norm_phone)
        if not isinstance(entry, dict):
            return AuthResult(ok=False, message="请先点击「获取验证码」。")
        if time.time() > float(entry.get("expires_at", 0)):
            db["sms_codes"].pop(norm_phone, None)
            self._save_db(db)
            return AuthResult(ok=False, message="验证码已过期，请重新获取。")
        if not hmac.compare_digest(clean_code, str(entry.get("code", ""))):
            return AuthResult(ok=False, message="验证码不正确，请检查后重试。")

        # Consume used code
        db["sms_codes"].pop(norm_phone, None)

        today = date.today().isoformat()
        record = db["users"].get(norm_phone)
        if not record:
            record = {
                "user_id": uuid.uuid4().hex[:16],
                "phone": norm_phone,
                "email": "",
                "nickname": (nickname or "").strip() or f"创作者{norm_phone[-4:]}",
                "plan": "free",
                "plan_expires_at": None,
                "daily_limit": DEFAULT_FREE_DAILY_LIMIT,
                "daily_used": 0,
                "quota_date": today,
                "salt": "",
                "password_hash": "",
            }
            db["users"][norm_phone] = record
            msg = "验证成功，已自动创建并登录账号。"
        else:
            if record.get("quota_date") != today:
                record["quota_date"] = today
                record["daily_used"] = 0
            msg = "登录成功。"

        self._save_db(db)
        return AuthResult(
            ok=True,
            message=msg,
            user=self._to_user(record, token=f"local_{secrets.token_hex(16)}"),
        )

    def register(self, phone: str, password: str, nickname: str = "") -> AuthResult:
        norm_phone = normalize_phone(phone)
        if not is_valid_cn_phone(norm_phone):
            return AuthResult(ok=False, message="请输入有效的 11 位中国大陆手机号。")
        if len(password or "") < 6:
            return AuthResult(ok=False, message="密码长度至少需要 6 位。")

        db = self._load_db()
        existing = db["users"].get(norm_phone)
        if existing and existing.get("password_hash"):
            return AuthResult(ok=False, message="该手机号已注册，请直接登录。")

        salt_hex, pw_hash = _hash_password(password)
        today = date.today().isoformat()
        if existing:
            existing["salt"] = salt_hex
            existing["password_hash"] = pw_hash
            if (nickname or "").strip():
                existing["nickname"] = nickname.strip()
            user_record = existing
            msg = "已为该手机号设置密码并登录。"
        else:
            user_record = {
                "user_id": uuid.uuid4().hex[:16],
                "phone": norm_phone,
                "email": "",
                "nickname": (nickname or "").strip() or f"创作者{norm_phone[-4:]}",
                "plan": "free",
                "plan_expires_at": None,
                "daily_limit": DEFAULT_FREE_DAILY_LIMIT,
                "daily_used": 0,
                "quota_date": today,
                "salt": salt_hex,
                "password_hash": pw_hash,
            }
            db["users"][norm_phone] = user_record
            msg = "注册成功，已自动登录。"

        self._save_db(db)
        return AuthResult(
            ok=True,
            message=msg,
            user=self._to_user(user_record, token=f"local_{secrets.token_hex(16)}"),
        )

    def login(self, phone: str, password: str) -> AuthResult:
        norm_phone = normalize_phone(phone)
        if not is_valid_cn_phone(norm_phone):
            return AuthResult(ok=False, message="请输入有效的 11 位中国大陆手机号。")

        db = self._load_db()
        record = db["users"].get(norm_phone)
        if not record:
            return AuthResult(ok=False, message="该手机号尚未注册，可使用验证码直接登录或先注册。")

        if not record.get("password_hash"):
            return AuthResult(ok=False, message="该账号尚未设置密码，请使用验证码登录或前往注册页设置密码。")

        _, candidate_hash = _hash_password(password or "", record.get("salt"))
        if not hmac.compare_digest(candidate_hash, record.get("password_hash", "")):
            return AuthResult(ok=False, message="手机号或密码不正确。")

        today = date.today().isoformat()
        if record.get("quota_date") != today:
            record["quota_date"] = today
            record["daily_used"] = 0
            self._save_db(db)

        return AuthResult(
            ok=True,
            message="登录成功。",
            user=self._to_user(record, token=f"local_{secrets.token_hex(16)}"),
        )

    def consume_quota(self, user: AuthUser, action_name: str = "") -> AuthResult:
        db = self._load_db()
        record = db["users"].get(self._lookup_key(user))
        if not record:
            return AuthResult(ok=False, message="登录状态已失效，请重新登录。")

        today = date.today().isoformat()
        if record.get("quota_date") != today:
            record["quota_date"] = today
            record["daily_used"] = 0

        if record.get("plan") == "pro":
            exp = record.get("plan_expires_at")
            if exp and exp != "永久有效":
                try:
                    if date.fromisoformat(exp) < date.today():
                        record["plan"] = "free"
                        record["plan_expires_at"] = None
                except ValueError:
                    pass
        if record.get("plan") == "pro":
            self._save_db(db)
            return AuthResult(ok=True, user=self._to_user(record, user.access_token))

        limit = int(record.get("daily_limit", DEFAULT_FREE_DAILY_LIMIT))
        used = int(record.get("daily_used", 0))
        if used >= limit:
            return AuthResult(
                ok=False,
                message=f"今日免费额度已用完（{used}/{limit}）。升级 Pro 会员即可无限次使用全部功能。",
                user=self._to_user(record, user.access_token),
            )

        record["daily_used"] = used + 1
        self._save_db(db)
        return AuthResult(ok=True, user=self._to_user(record, user.access_token))

    def redeem_code(self, user: AuthUser, raw_code: str) -> AuthResult:
        parsed = verify_redeem_code(raw_code)
        if not parsed:
            return AuthResult(ok=False, message="兑换码格式不正确或无效，请核对后重试。")

        db = self._load_db()
        if parsed.normalized in db["redeemed_codes"]:
            return AuthResult(ok=False, message="该兑换码已被使用，每个兑换码仅限激活一次。")

        record = db["users"].get(self._lookup_key(user))
        if not record:
            return AuthResult(ok=False, message="登录状态已失效，请重新登录。")

        current_exp = record.get("plan_expires_at") if record.get("plan") == "pro" else None
        new_exp = compute_new_expiry(current_exp, parsed.days)
        record["plan"] = "pro"
        record["plan_expires_at"] = new_exp
        db["redeemed_codes"][parsed.normalized] = {
            "user_id": record["user_id"],
            "account": self._lookup_key(user),
            "days": parsed.days,
            "redeemed_at": date.today().isoformat(),
        }
        self._save_db(db)
        exp_text = "永久有效" if new_exp == "永久有效" else f"有效期至 {new_exp}"
        return AuthResult(
            ok=True,
            message=f"兑换成功！已激活 {parsed.label}（{exp_text}）。",
            user=self._to_user(record, user.access_token),
        )

    def set_plan_demo(self, user: AuthUser, plan: str) -> AuthResult:
        db = self._load_db()
        record = db["users"].get(self._lookup_key(user))
        if not record:
            return AuthResult(ok=False, message="账号不存在，请重新登录。")
        record["plan"] = "pro" if plan == "pro" else "free"
        record["plan_expires_at"] = "2099-12-31" if record["plan"] == "pro" else None
        self._save_db(db)
        msg = "已切换为 Pro 会员（本地测试模式）。" if record["plan"] == "pro" else "已切回免费版（本地测试模式）。"
        return AuthResult(ok=True, message=msg, user=self._to_user(record, user.access_token))

    @staticmethod
    def _to_user(record: dict, token: str) -> AuthUser:
        return AuthUser(
            user_id=record["user_id"],
            phone=record.get("phone", ""),
            email=record.get("email", ""),
            nickname=record.get("nickname", ""),
            plan=record.get("plan", "free"),
            plan_expires_at=record.get("plan_expires_at"),
            daily_limit=int(record.get("daily_limit", DEFAULT_FREE_DAILY_LIMIT)),
            daily_used=int(record.get("daily_used", 0)),
            quota_date=record.get("quota_date") or date.today().isoformat(),
            access_token=token,
        )


class RemoteAuthProvider:
    """Standard REST client for a real auth & subscription backend."""

    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _post_json(self, path: str, payload: dict, token: str = "") -> tuple[int, dict]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with create_https_opener().open(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8") or "{}")
                return resp.status, body
        except HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8") or "{}")
            except Exception:
                body = {"detail": exc.reason or f"HTTP {exc.code}"}
            return exc.code, body
        except URLError as exc:
            return 0, {"detail": f"无法连接鉴权服务器：{exc.reason}"}

    @staticmethod
    def _user_from_response(data: dict, fallback_token: str = "") -> AuthUser:
        user_data = data.get("user") if isinstance(data.get("user"), dict) else data
        return AuthUser(
            user_id=str(user_data.get("userId") or user_data.get("id") or ""),
            phone=str(user_data.get("phone") or ""),
            email=str(user_data.get("email") or ""),
            nickname=str(user_data.get("nickname") or ""),
            plan=str(user_data.get("plan") or "free"),
            plan_expires_at=user_data.get("planExpiresAt"),
            daily_limit=int(user_data.get("dailyLimit", DEFAULT_FREE_DAILY_LIMIT)),
            daily_used=int(user_data.get("dailyUsed", 0)),
            quota_date=str(user_data.get("quotaDate") or date.today().isoformat()),
            access_token=str(data.get("accessToken") or user_data.get("accessToken") or fallback_token),
        )

    def send_sms_code(self, phone: str) -> AuthResult:
        norm_phone = normalize_phone(phone)
        if not is_valid_cn_phone(norm_phone):
            return AuthResult(ok=False, message="请输入有效的 11 位中国大陆手机号。")
        status, body = self._post_json("/api/auth/sms/send", {"phone": norm_phone})
        if 200 <= status < 300:
            return AuthResult(ok=True, message=str(body.get("message") or "验证码已发送，请注意查收短信。"))
        return AuthResult(ok=False, message=str(body.get("detail") or body.get("message") or "验证码发送失败。"))

    def login_with_sms(self, phone: str, code: str, nickname: str = "") -> AuthResult:
        norm_phone = normalize_phone(phone)
        if not is_valid_cn_phone(norm_phone):
            return AuthResult(ok=False, message="请输入有效的 11 位中国大陆手机号。")
        status, body = self._post_json(
            "/api/auth/sms/login",
            {"phone": norm_phone, "code": (code or "").strip(), "nickname": nickname},
        )
        if 200 <= status < 300:
            return AuthResult(ok=True, message="登录成功。", user=self._user_from_response(body))
        return AuthResult(ok=False, message=str(body.get("detail") or body.get("message") or "验证码登录失败。"))

    def register(self, phone: str, password: str, nickname: str = "") -> AuthResult:
        norm_phone = normalize_phone(phone)
        status, body = self._post_json(
            "/api/auth/register",
            {"phone": norm_phone, "password": password, "nickname": nickname},
        )
        if 200 <= status < 300:
            return AuthResult(ok=True, message="注册成功。", user=self._user_from_response(body))
        return AuthResult(ok=False, message=str(body.get("detail") or body.get("message") or "注册失败。"))

    def login(self, phone: str, password: str) -> AuthResult:
        norm_phone = normalize_phone(phone)
        status, body = self._post_json("/api/auth/login", {"phone": norm_phone, "password": password})
        if 200 <= status < 300:
            return AuthResult(ok=True, message="登录成功。", user=self._user_from_response(body))
        return AuthResult(ok=False, message=str(body.get("detail") or body.get("message") or "登录失败。"))

    def consume_quota(self, user: AuthUser, action_name: str = "") -> AuthResult:
        status, body = self._post_json("/api/auth/quota/consume", {"action": action_name}, token=user.access_token)
        if 200 <= status < 300:
            return AuthResult(ok=True, user=self._user_from_response(body, fallback_token=user.access_token))
        return AuthResult(ok=False, message=str(body.get("detail") or body.get("message") or "额度校验失败。"))

    def redeem_code(self, user: AuthUser, raw_code: str) -> AuthResult:
        normalized = normalize_redeem_code(raw_code)
        if not normalized:
            return AuthResult(ok=False, message="兑换码格式不正确，应为 LUMA-XXXX-XXXX-XXXX-XXXX。")
        status, body = self._post_json("/api/auth/redeem", {"code": normalized}, token=user.access_token)
        if 200 <= status < 300:
            return AuthResult(
                ok=True,
                message=str(body.get("message") or "兑换成功，Pro 会员已生效。"),
                user=self._user_from_response(body, fallback_token=user.access_token),
            )
        return AuthResult(ok=False, message=str(body.get("detail") or body.get("message") or "兑换失败。"))


class AuthManager:
    """High-level auth & quota coordinator used by the desktop app."""

    def __init__(
        self,
        session_path: str | Path,
        mock_store_path: str | Path,
        api_base_url: str = "",
    ) -> None:
        self.session_path = Path(session_path)
        self.mock_store_path = Path(mock_store_path)
        self.api_base_url = (api_base_url or os.environ.get("ACAN_AUTH_API_URL", "")).strip()
        self.remote = RemoteAuthProvider(self.api_base_url) if self.api_base_url else None
        self.mock = LocalMockAuthProvider(self.mock_store_path)
        self.current_user: AuthUser | None = self._load_session()

    @property
    def is_remote(self) -> bool:
        return self.remote is not None

    def _provider(self):
        return self.remote if self.remote is not None else self.mock

    def _load_session(self) -> AuthUser | None:
        if not self.session_path.exists():
            return None
        try:
            raw = json.loads(self.session_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("user_id") and (raw.get("phone") or raw.get("email")):
                return AuthUser(**{k: raw[k] for k in AuthUser.__dataclass_fields__ if k in raw})
        except Exception:
            pass
        return None

    def _save_session(self, user: AuthUser | None) -> None:
        self.current_user = user
        if user is None:
            try:
                self.session_path.unlink(missing_ok=True)
            except OSError:
                pass
            return
        _write_secure_json(self.session_path, asdict(user))

    def send_sms_code(self, phone: str) -> AuthResult:
        return self._provider().send_sms_code(phone)

    def login_with_sms(self, phone: str, code: str, nickname: str = "") -> AuthResult:
        res = self._provider().login_with_sms(phone, code, nickname)
        if res.ok and res.user:
            self._save_session(res.user)
        return res

    def register(self, phone: str, password: str, nickname: str = "") -> AuthResult:
        res = self._provider().register(phone, password, nickname)
        if res.ok and res.user:
            self._save_session(res.user)
        return res

    def login(self, phone: str, password: str) -> AuthResult:
        res = self._provider().login(phone, password)
        if res.ok and res.user:
            self._save_session(res.user)
        return res

    def logout(self) -> None:
        self._save_session(None)

    def check_and_consume_quota(self, action_name: str = "") -> tuple[bool, str, str]:
        """Validate login & daily quota.

        Returns ``(allowed, reason, gate_kind)`` where ``gate_kind`` is
        ``""``, ``"auth"``, or ``"upgrade"``.
        """
        if not self.current_user:
            return False, "请先登录账号后再使用此功能。", "auth"

        res = self._provider().consume_quota(self.current_user, action_name)
        if res.user:
            self._save_session(res.user)
        if res.ok:
            return True, "", ""
        gate = "auth" if "登录" in res.message else "upgrade"
        return False, res.message, gate

    def redeem_code(self, raw_code: str) -> AuthResult:
        if not self.current_user:
            return AuthResult(ok=False, message="请先登录账号后再兑换激活码。")
        res = self._provider().redeem_code(self.current_user, raw_code)
        if res.ok and res.user:
            self._save_session(res.user)
        return res

    def toggle_demo_pro(self) -> AuthResult:
        if self.remote is not None:
            return AuthResult(ok=False, message="已连接云端鉴权服务器，请前往官网完成会员订阅。")
        if not self.current_user:
            return AuthResult(ok=False, message="请先登录账号。")
        next_plan = "free" if self.current_user.plan == "pro" else "pro"
        res = self.mock.set_plan_demo(self.current_user, next_plan)
        if res.ok and res.user:
            self._save_session(res.user)
        return res

    def status_payload(self) -> dict:
        return {
            "loggedIn": self.current_user is not None,
            "isRemote": self.is_remote,
            "apiBaseUrl": self.api_base_url,
            "user": self.current_user.public_dict() if self.current_user else None,
        }
