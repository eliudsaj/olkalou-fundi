import os
import re
import tempfile
import unittest
from pathlib import Path

_test_database = tempfile.TemporaryDirectory(prefix="olkalou-paybill-tests-")
os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{Path(_test_database.name, 'test.db')}",
        "DEV_MODE": "true",
        "DEMO_MODE": "true",
        "INTASEND_TEST_MODE": "true",
        "ALLOW_ADMIN_ACTIONS": "true",
        "ADMIN_PASSWORD": "PaybillTestAdminPassword2026!",
        "SECRET_KEY": "paybill-tests-secret-key-long-enough-123456789",
        "BASE_URL": "http://127.0.0.1:5000",
    }
)

from app import Fundi, Lead, ManualPayment, Unlock, app, db, seed_database

app.config.update(TESTING=True, WTF_CSRF_ENABLED=True)


class PaybillWorkflowTests(unittest.TestCase):
    def setUp(self):
        with app.app_context():
            db.drop_all()
            db.create_all()
            seed_database()
            self.lead_id = Lead.query.filter_by(reference="OKF102A1").one().id
            self.initial_credits = Fundi.query.filter_by(phone="0700000000").one().credits
        self.fundi_client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.session.remove()

    def csrf_token(self, client, path):
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match, f"No CSRF token rendered at {path}")
        return match.group(1).decode(), response.data

    def login_fundi(self):
        token, _ = self.csrf_token(self.fundi_client, "/fundis")
        response = self.fundi_client.post(
            "/fundis",
            data={
                "csrf_token": token,
                "action": "login",
                "phone": "0700000000",
                "pin": "1234",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        token, _ = self.csrf_token(self.fundi_client, "/fundis")
        return token

    def submit_payment(self, token, code, amount="50", lead_id=""):
        return self.fundi_client.post(
            "/fundis/paybill",
            data={
                "csrf_token": token,
                "mpesa_code": code,
                "sender_phone": "0712345678",
                "amount_kes": amount,
                "lead_id": lead_id,
            },
            follow_redirects=True,
        )

    def test_code_validation_and_duplicate_prevention(self):
        token = self.login_fundi()
        self.assertEqual(
            self.fundi_client.post(
                "/fundis/paybill",
                data={"mpesa_code": "SL89K2M1P0", "sender_phone": "0712345678", "amount_kes": "50"},
            ).status_code,
            400,
        )
        self.assertIn(b"10-character M-Pesa transaction code", self.submit_payment(token, "BAD").data)
        self.assertIn(
            b"Kenyan phone number",
            self.fundi_client.post(
                "/fundis/paybill",
                data={
                    "csrf_token": token,
                    "mpesa_code": "AB12CD34EF",
                    "sender_phone": "123",
                    "amount_kes": "50",
                },
                follow_redirects=True,
            ).data,
        )
        self.assertIn(
            b"credit packages",
            self.fundi_client.post(
                "/fundis/paybill",
                data={
                    "csrf_token": token,
                    "mpesa_code": "AB12CD34EF",
                    "sender_phone": "0712345678",
                    "amount_kes": "99",
                },
                follow_redirects=True,
            ).data,
        )
        self.assertIn(b"Payment code submitted", self.submit_payment(token, "sl89k2m1p0").data)
        self.assertIn(b"already been submitted", self.submit_payment(token, "SL89K2M1P0").data)
        with app.app_context():
            payment = ManualPayment.query.one()
            self.assertEqual(payment.mpesa_code, "SL89K2M1P0")
            self.assertEqual(payment.credits_requested, 1)

    def test_admin_review_credits_and_direct_unlock(self):
        token = self.login_fundi()
        self.assertIn(
            b"Payment code submitted",
            self.submit_payment(token, "SL89K2M1P0", amount="100").data,
        )
        self.assertIn(
            b"Payment code submitted",
            self.submit_payment(token, "AB12CD34EF", lead_id=str(self.lead_id)).data,
        )
        self.assertIn(
            b"Payment code submitted",
            self.submit_payment(token, "ZX98YU76TR").data,
        )
        with app.app_context():
            payment_ids = {
                code: ManualPayment.query.filter_by(mpesa_code=code).one().id
                for code in ("SL89K2M1P0", "AB12CD34EF", "ZX98YU76TR")
            }

        demo_client = app.test_client()
        demo_token, _ = self.csrf_token(demo_client, "/admin")
        demo_client.post(
            "/admin",
            data={"csrf_token": demo_token, "demo_login": "true"},
            follow_redirects=True,
        )
        demo_token, dashboard = self.csrf_token(demo_client, "/admin")
        self.assertNotIn(b"SL89K2M1P0", dashboard)
        self.assertEqual(
            demo_client.post(
                f"/admin/paybill/{payment_ids['SL89K2M1P0']}/approve",
                data={"csrf_token": demo_token},
            ).status_code,
            403,
        )

        admin_client = app.test_client()
        admin_token, _ = self.csrf_token(admin_client, "/admin")
        admin_client.post(
            "/admin",
            data={
                "csrf_token": admin_token,
                "password": "PaybillTestAdminPassword2026!",
            },
            follow_redirects=True,
        )
        admin_token, dashboard = self.csrf_token(admin_client, "/admin")
        self.assertIn(b"Pending M-Pesa Paybill Confirmations", dashboard)
        self.assertIn(b"Approve &amp; Credit Fundi", dashboard)
        self.assertEqual(
            admin_client.post(
                f"/admin/paybill/{payment_ids['SL89K2M1P0']}/approve"
            ).status_code,
            400,
        )

        approved = admin_client.post(
            f"/admin/paybill/{payment_ids['SL89K2M1P0']}/approve",
            data={"csrf_token": admin_token},
            follow_redirects=True,
        )
        self.assertIn(b"2 credit(s) added", approved.data)
        direct_unlock = admin_client.post(
            f"/admin/paybill/{payment_ids['AB12CD34EF']}/approve",
            data={"csrf_token": admin_token},
            follow_redirects=True,
        )
        self.assertIn(b"One credit was used to unlock lead", direct_unlock.data)
        rejected = admin_client.post(
            f"/admin/paybill/{payment_ids['ZX98YU76TR']}/reject",
            data={"csrf_token": admin_token},
            follow_redirects=True,
        )
        self.assertIn(b"rejected", rejected.data)

        with app.app_context():
            fundi = Fundi.query.filter_by(phone="0700000000").one()
            self.assertEqual(fundi.credits, self.initial_credits + 2)
            self.assertEqual(Unlock.query.filter_by(fundi_id=fundi.id, lead_id=self.lead_id).count(), 1)
            self.assertEqual(
                ManualPayment.query.filter_by(mpesa_code="SL89K2M1P0").one().status,
                "approved",
            )
            self.assertEqual(
                ManualPayment.query.filter_by(mpesa_code="ZX98YU76TR").one().status,
                "rejected",
            )
        unlocked_lead = next(
            item for item in self.fundi_client.get("/api/leads").json["leads"]
            if item["id"] == self.lead_id
        )
        self.assertTrue(unlocked_lead["unlocked"])
        self.assertEqual(unlocked_lead["customer_phone"], "0712345890")


if __name__ == "__main__":
    unittest.main()
