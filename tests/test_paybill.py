import io
import json
import os
import re
import tempfile
import unittest
from html import escape, unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

_test_database = tempfile.TemporaryDirectory(prefix="olkalou-paybill-tests-")
os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{Path(_test_database.name, 'test.db')}",
        "DEV_MODE": "true",
        "DEMO_MODE": "true",
        "INTASEND_TEST_MODE": "true",
        "ALLOW_ADMIN_ACTIONS": "true",
        "ADMIN_PASSWORD": "PaybillTestAdminPassword2026!",
        "ADMIN_WHATSAPP_PHONE": "0711111222",
        "SECRET_KEY": "paybill-tests-secret-key-long-enough-123456789",
        "BASE_URL": "http://127.0.0.1:5000",
    }
)

import app as app_module

from app import (
    CustomerReview,
    Fundi,
    Lead,
    MarketingLead,
    ManualPayment,
    PROMO_VOICEOVER_SCRIPTS,
    SponsorAd,
    TRADE_BY_SLUG,
    TrainingStudent,
    Unlock,
    VisitLog,
    app,
    build_whatsapp_url,
    db,
    format_kenyan_whatsapp_phone,
    limiter,
    normalize_database_url,
    notify_admin_whatsapp,
    seed_database,
    service_area_matches,
)

app.config.update(TESTING=True, WTF_CSRF_ENABLED=True)


