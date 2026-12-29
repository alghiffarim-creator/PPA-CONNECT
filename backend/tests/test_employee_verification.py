"""Employee creation checks. No live credentials or database required."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException
from test_messaging import app
from app import employee_verification as ev


class EmployeeVerificationTests(unittest.TestCase):
    def setUp(self):
        self.admin = SimpleNamespace(id=42, role="admin")
        self.scope = ("employee-create", "https://testserver", 42, "email-test")
        self.db = Mock()
        self.db.get.return_value = SimpleNamespace(secret="fixture")
        self.employee = {"name": "Demo", "email": "demo@example.invalid", "password": "unused"}
        self.req, self.res = Mock(), Mock()

    def verify(self, **proof):
        data = ev.VerifiedCreation(employee=self.employee, **proof)
        ev.verify_once(self.db, self.admin, data, self.req, self.res, self.scope)

    def test_email_session_choices(self):
        with patch.object(ev, "binding", return_value=self.scope), patch.object(ev.core.cloud, "CLOUD", True):
            self.assertEqual(ev.methods(self.req, self.db, self.admin)["method"], "password")
            with self.assertRaises(HTTPException):
                self.verify(otp="012345")

    def test_missing_or_ambiguous_proof(self):
        for proof in ({}, {"otp": "ABCDEF"}, {"otp": "000000", "admin_password": "unused"}):
            with self.assertRaises(HTTPException):
                self.verify(**proof)

    def test_requires_active_totp_without_recovery_fallback(self):
        with patch.object(ev.core, "consume_factor", side_effect=[True, False]) as consume:
            self.verify(otp="012345")
            consume.assert_called_once_with(self.db, self.db.get.return_value, "012345", allow_recovery=False)
            with self.assertRaises(HTTPException):
                self.verify(otp="012345")
            self.db.get.return_value = None
            with self.assertRaises(HTTPException):
                self.verify(otp="012345")

    def test_reject_legacy_assertion(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            self.verify(assertion={"id": "other"})

    def test_failure_does_not_create_or_change_session(self):
        with patch.object(ev, "binding", return_value=self.scope), patch.object(ev.core, "enforce_limit"), \
             patch.object(ev.core, "create_user") as create, patch.object(ev.core, "audit") as audit:
            with self.assertRaises(HTTPException):
                ev.create_verified(ev.VerifiedCreation(employee=self.employee), self.req, self.res, self.db, self.admin)
            create.assert_not_called()
            audit.assert_called_once_with(self.db, 42, "reauth_failed", "employee_create")
            self.res.set_cookie.assert_not_called()
