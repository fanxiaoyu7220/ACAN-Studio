import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from acan_studio.core.auth import (
    AuthManager,
    DEFAULT_FREE_DAILY_LIMIT,
    is_valid_cn_phone,
    mask_phone,
    normalize_phone,
)
from acan_studio.core.redeem import generate_redeem_code, verify_redeem_code


class AuthManagerTests(unittest.TestCase):
    def test_phone_helpers(self):
        self.assertEqual(normalize_phone("+86 138-0013-8000"), "13800138000")
        self.assertTrue(is_valid_cn_phone("13800138000"))
        self.assertTrue(is_valid_cn_phone("+86 19912345678"))
        self.assertFalse(is_valid_cn_phone("12345678901"))
        self.assertFalse(is_valid_cn_phone("not-a-phone"))
        self.assertEqual(mask_phone("13800138000"), "138****8000")

    def test_sms_login_auto_register_and_set_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "auth_session.json"
            store_path = Path(tmp) / "auth_mock_users.json"
            manager = AuthManager(session_path, store_path)

            bad_send = manager.send_sms_code("12345")
            self.assertFalse(bad_send.ok)

            sent = manager.send_sms_code("13912345678")
            self.assertTrue(sent.ok)
            self.assertEqual(len(sent.debug_code), 6)

            wrong = manager.login_with_sms("13912345678", "000000" if sent.debug_code != "000000" else "111111")
            self.assertFalse(wrong.ok)

            ok = manager.login_with_sms("13912345678", sent.debug_code)
            self.assertTrue(ok.ok)
            self.assertIsNotNone(manager.current_user)
            self.assertEqual(manager.current_user.phone, "13912345678")
            self.assertEqual(manager.current_user.display_account(), "139****5678")

            # Code is single-use
            manager.logout()
            reuse = manager.login_with_sms("13912345678", sent.debug_code)
            self.assertFalse(reuse.ok)

            # Password login before setting password gives helpful prompt
            no_pw = manager.login("13912345678", "secret123")
            self.assertFalse(no_pw.ok)

            # Registering with same SMS-only phone sets password cleanly
            set_pw = manager.register("13912345678", "secret123", "小光")
            self.assertTrue(set_pw.ok)
            self.assertEqual(manager.current_user.nickname, "小光")

            manager.logout()
            pw_login = manager.login("13912345678", "secret123")
            self.assertTrue(pw_login.ok)

    def test_register_login_logout_and_session_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "auth_session.json"
            store_path = Path(tmp) / "auth_mock_users.json"
            manager = AuthManager(session_path, store_path)

            bad = manager.register("invalid", "123456")
            self.assertFalse(bad.ok)

            short_pw = manager.register("13800138000", "123")
            self.assertFalse(short_pw.ok)

            reg = manager.register("+86 138 0013 8000", "secret123", "灿灿")
            self.assertTrue(reg.ok)
            self.assertIsNotNone(manager.current_user)
            self.assertEqual(manager.current_user.phone, "13800138000")
            self.assertEqual(manager.current_user.plan, "free")
            self.assertTrue(session_path.exists())
            if os.name == "posix":
                self.assertEqual(session_path.stat().st_mode & 0o777, 0o600)

            dup = manager.register("13800138000", "secret123")
            self.assertFalse(dup.ok)

            manager.logout()
            self.assertIsNone(manager.current_user)
            self.assertFalse(session_path.exists())

            bad_login = manager.login("13800138000", "wrongpass")
            self.assertFalse(bad_login.ok)

            ok_login = manager.login("13800138000", "secret123")
            self.assertTrue(ok_login.ok)

            reloaded = AuthManager(session_path, store_path)
            self.assertIsNotNone(reloaded.current_user)
            self.assertEqual(reloaded.current_user.nickname, "灿灿")
            self.assertEqual(reloaded.current_user.phone, "13800138000")

    def test_quota_gate_free_limit_and_pro_unlimited(self):
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "auth_session.json"
            store_path = Path(tmp) / "auth_mock_users.json"
            manager = AuthManager(session_path, store_path)

            allowed, _, gate = manager.check_and_consume_quota("下载视频")
            self.assertFalse(allowed)
            self.assertEqual(gate, "auth")

            manager.register("13600001111", "secret123")
            for _ in range(DEFAULT_FREE_DAILY_LIMIT):
                allowed, _, gate = manager.check_and_consume_quota("下载视频")
                self.assertTrue(allowed)
                self.assertEqual(gate, "")

            allowed, msg, gate = manager.check_and_consume_quota("下载视频")
            self.assertFalse(allowed)
            self.assertEqual(gate, "upgrade")
            self.assertIn("Pro", msg)

            # Simulate next day reset
            db = json.loads(store_path.read_text(encoding="utf-8"))
            db["users"]["13600001111"]["quota_date"] = "2000-01-01"
            store_path.write_text(json.dumps(db), encoding="utf-8")

            allowed, _, _ = manager.check_and_consume_quota("下载视频")
            self.assertTrue(allowed)

            # Upgrade to Pro (demo) -> unlimited
            up = manager.toggle_demo_pro()
            self.assertTrue(up.ok)
            self.assertEqual(manager.current_user.plan, "pro")
            for _ in range(10):
                allowed, _, _ = manager.check_and_consume_quota("4K增强")
                self.assertTrue(allowed)

    def test_redeem_code_signing_stacking_and_single_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "auth_session.json"
            store_path = Path(tmp) / "auth_mock_users.json"
            manager = AuthManager(session_path, store_path)

            month_code = generate_redeem_code(days=30)
            year_code = generate_redeem_code(days=365)
            lifetime_code = generate_redeem_code(days=0)

            parsed = verify_redeem_code(month_code.lower().replace("-", " "))
            self.assertIsNotNone(parsed)
            self.assertEqual(parsed.days, 30)

            # Tampered code must fail verification
            tampered = month_code[:-1] + ("A" if month_code[-1] != "A" else "B")
            self.assertIsNone(verify_redeem_code(tampered))

            # Must be logged in
            not_logged = manager.redeem_code(month_code)
            self.assertFalse(not_logged.ok)

            manager.register("13700002222", "secret123")

            bad = manager.redeem_code(tampered)
            self.assertFalse(bad.ok)

            ok1 = manager.redeem_code(month_code)
            self.assertTrue(ok1.ok)
            self.assertEqual(manager.current_user.plan, "pro")
            expected_30 = (date.today() + timedelta(days=30)).isoformat()
            self.assertEqual(manager.current_user.plan_expires_at, expected_30)

            # Single-use protection
            dup = manager.redeem_code(month_code)
            self.assertFalse(dup.ok)
            self.assertIn("已被使用", dup.message)

            # Stacking another code extends expiry
            ok2 = manager.redeem_code(year_code)
            self.assertTrue(ok2.ok)
            expected_395 = (date.today() + timedelta(days=395)).isoformat()
            self.assertEqual(manager.current_user.plan_expires_at, expected_395)

            # Lifetime code upgrades to 永久有效
            ok3 = manager.redeem_code(lifetime_code)
            self.assertTrue(ok3.ok)
            self.assertEqual(manager.current_user.plan_expires_at, "永久有效")


if __name__ == "__main__":
    unittest.main()