class PaybillWorkflowTests(unittest.TestCase):
    def test_training_onboarding_page_has_metadata_registration_and_next_steps(self):
        client = app.test_client()
        with patch.dict(
            app.config,
            {
                "TRAINING_GOOGLE_FORM_EMBED_URL": "",
                "TRAINING_WHATSAPP_GROUP_URL": "",
                "TRAINING_INTASEND_PAYMENT_URL": "",
            },
        ):
            response = client.get("/training")
        self.assertEqual(response.status_code, 200)
        page = response.data
        title = b"KaziPro Digital Micro-Gigs Training | Ol Kalou &amp; Nyandarua"
        self.assertIn(b"<title>" + title + b"</title>", page)
        self.assertIn(b'property="og:title" content="' + title + b'"', page)
        self.assertIn(
            b'property="og:url" content="https://kazipro.elysee.co.ke/training"',
            page,
        )
        self.assertIn(b"OL KALOU &amp; NYANDARUA DIGITAL SKILLS", page)
        self.assertIn(
            "Online Micro-Gigs &amp; AI Data Training — Student Onboarding".encode(),
            page,
        )
        self.assertIn(b"Beginner-friendly (Phone &amp; Laptop)", page)
        self.assertIn(b"Verified global platforms", page)
        self.assertIn(b"Live practical tasks", page)
        self.assertIn(b'href="/training"', page)
        self.assertIn(b"online registration form is not configured yet", page)
        self.assertIn(b"Switch to the <strong>Quick Details</strong> tab", page)
        self.assertNotIn(b'title="KaziPro Day 1 Student Registration Google Form"', page)
        self.assertIn(
            b'id="quick-details-tab" type="button" role="tab" aria-selected="true"',
            page,
        )
        self.assertIn(
            b'id="online-form-panel" role="tabpanel" aria-labelledby="online-form-tab" data-training-panel="online" hidden',
            page,
        )
        self.assertIn(b'action="/training/register" method="post"', page)
        self.assertIn(b'data-ajax-form', page)
        self.assertIn(b'id="training-registration-confirmed"', page)
        for field in (
            b'name="full_name"',
            b'name="whatsapp_number"',
            b'name="work_gmail"',
            b'name="primary_device"',
            b'name="internet_access"',
            b'name="national_id_status"',
            b'name="experience_level"',
            b'name="payout_methods"',
        ):
            self.assertIn(field, page)
        fallback_link = re.search(
            rb'href="(https://wa\.me/\d+\?text=[^"]+)"',
            page,
        )
        self.assertIsNotNone(fallback_link)
        fallback_message = parse_qs(
            urlsplit(fallback_link.group(1).decode()).query
        )["text"][0]
        self.assertIn("please share the Online Micro-Gigs", fallback_message)
        self.assertNotIn(b"Complete Cohort Commitment Fee", page)
        self.assertIn(b"id=\"support-chat-widget\"", page)
        response.close()

    def test_training_urls_render_configured_embed_invite_and_payment(self):
        client = app.test_client()
        form_url = "https://docs.google.com/forms/d/e/sample/viewform?embedded=true"
        group_url = "https://chat.whatsapp.com/cohortInvite"
        payment_url = "https://payment.intasend.com/pay/cohortFee"
        with patch.dict(
            app.config,
            {
                "TRAINING_GOOGLE_FORM_EMBED_URL": form_url,
                "TRAINING_WHATSAPP_GROUP_URL": group_url,
                "TRAINING_INTASEND_PAYMENT_URL": payment_url,
            },
        ):
            response = client.get("/training")

        page = response.data
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b'src="https://docs.google.com/forms/d/e/sample/viewform?embedded=true"',
            page,
        )
        self.assertIn(b'width="100%"', page)
        self.assertIn(b'height="1150"', page)
        self.assertIn(
            b'href="https://chat.whatsapp.com/cohortInvite" target="_blank" rel="noopener"',
            page,
        )
        self.assertIn(
            b'href="https://payment.intasend.com/pay/cohortFee" target="_blank" rel="noopener"',
            page,
        )
        self.assertIn(b"Complete Cohort Commitment Fee", page)
        response.close()

    def test_training_registration_saves_student_and_returns_whatsapp_confirmation(self):
        client = app.test_client()
        token, _ = self.csrf_token(client, "/training")
        payload = {
            "csrf_token": token,
            "full_name": "Amina Wanjiku",
            "whatsapp_number": "0712 345 678",
            "work_gmail": "amina.work@gmail.com",
            "primary_device": "Both Laptop & Phone",
            "internet_access": "Home/Office Wi-Fi",
            "national_id_status": "Has Physical ID",
            "experience_level": "Tried Before (No Payout)",
            "payout_methods": ["M-Pesa", "PayPal", "Crypto/Airtm"],
        }
        with patch.dict(app.config, {"TRAINING_WHATSAPP_GROUP_URL": ""}):
            response = client.post(
                "/training/register",
                data=payload,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json",
                },
            )

        self.assertEqual(response.status_code, 201)
        result = response.get_json()
        self.assertTrue(result["ok"])
        self.assertIn("Registration Confirmed", result["message"])
        self.assertEqual(result["confirmation_label"], "Confirm on WhatsApp")
        self.assertIn("wa.me/254711111222?text=", result["confirmation_url"])
        with app.app_context():
            student = db.session.get(TrainingStudent, result["student_id"])
            self.assertIsNotNone(student)
            self.assertEqual(student.full_name, "Amina Wanjiku")
            self.assertEqual(student.whatsapp_phone, "254712345678")
            self.assertEqual(student.work_gmail, "amina.work@gmail.com")
            self.assertEqual(student.device_type, "Both Laptop & Phone")
            self.assertEqual(student.payout_methods, "M-Pesa, PayPal, Crypto/Airtm")
            self.assertEqual(student.status, "Registered")
        response.close()

    def test_training_registration_uses_configured_whatsapp_group(self):
        client = app.test_client()
        token, _ = self.csrf_token(client, "/training")
        payload = {
            "csrf_token": token,
            "full_name": "Peter Maina",
            "whatsapp_number": "254701234567",
            "work_gmail": "peter.maina@gmail.com",
            "primary_device": "Android Smartphone",
            "internet_access": "Mobile Data Bundles",
            "national_id_status": "Waiting Slip",
            "experience_level": "Complete Beginner",
        }
        with patch.dict(
            app.config,
            {"TRAINING_WHATSAPP_GROUP_URL": "https://chat.whatsapp.com/cohortInvite"},
        ):
            response = client.post(
                "/training/register",
                data=payload,
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json()["confirmation_url"],
            "https://chat.whatsapp.com/cohortInvite",
        )
        self.assertEqual(
            response.get_json()["confirmation_label"], "Join the WhatsApp Cohort Group"
        )
        response.close()

    def test_admin_training_student_csv_export_requires_authenticated_admin(self):
        with app.app_context():
            student = TrainingStudent(
                full_name="=Amina Wanjiku",
                whatsapp_phone="254712345678",
                work_gmail="amina.work@gmail.com",
                device_type="Laptop",
                internet_access="Home/Office Wi-Fi",
                national_id_status="Has Physical ID",
                experience_level="Complete Beginner",
                payout_methods="M-Pesa",
            )
            db.session.add(student)
            db.session.commit()

        client = app.test_client()
        self.assertEqual(client.get("/admin/training/export.csv").status_code, 302)
        token, _ = self.csrf_token(client, "/admin")
        login = client.post(
            "/admin",
            data={
                "csrf_token": token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        self.assertEqual(login.status_code, 302)
        admin_page = client.get("/admin")
        self.assertIn(b"Digital Training Students", admin_page.data)
        self.assertIn(b"Export CSV", admin_page.data)

        response = client.get("/admin/training/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn(
            b"Full name,WhatsApp phone,Work Gmail,Device,Internet access",
            response.data,
        )
        self.assertIn(b"'=Amina Wanjiku,254712345678,amina.work@gmail.com", response.data)
        self.assertIn(
            'attachment; filename="kazipro-training-students.csv"',
            response.headers["Content-Disposition"],
        )
        response.close()

        demo_client = app.test_client()
        token, _ = self.csrf_token(demo_client, "/admin")
        demo_client.post(
            "/admin",
            data={"csrf_token": token, "demo_login": "true"},
        )
        self.assertEqual(
            demo_client.get("/admin/training/export.csv").status_code, 403
        )

    def test_training_page_uses_shared_registration_interactions(self):
        client = app.test_client()
        script = client.get("/static/app.js").get_data(as_text=True)
        self.assertIn('document.querySelectorAll("[data-training-tab]")', script)
        self.assertIn('form.matches("[data-training-form]")', script)
        self.assertIn("training-registration-confirmed", script)
        self.assertIn('select.selectedOptions[0]?.hasAttribute("data-training-route")', script)
        self.assertIn('window.location.assign("/training")', script)

        homepage = client.get("/")
        self.assertIn(b"Join Online Micro-Gigs Training", homepage.data)
        self.assertIn(b'href="/training">Explore Online Micro-Gigs', homepage.data)
        self.assertIn(b'Digital Training</a>', homepage.data)
        self.assertIn(b'data-support-message="Hello KaziPro, I want to join the Online Micro-Gigs &amp; AI Data Training cohort. https://kazipro.elysee.co.ke/training"', homepage.data)
        self.assertIn(b'<a href="/training">Digital Training</a>', homepage.data)

    def test_customer_express_booking_page_and_alias_create_leads(self):
        client = app.test_client()
        token, page = self.csrf_token(client, "/get-help")
        self.assertIn(b"Need a trusted artisan?", page)
        self.assertIn(b"Plumbing", page)
        self.assertIn(b"Use My Location", page)
        self.assertIn(b"Call KaziPro", page)
        self.assertIn(b"WhatsApp KaziPro", page)
        self.assertIn(b"Share KaziPro With a Neighbor on WhatsApp", page)
        self.assertIn(b"Copy Link", page)
        self.assertIn(b"data-native-share", page)
        self.assertIn(b"data-copy-text", page)
        app_script = client.get("/static/app.js").get_data(as_text=True)
        self.assertIn("navigator.share", app_script)
        self.assertIn("form.matches(\"[data-get-help-form]\")", app_script)
        self.assertIn("confirmation.scrollIntoView", app_script)
        self.assertIn(b'href="/get-help"', app.test_client().get("/").data)
        self.assertEqual(client.get("/request").status_code, 200)

        payload = {
            "csrf_token": token,
            "category": "Plumbing & Pipe Fitting",
            "area": "Ol Kalou Town",
            "phone": "254712345678",
        }
        with patch("app.notify_admin_whatsapp") as notify:
            response = client.post(
                "/get-help",
                data=payload,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json",
                },
            )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json["ok"])
        self.assertRegex(response.json["tracking_code"], r"^OK-[A-Z0-9]+$")
        self.assertEqual(
            response.json["track_url"],
            "https://kazipro.elysee.co.ke/track",
        )
        self.assertIn(response.json["tracking_code"], response.json["message"])
        notify.assert_called_once()

        with app.app_context():
            lead = Lead.query.filter_by(
                tracking_code=response.json["tracking_code"]
            ).one()
            self.assertEqual(lead.category, "Plumbing & Pipe Fitting")
            self.assertEqual(lead.area, "Ol Kalou Town")
            self.assertEqual(lead.customer_phone, "0712345678")
            self.assertEqual(lead.customer_name, "Local Customer")

    def test_customer_express_booking_non_ajax_shows_tracking_confirmation(self):
        client = app.test_client()
        token, _ = self.csrf_token(client, "/request")
        with patch("app.notify_admin_whatsapp"):
            response = client.post(
                "/request",
                data={
                    "csrf_token": token,
                    "category": "Electrical & Solar Installation",
                    "area": "Rurii",
                    "phone": "0712345678",
                    "name": "Mary",
                    "description": "A light is not working",
                },
                follow_redirects=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your request is live", response.data)
        self.assertIn(b"OK-", response.data)
        self.assertIn(b"Track my request", response.data)
        self.assertIn(b"Share KaziPro With a Neighbor on WhatsApp", response.data)
        self.assertIn(b"Copy Link", response.data)
        self.assertIn(b"Jaribu hapa", response.data)
        self.assertIn(b"https://kazipro.elysee.co.ke/get-help", response.data)

    def test_whatsapp_helpers_format_numbers_and_match_service_areas(self):
        self.assertEqual(format_kenyan_whatsapp_phone("0712 345 678"), "254712345678")
        self.assertEqual(format_kenyan_whatsapp_phone("+254112345678"), "254112345678")
        self.assertEqual(format_kenyan_whatsapp_phone("12345"), "")
        message = "KaziPro job: plumbing & solar — near you"
        whatsapp_url = build_whatsapp_url("0112345678", message)
        self.assertEqual(urlsplit(whatsapp_url).path, "/254112345678")
        self.assertEqual(parse_qs(urlsplit(whatsapp_url).query)["text"][0], message)
        self.assertTrue(service_area_matches("Ol Kalou Town", ["Ol Kalou Town"]))
        self.assertTrue(service_area_matches("Engineer, Nyandarua", ["Engineer"]))
        self.assertFalse(service_area_matches("Nyahururu", ["Rurii"]))

    def test_admin_whatsapp_dispatch_is_queued_and_uses_four_second_timeout(self):
        message = "New KaziPro job request."
        with patch.dict(
            app.config,
            {
                "ADMIN_WHATSAPP_PHONE": "254729576473",
                "CALLMEBOT_API_KEY": "test-callmebot-key",
                "ADMIN_WEBHOOK_URL": "",
            },
        ):
            with patch("app._admin_notification_executor.submit") as submit:
                notify_admin_whatsapp(message)
            submit.assert_called_once_with(
                app_module._send_admin_whatsapp,
                "254729576473",
                message,
                "test-callmebot-key",
                "",
            )

        response = Mock()
        response.is_redirect = False
        with patch("app.requests.get", return_value=response) as get:
            result = app_module._send_admin_whatsapp(
                "254729576473",
                message,
                "test-callmebot-key",
                "",
            )
        self.assertTrue(result)
        get.assert_called_once_with(
            "https://api.callmebot.com/whatsapp.php",
            params={
                "phone": "254729576473",
                "text": message,
                "apikey": "test-callmebot-key",
            },
            timeout=4,
            allow_redirects=False,
        )

        webhook_response = Mock()
        webhook_response.is_redirect = False
        webhook_url = "https://hooks.example.co.ke/kazipro"
        with patch("app.requests.post", return_value=webhook_response) as post:
            result = app_module._send_admin_whatsapp(
                "254729576473",
                message,
                "",
                webhook_url,
            )
        self.assertTrue(result)
        post.assert_called_once_with(
            webhook_url,
            json={"phone": "254729576473", "message": message},
            timeout=4,
            allow_redirects=False,
        )
        with patch(
            "app.requests.post",
            side_effect=app_module.requests.Timeout("webhook timed out"),
        ) as timed_out_post:
            self.assertFalse(
                app_module._send_admin_whatsapp(
                    "254729576473",
                    message,
                    "",
                    webhook_url,
                )
            )
        self.assertEqual(timed_out_post.call_args.kwargs["timeout"], 4)

    def test_whatsapp_bot_dispatch_sends_normalized_payload_with_bearer_secret(self):
        response = Mock(is_redirect=False)
        with patch.dict(
            app.config,
            {
                "WHATSAPP_BOT_WEBHOOK_URL": "https://bot.example/events",
                "WHATSAPP_BOT_SECRET": "bot-test-secret",
            },
        ):
            with patch("app.threading.Thread") as thread_class:
                with patch("app.requests.post", return_value=response) as post:
                    result = app_module.dispatch_whatsapp_bot_notification(
                        "job_created",
                        "0712 345 678",
                        "Amina Wanjiku",
                        "Your job is confirmed.",
                        {"tracking_code": "OK-1234"},
                    )
                    self.assertTrue(result)
                    thread_args = thread_class.call_args.kwargs
                    self.assertTrue(thread_args["daemon"])
                    thread_args["target"](*thread_args["args"])

        post.assert_called_once_with(
            "https://bot.example/events",
            json={
                "event": "job_created",
                "phone": "254712345678",
                "recipient_name": "Amina Wanjiku",
                "message": "Your job is confirmed.",
                "data": {"tracking_code": "OK-1234"},
            },
            headers={"Authorization": "Bearer bot-test-secret"},
            timeout=5,
            allow_redirects=False,
        )

    def test_postgres_urls_use_psycopg_driver_and_keep_supported_options(self):
        normalized = normalize_database_url(
            "postgres://dbuser:dbpass@neon.example/service"
            "?sslmode=require&channel_binding=require&pgbouncer=true"
        )
        self.assertEqual(
            normalized,
            "postgresql+psycopg://dbuser:dbpass@neon.example/service"
            "?sslmode=require&channel_binding=require",
        )
        self.assertEqual(
            normalize_database_url("postgresql://dbuser@localhost/service"),
            "postgresql+psycopg://dbuser@localhost/service",
        )
        self.assertEqual(
            normalize_database_url("postgresql+psycopg://dbuser@localhost/service"),
            "postgresql+psycopg://dbuser@localhost/service",
        )
        self.assertEqual(
            normalize_database_url("sqlite:///olkalou.db"),
            "sqlite:///olkalou.db",
        )
        self.assertEqual(
            app.config["SQLALCHEMY_ENGINE_OPTIONS"],
            {"pool_pre_ping": True, "pool_recycle": 300},
        )

    def test_customer_review_schema_compiles_for_postgresql(self):
        ddl = str(
            CreateTable(CustomerReview.__table__).compile(
                dialect=postgresql.dialect()
            )
        )
        self.assertIn("CREATE TABLE customer_review", ddl)
        self.assertIn("rating BETWEEN 1 AND 5", ddl)

    def test_verified_fundi_directory_filters_and_booking_prefill(self):
        with app.app_context():
            fundi = Fundi.query.filter_by(phone="0700000000").one()
            completed_lead = Lead.query.filter_by(reference="OKF102A1").one()
            completed_lead.status = "completed"
            db.session.add(Unlock(fundi_id=fundi.id, lead_id=completed_lead.id))
            db.session.add(
                Fundi(
                    phone="0711111111",
                    fundi_name="Unverified Fundi",
                    pin_hash="unused",
                    verified=False,
                )
            )
            db.session.commit()

        client = app.test_client()
        response = client.get("/directory")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Peter Maina", response.data)
        self.assertIn(b"Nyandarua VTC", response.data)
        self.assertIn(b"VTC Graduate / NITA Certified", response.data)
        self.assertIn(b"KaziPro Verified", response.data)
        self.assertIn(b"1</strong> completed jobs", response.data)
        self.assertNotIn(b"Unverified Fundi", response.data)
        self.assertIn(
            b"/get-help?category=Plumbing+%26+Pipe+Fitting",
            response.data,
        )
        self.assertIn(b"Recommend KaziPro to Friends", response.data)
        self.assertIn(b"https://wa.me/?text=", response.data)
        preselected_help = client.get(
            "/get-help?category=Plumbing+%26+Pipe+Fitting"
        )
        self.assertIn(b'value="Plumbing &amp; Pipe Fitting" required checked', preselected_help.data)

        filtered = client.get(
            "/directory?trade=Plumbing+%26+Pipe+Fitting&ward=Rurii"
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertIn(b"Peter Maina", filtered.data)
        self.assertNotIn(b"Unverified Fundi", filtered.data)
        self.assertEqual(client.get("/").status_code, 200)

    def test_booking_tracking_checks_phone_and_shows_unlocked_fundi(self):
        client = app.test_client()
        token, _ = self.csrf_token(client, "/")
        booking = client.post(
            "/book",
            data={
                "csrf_token": token,
                "category": "Plumbing & Pipe Fitting",
                "sub_service": "Pipe Repairs & Leaks",
                "area": "Kahawa Sukari, Kiambu",
                "urgency": "Today",
                "description": "A pipe under the sink is leaking and needs repair.",
                "name": "Wanjiku Njeri",
                "phone": "0712345678",
            },
        )
        self.assertEqual(booking.status_code, 302)
        confirmation = client.get(booking.headers["Location"])
        self.assertEqual(confirmation.status_code, 200)
        self.assertIn(
            b"Send Alert to Admin WhatsApp (254711111222)", confirmation.data
        )
        self.assertIn(b"https://wa.me/254711111222?text=", confirmation.data)
        self.assertIn(
            b'data-local-notification-title="KaziPro request submitted"',
            confirmation.data,
        )
        self.assertIn(b"Kahawa Sukari, Kiambu", confirmation.data)
        self.assertIn(b"Send Details to My WhatsApp (Save Ref Code)", confirmation.data)
        self.assertIn(b"https://wa.me/?text=Hi%21+Saving+my+KaziPro", confirmation.data)
        match = re.search(rb"OK-\d{4}", confirmation.data)
        self.assertIsNotNone(match)
        tracking_code = match.group().decode()

        token, _ = self.csrf_token(client, "/track")
        not_found = client.post(
            "/track",
            data={"csrf_token": token, "phone": "0711111111", "tracking_code": tracking_code},
        )
        self.assertIn(b"We couldn\xe2\x80\x99t find a request", not_found.data)

        submitted = client.post(
            "/track",
            data={"csrf_token": token, "phone": "0712345678", "tracking_code": tracking_code},
        )
        self.assertIn(b"Submitted", submitted.data)
        self.assertIn(b"Send Details to My WhatsApp (Save Ref Code)", submitted.data)
        self.assertIn(b"Recommend KaziPro to Friends", submitted.data)
        self.assertIn(b"https://wa.me/?text=", submitted.data)

        self.login_fundi()
        with app.app_context():
            lead = Lead.query.filter_by(tracking_code=tracking_code).one()
            lead_id = lead.id
        fundi_token, _ = self.csrf_token(self.fundi_client, "/fundis")
        response = self.fundi_client.post(
            f"/api/leads/{lead_id}/unlock",
            json={},
            headers={"X-CSRFToken": fundi_token},
        )
        self.assertEqual(response.status_code, 200)

        unlocked = client.post(
            "/track",
            data={"csrf_token": token, "phone": "0712345678", "tracking_code": tracking_code},
        )
        self.assertIn(b"Unlocked by Verified Artisan", unlocked.data)
        self.assertIn(b"Peter Maina", unlocked.data)
        self.assertIn(b"NITA Grade II", unlocked.data)

        admin = app.test_client()
        admin_token, _ = self.csrf_token(admin, "/admin")
        admin.post(
            "/admin",
            data={
                "csrf_token": admin_token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        admin_token, _ = self.csrf_token(admin, "/admin")
        completed = admin.post(
            f"/admin/leads/{lead_id}/status",
            data={"csrf_token": admin_token, "status": "completed"},
        )
        self.assertEqual(completed.status_code, 302)
        final_status = client.post(
            "/track",
            data={"csrf_token": token, "phone": "0712345678", "tracking_code": tracking_code},
        )
        self.assertIn(b"Completed", final_status.data)

    def test_referral_credit_awarded_once_when_referred_fundi_is_verified(self):
        with app.app_context():
            referrer = Fundi.query.filter_by(phone="0700000000").one()
            referral_code = referrer.referral_code
            initial_credits = referrer.credits

        registration_client = app.test_client()
        token, registration_page = self.csrf_token(
            registration_client, f"/fundis?referral_code={referral_code}"
        )
        self.assertIn(f'value="{referral_code}"'.encode(), registration_page)
        registered = registration_client.post(
            "/fundis",
            data={
                "csrf_token": token,
                "action": "register",
                "fundi_name": "Amina Wanjiru",
                "phone": "0712345000",
                "pin": "4567",
                "training_background": "VTC Graduate / NITA Certified",
                "certification": "NITA Grade II",
                "institution": "Rurii VTC",
                "trade_categories": ["Plumbing & Pipe Fitting"],
                "service_zones": ["Rurii"],
                "referral_code": referral_code.lower(),
            },
            follow_redirects=True,
        )
        self.assertEqual(registered.status_code, 200)
        with app.app_context():
            referred = Fundi.query.filter_by(phone="0712345000").one()
            referred_id = referred.id
            referred_code = referred.referral_code
            self.assertEqual(referred.referred_by_id, referrer.id)
            self.assertTrue(referred.referral_code)
            self.assertNotEqual(referred.referral_code, referral_code)
        self.assertIn(referred_code.encode(), registered.data)

        admin = app.test_client()
        token, _ = self.csrf_token(admin, "/admin")
        admin.post(
            "/admin",
            data={
                "csrf_token": token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        token, _ = self.csrf_token(admin, "/admin")
        response = admin.post(
            f"/admin/fundis/{referred_id}/verify",
            data={"csrf_token": token, "verified": "true"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Send WhatsApp Receipt to Pro", response.data)
        self.assertIn(b"https://wa.me/254712345000?text=Habari+", response.data)
        with app.app_context():
            self.assertEqual(
                Fundi.query.filter_by(phone="0700000000").one().credits,
                initial_credits + 1,
            )
            self.assertTrue(db.session.get(Fundi, referred_id).referral_credit_awarded)

        token, _ = self.csrf_token(admin, "/admin")
        admin.post(
            f"/admin/fundis/{referred_id}/verify",
            data={"csrf_token": token, "verified": "false"},
        )
        token, _ = self.csrf_token(admin, "/admin")
        admin.post(
            f"/admin/fundis/{referred_id}/verify",
            data={"csrf_token": token, "verified": "true"},
        )
        with app.app_context():
            self.assertEqual(
                Fundi.query.filter_by(phone="0700000000").one().credits,
                initial_credits + 1,
            )

    def test_site_trained_artisan_can_register_and_get_a_public_verification_badge(self):
        registration_client = app.test_client()
        token, registration_page = self.csrf_token(registration_client, "/fundis")
        self.assertIn(b"On-Site / Apprenticeship Trained", registration_page)
        registered = registration_client.post(
            "/fundis",
            data={
                "csrf_token": token,
                "action": "register",
                "fundi_name": "James Njoroge",
                "phone": "0712345001",
                "pin": "4567",
                "training_background": "On-Site / Apprenticeship Trained",
                "trade_categories": ["Carpentry & Joinery"],
                "service_zones": ["Engineer"],
            },
            follow_redirects=True,
        )
        self.assertEqual(registered.status_code, 200)
        self.assertIn(b"James Njoroge", registered.data)
        with app.app_context():
            fundi = Fundi.query.filter_by(phone="0712345001").one()
            fundi_id = fundi.id
            self.assertEqual(
                fundi.training_background, "On-Site / Apprenticeship Trained"
            )
            self.assertEqual(fundi.credential_label, "")

        admin = app.test_client()
        token, _ = self.csrf_token(admin, "/admin")
        admin.post(
            "/admin",
            data={
                "csrf_token": token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        token, _ = self.csrf_token(admin, "/admin")
        verified = admin.post(
            f"/admin/fundis/{fundi_id}/verify",
            data={"csrf_token": token, "verified": "true"},
        )
        self.assertEqual(verified.status_code, 302)

        profile = registration_client.get(f"/fundi/{fundi_id}")
        self.assertIn(b"KaziPro verified artisan", profile.data)
        self.assertIn(b"On-Site / Apprenticeship Trained", profile.data)
        directory = app.test_client().get("/directory")
        self.assertIn(b"James Njoroge", directory.data)
        self.assertIn(b"On-Site / Apprenticeship Trained", directory.data)

    def setUp(self):
        limiter.enabled = False
        limiter.reset()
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

    def login_admin(self, client=None):
        client = client or app.test_client()
        token, _ = self.csrf_token(client, "/admin")
        response = client.post(
            "/admin",
            data={
                "csrf_token": token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        self.assertEqual(response.status_code, 302)
        token, _ = self.csrf_token(client, "/admin")
        return client, token

    def test_admin_crud_for_managed_resources_and_action_controls(self):
        client, token = self.login_admin()
        dashboard = client.get("/admin")
        for control in (
            b"Add New Customer Lead",
            b"Add New Artisan",
            b"Add New Student",
            b"Add New Review",
            b"Add New Sponsor",
            b"Add New Callback",
            b"<th>Actions</th>",
            b">View</summary>",
            b">Edit</summary>",
            b">Delete</button>",
        ):
            self.assertIn(control, dashboard.data)

        sponsor_response = client.post(
            "/admin/sponsors",
            data={
                "csrf_token": token,
                "business_name": "Ol Kalou Hardware",
                "tagline": "Building supplies",
                "website_url": "https://example.com",
                "placement": "home_middle",
            },
        )
        self.assertEqual(sponsor_response.status_code, 302)
        with app.app_context():
            sponsor = SponsorAd.query.filter_by(
                business_name="Ol Kalou Hardware"
            ).one()
            sponsor_id = sponsor.id
        self.assertEqual(
            client.post(
                f"/admin/sponsors/{sponsor_id}/edit",
                data={
                    "csrf_token": token,
                    "business_name": "Ol Kalou Builders",
                    "tagline": "Mabati and cement",
                    "website_url": "https://example.com",
                    "placement": "directory_top",
                },
            ).status_code,
            302,
        )
        with app.app_context():
            self.assertEqual(
                db.session.get(SponsorAd, sponsor_id).business_name,
                "Ol Kalou Builders",
            )
        self.assertEqual(
            client.post(
                f"/admin/sponsors/{sponsor_id}/delete",
                data={"csrf_token": token},
            ).status_code,
            302,
        )
        with app.app_context():
            self.assertIsNone(db.session.get(SponsorAd, sponsor_id))

        review_response = client.post(
            "/admin/reviews",
            data={
                "csrf_token": token,
                "reviewer_name": "Joyce",
                "ward": "Rurii",
                "trade_name": "Plumbing",
                "rating": "5",
                "comment": "Quick and careful service.",
                "is_approved": "false",
            },
        )
        self.assertEqual(review_response.status_code, 302)
        with app.app_context():
            review = CustomerReview.query.filter_by(reviewer_name="Joyce").one()
            review_id = review.id
        self.assertEqual(
            client.post(
                f"/admin/reviews/{review_id}/edit",
                data={
                    "csrf_token": token,
                    "reviewer_name": "Joyce Wanjiku",
                    "ward": "Rurii",
                    "trade_name": "Plumbing",
                    "rating": "4",
                    "comment": "Updated review.",
                    "is_approved": "true",
                },
            ).status_code,
            302,
        )
        with app.app_context():
            review = db.session.get(CustomerReview, review_id)
            self.assertEqual(review.reviewer_name, "Joyce Wanjiku")
            self.assertTrue(review.is_approved)
        self.assertEqual(
            client.post(
                f"/admin/reviews/{review_id}/delete",
                data={"csrf_token": token},
            ).status_code,
            302,
        )

        student_payload = {
            "csrf_token": token,
            "full_name": "Amina Wanjiku",
            "whatsapp_number": "0712345678",
            "work_gmail": "amina@gmail.com",
            "primary_device": "Laptop",
            "internet_access": "Home/Office Wi-Fi",
            "national_id_status": "Has Physical ID",
            "experience_level": "Complete Beginner",
            "payout_methods": ["M-Pesa"],
        }
        self.assertEqual(
            client.post("/admin/training/students", data=student_payload).status_code,
            302,
        )
        with app.app_context():
            student = TrainingStudent.query.filter_by(full_name="Amina Wanjiku").one()
            student_id = student.id
        student_payload["full_name"] = "Amina Njeri"
        self.assertEqual(
            client.post(
                f"/admin/training/students/{student_id}/edit",
                data=student_payload,
            ).status_code,
            302,
        )
        with app.app_context():
            self.assertEqual(
                db.session.get(TrainingStudent, student_id).full_name, "Amina Njeri"
            )
        self.assertEqual(
            client.post(
                f"/admin/training/students/{student_id}/delete",
                data={"csrf_token": token},
            ).status_code,
            302,
        )

        callback_payload = {
            "csrf_token": token,
            "name": "Peter Maina",
            "phone": "0712345678",
            "interest": "Need an Artisan",
            "ward": "Rurii",
            "utm_source": "direct",
        }
        self.assertEqual(
            client.post("/admin/marketing-leads", data=callback_payload).status_code,
            302,
        )
        with app.app_context():
            callback = MarketingLead.query.filter_by(name="Peter Maina").one()
            callback_id = callback.id
        callback_payload["name"] = "Peter Njoroge"
        self.assertEqual(
            client.post(
                f"/admin/marketing-leads/{callback_id}/edit",
                data=callback_payload,
            ).status_code,
            302,
        )
        with app.app_context():
            self.assertEqual(
                db.session.get(MarketingLead, callback_id).name, "Peter Njoroge"
            )
        self.assertEqual(
            client.post(
                f"/admin/marketing-leads/{callback_id}/delete",
                data={"csrf_token": token},
            ).status_code,
            302,
        )

        lead_payload = {
            "csrf_token": token,
            "category": "Plumbing & Pipe Fitting",
            "sub_service": "Pipe Repairs & Leaks",
            "area": "Ol Kalou Town",
            "urgency": "Today",
            "description": "Kitchen pipe leak.",
            "customer_name": "Mary",
            "customer_phone": "0712345678",
        }
        self.assertEqual(
            client.post("/admin/leads", data=lead_payload).status_code, 302
        )
        with app.app_context():
            lead = Lead.query.filter_by(customer_name="Mary").one()
            lead_id = lead.id
        lead_payload.update(
            {
                "customer_name": "Mary Wanjiku",
                "status": "completed",
            }
        )
        self.assertEqual(
            client.post(
                f"/admin/leads/{lead_id}/edit",
                data=lead_payload,
            ).status_code,
            302,
        )
        with app.app_context():
            lead = db.session.get(Lead, lead_id)
            self.assertEqual(lead.customer_name, "Mary Wanjiku")
            self.assertEqual(lead.status, "completed")
        self.assertEqual(
            client.post(
                f"/admin/leads/{lead_id}/delete",
                data={"csrf_token": token},
            ).status_code,
            302,
        )

        artisan_payload = {
            "csrf_token": token,
            "fundi_name": "James Njoroge",
            "phone": "0719876543",
            "pin": "5678",
            "credits": "0",
            "training_background": "On-Site / Apprenticeship Trained",
            "trades": ["Plumbing & Pipe Fitting"],
            "zones": ["Ol Kalou Town"],
        }
        self.assertEqual(
            client.post("/admin/fundis", data=artisan_payload).status_code, 302
        )
        with app.app_context():
            artisan = Fundi.query.filter_by(phone="0719876543").one()
            artisan_id = artisan.id
        artisan_payload.pop("pin")
        artisan_payload.update(
            {"fundi_name": "James K. Njoroge", "credits": "2"}
        )
        self.assertEqual(
            client.post(
                f"/admin/fundis/{artisan_id}/edit",
                data=artisan_payload,
            ).status_code,
            302,
        )
        with app.app_context():
            artisan = db.session.get(Fundi, artisan_id)
            self.assertEqual(artisan.fundi_name, "James K. Njoroge")
            self.assertEqual(artisan.credits, 2)
        self.assertEqual(
            client.post(
                f"/admin/fundis/{artisan_id}/delete",
                data={"csrf_token": token},
            ).status_code,
            302,
        )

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
        self.assertIn(b"WhatsApp dispatch disabled in read-only demo", dashboard)
        self.assertNotIn(b"wa.me/254712345890", dashboard)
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
        self.assertIn(b"Approve &amp; Credit Artisan", dashboard)
        self.assertIn(b"Alert Pro on WhatsApp", dashboard)
        self.assertIn(b"https://wa.me/254700000000?text=%F0%9F%94%94+", dashboard)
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
        self.assertIn(b"Send WhatsApp Receipt to Pro", approved.data)
        self.assertIn(b"https://wa.me/254700000000?text=Good+news+", approved.data)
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
        admin_dashboard = admin_client.get("/admin")
        self.assertIn(b"Notify Customer on WhatsApp", admin_dashboard.data)
        self.assertIn(b"https://wa.me/254712345890?text=Good+news+", admin_dashboard.data)
        review_message = (
            "Habari Sample Customer! Thank you for using KaziPro for your "
            "Plumbing & Pipe Fitting request in Rurii. Please share a quick "
            "5-star review to help other Ol Kalou & Nyandarua neighbors 👉 "
            "https://kazipro.elysee.co.ke/#reviews"
        )
        self.assertIn(
            build_whatsapp_url("0712345890", review_message).encode(),
            admin_dashboard.data,
        )
        self.assertIn(b"Request Review on WhatsApp", admin_dashboard.data)
        unlocked_lead = next(
            item for item in self.fundi_client.get("/api/leads").json["leads"]
            if item["id"] == self.lead_id
        )
        self.assertTrue(unlocked_lead["unlocked"])
        self.assertEqual(unlocked_lead["customer_phone"], "0712345890")

    def test_completed_lead_can_request_customer_review(self):
        with app.app_context():
            lead = Lead.query.filter_by(reference="OKF102A2").one()
            lead.status = "completed"
            db.session.commit()

        client = app.test_client()
        token, _ = self.csrf_token(client, "/admin")
        client.post(
            "/admin",
            data={
                "csrf_token": token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        dashboard = client.get("/admin")
        self.assertEqual(dashboard.data.count(b"Request Review on WhatsApp"), 1)
        review_message = (
            "Habari Sample Customer! Thank you for using KaziPro for your "
            "Electrical & Solar Installation request in Ol Kalou Town. Please "
            "share a quick 5-star review to help other Ol Kalou & Nyandarua "
            "neighbors 👉 https://kazipro.elysee.co.ke/#reviews"
        )
        self.assertIn(
            build_whatsapp_url("0723456789", review_message).encode(),
            dashboard.data,
        )

    def test_homepage_shows_approved_average_and_external_google_review_link(self):
        with app.app_context():
            db.session.add_all(
                [
                    CustomerReview(
                        reviewer_name="Approved Reviewer",
                        ward="Rurii",
                        trade_name="Plumbing & Pipe Fitting",
                        rating=4,
                        comment="The repair was completed neatly.",
                        is_approved=True,
                    ),
                    CustomerReview(
                        reviewer_name="Pending Reviewer",
                        ward="Passenga",
                        trade_name="Electrical & Solar Installation",
                        rating=1,
                        comment="This review is pending approval.",
                    ),
                ]
            )
            db.session.commit()

        client = app.test_client()
        with patch.dict(app.config, {"GOOGLE_REVIEW_URL": "https://g.page/r/example-review"}):
            page = client.get("/")
        self.assertIn(
            'aria-label="Average rating 4.0 out of 5 stars">★★★★★'.encode(),
            page.data,
        )
        self.assertIn(
            "<strong>4.0 / 5</strong> · 1 approved customer review".encode(),
            page.data,
        )
        self.assertIn(
            b'href="https://g.page/r/example-review" target="_blank" rel="noopener noreferrer">Rate Us on Google',
            page.data,
        )
        self.assertNotIn(b"This review is pending approval.", page.data)

    def test_pwa_manifest_service_worker_and_install_analytics(self):
        client = app.test_client()
        manifest_response = client.get("/manifest.json")
        self.assertEqual(manifest_response.status_code, 200)
        self.assertEqual(manifest_response.mimetype, "application/manifest+json")
        manifest = manifest_response.get_json()
        self.assertEqual(manifest["name"], "KaziPro — Ol Kalou & Nyandarua Artisans")
        self.assertEqual(manifest["short_name"], "KaziPro")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["background_color"], "#ffffff")
        self.assertEqual(manifest["theme_color"], "#065f46")
        self.assertEqual(
            {icon["sizes"] for icon in manifest["icons"]}, {"192x192", "512x512"}
        )
        for icon in manifest["icons"]:
            self.assertEqual(icon["type"], "image/png")
            self.assertEqual(icon["purpose"], "any maskable")
            icon_response = client.get(icon["src"])
            self.assertEqual(icon_response.status_code, 200)
            icon_response.close()
        apple_icon_response = client.get("/static/icons/apple-touch-icon.png")
        self.assertEqual(apple_icon_response.status_code, 200)
        apple_icon_response.close()

        pwa_landing = client.get("/?source=pwa")
        self.assertEqual(pwa_landing.status_code, 200)
        self.assertIn(b"/manifest.json", pwa_landing.data)
        self.assertIn(b"/static/style.css?v=19", pwa_landing.data)
        self.assertIn(b"/static/app.js?v=19", pwa_landing.data)
        pwa_landing.close()
        service_worker = client.get("/sw.js")
        self.assertEqual(service_worker.status_code, 200)
        self.assertEqual(service_worker.headers["Service-Worker-Allowed"], "/")
        self.assertIn(b"notificationclick", service_worker.data)
        self.assertIn(b"kazipro-static-v19", service_worker.data)
        self.assertIn(b"/static/style.css?v=19", service_worker.data)
        self.assertIn(b"/static/app.js?v=19", service_worker.data)
        static_start = service_worker.data.index(
            b'if (url.pathname.startsWith("/static/"))'
        )
        navigation_start = service_worker.data.index(
            b'if (request.mode === "navigate")'
        )
        static_fetch_handler = service_worker.data[static_start:navigation_start]
        self.assertIn(b'fetch(request, { cache: "no-cache" })', static_fetch_handler)
        self.assertIn(b"if (!response.ok) return response;", static_fetch_handler)
        self.assertIn(b"cache.put(request, responseToCache)", static_fetch_handler)
        self.assertIn(b"() => caches.match(request)", static_fetch_handler)
        self.assertLess(
            static_fetch_handler.index(b"fetch(request"),
            static_fetch_handler.index(b"caches.match(request)"),
        )
        self.login_fundi()
        portal = self.fundi_client.get("/fundis")
        self.assertIn(b"Enable Job &amp; Lead Alerts", portal.data)
        alert_leads = self.fundi_client.get("/api/leads?alerts=1").get_json()["leads"]
        self.assertTrue(alert_leads)
        self.assertTrue(all(lead["matches_profile"] for lead in alert_leads))
        self.assertTrue(all(not lead["unlocked"] for lead in alert_leads))
        self.assertIn(b"/admin", service_worker.data)
        self.assertIn(b"offline.html", service_worker.data)

        token, _ = self.csrf_token(client, "/")
        self.assertEqual(
            client.post("/api/analytics/pwa-install", json={}).status_code, 400
        )
        first_install = client.post(
            "/api/analytics/pwa-install",
            json={},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(first_install.status_code, 200)
        self.assertTrue(first_install.json["recorded"])
        repeated_install = client.post(
            "/api/analytics/pwa-install",
            json={},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(repeated_install.status_code, 200)
        self.assertFalse(repeated_install.json["recorded"])
        with app.app_context():
            self.assertEqual(VisitLog.query.filter_by(path="/pwa-install").count(), 1)
            self.assertEqual(
                VisitLog.query.filter_by(path="/", utm_source="pwa").count(), 1
            )

    def test_visit_attribution_privacy_and_marketing_callback(self):
        client = app.test_client()
        user_agent = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile"
        self.assertEqual(app.config["ADMIN_WHATSAPP_PHONE"], "254711111222")
        home_page = client.get("/")
        self.assertIn(b"https://wa.me/254711111222?text=", home_page.data)
        response = client.get(
            "/promo?utm_source=whatsapp&utm_campaign=promo",
            headers={
                "User-Agent": user_agent,
                "Referer": "https://social.example/group?private=tracking",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'data-admin-whatsapp-phone="254711111222"', response.data)
        self.assertIn(b"install-prompt-card", response.data)
        self.assertIn(b"support-chat-panel", response.data)
        self.assertIn(b"utm_source=whatsapp&amp;utm_campaign=promo", response.data)
        self.assertIn(
            b"%3Futm_source%3Dfacebook%26utm_campaign%3Dpromo", response.data
        )
        self.assertIn(b"%3Futm_source%3Dx%26utm_campaign%3Dpromo", response.data)
        client.get("/fundis?utm_source=tiktok")
        with app.app_context():
            visit = VisitLog.query.filter_by(path="/promo").one()
            self.assertEqual(visit.utm_source, "whatsapp")
            self.assertEqual(visit.utm_campaign, "promo")
            self.assertEqual(visit.device_type, "Mobile")
            self.assertEqual(visit.referrer, "https://social.example")
            self.assertEqual(len(visit.visitor_hash), 64)
            self.assertFalse(hasattr(visit, "ip_address"))
            self.assertFalse(hasattr(visit, "user_agent"))
            self.assertEqual(
                VisitLog.query.filter_by(path="/fundis", utm_source="tiktok").count(),
                1,
            )

        token, home_page = self.csrf_token(client, "/?utm_source=whatsapp")
        self.assertIn(b'name="utm_source" value="whatsapp"', home_page)
        callback_form = re.search(
            rb'<form id="callback-form" method="POST" action="([^"]+)"',
            home_page,
        )
        self.assertIsNotNone(callback_form)
        self.assertEqual(callback_form.group(1), b"/marketing-lead")
        self.assertIn(b'name="csrf_token" value="' + token.encode() + b'"', home_page)
        self.assertIn(b'<form method="post" action="/book"', home_page)
        callback_data = {
            "csrf_token": token,
            "name": "Wanjiku Njeri",
            "phone": "0712345678",
            "interest": "Need an Artisan",
            "ward": "Kahawa Sukari, Kiambu",
            "utm_source": "whatsapp",
        }
        invalid = dict(callback_data, phone="12345")
        invalid_response = client.post(
            "/marketing-lead", data=invalid, follow_redirects=True
        )
        self.assertIn(b"valid 07/01 Kenyan phone number", invalid_response.data)
        callback_post = client.post(
            "/marketing-lead", data=callback_data, follow_redirects=False
        )
        self.assertEqual(callback_post.status_code, 302)
        self.assertEqual(callback_post.headers["Location"], "/#callback-section")
        callback_response = client.get(callback_post.headers["Location"])
        self.assertEqual(callback_response.status_code, 200)
        self.assertIn(
            b"Send Alert to KaziPro WhatsApp (254711111222)", callback_response.data
        )
        self.assertIn(
            b'id="callback-confirmation" class="callback-confirmation-card success"',
            callback_response.data,
        )
        self.assertIn(
            b"Your callback request was received. We\xe2\x80\x99ll call or WhatsApp you soon.",
            callback_response.data,
        )
        self.assertIn(
            b'href="https://wa.me/254711111222?text=New+KaziPro+callback+request',
            callback_response.data,
        )
        self.assertIn(
            b'data-local-notification-title="KaziPro callback request submitted"',
            callback_response.data,
        )
        with app.app_context():
            lead = MarketingLead.query.one()
            self.assertEqual(lead.name, "Wanjiku Njeri")
            self.assertEqual(lead.phone, "0712345678")
            self.assertEqual(lead.utm_source, "whatsapp")
            self.assertEqual(lead.ward, "Kahawa Sukari, Kiambu")

        with app.app_context():
            self.assertEqual(
                MarketingLead.query.filter_by(phone="0712345678").count(),
                1,
            )

        script_response = client.get("/static/app.js")
        script_text = script_response.get_data(as_text=True)
        script_response.close()
        self.assertNotIn('document.getElementById("callback-form")', script_text)

    def test_only_install_and_support_popups_are_active(self):
        client = app.test_client()
        for path in ("/", "/admin", "/fundis", "/directory", "/promo", "/training"):
            page = client.get(path)
            self.assertEqual(page.status_code, 200, path)
            self.assertIn(b'id="install-prompt-card"', page.data, path)
            self.assertIn(b'id="nav-install-btn"', page.data, path)
            nav_button = re.search(rb'<button id="nav-install-btn"[^>]*>', page.data)
            self.assertIsNotNone(nav_button, path)
            self.assertNotIn(b" hidden", nav_button.group(0), path)
            self.assertIn(b"Tap Share (", page.data, path)
            self.assertIn(b'id="support-chat-widget"', page.data, path)
            self.assertIn(b'Digital Training</a>', page.data, path)
            self.assertIn(b'Join Online Micro-Gigs Training', page.data, path)
            self.assertNotIn(b"exit-reminder", page.data, path)
            self.assertNotIn(b"Leaving So Soon", page.data, path)
            self.assertNotIn(b"welcome-back-bar", page.data, path)

        script = client.get("/static/app.js")
        script_text = script.get_data(as_text=True)
        script.close()
        self.assertIn('window.addEventListener("beforeinstallprompt"', script_text)
        self.assertIn("event.preventDefault();", script_text)
        self.assertIn("await promptEvent.prompt();", script_text)
        self.assertIn("await promptEvent.userChoice", script_text)
        self.assertIn('navInstallButton?.addEventListener("click", () => triggerInstallPrompt("header"))', script_text)
        self.assertIn('typeof installGuideDialog.showModal === "function"', script_text)
        self.assertIn("standaloneDisplayMode?.matches || window.navigator.standalone === true", script_text)
        self.assertIn("kazipro-install-prompt-hidden-session", script_text)
        self.assertIn("kazipro-install-prompt-dismissed-at", script_text)
        self.assertIn("installDismissalDuration = 7 * 24 * 60 * 60 * 1000", script_text)
        self.assertIn("setTimeout(() => hideInstallCard(), 10_000)", script_text)
        self.assertIn("setTimeout(() => hideInstallCard(), 5_000)", script_text)
        self.assertIn("showInstallCard();", script_text)
        self.assertNotIn("install-app-floating", script_text)
        self.assertIn("olkalou-pwa-install-recorded", script_text)
        self.assertIn("Tap Share → Add to Home Screen.", script_text)
        self.assertNotIn("}, 3000);", script_text)
        for removed_behavior in (
            "exitReminder",
            "kazipro-exit-reminder",
            "kazipro-followup-draft",
            "popstate",
            "mouseout",
            "showExitReminder",
            "welcomeBackBar",
        ):
            self.assertNotIn(removed_behavior, script_text)
        self.assertIn('window.open(url, "_blank", "noopener,noreferrer")', script_text)
        self.assertIn("https://wa.me/${adminWhatsAppPhone}?text=", script_text)
        self.assertIn('document.addEventListener("visibilitychange"', script_text)

        styles = client.get("/static/style.css")
        style_text = styles.get_data(as_text=True)
        styles.close()
        self.assertIn(".floating-install-card{position:fixed;z-index:9998;", style_text)
        self.assertIn(".floating-install-card.is-hiding{opacity:0;", style_text)
        self.assertIn(".support-chat-widget{position:fixed;z-index:9999;", style_text)
        self.assertIn(".modal-backdrop{position:fixed;inset:0;z-index:10000;", style_text)

    def test_ajax_forms_return_json_and_leads_queue_admin_notifications(self):
        client = app.test_client()
        token, homepage = self.csrf_token(client, "/")
        self.assertIn(b'id="booking-form" data-ajax-form', homepage)
        self.assertIn(b'id="callback-form"', homepage)
        self.assertIn(b'class="review-form" method="post"', homepage)
        ajax_headers = {"X-Requested-With": "XMLHttpRequest"}

        booking_data = {
            "csrf_token": token,
            "category": "Plumbing & Pipe Fitting",
            "sub_service": "Pipe Repairs & Leaks",
            "area": "Rurii",
            "urgency": "Today",
            "description": "A pipe under the sink is leaking and needs repair.",
            "name": "Wanjiku Njeri",
            "phone": "0712345678",
        }
        invalid_booking = client.post(
            "/book",
            data=dict(booking_data, phone="123"),
            headers=ajax_headers,
        )
        self.assertEqual(invalid_booking.status_code, 400)
        self.assertFalse(invalid_booking.json["ok"])
        self.assertIn("valid Kenyan mobile number", invalid_booking.json["error"])
        with patch("app.notify_admin_whatsapp") as notify:
            booking = client.post("/book", data=booking_data, headers=ajax_headers)
        self.assertEqual(booking.status_code, 200)
        self.assertTrue(booking.json["ok"])
        self.assertIn("https://wa.me/254711111222?text=", booking.json["whatsapp_url"])
        notify.assert_called_once()
        with app.app_context():
            saved_booking = Lead.query.filter_by(customer_name="Wanjiku Njeri").one()
            self.assertEqual(saved_booking.area, "Rurii")

        callback_data = {
            "csrf_token": token,
            "name": "Amina Wanjiku",
            "phone": "0712345678",
            "interest": "Need an Artisan",
            "ward": "Engineer",
        }
        invalid_callback = client.post(
            "/marketing-lead",
            data=dict(callback_data, phone="123"),
            headers={"Accept": "application/json"},
        )
        self.assertEqual(invalid_callback.status_code, 400)
        self.assertFalse(invalid_callback.json["ok"])
        with patch("app.notify_admin_whatsapp") as notify:
            callback = client.post(
                "/marketing-lead",
                data=callback_data,
                headers={"Accept": "application/json"},
            )
        self.assertEqual(callback.status_code, 200)
        self.assertTrue(callback.json["ok"])
        self.assertIn("https://wa.me/254711111222?text=", callback.json["whatsapp_url"])
        notify.assert_called_once()
        with app.app_context():
            self.assertEqual(
                MarketingLead.query.filter_by(name="Amina Wanjiku").count(),
                1,
            )
        invalid_review = client.post(
            "/reviews",
            data={
                "csrf_token": token,
                "reviewer_name": "Amina",
                "ward": "Rurii",
                "trade_name": "Plumbing & Pipe Fitting",
                "rating": "0",
                "comment": "This review rating is invalid.",
            },
            headers=ajax_headers,
        )
        self.assertEqual(invalid_review.status_code, 400)
        self.assertFalse(invalid_review.json["ok"])
        review = client.post(
            "/reviews",
            data={
                "csrf_token": token,
                "reviewer_name": "Amina Wanjiku",
                "ward": "Rurii",
                "trade_name": "Plumbing & Pipe Fitting",
                "rating": "5",
                "comment": "The artisan arrived on time and repaired our leaking pipe.",
            },
            headers=ajax_headers,
        )
        self.assertEqual(review.status_code, 200)
        self.assertTrue(review.json["ok"])

        admin_token, _ = self.csrf_token(client, "/admin")
        client.post(
            "/admin",
            data={
                "csrf_token": admin_token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        admin_token, admin_page = self.csrf_token(client, "/admin")
        self.assertIn(b'class="sponsor-admin-form mt-4" method="post"', admin_page)
        self.assertIn(b'data-ajax-form', admin_page)
        invalid_sponsor = client.post(
            "/admin/sponsors",
            data={
                "csrf_token": admin_token,
                "business_name": "Bad Link Sponsor",
                "tagline": "This invalid link must be rejected.",
                "whatsapp_url": "javascript:alert(1)",
                "placement": "home_middle",
            },
            headers=ajax_headers,
        )
        self.assertEqual(invalid_sponsor.status_code, 400)
        self.assertFalse(invalid_sponsor.json["ok"])
        sponsor = client.post(
            "/admin/sponsors",
            data={
                "csrf_token": admin_token,
                "business_name": "AJAX Sponsor",
                "tagline": "A sponsor saved without leaving the dashboard.",
                "website_url": "https://example.co.ke",
                "placement": "home_middle",
            },
            headers=ajax_headers,
        )
        self.assertEqual(sponsor.status_code, 200)
        self.assertTrue(sponsor.json["ok"])
        self.assertIn("AJAX Sponsor", sponsor.json["message"])
        script_response = client.get("/static/app.js")
        script_text = script_response.get_data(as_text=True)
        script_response.close()
        self.assertIn('document.querySelectorAll("form[data-ajax-form]")', script_text)
        self.assertIn("Sending your request securely", script_text)
        self.assertIn("Open WhatsApp Alert", script_text)

    def test_whatsapp_bot_notifies_booking_customer_artisan_and_verification(self):
        client = app.test_client()
        token, _ = self.csrf_token(client, "/")
        booking_data = {
            "csrf_token": token,
            "category": "Plumbing & Pipe Fitting",
            "sub_service": "Pipe Repairs & Leaks",
            "area": "Rurii",
            "urgency": "Today",
            "description": "A leaking pipe under the sink needs a repair.",
            "name": "Wanjiku Njeri",
            "phone": "0712345678",
        }
        bot_response = Mock(is_redirect=False)

        def run_notification_thread(**thread_args):
            self.assertTrue(thread_args["daemon"])
            thread_args["target"](*thread_args["args"])
            return Mock()

        with patch.dict(
            app.config,
            {
                "WHATSAPP_BOT_WEBHOOK_URL": "https://bot.example/events",
                "WHATSAPP_BOT_SECRET": "bot-test-secret",
            },
        ):
            with patch("app.threading.Thread", side_effect=run_notification_thread):
                with patch("app.requests.post", return_value=bot_response) as post:
                    with patch("app.notify_admin_whatsapp"):
                        booking = client.post("/book", data=booking_data)
                    self.assertEqual(booking.status_code, 302)

                    payloads = [call.kwargs["json"] for call in post.call_args_list]
                    created = next(
                        item for item in payloads if item["event"] == "job_created"
                    )
                    artisan_lead = next(
                        item for item in payloads if item["event"] == "new_job_lead"
                    )
                    self.assertEqual(created["phone"], "254712345678")
                    self.assertEqual(created["recipient_name"], "Wanjiku Njeri")
                    self.assertIn("Track it here:", created["message"])
                    self.assertTrue(created["data"]["tracking_code"].startswith("OK-"))
                    self.assertEqual(artisan_lead["phone"], "254700000000")
                    self.assertEqual(
                        artisan_lead["recipient_name"], "Peter Maina"
                    )

                    with app.app_context():
                        unverified = Fundi(
                            phone="0112233445",
                            fundi_name="Amina Wanjiku",
                            pin_hash=app_module.generate_password_hash("2468"),
                        )
                        unverified.trades = ["Plumbing & Pipe Fitting"]
                        unverified.zones = ["Rurii"]
                        db.session.add(unverified)
                        db.session.commit()
                        unverified_id = unverified.id

                    admin = app.test_client()
                    admin_token, _ = self.csrf_token(admin, "/admin")
                    admin.post(
                        "/admin",
                        data={
                            "csrf_token": admin_token,
                            "password": app.config["ADMIN_PASSWORD"],
                        },
                    )
                    admin_token, dashboard = self.csrf_token(admin, "/admin")
                    self.assertIn(b"Send Bot Welcome", dashboard)
                    verified = admin.post(
                        f"/admin/fundis/{unverified_id}/verify",
                        data={"csrf_token": admin_token, "verified": "true"},
                    )
                    self.assertEqual(verified.status_code, 302)
                    welcome = next(
                        item
                        for item in [call.kwargs["json"] for call in post.call_args_list]
                        if item["event"] == "artisan_verified"
                    )
                    self.assertEqual(welcome["phone"], "254112233445")
                    self.assertEqual(welcome["recipient_name"], "Amina Wanjiku")
                    self.assertIn("free trial credits ready", welcome["message"])

                    manual = admin.post(
                        f"/admin/artisans/{unverified_id}/notify-verified",
                        data={"csrf_token": admin_token},
                    )
                    self.assertEqual(manual.status_code, 302)
                    manual_welcome = [
                        call.kwargs["json"]
                        for call in post.call_args_list
                        if call.kwargs["json"]["event"] == "artisan_verified"
                    ][-1]
                    self.assertTrue(manual_welcome["data"]["manual"])

                    self.assertTrue(
                        all(
                            call.kwargs["headers"]
                            == {"Authorization": "Bearer bot-test-secret"}
                            and call.kwargs["timeout"] == 5
                            for call in post.call_args_list
                        )
                    )

    def test_whatsapp_bot_notifies_customer_on_unlock_and_artisan_on_paybill(self):
        bot_response = Mock(is_redirect=False)

        def run_notification_thread(**thread_args):
            self.assertTrue(thread_args["daemon"])
            thread_args["target"](*thread_args["args"])
            return Mock()

        with patch.dict(
            app.config,
            {
                "WHATSAPP_BOT_WEBHOOK_URL": "https://bot.example/events",
                "WHATSAPP_BOT_SECRET": "",
            },
        ):
            with patch("app.threading.Thread", side_effect=run_notification_thread):
                with patch("app.requests.post", return_value=bot_response) as post:
                    token = self.login_fundi()
                    unlocked = self.fundi_client.post(
                        f"/api/leads/{self.lead_id}/unlock",
                        json={},
                        headers={"X-CSRFToken": token},
                    )
                    self.assertEqual(unlocked.status_code, 200)
                    unlocked_payload = post.call_args.kwargs["json"]
                    self.assertEqual(unlocked_payload["event"], "job_unlocked")
                    self.assertEqual(unlocked_payload["phone"], "254712345890")
                    self.assertIn("Peter Maina", unlocked_payload["message"])

                    token = self.login_fundi()
                    submitted = self.submit_payment(
                        token,
                        "AB12CD34EF",
                        amount="100",
                    )
                    self.assertIn(b"Payment code submitted", submitted.data)
                    with app.app_context():
                        payment_id = ManualPayment.query.filter_by(
                            mpesa_code="AB12CD34EF"
                        ).one().id

                    admin = app.test_client()
                    admin_token, _ = self.csrf_token(admin, "/admin")
                    admin.post(
                        "/admin",
                        data={
                            "csrf_token": admin_token,
                            "password": app.config["ADMIN_PASSWORD"],
                        },
                    )
                    admin_token, _ = self.csrf_token(admin, "/admin")
                    approved = admin.post(
                        f"/admin/paybill/{payment_id}/approve",
                        data={"csrf_token": admin_token},
                    )
                    self.assertEqual(approved.status_code, 302)
                    paybill_payload = [
                        call.kwargs["json"]
                        for call in post.call_args_list
                        if call.kwargs["json"]["event"] == "paybill_approved"
                    ][0]
                    self.assertEqual(paybill_payload["phone"], "254700000000")
                    self.assertEqual(
                        paybill_payload["data"]["mpesa_code"], "AB12CD34EF"
                    )
                    self.assertEqual(paybill_payload["data"]["paybill"], "522522")
                    self.assertEqual(paybill_payload["data"]["account"], "7971204")

    def test_bot_create_job_rejects_missing_or_invalid_secret(self):
        client = app.test_client()
        with patch.dict(
            app.config,
            {
                "WHATSAPP_BOT_SECRET": "expected-bot-secret",
                "WHATSAPP_BOT_WEBHOOK_URL": "",
            },
        ):
            missing_secret = client.post(
                "/api/bot/create-job",
                json={"customer_phone": "0712345678"},
            )
            invalid_secret = client.post(
                "/api/bot/create-job",
                json={"customer_phone": "0712345678"},
                headers={"Authorization": "Bearer incorrect-secret"},
            )
            invalid_header_secret = client.post(
                "/api/bot/create-job",
                json={"customer_phone": "0712345678"},
                headers={"X-Bot-Secret": "incorrect-secret"},
            )

        for response in (missing_secret, invalid_secret, invalid_header_secret):
            self.assertEqual(response.status_code, 401)
            self.assertEqual(
                response.get_json(),
                {"ok": False, "error": "Unauthorized"},
            )
        with app.app_context():
            self.assertEqual(
                Lead.query.filter_by(customer_phone="0712345678").count(),
                0,
            )

    def test_bot_create_job_persists_lead_and_returns_whatsapp_reply(self):
        bot_response = Mock(is_redirect=False)

        def run_notification_thread(**thread_args):
            self.assertTrue(thread_args["daemon"])
            thread_args["target"](*thread_args["args"])
            return Mock()

        with patch.dict(
            app.config,
            {
                "WHATSAPP_BOT_SECRET": "bot-create-secret",
                "WHATSAPP_BOT_WEBHOOK_URL": "https://bot.example/events",
            },
        ):
            with patch("app.threading.Thread", side_effect=run_notification_thread):
                with patch("app.requests.post", return_value=bot_response) as post:
                    response = app.test_client().post(
                        "/api/bot/create-job",
                        json={
                            "customer_name": "Mary Wanjiku",
                            "customer_phone": "+254 712 345 678",
                            "trade": "PLUMB",
                            "service": "Leaking pipe / tank repair",
                            "location": "Ol Kalou Town",
                            "description": "Kitchen sink pipe leaking, booked via WhatsApp",
                        },
                        headers={"X-Bot-Secret": "bot-create-secret"},
                    )

        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertRegex(payload["reference_code"], r"^OK-\d{4}$")
        self.assertEqual(
            payload["track_url"], "https://kazipro.elysee.co.ke/track"
        )
        self.assertIn("Asante Mary Wanjiku!", payload["reply_message"])
        self.assertIn("Plumbing & Pipe Fitting in Ol Kalou Town", payload["reply_message"])
        self.assertIn(payload["reference_code"], payload["reply_message"])
        self.assertEqual(
            payload["reply_message"].split("Track anytime: ")[1],
            payload["track_url"],
        )

        with app.app_context():
            lead = db.session.get(Lead, payload["job_id"])
            self.assertIsNotNone(lead)
            self.assertEqual(lead.customer_phone, "0712345678")
            self.assertEqual(lead.category, "Plumbing & Pipe Fitting")
            self.assertEqual(lead.sub_service, "Pipe Repairs & Leaks")
            self.assertEqual(lead.area, "Ol Kalou Town")
            self.assertEqual(lead.urgency, "Today")
            self.assertEqual(
                lead.description,
                "Kitchen sink pipe leaking, booked via WhatsApp",
            )

        lead_alerts = [
            call.kwargs["json"]
            for call in post.call_args_list
            if call.kwargs["json"]["event"] == "new_job_lead"
        ]
        self.assertEqual(
            {alert["phone"] for alert in lead_alerts},
            {"254700000000", "254711111222"},
        )
        self.assertTrue(
            all(
                call.kwargs["headers"]
                == {"Authorization": "Bearer bot-create-secret"}
                and call.kwargs["timeout"] == 5
                for call in post.call_args_list
            )
        )

    def test_bot_create_job_defaults_name_and_uses_general_trade_fallback(self):
        with patch.dict(
            app.config,
            {
                "WHATSAPP_BOT_SECRET": "bot-create-secret",
                "WHATSAPP_BOT_WEBHOOK_URL": "",
            },
        ):
            response = app.test_client().post(
                "/api/bot/create-job",
                json={
                    "customer_phone": "0112345678",
                    "trade": "zzqvxx",
                    "service": "qqzzvv",
                    "description": "A general service request booked via WhatsApp.",
                },
                headers={"Authorization": "Bearer bot-create-secret"},
            )

        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertIn("Asante WhatsApp Customer!", payload["reply_message"])
        with app.app_context():
            lead = db.session.get(Lead, payload["job_id"])
            self.assertEqual(lead.customer_phone, "0112345678")
            self.assertEqual(lead.customer_name, "WhatsApp Customer")
            self.assertEqual(lead.urgency, "Today")
            self.assertEqual(lead.category, "Building & Construction Technology")

    def test_booking_map_is_homepage_only_and_linked_to_location_input(self):
        client = app.test_client()
        homepage = client.get("/")
        self.assertEqual(homepage.status_code, 200)
        self.assertIn(b'id="kazipro-map"', homepage.data)
        self.assertIn(b"leaflet@1.9.4/dist/leaflet.css", homepage.data)
        self.assertIn(b"leaflet@1.9.4/dist/leaflet.js", homepage.data)
        self.assertLess(
            homepage.data.index(b'id="booking-area"'),
            homepage.data.index(b'id="kazipro-map"'),
        )

        for path in ("/directory", "/fundis", "/admin", "/promo"):
            response = client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertNotIn(b"leaflet@1.9.4", response.data, path)
            self.assertNotIn(b'id="kazipro-map"', response.data, path)

        script_response = client.get("/static/app.js")
        script_text = script_response.get_data(as_text=True)
        script_response.close()
        for ward in (
            "Ol Kalou Town", "Rurii", "Passenga", "Gichungo", "Captain",
            "Kaimbaga", "Mirangine", "Engineer", "Nyahururu",
        ):
            self.assertIn(f'["{ward}"', script_text)
        self.assertIn("setView(mapCenter, 12)", script_text)
        self.assertIn("bookingMap.flyTo([latitude, longitude]", script_text)
        self.assertIn('bookingMap.on("click"', script_text)
        self.assertIn('bookingPin.on("dragend"', script_text)
        self.assertIn("reverseGeocodeCoordinates(latitude, longitude)", script_text)

    def test_admin_analytics_and_demo_masked_csv_export(self):
        with app.app_context():
            db.session.add(
                MarketingLead(
                    name="=2+2",
                    phone="0712345678",
                    interest="Need an Artisan",
                    ward="Rurii",
                    utm_source="facebook",
                )
            )
            db.session.commit()

        guest_client = app.test_client()
        self.assertEqual(guest_client.get("/admin/export-leads.csv").status_code, 302)

        demo_client = app.test_client()
        demo_token, _ = self.csrf_token(demo_client, "/admin")
        demo_client.post(
            "/admin",
            data={"csrf_token": demo_token, "demo_login": "true"},
            follow_redirects=True,
        )
        _, dashboard = self.csrf_token(demo_client, "/admin")
        self.assertIn(b"Marketing &amp; Link Clicks", dashboard)
        self.assertIn(b"Export leads CSV", dashboard)
        demo_csv = demo_client.get("/admin/export-leads.csv")
        self.assertEqual(demo_csv.status_code, 200)
        self.assertEqual(demo_csv.mimetype, "text/csv")
        self.assertIn(b"0712 *** 678", demo_csv.data)
        self.assertNotIn(b"0712345678", demo_csv.data)
        self.assertIn(b"'=2+2", demo_csv.data)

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
        real_admin_csv = admin_client.get("/admin/export-leads.csv")
        self.assertEqual(real_admin_csv.status_code, 200)
        self.assertIn(b"0712345678", real_admin_csv.data)

    def test_admin_and_artisan_alert_permission_controls_render(self):
        self.login_fundi()
        portal = self.fundi_client.get("/fundis")
        self.assertIn(b"Enable Job &amp; Lead Alerts", portal.data)

        admin = app.test_client()
        token, _ = self.csrf_token(admin, "/admin")
        admin.post(
            "/admin",
            data={
                "csrf_token": token,
                "password": "PaybillTestAdminPassword2026!",
            },
        )
        dashboard = admin.get("/admin")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Enable Job &amp; Lead Alerts", dashboard.data)
        self.assertIn(b'id="enable-admin-alerts"', dashboard.data)

    def test_promo_page_renders_selectable_canvas_video_generator(self):
        response = app.test_client().get("/promo")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"KaziPro", response.data)
        self.assertIn(b"https://kazipro.elysee.co.ke", response.data)
        self.assertIn(
            b'<link rel="canonical" href="https://kazipro.elysee.co.ke/promo">',
            response.data,
        )
        self.assertIn(
            b'content="KaziPro | Ol Kalou &amp; Nyandarua Certified VTC &amp; Site-Trained Artisans"',
            response.data,
        )
        self.assertIn(b"Full Platform Demo (60s)", response.data)
        self.assertIn(b"Full Platform Walkthrough (60s)", response.data)
        self.assertIn(b'<option value="60" selected>', response.data)
        self.assertIn(b"15 Seconds \xe2\x80\x94 Quick Status", response.data)
        self.assertIn(b"30 Seconds \xe2\x80\x94 Social Highlight", response.data)
        self.assertIn(b"45 Seconds \xe2\x80\x94 Complete Dashboard Demo", response.data)
        self.assertNotIn(b'id="promo-video-audio"', response.data)
        self.assertIn(
            b"Every export includes synchronized Kenyan voiceover and soft ambient music",
            response.data,
        )
        self.assertIn(b"downloads as a mobile-ready H.264/AAC MP4", response.data)
        self.assertIn(b'<video id="promo-video-preview"', response.data)
        muxer_cdn = b"https://cdn.jsdelivr.net/npm/mp4-muxer@5.1.3/build/mp4-muxer.min.js"
        self.assertIn(muxer_cdn, response.data)
        self.assertLess(
            response.data.index(muxer_cdn),
            response.data.index(b'<script src="/static/promo-video.js"></script>'),
        )
        self.assertIn(b'<script src="/static/promo-video.js"></script>', response.data)
        self.assertIn(
            b'<canvas id="promo-video-canvas" class="promo-video-canvas" width="720" height="1280"',
            response.data,
        )
        self.assertIn(b'meta name="csrf-token"', response.data)
        self.assertIn(b"controls playsinline", response.data)
        video_script = app.test_client().get("/static/promo-video.js")
        self.assertEqual(video_script.status_code, 200)
        video_script_text = video_script.get_data(as_text=True)
        video_script.close()
        self.assertIn(
            "Math.max(\n        duration * 1000,\n        Math.ceil(voiceBuffer.duration * 1000) + 1200,",
            video_script_text,
        )
        self.assertIn("await context.resume();", video_script_text)
        self.assertIn("recorder.start(250);", video_script_text)
        self.assertIn("audioSetup.voiceSource.onended", video_script_text)
        self.assertIn("voiceGain.gain.value = 1.0;", video_script_text)
        self.assertIn("musicGain.gain.linearRampToValueAtTime(0.08", video_script_text)
        self.assertIn("audioSetup.audioDest.stream.getAudioTracks()", video_script_text)
        self.assertIn("typeof window.VideoEncoder !== \"function\"", video_script_text)
        self.assertIn("typeof window.AudioEncoder !== \"function\"", video_script_text)
        self.assertIn("typeof window.MediaStreamTrackProcessor !== \"function\"", video_script_text)
        self.assertIn("new muxerLibrary.ArrayBufferTarget()", video_script_text)
        self.assertIn("new muxerLibrary.Muxer({", video_script_text)
        self.assertIn('codec: "avc1.42001f"', video_script_text)
        self.assertIn('codec: "mp4a.40.2"', video_script_text)
        self.assertIn("sampleRate: 48_000", video_script_text)
        self.assertIn("firstTimestampBehavior: \"offset\"", video_script_text)
        self.assertIn("new window.MediaStreamTrackProcessor({ track })", video_script_text)
        self.assertIn("encoder.encode(audioData)", video_script_text)
        self.assertIn("videoEncoder.encode(frame,", video_script_text)
        self.assertIn("new AudioContextClass({ sampleRate: 48_000 })", video_script_text)
        native_branch_start = video_script_text.index("if (browserMp4Supported) {")
        fallback_branch_start = video_script_text.index("} else {", native_branch_start)
        conversion_call = video_script_text.index(
            'fetch("/api/convert-promo-mp4"', fallback_branch_start
        )
        self.assertGreater(conversion_call, fallback_branch_start)
        self.assertIn('"video/mp4;codecs=avc1,mp4a.40.2"', video_script_text)
        self.assertIn(
            'if (mimeType === "video/mp4" && !explicitMp4Supported) return false;',
            video_script_text,
        )
        self.assertIn('"video/webm;codecs=vp9,opus"', video_script_text)
        self.assertIn(
            'formData.append("video", recordedBlob, "kazipro-olkalou-promo.webm");',
            video_script_text,
        )
        self.assertIn('fetch("/api/convert-promo-mp4"', video_script_text)
        self.assertIn('headers: { "X-CSRFToken": csrfToken }', video_script_text)
        self.assertIn("new AbortController()", video_script_text)
        self.assertIn("signal: conversionController?.signal", video_script_text)
        self.assertIn("canvas.captureStream(24)", video_script_text)
        self.assertIn("videoBitsPerSecond: 1_800_000", video_script_text)
        self.assertIn(
            "Downloaded WebM video (MP4 server converter busy)",
            video_script_text,
        )
        self.assertIn('download.click();', video_script_text)
        self.assertIn(
            'status.textContent = `Your ${actualDuration}-second H.264/AAC MP4, including the complete voiceover and ending hold, is ready to preview and download.`;\n        download.click();',
            video_script_text,
        )
        self.assertIn('status.textContent = "Finalizing WhatsApp-ready MP4...";', video_script_text)
        self.assertIn(
            'download.download = `kazipro-olkalou-promo.${fileExtension}`;',
            video_script_text,
        )
        self.assertIn("function drawTapIndicator(context, x, y, phase)", video_script_text)
        for scene_label in (
            "WELCOME & MISSION",
            "CUSTOMER TRADE & MAP BOOKING",
            "VERIFIED DIRECTORY & JOB TRACKER",
            "ARTISAN PORTAL & LEAD UNLOCK",
            "ADMIN CONTROL & LOCAL PARTNERS",
            "YOUR LOCAL CONNECTION STARTS HERE",
        ):
            self.assertIn(scene_label, video_script_text)
        for scene_detail in (
            "USE MY LOCATION",
            "07XX XXX XXX",
            "OK-4821",
            "Paybill 522522",
            "Account 7971204",
            "OL KALOU SHOP SPONSOR BANNERS",
            "INSTALL KAZIPRO APP",
            "PRINT THE QR POSTER",
            "BOOK A TRUSTED ARTISAN TODAY",
            "REGISTER FREE!",
        ):
            self.assertIn(scene_detail, video_script_text)
        mime_candidates = [
            '"video/mp4;codecs=avc1,mp4a.40.2"',
            '"video/mp4"',
            '"video/webm;codecs=vp9,opus"',
            '"video/webm;codecs=vp8,opus"',
            '"video/webm"',
        ]
        mime_type_implementation = video_script_text[
            video_script_text.index("function supportedMimeType()"):
        ]
        self.assertEqual(
            [mime_type_implementation.index(candidate) for candidate in mime_candidates],
            sorted(mime_type_implementation.index(candidate) for candidate in mime_candidates),
        )
        promo_styles = (Path(__file__).resolve().parents[1] / "static/style.css").read_text()
        self.assertIn(
            ".promo-video-preview{display:block;width:100%;height:100%;aspect-ratio:9 / 16;"
            "background:#10271d;object-fit:contain;object-position:center}",
            promo_styles,
        )
        config_match = re.search(
            rb'<script id="promo-video-config" type="application/json">(.*?)</script>',
            response.data,
            re.S,
        )
        self.assertIsNotNone(config_match)
        config = json.loads(config_match.group(1))
        self.assertEqual(config["durations"], [15, 30, 45, 60])
        self.assertEqual(config["defaultDuration"], 60)
        self.assertEqual(config["domain"], "kazipro.elysee.co.ke")
        self.assertEqual(config["url"], "https://kazipro.elysee.co.ke")
        self.assertEqual(
            config["trades"],
            [
                "Building & Construction Technology",
                "Plumbing & Pipe Fitting",
                "Electrical & Solar Installation",
                "Metalwork, Welding & Fabrication",
                "Carpentry & Joinery",
                "Motor Vehicle & Motorcycle Mechanics",
                "Fashion Design & Garment Making",
                "Hairdressing & Beauty Therapy",
                "Catering, Bakery & Hospitality",
                "ICT, Electronics & Phone Repair",
                "Agribusiness & Farm Support",
            ],
        )

        for duration, script in PROMO_VOICEOVER_SCRIPTS.items():
            self.assertIn("Ol Kalou", script, str(duration))
            self.assertIn("Nyandarua", script, str(duration))
            self.assertIn("site-trained", script.lower(), str(duration))
        for area in (
            "Rurii",
            "Passenga",
            "Gichungo",
            "Captain",
            "Kaimbaga",
            "Mirangine",
            "Engineer",
            "Nyahururu",
        ):
            self.assertIn(area, PROMO_VOICEOVER_SCRIPTS[30])
        self.assertIn("M-Pesa Paybill 522522", PROMO_VOICEOVER_SCRIPTS[30])
        full_demo_script = PROMO_VOICEOVER_SCRIPTS[60]
        for phrase in (
            "interactive map",
            "directory",
            "tracking code",
            "matching job alerts",
            "two free trial credits",
            "m-pesa paybill 522522",
            "account 7971204",
            "shop sponsor banners",
            "one-tap whatsapp",
            "qr poster",
            "register free",
            "kazipro.elysee.co.ke",
        ):
            self.assertIn(phrase, full_demo_script.lower())
        self.assertEqual(
            config["areas"],
            [
                "Ol Kalou Town",
                "Rurii",
                "Passenga",
                "Gichungo",
                "Captain",
                "Kaimbaga",
                "Mirangine",
                "Engineer",
                "Nyahururu",
            ],
        )

    def test_promo_voiceover_endpoint_validates_duration_and_caches_mp3(self):
        client = app.test_client()
        with tempfile.TemporaryDirectory() as cache_dir:
            with patch("app.tempfile.gettempdir", return_value=cache_dir):
                with patch("app.generate_promo_voiceover") as generate_voiceover:
                    def write_test_mp3(destination, duration):
                        Path(destination).write_bytes(b"ID3-test-audio")
                        return "edge-tts"

                    generate_voiceover.side_effect = write_test_mp3
                    invalid = client.get("/api/promo-voiceover?duration=20")
                    self.assertEqual(invalid.status_code, 400)
                    self.assertEqual(generate_voiceover.call_count, 0)

                    with client.get("/api/promo-voiceover?duration=15") as first:
                        self.assertEqual(first.status_code, 200)
                        self.assertEqual(first.mimetype, "audio/mpeg")
                        self.assertTrue(first.data.startswith(b"ID3"))
                        self.assertIn("max-age=86400", first.headers["Cache-Control"])
                        first_data = first.data

                    with client.get("/api/promo-voiceover?duration=15") as second:
                        self.assertEqual(second.status_code, 200)
                        self.assertEqual(second.data, first_data)
                    generate_voiceover.assert_called_once()

                    with client.get("/api/promo-voiceover?duration=60") as demo:
                        self.assertEqual(demo.status_code, 200)
                        self.assertEqual(demo.mimetype, "audio/mpeg")
                        self.assertTrue(demo.data.startswith(b"ID3"))
                        self.assertIn(
                            "kazipro-voiceover-60s.mp3",
                            demo.headers["Content-Disposition"],
                        )
                    self.assertEqual(generate_voiceover.call_count, 2)
                    self.assertEqual(generate_voiceover.call_args.args[1], 60)

            with tempfile.TemporaryDirectory() as cache_dir:
                with patch("app.tempfile.gettempdir", return_value=cache_dir):
                    with patch("app.generate_promo_voiceover", return_value=None):
                        unavailable = client.get("/api/promo-voiceover?duration=30")
                        self.assertEqual(unavailable.status_code, 503)
                        self.assertIn(b"require narration audio", unavailable.data)

    def test_promo_webm_converter_limits_uploads_and_cleans_temporary_files(self):
        client = app.test_client()
        self.assertEqual(app_module.PROMO_CONVERSION_MAX_BYTES, 50 * 1024 * 1024)
        self.assertEqual(
            app_module.PROMO_CONVERSION_REQUEST_BYTES,
            51 * 1024 * 1024,
        )
        token, _ = self.csrf_token(client, "/")
        headers = {"X-CSRFToken": token}

        missing = client.post("/api/convert-promo-mp4", headers=headers)
        self.assertEqual(missing.status_code, 400)
        invalid_type = client.post(
            "/api/convert-promo-mp4",
            data={"video": (io.BytesIO(b"not-webm"), "video.mp4")},
            headers=headers,
        )
        self.assertEqual(invalid_type.status_code, 415)

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("app.tempfile.gettempdir", return_value=temp_dir):
                with patch(
                    "imageio_ffmpeg.get_ffmpeg_exe", return_value="/usr/bin/ffmpeg"
                ) as get_ffmpeg:
                    with patch("app.subprocess.run") as run_converter:
                        def write_fake_mp4(command, **_kwargs):
                            Path(command[-1]).write_bytes(b"valid-mp4-data")

                        run_converter.side_effect = write_fake_mp4
                        payload = b"webm-sample" * (27 * 1024 * 1024 // 11 + 1)
                        response = client.post(
                            "/api/convert-promo-mp4",
                            data={"video": (io.BytesIO(payload), "promo.webm")},
                            headers=headers,
                        )
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.mimetype, "video/mp4")
                        self.assertIn(
                            'filename=kazipro-olkalou-promo.mp4',
                            response.headers["Content-Disposition"],
                        )
                        self.assertEqual(response.data, b"valid-mp4-data")
                        command = run_converter.call_args.args[0]
                        self.assertEqual(
                            command[1:],
                            [
                                "-y",
                                "-threads",
                                "1",
                                "-i",
                                command[5],
                                "-vf",
                                "scale=720:1280:flags=fast_bilinear",
                                "-r",
                                "24",
                                "-c:v",
                                "libx264",
                                "-threads",
                                "1",
                                "-preset",
                                "ultrafast",
                                "-tune",
                                "fastdecode",
                                "-crf",
                                "26",
                                "-pix_fmt",
                                "yuv420p",
                                "-c:a",
                                "aac",
                                "-b:a",
                                "96k",
                                "-ac",
                                "1",
                                "-movflags",
                                "+faststart",
                                command[-1],
                            ],
                        )
                        self.assertTrue(command[5].endswith(".webm"))
                        self.assertTrue(command[-1].endswith(".mp4"))
                        self.assertTrue(run_converter.call_args.kwargs["check"])
                        self.assertEqual(run_converter.call_args.kwargs["timeout"], 25)
                        response.close()
                        self.assertEqual(list(Path(temp_dir).iterdir()), [])
                        get_ffmpeg.assert_called_once_with()

                    with patch("imageio_ffmpeg.get_ffmpeg_exe", return_value="/usr/bin/ffmpeg"):
                        with patch(
                            "app.subprocess.run",
                            side_effect=app_module.subprocess.CalledProcessError(
                                1,
                                ["ffmpeg"],
                                stderr=b"encoder failed on sample",
                            ),
                        ):
                            with self.assertLogs("app", level="ERROR") as conversion_logs:
                                conversion_error = client.post(
                                    "/api/convert-promo-mp4",
                                    data={"video": (io.BytesIO(b"webm-sample"), "promo.webm")},
                                    headers=headers,
                                )
                    self.assertEqual(conversion_error.status_code, 422)
                    self.assertEqual(
                        conversion_error.get_json()["error"],
                        "The uploaded WebM video could not be converted.",
                    )
                    self.assertIn(
                        "encoder failed on sample",
                        conversion_error.get_json()["details"],
                    )
                    self.assertEqual(conversion_error.get_json()["return_code"], 1)
                    self.assertIn(
                        "encoder failed on sample",
                        "\n".join(conversion_logs.output),
                    )
                    self.assertEqual(list(Path(temp_dir).iterdir()), [])

            with patch("app.PROMO_CONVERSION_MAX_BYTES", 16):
                oversized = client.post(
                    "/api/convert-promo-mp4",
                    data={"video": (io.BytesIO(b"x" * 17), "promo.webm")},
                    headers=headers,
                )
                self.assertEqual(oversized.status_code, 413)

    def test_sponsor_placements_click_tracking_and_privacy_policy(self):
        placements = ("directory_top", "track_middle", "promo_footer")
        with app.app_context():
            for placement in placements:
                db.session.add(
                    SponsorAd(
                        business_name=f"Partner {placement}",
                        tagline="Local services for Ol Kalou customers.",
                        phone="0712345678",
                        whatsapp_url="https://wa.me/254712345678",
                        website_url="https://example.co.ke",
                        placement=placement,
                        is_active=True,
                    )
                )
            db.session.commit()
            ad_id = SponsorAd.query.filter_by(placement="directory_top").one().id
            inactive_id = SponsorAd(
                business_name="Paused partner",
                tagline="This banner is paused.",
                whatsapp_url="https://wa.me/254712345678",
                placement="track_middle",
                is_active=False,
            )
            db.session.add(inactive_id)
            db.session.commit()
            inactive_id = inactive_id.id

        client = app.test_client()
        home_page = client.get("/")
        directory_page = client.get("/directory")
        track_page = client.get("/track")
        promo_page = client.get("/promo")
        self.assertIn(b"Advertise Your Ol Kalou Shop Here", home_page.data)
        self.assertIn(
            b"https://wa.me/254711111222?text=Hello%20KaziPro", home_page.data
        )
        self.assertIn(b"Partner directory_top", directory_page.data)
        self.assertIn(b"Partner track_middle", track_page.data)
        self.assertIn(b"Partner promo_footer", promo_page.data)

        click = client.get(f"/ad-click/{ad_id}?target=whatsapp")
        self.assertEqual(click.status_code, 302)
        self.assertEqual(click.headers["Location"], "https://wa.me/254712345678")
        website_click = client.get(f"/ad-click/{ad_id}?target=website")
        self.assertEqual(website_click.headers["Location"], "https://example.co.ke")
        self.assertEqual(client.get(f"/ad-click/{ad_id}?target=invalid").status_code, 404)
        self.assertEqual(client.get(f"/ad-click/{inactive_id}").status_code, 404)
        token, _ = self.csrf_token(client, "/")
        tracked_direct_click = client.post(
            f"/api/ad-click/{ad_id}", headers={"X-CSRFToken": token}
        )
        self.assertEqual(tracked_direct_click.status_code, 200)
        self.assertTrue(tracked_direct_click.json["recorded"])
        with app.app_context():
            self.assertEqual(db.session.get(SponsorAd, ad_id).clicks, 3)

        privacy_page = client.get("/privacy")
        self.assertEqual(privacy_page.status_code, 200)
        self.assertIn(b"customer phone numbers are masked", privacy_page.data.lower())
        self.assertIn(b"third-party advertising providers", privacy_page.data.lower())
        self.assertIn(b"Privacy Policy", home_page.data)

    def test_admin_can_create_toggle_and_delete_sponsor_banners(self):
        client = app.test_client()
        token, _ = self.csrf_token(client, "/admin")
        client.post(
            "/admin",
            data={
                "csrf_token": token,
                "password": "PaybillTestAdminPassword2026!",
            },
            follow_redirects=True,
        )
        token, dashboard = self.csrf_token(client, "/admin")
        self.assertIn(b"Ads &amp; Local Sponsors", dashboard)
        self.assertIn(b"Advertise Your Ol Kalou Shop Here", dashboard)

        self.assertEqual(
            client.post(
                "/admin/sponsors",
                data={
                    "business_name": "Missing token",
                    "tagline": "This request must be CSRF protected.",
                    "whatsapp_url": "https://wa.me/254712345678",
                    "placement": "home_middle",
                },
            ).status_code,
            400,
        )
        invalid = client.post(
            "/admin/sponsors",
            data={
                "csrf_token": token,
                "business_name": "Unsafe link sponsor",
                "tagline": "An invalid destination must be rejected.",
                "whatsapp_url": "javascript:alert(1)",
                "placement": "home_middle",
            },
        )
        self.assertEqual(invalid.status_code, 302)
        with app.app_context():
            self.assertIsNone(
                SponsorAd.query.filter_by(business_name="Unsafe link sponsor").first()
            )

        created = client.post(
            "/admin/sponsors",
            data={
                "csrf_token": token,
                "business_name": "Town Hardware",
                "tagline": "Mabati and plumbing supplies in Ol Kalou Town.",
                "phone": "0712345678",
                "placement": "directory_top",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Sponsor banner for Town Hardware added", created.data)
        with app.app_context():
            sponsor = SponsorAd.query.filter_by(business_name="Town Hardware").one()
            sponsor_id = sponsor.id
            self.assertTrue(sponsor.whatsapp_url.startswith("https://wa.me/254712345678"))

        token, _ = self.csrf_token(client, "/admin")
        toggled = client.post(
            f"/admin/sponsors/{sponsor_id}/toggle",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn(b"Town Hardware sponsor banner paused", toggled.data)
        self.assertEqual(client.get(f"/ad-click/{sponsor_id}").status_code, 404)
        token, _ = self.csrf_token(client, "/admin")
        deleted = client.post(
            f"/admin/sponsors/{sponsor_id}/delete",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn(b"Town Hardware sponsor banner deleted", deleted.data)

    def test_ad_network_settings_render_head_script_and_slots(self):
        original = {
            key: app.config[key]
            for key in ("ADSENSE_CLIENT_ID", "ADSENSE_SLOT_ID", "CUSTOM_AD_SCRIPT")
        }
        client = app.test_client()
        try:
            app.config.update(
                ADSENSE_CLIENT_ID="ca-pub-1234567890123456",
                ADSENSE_SLOT_ID="1234567890",
                CUSTOM_AD_SCRIPT="",
            )
            adsense_page = client.get("/")
            self.assertIn(b"pagead2.googlesyndication.com", adsense_page.data)
            self.assertIn(b'data-ad-slot="1234567890"', adsense_page.data)

            app.config.update(
                ADSENSE_CLIENT_ID="",
                ADSENSE_SLOT_ID="",
                CUSTOM_AD_SCRIPT='<script id="configured-ad-provider"></script>',
            )
            custom_script_page = client.get("/track")
            self.assertIn(b'id="configured-ad-provider"', custom_script_page.data)
            self.assertIn(b'data-ad-placement="track_middle"', custom_script_page.data)
        finally:
            app.config.update(original)

    def test_security_headers_and_auth_submission_rate_limits(self):
        limiter.enabled = True
        limiter.reset()
        try:
            admin_client = app.test_client()
            admin_client.environ_base["REMOTE_ADDR"] = "192.0.2.101"
            token, _ = self.csrf_token(admin_client, "/admin")
            for attempt in range(5):
                response = admin_client.post(
                    "/admin",
                    data={"csrf_token": token, "password": f"incorrect-{attempt}"},
                )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    response.headers["X-Content-Type-Options"], "nosniff"
                )
                self.assertEqual(response.headers["X-Frame-Options"], "DENY")
                self.assertEqual(
                    response.headers["Referrer-Policy"],
                    "strict-origin-when-cross-origin",
                )
            self.assertEqual(
                admin_client.post(
                    "/admin",
                    data={"csrf_token": token, "password": "another-wrong-password"},
                ).status_code,
                429,
            )

            fundi_client = app.test_client()
            fundi_client.environ_base["REMOTE_ADDR"] = "192.0.2.102"
            token, _ = self.csrf_token(fundi_client, "/fundis")
            for _ in range(10):
                self.assertEqual(
                    fundi_client.post(
                        "/fundis",
                        data={
                            "csrf_token": token,
                            "action": "login",
                            "phone": "0700000000",
                            "pin": "9999",
                        },
                    ).status_code,
                    302,
                )
            self.assertEqual(
                fundi_client.post(
                    "/fundis",
                    data={
                        "csrf_token": token,
                        "action": "login",
                        "phone": "0700000000",
                        "pin": "9999",
                    },
                ).status_code,
                429,
            )

            booking_client = app.test_client()
            booking_client.environ_base["REMOTE_ADDR"] = "192.0.2.103"
            token, _ = self.csrf_token(booking_client, "/")
            booking_data = {
                "csrf_token": token,
                "category": "Plumbing & Pipe Fitting",
                "sub_service": "Pipe Repairs & Leaks",
                "area": "Rurii",
                "urgency": "Today",
                "description": "A pipe is leaking and needs a local repair.",
                "name": "Wanjiku Njeri",
                "phone": "0712345678",
            }
            for _ in range(10):
                self.assertEqual(booking_client.post("/book", data=booking_data).status_code, 302)
            self.assertEqual(booking_client.post("/book", data=booking_data).status_code, 429)

            callback_client = app.test_client()
            callback_client.environ_base["REMOTE_ADDR"] = "192.0.2.104"
            token, _ = self.csrf_token(callback_client, "/")
            callback_data = {
                "csrf_token": token,
                "name": "Wanjiku Njeri",
                "phone": "0712345678",
                "interest": "Need an Artisan",
                "ward": "Rurii",
                "utm_source": "direct",
            }
            for _ in range(10):
                self.assertEqual(
                    callback_client.post("/marketing-lead", data=callback_data).status_code,
                    302,
                )
            self.assertEqual(
                callback_client.post("/marketing-lead", data=callback_data).status_code,
                429,
            )
        finally:
            limiter.enabled = False
            limiter.reset()

    def test_local_seo_routes_sitemap_and_trade_landing_pages(self):
        client = app.test_client()
        self.assertEqual(app.config["PUBLIC_SITE_URL"], "https://kazipro.elysee.co.ke")
        homepage = client.get("/")
        self.assertIn(
            b'<meta name="google-site-verification" content="Dqy_bLd05YLoVEz-P7m29TdbOZqxJZtIxXHviqWp3T4">',
            homepage.data,
        )
        self.assertIn(b"Browse Artisans", homepage.data)
        self.assertIn(b"Certified VTC &amp; Site-Trained Artisans in Ol Kalou &amp; Nyandarua", homepage.data)
        self.assertIn(b'id="kenya-locations"', homepage.data)
        self.assertEqual(app.config["GOOGLE_REVIEW_URL"], "#reviews")
        self.assertEqual(homepage.data.count(b"data-use-my-location"), 2)
        app_script_response = client.get("/static/app.js")
        app_script = app_script_response.get_data(as_text=True)
        app_script_response.close()
        self.assertIn("nominatim.openstreetmap.org/reverse", app_script)
        self.assertIn("error.PERMISSION_DENIED", app_script)
        for area in (
            "Ol Kalou Town", "Rurii", "Passenga", "Gichungo", "Captain",
            "Kaimbaga", "Mirangine", "Engineer", "Nyahururu",
        ):
            self.assertIn(f'value="{area}"'.encode(), homepage.data)

        robots = client.get("/robots.txt")
        self.assertEqual(robots.status_code, 200)
        self.assertIn(b"User-agent: *\nAllow: /", robots.data)
        self.assertIn(
            b"Sitemap: https://kazipro.elysee.co.ke/sitemap.xml",
            robots.data,
        )

        sitemap = client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        root = ET.fromstring(sitemap.data)
        namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        sitemap_urls = {
            entry.findtext("sm:loc", namespaces=namespace)
            for entry in root.findall("sm:url", namespace)
        }
        expected_urls = {
            "https://kazipro.elysee.co.ke/",
            "https://kazipro.elysee.co.ke/directory",
            "https://kazipro.elysee.co.ke/track",
            "https://kazipro.elysee.co.ke/promo",
            "https://kazipro.elysee.co.ke/poster",
            "https://kazipro.elysee.co.ke/privacy",
            "https://kazipro.elysee.co.ke/sitemap",
        }
        expected_urls.update(
            f"https://kazipro.elysee.co.ke/services/{slug}"
            for slug in TRADE_BY_SLUG
        )
        self.assertTrue(expected_urls.issubset(sitemap_urls))
        self.assertEqual(
            sum("/services/" in url for url in sitemap_urls),
            11,
        )

        html_sitemap = client.get("/sitemap")
        self.assertEqual(html_sitemap.status_code, 200)
        for trade in TRADE_BY_SLUG.values():
            self.assertIn(escape(trade).encode(), html_sitemap.data)
        for area in (
            "Ol Kalou Town", "Rurii", "Passenga", "Gichungo", "Captain",
            "Kaimbaga", "Mirangine", "Engineer", "Nyahururu",
        ):
            self.assertIn(area.encode(), html_sitemap.data)

        route_paths = ["/", "/directory", "/track", "/promo", "/sitemap"] + [
            f"/services/{slug}" for slug in TRADE_BY_SLUG
        ]
        titles = set()
        for path in route_paths:
            response = client.get(path)
            self.assertEqual(response.status_code, 200, path)
            title_match = re.search(rb"<title>(.*?)</title>", response.data, re.S)
            description_match = re.search(
                rb'<meta name="description" content="([^"]*)"', response.data
            )
            canonical_match = re.search(
                rb'<link rel="canonical" href="([^"]*)"', response.data
            )
            schema_match = re.search(
                rb'<script type="application/ld\+json">(.*?)</script>',
                response.data,
                re.S,
            )
            self.assertIsNotNone(title_match, path)
            self.assertIsNotNone(description_match, path)
            self.assertIsNotNone(canonical_match, path)
            self.assertIsNotNone(schema_match, path)
            title = unescape(title_match.group(1).decode())
            description = unescape(description_match.group(1).decode())
            canonical = unescape(canonical_match.group(1).decode())
            self.assertNotIn(title, titles, f"Duplicate title on {path}")
            titles.add(title)
            self.assertGreaterEqual(len(description), 140, path)
            self.assertLessEqual(len(description), 155, path)
            self.assertIn("Ol Kalou", description, path)
            expected_canonical = (
                "https://kazipro.elysee.co.ke/"
                if path == "/"
                else f"https://kazipro.elysee.co.ke{path}"
            )
            self.assertEqual(canonical, expected_canonical)
            schema = json.loads(schema_match.group(1))
            self.assertEqual(schema["@context"], "https://schema.org")
            schema_types = {item["@type"] for item in schema["@graph"]}
            self.assertTrue({"LocalBusiness", "Service"}.issubset(schema_types))
            service_schema = next(
                item for item in schema["@graph"] if item["@type"] == "Service"
            )
            self.assertEqual(service_schema["description"], description)
            self.assertEqual(service_schema["url"], canonical)

    def test_customer_reviews_require_approval_and_publish_aggregate_data(self):
        client = app.test_client()
        token, _ = self.csrf_token(client, "/")
        submitted = client.post(
            "/reviews",
            data={
                "csrf_token": token,
                "reviewer_name": "Amina Wanjiku",
                "ward": "Passenga",
                "trade_name": "Plumbing & Pipe Fitting",
                "rating": "5",
                "comment": "The artisan repaired our water line and explained the work clearly.",
            },
            follow_redirects=True,
        )
        self.assertEqual(submitted.status_code, 200)
        self.assertIn(b"will appear after admin approval", submitted.data)
        with app.app_context():
            review = CustomerReview.query.filter_by(reviewer_name="Amina Wanjiku").one()
            review_id = review.id
            self.assertFalse(review.is_approved)
            self.assertFalse(review.is_sample)

        homepage = client.get("/")
        self.assertNotIn(b"The artisan repaired our water line", homepage.data)
        schema_match = re.search(
            rb'<script type="application/ld\+json">(.*?)</script>',
            homepage.data,
            re.S,
        )
        business_schema = next(
            item
            for item in json.loads(schema_match.group(1))["@graph"]
            if item["@type"] == "LocalBusiness"
        )
        self.assertNotIn("aggregateRating", business_schema)

        token, _ = self.csrf_token(client, "/admin")
        login = client.post(
            "/admin",
            data={"csrf_token": token, "password": "PaybillTestAdminPassword2026!"},
            follow_redirects=True,
        )
        self.assertEqual(login.status_code, 200)
        admin_page = client.get("/admin")
        self.assertIn(b"Customer Reviews Approval", admin_page.data)
        self.assertIn(b"Sample copy", admin_page.data)
        token = (
            re.search(rb'name="csrf_token" value="([^"]+)"', admin_page.data)
            .group(1)
            .decode()
        )
        approved = client.post(
            f"/admin/reviews/{review_id}/approve",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(approved.status_code, 200)
        self.assertIn(b"Customer review approved", approved.data)

        homepage = client.get("/")
        self.assertIn(b"The artisan repaired our water line", homepage.data)
        schema_match = re.search(
            rb'<script type="application/ld\+json">(.*?)</script>',
            homepage.data,
            re.S,
        )
        business_schema = next(
            item
            for item in json.loads(schema_match.group(1))["@graph"]
            if item["@type"] == "LocalBusiness"
        )
        self.assertEqual(business_schema["aggregateRating"]["reviewCount"], 1)
        self.assertEqual(business_schema["aggregateRating"]["ratingValue"], 5.0)
        self.assertEqual(
            business_schema["review"][0]["reviewBody"],
            "The artisan repaired our water line and explained the work clearly.",
        )

        trade = "Plumbing & Pipe Fitting"
        trade_slug = next(slug for slug, value in TRADE_BY_SLUG.items() if value == trade)
        landing = client.get(f"/services/{trade_slug}")
        self.assertIn(
            b"Plumbing &amp; Pipe Fitting artisans in Ol Kalou &amp; Nyandarua",
            landing.data,
        )
        self.assertIn(
            b'href="/?category=Plumbing+%26+Pipe+Fitting#booking-form"',
            landing.data,
        )
        self.assertEqual(client.get("/services/not-a-real-trade").status_code, 404)

    def test_printable_poster_renders_all_trades_and_qr_target(self):
        response = app.test_client().get("/poster")
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"NEED A TRUSTED ARTISAN IN OL KALOU &amp; NYANDARUA?",
            response.data,
        )
        self.assertIn(b"SCAN TO BOOK", response.data)
        self.assertIn(
            b'data-qr-url="https://kazipro.elysee.co.ke/get-help?utm_source=poster_qr"',
            response.data,
        )
        self.assertIn(b"Full A4 Wall Poster", response.data)
        self.assertIn(b"4-per-Page Counter &amp; Boda Stickers", response.data)
        self.assertEqual(response.data.count(b'class="poster-sticker"'), 4)
        self.assertIn(
            b"UNATAFUTA FUNDI OL KALOU &amp; NYANDARUA?",
            response.data,
        )
        self.assertIn(b"Piga/WhatsApp", response.data)
        self.assertIn(
            b"Plumber \xc2\xb7 Solar \xc2\xb7 Welder \xc2\xb7 Mechanic \xc2\xb7 Carpenter \xc2\xb7 Tailor",
            response.data,
        )
        self.assertIn(b"Print / Save as PDF", response.data)
        self.assertIn(b'<script src="/static/poster-qr.js?v=18" defer></script>', response.data)
        for trade in (
            "Building &amp; Construction Technology",
            "Plumbing &amp; Pipe Fitting",
            "Electrical &amp; Solar Installation",
            "Metalwork, Welding &amp; Fabrication",
            "Carpentry &amp; Joinery",
            "Motor Vehicle &amp; Motorcycle Mechanics",
            "Fashion Design &amp; Garment Making",
            "Hairdressing &amp; Beauty Therapy",
            "Catering, Bakery &amp; Hospitality",
            "ICT, Electronics &amp; Phone Repair",
            "Agribusiness &amp; Farm Support",
        ):
            self.assertIn(trade.encode(), response.data)


if __name__ == "__main__":
    unittest.main()
