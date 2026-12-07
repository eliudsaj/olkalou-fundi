import csv
import difflib
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import subprocess
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

import requests
from dotenv import load_dotenv
from flask import (
    Flask,
    Request as FlaskRequest,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect, generate_csrf
from sqlalchemy import event, func, inspect, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import selectinload
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)
_admin_notification_executor = ThreadPoolExecutor(
    max_workers=2,
    thread_name_prefix="kazipro-admin-whatsapp",
)

PROMO_CONVERSION_MAX_BYTES = 50 * 1024 * 1024
PROMO_CONVERSION_REQUEST_BYTES = PROMO_CONVERSION_MAX_BYTES + 1024 * 1024


class KaziProRequest(FlaskRequest):
    @property
    def max_content_length(self):
        if self.endpoint == "convert_promo_mp4":
            return PROMO_CONVERSION_REQUEST_BYTES
        return current_app.config.get("MAX_CONTENT_LENGTH")


_PSYCOPG_QUERY_PARAMETERS = frozenset(
    {
        "application_name",
        "channel_binding",
        "client_encoding",
        "connect_timeout",
        "dbname",
        "fallback_application_name",
        "gssencmode",
        "gsslib",
        "host",
        "hostaddr",
        "keepalives",
        "keepalives_count",
        "keepalives_idle",
        "keepalives_interval",
        "krbsrvname",
        "load_balance_hosts",
        "options",
        "passfile",
        "password",
        "port",
        "require_auth",
        "service",
        "sslcert",
        "sslcertmode",
        "sslcompression",
        "sslcrl",
        "sslcrldir",
        "sslkey",
        "sslmode",
        "sslnegotiation",
        "sslpassword",
        "sslrootcert",
        "ssl_max_protocol_version",
        "ssl_min_protocol_version",
        "target_session_attrs",
        "tcp_user_timeout",
        "user",
    }
)


def normalize_database_url(database_url):
    parsed = urlsplit(database_url)
    if parsed.scheme not in {
        "postgres",
        "postgresql",
        "postgresql+psycopg",
        "postgresql+psycopg2",
    }:
        return database_url

    query = urlencode(
        [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key in _PSYCOPG_QUERY_PARAMETERS
        ]
    )
    return urlunsplit(
        (
            "postgresql+psycopg",
            parsed.netloc,
            parsed.path,
            query,
            parsed.fragment,
        )
    )


def format_kenyan_whatsapp_phone(phone):
    digits = re.sub(r"\D", "", phone or "")
    if re.fullmatch(r"(?:07|01)\d{8}", digits):
        return f"254{digits[1:]}"
    if re.fullmatch(r"254[17]\d{8}", digits):
        return digits
    return ""


def build_whatsapp_url(phone, message):
    destination = format_kenyan_whatsapp_phone(phone) if phone else ""
    if phone and not destination:
        return ""
    recipient = f"/{destination}" if destination else "/"
    return f"https://wa.me{recipient}?{urlencode({'text': message})}"


def wants_json_response():
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.accept_mimetypes.best == "application/json"
    )


def _send_admin_whatsapp(phone, message_text, callmebot_api_key, admin_webhook_url):
    try:
        if callmebot_api_key:
            response = requests.get(
                "https://api.callmebot.com/whatsapp.php",
                params={
                    "phone": phone,
                    "text": message_text,
                    "apikey": callmebot_api_key,
                },
                timeout=4,
                allow_redirects=False,
            )
        elif admin_webhook_url:
            webhook = urlsplit(admin_webhook_url)
            if webhook.scheme != "https" or not webhook.netloc:
                logger.error("ADMIN_WEBHOOK_URL must be an HTTPS URL.")
                return False
            response = requests.post(
                admin_webhook_url,
                json={"phone": phone, "message": message_text},
                timeout=4,
                allow_redirects=False,
            )
        else:
            return False
        response.raise_for_status()
        if response.is_redirect:
            logger.error("Admin WhatsApp notification endpoint returned a redirect.")
            return False
        return True
    except requests.RequestException as error:
        logger.warning(
            "Could not deliver the asynchronous admin WhatsApp notification (%s).",
            type(error).__name__,
        )
        return False


def notify_admin_whatsapp(message_text):
    phone = format_kenyan_whatsapp_phone(app.config["ADMIN_WHATSAPP_PHONE"])
    if not phone or not (
        app.config["CALLMEBOT_API_KEY"] or app.config["ADMIN_WEBHOOK_URL"]
    ):
        return
    try:
        _admin_notification_executor.submit(
            _send_admin_whatsapp,
            phone,
            message_text,
            app.config["CALLMEBOT_API_KEY"],
            app.config["ADMIN_WEBHOOK_URL"],
        )
    except RuntimeError:
        logger.exception("Could not enqueue the admin WhatsApp notification.")


def _send_whatsapp_bot_notification(webhook_url, secret, payload):
    try:
        endpoint = urlsplit(webhook_url)
    except ValueError:
        logger.error("WHATSAPP_BOT_WEBHOOK_URL is malformed.")
        return False
    if endpoint.scheme not in {"http", "https"} or not endpoint.netloc:
        logger.error("WHATSAPP_BOT_WEBHOOK_URL must be an HTTP or HTTPS URL.")
        return False

    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    try:
        response = requests.post(
            webhook_url,
            json=payload,
            headers=headers,
            timeout=5,
            allow_redirects=False,
        )
        if response.is_redirect:
            logger.warning(
                "WhatsApp bot webhook returned a redirect for event %s.",
                payload["event"],
            )
            return False
        response.raise_for_status()
    except requests.RequestException as error:
        logger.warning(
            "WhatsApp bot webhook failed for event %s (%s).",
            payload["event"],
            type(error).__name__,
        )
        return False

    logger.info(
        "WhatsApp bot webhook delivered event=%s recipient=***%s.",
        payload["event"],
        payload["phone"][-4:],
    )
    return True


def dispatch_whatsapp_bot_notification(
    event, phone, recipient_name, message, extra=None
):
    webhook_url = app.config["WHATSAPP_BOT_WEBHOOK_URL"]
    if not webhook_url:
        return False

    normalized_phone = format_kenyan_whatsapp_phone(phone)
    if not normalized_phone:
        logger.warning(
            "Skipping WhatsApp bot event %s because the recipient phone is invalid.",
            event,
        )
        return False

    payload = {
        "event": event,
        "phone": normalized_phone,
        "recipient_name": recipient_name or "",
        "message": message,
        "data": extra or {},
    }
    try:
        threading.Thread(
            target=_send_whatsapp_bot_notification,
            args=(webhook_url, app.config["WHATSAPP_BOT_SECRET"], payload),
            daemon=True,
        ).start()
    except RuntimeError:
        logger.exception("Could not start WhatsApp bot notification thread.")
        return False
    return True


def artisan_verified_bot_message(fundi):
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    name = fundi.fundi_name or "artisan"
    trades = ", ".join(fundi.trades) or "your trade"
    return (
        f"Habari {name}! 🎉 Your KaziPro profile is now VERIFIED for {trades} "
        f"in Ol Kalou & Nyandarua with free trial credits ready. Log in to view "
        f"& unlock customer jobs 👉 {site_url}/fundis"
    )


def dispatch_new_job_lead_notifications(lead):
    if not app.config["WHATSAPP_BOT_WEBHOOK_URL"]:
        return
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    tracking_code = lead.tracking_code or lead.reference
    artisan_message = (
        f"🔔 New KaziPro job lead: {lead.category} ({lead.sub_service}) in "
        f"{lead.area}, {lead.urgency}. Ref: {tracking_code}. Log in to view and "
        f"unlock the customer contact 👉 {site_url}/fundis"
    )
    for fundi in Fundi.query.filter_by(verified=True).all():
        if lead.category not in fundi.trades:
            continue
        dispatch_whatsapp_bot_notification(
            "new_job_lead",
            fundi.phone,
            fundi.fundi_name,
            artisan_message,
            {
                "lead_id": lead.id,
                "reference": lead.reference,
                "tracking_code": tracking_code,
                "trade": lead.category,
                "area": lead.area,
                "urgency": lead.urgency,
            },
        )

    admin_message = (
        f"New KaziPro job lead: {lead.category} ({lead.sub_service}) in "
        f"{lead.area}, {lead.urgency}. Customer: {lead.customer_name} · "
        f"{lead.customer_phone}. Ref: {tracking_code}. Review: {site_url}/admin"
    )
    dispatch_whatsapp_bot_notification(
        "new_job_lead",
        app.config["ADMIN_WHATSAPP_PHONE"],
        "KaziPro Admin",
        admin_message,
        {
            "lead_id": lead.id,
            "reference": lead.reference,
            "tracking_code": tracking_code,
            "trade": lead.category,
            "area": lead.area,
            "urgency": lead.urgency,
            "customer_name": lead.customer_name,
            "customer_phone": lead.customer_phone,
        },
    )


def dispatch_job_created_notifications(lead):
    if not app.config["WHATSAPP_BOT_WEBHOOK_URL"]:
        return
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    tracking_code = lead.tracking_code or lead.reference
    customer_message = (
        f"Habari {lead.customer_name}! Your {lead.category} request in {lead.area} "
        f"is confirmed. Ref: {tracking_code}. Track it here: {site_url}/track"
    )
    dispatch_whatsapp_bot_notification(
        "job_created",
        lead.customer_phone,
        lead.customer_name,
        customer_message,
        {
            "lead_id": lead.id,
            "reference": lead.reference,
            "tracking_code": tracking_code,
            "trade": lead.category,
            "area": lead.area,
        },
    )
    dispatch_new_job_lead_notifications(lead)


def dispatch_job_unlocked_notification(lead, fundi):
    tracking_code = lead.tracking_code or lead.reference
    message = (
        f"Habari {lead.customer_name}! Verified artisan "
        f"{fundi.fundi_name or 'a KaziPro artisan'} has accepted your "
        f"{lead.category} job (Ref: {tracking_code}) and will contact you shortly."
    )
    dispatch_whatsapp_bot_notification(
        "job_unlocked",
        lead.customer_phone,
        lead.customer_name,
        message,
        {
            "lead_id": lead.id,
            "reference": lead.reference,
            "tracking_code": tracking_code,
            "trade": lead.category,
            "artisan_name": fundi.fundi_name or "",
        },
    )


app = Flask(__name__)
app.request_class = KaziProRequest
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-key-change-in-prod")
database_url = os.getenv("DATABASE_URL", "sqlite:///olkalou.db")
if database_url.startswith("sqlite:///") and not database_url.startswith("sqlite:////"):
    database_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), database_url.removeprefix("sqlite:///")
    )
    database_url = f"sqlite:///{database_path}"
app.config["SQLALCHEMY_DATABASE_URI"] = normalize_database_url(database_url)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
}
app.config["DEV_MODE"] = os.getenv("DEV_MODE", "false").strip().lower() == "true"
app.config["DEMO_MODE"] = os.getenv("DEMO_MODE", "false").strip().lower() == "true"
app.config["INTASEND_TEST_MODE"] = (
    os.getenv(
        "INTASEND_TEST_MODE", "true" if app.config["DEMO_MODE"] else "false"
    ).strip().lower()
    == "true"
)
app.config["ALLOW_ADMIN_ACTIONS"] = (
    os.getenv("ALLOW_ADMIN_ACTIONS", "false").strip().lower() == "true"
)
app.config["ADMIN_PASSWORD"] = os.getenv("ADMIN_PASSWORD", "admin1234")
configured_admin_whatsapp_phone = (
    os.getenv("ADMIN_WHATSAPP_PHONE", "").strip() or "254729576473"
)
app.config["ADMIN_WHATSAPP_PHONE"] = (
    format_kenyan_whatsapp_phone(configured_admin_whatsapp_phone)
    or re.sub(r"[\s+]", "", configured_admin_whatsapp_phone)
)
app.config["CALLMEBOT_API_KEY"] = os.getenv("CALLMEBOT_API_KEY", "").strip()
app.config["ADMIN_WEBHOOK_URL"] = os.getenv("ADMIN_WEBHOOK_URL", "").strip()
app.config["WHATSAPP_BOT_WEBHOOK_URL"] = os.getenv(
    "WHATSAPP_BOT_WEBHOOK_URL", ""
).strip()
app.config["WHATSAPP_BOT_SECRET"] = os.getenv("WHATSAPP_BOT_SECRET", "").strip()
if app.config["ADMIN_WHATSAPP_PHONE"] and not format_kenyan_whatsapp_phone(
    app.config["ADMIN_WHATSAPP_PHONE"]
):
    logger.warning("ADMIN_WHATSAPP_PHONE is not a valid Kenyan mobile number.")
app.config["INTASEND_PUBLISHABLE_KEY"] = os.getenv("INTASEND_PUBLISHABLE_KEY", "")
app.config["INTASEND_SECRET_KEY"] = os.getenv("INTASEND_SECRET_KEY", "")
app.config["BASE_URL"] = os.getenv(
    "BASE_URL", "https://kazipro.elysee.co.ke"
).rstrip("/")
app.config["PUBLIC_SITE_URL"] = os.getenv(
    "PUBLIC_SITE_URL", "https://kazipro.elysee.co.ke"
).rstrip("/")
app.config["TRAINING_GOOGLE_FORM_EMBED_URL"] = os.getenv(
    "TRAINING_GOOGLE_FORM_EMBED_URL", ""
).strip()
app.config["TRAINING_WHATSAPP_GROUP_URL"] = os.getenv(
    "TRAINING_WHATSAPP_GROUP_URL", ""
).strip()
app.config["TRAINING_INTASEND_PAYMENT_URL"] = os.getenv(
    "TRAINING_INTASEND_PAYMENT_URL", ""
).strip()
google_review_url = os.getenv("GOOGLE_REVIEW_URL", "#reviews").strip() or "#reviews"
google_review_parts = urlsplit(google_review_url)
app.config["GOOGLE_REVIEW_URL"] = (
    google_review_url
    if google_review_url == "#reviews"
    or (google_review_parts.scheme == "https" and google_review_parts.netloc)
    else "#reviews"
)
adsense_client_id = os.getenv("ADSENSE_CLIENT_ID", "").strip()
app.config["ADSENSE_CLIENT_ID"] = (
    adsense_client_id if re.fullmatch(r"ca-pub-\d+", adsense_client_id) else ""
)
adsense_slot_id = os.getenv("ADSENSE_SLOT_ID", "").strip()
app.config["ADSENSE_SLOT_ID"] = (
    adsense_slot_id if adsense_slot_id.isdigit() else ""
)
app.config["CUSTOM_AD_SCRIPT"] = os.getenv("CUSTOM_AD_SCRIPT", "").strip()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = app.config["BASE_URL"].startswith("https://")
app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024
app.config["RATELIMIT_STORAGE_URI"] = os.getenv(
    "RATELIMIT_STORAGE_URI", "memory://"
)
app.config["RATELIMIT_HEADERS_ENABLED"] = True

if not app.config["DEV_MODE"]:
    if len(app.config["SECRET_KEY"]) < 32 or app.config["SECRET_KEY"].startswith(
        ("dev-", "replace-with-")
    ):
        raise RuntimeError("Set a unique SECRET_KEY of at least 32 characters before production.")
    if len(app.config["ADMIN_PASSWORD"]) < 12 or app.config["ADMIN_PASSWORD"].startswith(
        ("admin1234", "replace-with-")
    ):
        raise RuntimeError("Set a unique ADMIN_PASSWORD of at least 12 characters before production.")


def flash_with_whatsapp(
    text,
    phone,
    whatsapp_message,
    button_label,
    notification_title="",
    notification_body="",
):
    whatsapp_url = build_whatsapp_url(phone, whatsapp_message)
    if not whatsapp_url:
        flash(text, "success")
        return
    flash(
        {
            "text": text,
            "whatsapp_url": whatsapp_url,
            "button_label": button_label,
            "notification_title": notification_title,
            "notification_body": notification_body,
        },
        "success",
    )


def tracking_whatsapp_url(lead):
    message = (
        f"Hi! Saving my KaziPro request details. Tracking code: {lead.tracking_code}. "
        f"Service: {lead.category} · {lead.area}. Track anytime: "
        f"{app.config['PUBLIC_SITE_URL']}/track"
    )
    return build_whatsapp_url(None, message)


db = SQLAlchemy(app)
csrf = CSRFProtect(app)
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    storage_uri=app.config["RATELIMIT_STORAGE_URI"],
)


@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

CATEGORY_CATALOG = [
    {
        "name": "Building & Construction Technology",
        "tagline": "Build it strong. Finish it right.",
        "sub_services": ["Masonry & Stone Work", "Plastering & Tiling", "Concrete Works", "House Renovations", "Fencing"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M7 22 24 8l17 14v18H7zM18 40V27h12v13M7 22h34M14 17h1m17 0h1"/></svg>',
    },
    {
        "name": "Plumbing & Pipe Fitting",
        "tagline": "Leaks, tanks, pumps — sorted.",
        "sub_services": ["Pipe Repairs & Leaks", "Water Tank & Gutter Installation", "Borehole/Pump Piping", "Bathroom/Toilet Fittings", "Drainage"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M24 5s-13 15-13 25a13 13 0 0 0 26 0C37 20 24 5 24 5Z"/><path d="M18 31a7 7 0 0 0 7 6"/></svg>',
    },
    {
        "name": "Electrical & Solar Installation",
        "tagline": "Power and light, safely installed.",
        "sub_services": ["Domestic House Wiring", "Meter Box & Fault Troubleshooting", "Solar Panel & Inverter Setup", "Security Lights"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="m27 5-17 23h12l-1 15 17-24H26l1-14Z"/></svg>',
    },
    {
        "name": "Metalwork, Welding & Fabrication",
        "tagline": "Made to measure. Made to last.",
        "sub_services": ["Metallic Gates & Doors", "Window Grilles", "Water Tank Stands", "Greenhouse Frames", "General Welding"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="m30 7 11 11-7 7-11-11 7-7ZM8 40l18-18M10 8l7 2 3 7-5 5-7-3-2-7 4-4ZM27 26l7 7-8 8-7-7 8-8Z"/></svg>',
    },
    {
        "name": "Carpentry & Joinery",
        "tagline": "Thoughtful woodwork for your home.",
        "sub_services": ["Roofing Trusses", "Wooden Doors & Frames", "Wardrobes & Kitchen Cabinets", "Custom Furniture Repair"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M9 7h30v34H9zM15 7v34M15 13h24M15 34h24M32 23h1"/></svg>',
    },
    {
        "name": "Motor Vehicle & Motorcycle Mechanics",
        "tagline": "Keep your wheels moving.",
        "sub_services": ["Car Engine & Brake Servicing", "Auto Electrical & Battery", "Boda Boda / Motorcycle Repair", "Panel Beating & Spray Painting"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="m7 29 4-12h25l5 12v9h-5v-5H12v5H7zM11 27h27M15 17l3-6h13l4 6M14 29h1m18 0h1"/></svg>',
    },
    {
        "name": "Fashion Design & Garment Making",
        "tagline": "Custom fits for every occasion.",
        "sub_services": ["Custom Tailoring & Suits", "School Uniforms", "Kitenge/Event Wear", "Clothes Alterations & Zip Repair"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M10 8a5 5 0 1 0 0 10 5 5 0 0 0 0-10Zm28 22a5 5 0 1 0 0 10 5 5 0 0 0 0-10ZM14 17l20 14M13 18l-5 22m26-10 6-7"/></svg>',
    },
    {
        "name": "Hairdressing & Beauty Therapy",
        "tagline": "Feel fresh. Look your best.",
        "sub_services": ["Salon Braiding & Weaving", "Barber / Kinyozi Services", "Bridal/Event Makeup", "Manicure & Pedicure"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M24 5 27 17l11-7-7 11 12 3-12 3 7 11-11-7-3 12-3-12-11 7 7-11-12-3 12-3-7-11 11 7z"/></svg>',
    },
    {
        "name": "Catering, Bakery & Hospitality",
        "tagline": "Good food. Beautiful gatherings.",
        "sub_services": ["Event Catering & Cooking", "Custom Cakes & Pastries", "Tent & Chair Setup"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M8 23h32v18H8zM8 23a8 8 0 0 1 16 0 8 8 0 0 1 16 0M24 9v5m-8-7 2 5m14-5-2 5M15 31h1m8 0h1m8 0h1"/></svg>',
    },
    {
        "name": "ICT, Electronics & Phone Repair",
        "tagline": "Devices fixed. Connections restored.",
        "sub_services": ["Smartphone Screen & Charging Port Repair", "TV/Radio/Appliance Repair", "Computer Maintenance & Software", "Wi-Fi/CCTV Setup"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><rect x="13" y="5" width="22" height="38" rx="4"/><path d="M20 10h8m-7 27h6"/></svg>',
    },
    {
        "name": "Agribusiness & Farm Support",
        "tagline": "Practical solutions for local farms.",
        "sub_services": ["Greenhouse & Drip Irrigation Setup", "Zero-Grazing Unit Construction", "Tractor/Farm Machinery Repair"],
        "icon": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M39 7C21 7 10 15 10 29a12 12 0 0 0 12 12C36 41 41 25 39 7Z"/><path d="M9 42c7-12 15-19 27-27M19 30l-1-9m8 2 8-1"/></svg>',
    },
]
CATEGORIES = [category["name"] for category in CATEGORY_CATALOG]
TRAINING_BACKGROUNDS = (
    "VTC Graduate / NITA Certified",
    "On-Site / Apprenticeship Trained",
    "Both VTC & Site Experience",
)
CATEGORY_BY_NAME = {category["name"]: category for category in CATEGORY_CATALOG}
TRADE_BY_SLUG = {
    re.sub(r"[^a-z0-9]+", "-", category.lower()).strip("-"): category
    for category in CATEGORIES
}
TRADE_SEO_LABELS = {
    "Building & Construction Technology": "building and construction",
    "Plumbing & Pipe Fitting": "plumbing and pipe fitting",
    "Electrical & Solar Installation": "electrical and solar installation",
    "Metalwork, Welding & Fabrication": "welding and metal fabrication",
    "Carpentry & Joinery": "carpentry and joinery",
    "Motor Vehicle & Motorcycle Mechanics": "vehicle and motorcycle repair",
    "Fashion Design & Garment Making": "fashion design and garment making",
    "Hairdressing & Beauty Therapy": "hairdressing and beauty",
    "Catering, Bakery & Hospitality": "catering, bakery and hospitality",
    "ICT, Electronics & Phone Repair": "ICT, electronics and phone repair",
    "Agribusiness & Farm Support": "agribusiness and farm support",
}
LOCAL_SERVICE_ZONES = [
    "Ol Kalou Town",
    "Rurii",
    "Passenga",
    "Gichungo",
    "Captain",
    "Kaimbaga",
    "Mirangine",
    "Engineer",
]
SERVICE_ZONES = LOCAL_SERVICE_ZONES + ["Nyahururu"]
SEO_PAGE_META = {
    "home": (
        "Certified VTC & Site-Trained Artisans in Ol Kalou & Nyandarua | KaziPro",
        "Certified VTC & site-trained artisans in Ol Kalou & Nyandarua: Ol Kalou Town, Rurii, Passenga, Gichungo, Captain, Kaimbaga, Mirangine, Engineer, Nyahururu.",
    ),
    "directory": (
        "Browse Certified VTC & Site-Trained Artisans | KaziPro",
        "Browse verified VTC and site-trained artisans in Ol Kalou & Nyandarua: Rurii, Passenga, Gichungo, Captain, Kaimbaga, Mirangine, Engineer & Nyahururu.",
    ),
    "track": (
        "Track Your Artisan Request in Ol Kalou & Nyandarua | KaziPro",
        "Track your artisan request in Ol Kalou & Nyandarua. Enter your phone and code to see when a verified local specialist accepts or completes the job.",
    ),
    "training": (
        "KaziPro Digital Micro-Gigs Training | Ol Kalou & Nyandarua",
        "Join KaziPro's beginner-friendly online micro-gigs and AI data training onboarding in Ol Kalou and Nyandarua. Learn practical tasks, platform verification and payout options.",
    ),
    "promo": (
        "KaziPro | Ol Kalou & Nyandarua Certified VTC & Site-Trained Artisans",
        "Share KaziPro's certified VTC and site-trained artisans across Ol Kalou and Nyandarua with local captions, printable flyer and narrated promo video.",
    ),
    "html_sitemap": (
        "KaziPro HTML Sitemap | Ol Kalou & Nyandarua Artisans",
        "Explore KaziPro pages, 11 VTC trades, and Ol Kalou & Nyandarua service wards including Ol Kalou Town, Rurii, Passenga, Engineer and Nyahururu.",
    ),
}
AREAS = SERVICE_ZONES + ["Kwa Haraka", "Kasuku", "Boiman", "Silibwet"]
URGENCIES = ["Emergency (Within 2 Hours)", "Today", "Within 24 Hours", "Flexible"]
PHONE_RE = re.compile(r"^(?:07|01)\d{8}$")
LEAD_PRICE_KES = 100
MAX_UNLOCKS_PER_LEAD = 3
PAYBILL_BUSINESS_NO = "522522"
PAYBILL_ACCOUNT_NO = "7971204"
PAYBILL_CREDIT_PACKAGES = {50: 1, 100: 2, 200: 5}
BOT_TRADE_KEYWORDS = (
    (
        "Electrical & Solar Installation",
        ("electric", "solar", "inverter", "wiring", "wire", "power", "lighting"),
    ),
    (
        "Plumbing & Pipe Fitting",
        ("plumb", "pipe", "leak", "tank", "borehole", "pump", "drain", "tap", "water"),
    ),
    (
        "Metalwork, Welding & Fabrication",
        ("weld", "fabricat", "metal", "gate", "grill"),
    ),
    (
        "Carpentry & Joinery",
        ("carpent", "joiner", "wood", "cabinet", "furniture", "truss"),
    ),
    (
        "Motor Vehicle & Motorcycle Mechanics",
        ("mechanic", "vehicle", "motorcycle", "boda", "engine", "brake", "car"),
    ),
    (
        "ICT, Electronics & Phone Repair",
        ("phone", "screen", "computer", "wifi", "cctv", "electronics", "appliance", "device"),
    ),
    (
        "Fashion Design & Garment Making",
        ("tailor", "sewing", "fashion", "garment", "uniform", "clothes", "zip"),
    ),
    (
        "Hairdressing & Beauty Therapy",
        ("hair", "barber", "salon", "beauty", "braid", "makeup", "manicure"),
    ),
    (
        "Catering, Bakery & Hospitality",
        ("cater", "bakery", "cake", "food", "hospitality", "tent", "chair"),
    ),
    (
        "Agribusiness & Farm Support",
        ("farm", "irrigation", "tractor", "greenhouse", "livestock", "agri"),
    ),
    (
        "Building & Construction Technology",
        ("building", "construction", "mason", "masonry", "tiling", "plaster", "renovation", "fenc"),
    ),
)


def normalize_bot_text(value):
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def match_bot_trade_and_service(trade, service):
    trade_text = normalize_bot_text(trade)
    service_text = normalize_bot_text(service)
    category_name = None

    for category in CATEGORY_CATALOG:
        normalized_category = normalize_bot_text(category["name"])
        if trade_text and (
            trade_text == normalized_category
            or normalized_category in trade_text
            or (len(trade_text) >= 4 and trade_text in normalized_category)
        ):
            category_name = category["name"]
            break

    if not category_name:
        for source in (trade_text, service_text):
            for candidate, keywords in BOT_TRADE_KEYWORDS:
                if any(keyword in source for keyword in keywords):
                    category_name = candidate
                    break
            if category_name:
                break

    if not category_name and service_text:
        for category in CATEGORY_CATALOG:
            if any(
                normalize_bot_text(sub_service) == service_text
                for sub_service in category["sub_services"]
            ):
                category_name = category["name"]
                break

    if not category_name:
        best_category = None
        best_score = 0.0
        for category in CATEGORY_CATALOG:
            category_text = normalize_bot_text(category["name"])
            trade_score = (
                difflib.SequenceMatcher(None, trade_text, category_text).ratio()
                if trade_text
                else 0.0
            )
            service_score = max(
                (
                    difflib.SequenceMatcher(
                        None, service_text, normalize_bot_text(sub_service)
                    ).ratio()
                    for sub_service in category["sub_services"]
                ),
                default=0.0,
            )
            score = max(trade_score, service_score * 0.9)
            if score > best_score:
                best_category = category["name"]
                best_score = score
        if best_score >= 0.25:
            category_name = best_category

    if not category_name:
        category_name = "Building & Construction Technology"

    sub_services = CATEGORY_BY_NAME[category_name]["sub_services"]
    if not service_text:
        return category_name, sub_services[0]

    normalized_services = {
        sub_service: normalize_bot_text(sub_service) for sub_service in sub_services
    }
    for sub_service, normalized_sub_service in normalized_services.items():
        if (
            service_text == normalized_sub_service
            or normalized_sub_service in service_text
            or service_text in normalized_sub_service
        ):
            return category_name, sub_service

    if category_name == "Plumbing & Pipe Fitting":
        if "pipe" in service_text or "leak" in service_text:
            return category_name, "Pipe Repairs & Leaks"
        if "tank" in service_text or "gutter" in service_text:
            return category_name, "Water Tank & Gutter Installation"
        if "borehole" in service_text or "pump" in service_text:
            return category_name, "Borehole/Pump Piping"

    best_service = max(
        sub_services,
        key=lambda item: difflib.SequenceMatcher(
            None, service_text, normalized_services[item]
        ).ratio(),
    )
    return category_name, best_service


def normalize_bot_urgency(value):
    normalized_value = normalize_bot_text(value)
    for urgency in URGENCIES:
        if normalize_bot_text(urgency) == normalized_value:
            return urgency
    if "emergency" in normalized_value or "urgent" in normalized_value:
        return "Emergency (Within 2 Hours)"
    if "24" in normalized_value or "tomorrow" in normalized_value:
        return "Within 24 Hours"
    if "flex" in normalized_value:
        return "Flexible"
    return "Today"
TOP_REQUESTED_TRADES = [
    ("Plumbing & Water", 28),
    ("Electrical & Solar", 24),
    ("Welding & Fabrication", 19),
    ("Construction", 16),
    ("Mechanics & Tailoring", 13),
]
TRACKED_VISIT_PATHS = ("/", "/fundis", "/promo")
MARKETING_SOURCE_LABELS = {
    "direct": "Direct",
    "whatsapp": "WhatsApp",
    "facebook": "Facebook",
    "tiktok": "TikTok",
    "qr": "QR",
    "pwa": "PWA",
    "x": "X",
    "instagram": "Instagram",
    "other": "Other",
}
MARKETING_INTERESTS = (
    "Need an Artisan",
    "Register as a VTC Artisan",
    "Join Online Micro-Gigs Training",
)
SPONSOR_PLACEMENTS = {
    "home_middle": "Homepage · below services",
    "directory_top": "Artisan directory · top",
    "track_middle": "Job tracker · below form",
    "promo_footer": "Promo page · footer",
}


@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(connection, _record):
    if connection.__class__.__module__ == "sqlite3":
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


class Lead(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(16), unique=True, nullable=False, index=True)
    tracking_code = db.Column(db.String(7), nullable=True, unique=True, index=True)
    category = db.Column(db.String(80), nullable=False)
    sub_service = db.Column(db.String(120), nullable=False, default="")
    area = db.Column(db.String(120), nullable=False)
    urgency = db.Column(db.String(40), nullable=False)
    description = db.Column(db.String(1200), nullable=False)
    customer_name = db.Column(db.String(80), nullable=False)
    customer_phone = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="open", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    unlocks = db.relationship("Unlock", cascade="all, delete-orphan", backref="lead")
    payments = db.relationship("Payment", cascade="all, delete-orphan", backref="lead")


class Fundi(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(10), unique=True, nullable=False, index=True)
    fundi_name = db.Column(db.String(80), nullable=False, default="")
    trade_categories = db.Column(db.Text, nullable=False, default="[]")
    training_background = db.Column(db.String(80), nullable=False, default="")
    certification = db.Column(db.String(120), nullable=False, default="")
    institution = db.Column(db.String(120), nullable=False, default="")
    service_zones = db.Column(db.Text, nullable=False, default="[]")
    pin_hash = db.Column(db.String(255), nullable=False)
    verified = db.Column(db.Boolean, nullable=False, default=False)
    credits = db.Column(db.Integer, nullable=False, default=0)
    trial_credit_granted = db.Column(db.Boolean, nullable=False, default=False)
    referral_code = db.Column(db.String(10), nullable=True, unique=True, index=True)
    referred_by_id = db.Column(
        db.Integer, db.ForeignKey("fundi.id", ondelete="SET NULL"), nullable=True
    )
    referral_credit_awarded = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    unlocks = db.relationship("Unlock", cascade="all, delete-orphan", backref="fundi")
    payments = db.relationship("Payment", cascade="all, delete-orphan", backref="fundi")

    @property
    def trades(self):
        return parse_json_list(self.trade_categories, CATEGORIES, "trade_categories")

    @trades.setter
    def trades(self, values):
        self.trade_categories = json.dumps([value for value in values if value in CATEGORIES])

    @property
    def zones(self):
        return parse_json_list(self.service_zones, SERVICE_ZONES, "service_zones")

    @zones.setter
    def zones(self, values):
        self.service_zones = json.dumps([value for value in values if value in SERVICE_ZONES])

    @property
    def credential_label(self):
        return " · ".join(value for value in (self.certification, self.institution) if value)


def generate_tracking_code():
    for _ in range(100):
        code = f"OK-{secrets.randbelow(9000) + 1000}"
        if not Lead.query.filter_by(tracking_code=code).first():
            return code
    raise RuntimeError("Could not generate a unique customer tracking code.")


def generate_referral_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(100):
        code = "OKF-" + "".join(secrets.choice(alphabet) for _ in range(6))
        if not Fundi.query.filter_by(referral_code=code).first():
            return code
    raise RuntimeError("Could not generate a unique fundi referral code.")


class Unlock(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fundi_id = db.Column(db.Integer, db.ForeignKey("fundi.id", ondelete="CASCADE"), nullable=False)
    lead_id = db.Column(db.Integer, db.ForeignKey("lead.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint("fundi_id", "lead_id", name="uq_fundi_lead_unlock"),)


class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(36), unique=True, nullable=False, index=True)
    provider_invoice_id = db.Column(db.String(100), nullable=True, index=True)
    fundi_id = db.Column(db.Integer, db.ForeignKey("fundi.id", ondelete="CASCADE"), nullable=False)
    lead_id = db.Column(db.Integer, db.ForeignKey("lead.id", ondelete="CASCADE"), nullable=False)
    amount = db.Column(db.Integer, nullable=False, default=LEAD_PRICE_KES)
    status = db.Column(db.String(16), nullable=False, default="pending", index=True)
    simulated = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    completed_at = db.Column(db.DateTime, nullable=True)


class ManualPayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fundi_id = db.Column(db.Integer, db.ForeignKey("fundi.id"), nullable=False, index=True)
    lead_id = db.Column(db.Integer, db.ForeignKey("lead.id", ondelete="SET NULL"), nullable=True)
    amount_kes = db.Column(db.Integer, nullable=False)
    mpesa_code = db.Column(db.String(10), nullable=False, unique=True, index=True)
    sender_phone = db.Column(db.String(10), nullable=False)
    credits_requested = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(16), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    fundi = db.relationship("Fundi")


class VisitLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    path = db.Column(db.String(255), nullable=False, index=True)
    utm_source = db.Column(db.String(40), nullable=False, default="direct", index=True)
    utm_campaign = db.Column(db.String(100), nullable=False, default="")
    device_type = db.Column(db.String(16), nullable=False, default="Desktop")
    referrer = db.Column(db.String(255), nullable=False, default="")
    visitor_hash = db.Column(db.String(64), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


class MarketingLead(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(10), nullable=False)
    interest = db.Column(db.String(40), nullable=False)
    ward = db.Column(db.String(120), nullable=False)
    utm_source = db.Column(db.String(40), nullable=False, default="direct", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


class CustomerReview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reviewer_name = db.Column(db.String(80), nullable=False)
    ward = db.Column(db.String(120), nullable=False)
    trade_name = db.Column(db.String(80), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=False)
    is_approved = db.Column(db.Boolean, nullable=False, default=False, index=True)
    is_sample = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)

    __table_args__ = (
        db.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_customer_review_rating"),
    )


TRAINING_DEVICE_TYPES = (
    "Laptop",
    "Android Smartphone",
    "iPhone",
    "Both Laptop & Phone",
)
TRAINING_INTERNET_OPTIONS = (
    "Home/Office Wi-Fi",
    "Mobile Data Bundles",
    "Cyber Cafe / Lab",
)
TRAINING_NATIONAL_ID_OPTIONS = ("Has Physical ID", "Waiting Slip", "Under 18")
TRAINING_EXPERIENCE_OPTIONS = (
    "Complete Beginner",
    "Tried Before (No Payout)",
    "Earned Before",
)
TRAINING_PAYOUT_OPTIONS = ("M-Pesa", "PayPal", "Payoneer", "Crypto/Airtm")


class TrainingStudent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    whatsapp_phone = db.Column(db.String(12), nullable=False)
    work_gmail = db.Column(db.String(254), nullable=False)
    device_type = db.Column(db.String(40), nullable=False)
    internet_access = db.Column(db.String(40), nullable=False)
    national_id_status = db.Column(db.String(24), nullable=False)
    experience_level = db.Column(db.String(32), nullable=False)
    payout_methods = db.Column(db.String(80), nullable=False, default="")
    status = db.Column(db.String(24), nullable=False, default="Registered")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


class SponsorAd(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    business_name = db.Column(db.String(120), nullable=False)
    tagline = db.Column(db.String(240), nullable=False)
    phone = db.Column(db.String(16), nullable=False, default="")
    whatsapp_url = db.Column(db.String(512), nullable=False, default="")
    website_url = db.Column(db.String(512), nullable=False, default="")
    badge_text = db.Column(
        db.String(80), nullable=False, default="Sponsored · KaziPro Partner"
    )
    placement = db.Column(db.String(24), nullable=False, index=True)
    clicks = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


def build_seo_metadata():
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    canonical_url = f"{site_url}/" if request.path == "/" else f"{site_url}{request.path}"
    trade = None

    if request.endpoint == "trade_service_page":
        trade = TRADE_BY_SLUG.get((request.view_args or {}).get("trade_slug", ""))
        if trade:
            title = f"{trade} Artisans in Ol Kalou & Nyandarua | KaziPro"
            description = (
                f"Find {TRADE_SEO_LABELS[trade]} artisans near you in Ol Kalou & Nyandarua. "
                "Certified VTC, NITA and site-trained experts. Book with KaziPro today."
            )
        else:
            title, description = (
                "Trusted Artisans in Ol Kalou & Nyandarua | KaziPro",
                "Find certified VTC and site-trained artisans in Ol Kalou and Nyandarua. Browse local trades and book a trusted KaziPro artisan today.",
            )
    else:
        title, description = SEO_PAGE_META.get(
            request.endpoint,
            (
                "KaziPro — Ol Kalou & Nyandarua Certified VTC & Site-Trained Artisans",
                "Find certified VTC graduates, NITA technicians and site-trained artisans in Ol Kalou & Nyandarua. Browse local trades and connect on KaziPro.",
            ),
        )

    areas_served = [
        {"@type": "AdministrativeArea", "name": area}
        for area in (
            "Ol Kalou Town",
            "Rurii",
            "Passenga",
            "Gichungo",
            "Captain",
            "Kaimbaga",
            "Mirangine",
            "Engineer",
            "Nyahururu",
            "Nyandarua County",
        )
    ]
    business_id = f"{site_url}/#localbusiness"
    business = {
        "@type": "LocalBusiness",
        "@id": business_id,
        "name": "KaziPro — Ol Kalou & Nyandarua Certified VTC & Site-Trained Artisans",
        "description": (
            "KaziPro connects customers with ready-to-work VTC graduates, NITA "
            "trade-tested technicians, and experienced site-trained artisans in "
            "Ol Kalou and Nyandarua."
        ),
        "url": f"{site_url}/",
        "image": (
            "https://images.unsplash.com/"
            "photo-1504307651254-35680f356dfd?w=900&q=70&fm=webp"
        ),
        "areaServed": areas_served,
    }
    service = {
        "@type": "Service",
        "@id": f"{canonical_url}#service",
        "name": f"{trade} artisans in Ol Kalou and Nyandarua" if trade else title,
        "serviceType": trade or "VTC-certified and site-trained artisan booking",
        "description": description,
        "url": canonical_url,
        "provider": {"@id": business_id},
        "areaServed": areas_served,
    }
    if request.endpoint == "home":
        average_rating, review_count = (
            db.session.query(
                func.avg(CustomerReview.rating),
                func.count(CustomerReview.id),
            )
            .filter_by(is_approved=True, is_sample=False)
            .one()
        )
        if review_count:
            business["aggregateRating"] = {
                "@type": "AggregateRating",
                "ratingValue": round(float(average_rating), 1),
                "reviewCount": review_count,
                "bestRating": 5,
                "worstRating": 1,
            }
            business["review"] = [
                {
                    "@type": "Review",
                    "author": {"@type": "Person", "name": review.reviewer_name},
                    "datePublished": review.created_at.date().isoformat(),
                    "reviewBody": review.comment,
                    "reviewRating": {
                        "@type": "Rating",
                        "ratingValue": review.rating,
                        "bestRating": 5,
                        "worstRating": 1,
                    },
                }
                for review in (
                    CustomerReview.query.filter_by(is_approved=True, is_sample=False)
                    .order_by(CustomerReview.created_at.desc())
                    .limit(10)
                    .all()
                )
            ]
    return {
        "title": title,
        "description": description,
        "canonical": canonical_url,
        "structured_data": {
            "@context": "https://schema.org",
            "@graph": [business, service],
        },
    }


@app.context_processor
def inject_template_values():
    return {
        "dev_mode": app.config["DEV_MODE"],
        "demo_mode": app.config["DEMO_MODE"],
        "categories": CATEGORIES,
        "category_catalog": CATEGORY_CATALOG,
        "service_zones": SERVICE_ZONES,
        "areas": AREAS,
        "urgencies": URGENCIES,
        "marketing_interests": MARKETING_INTERESTS,
        "marketing_sources": MARKETING_SOURCE_LABELS,
        "training_backgrounds": TRAINING_BACKGROUNDS,
        "training_device_types": TRAINING_DEVICE_TYPES,
        "training_internet_options": TRAINING_INTERNET_OPTIONS,
        "training_national_id_options": TRAINING_NATIONAL_ID_OPTIONS,
        "training_experience_options": TRAINING_EXPERIENCE_OPTIONS,
        "training_payout_options": TRAINING_PAYOUT_OPTIONS,
        "training_student_statuses": (
            "Registered",
            "Contacted",
            "Enrolled",
            "Completed",
            "Withdrawn",
        ),
        "allow_admin_actions": app.config["ALLOW_ADMIN_ACTIONS"],
        "intasend_test_mode": app.config["INTASEND_TEST_MODE"],
        "mask_phone": mask_phone,
        "csrf_token": generate_csrf,
        "adsense_client_id": app.config["ADSENSE_CLIENT_ID"],
        "adsense_slot_id": app.config["ADSENSE_SLOT_ID"],
        "custom_ad_script": app.config["CUSTOM_AD_SCRIPT"],
        "admin_whatsapp_phone": app.config["ADMIN_WHATSAPP_PHONE"],
        "google_review_url": app.config["GOOGLE_REVIEW_URL"],
        "public_site_url": app.config["PUBLIC_SITE_URL"].rstrip("/"),
        "seo_meta": build_seo_metadata(),
    }


def active_sponsor_ads(placement):
    return (
        SponsorAd.query.filter_by(placement=placement, is_active=True)
        .order_by(SponsorAd.id.asc())
        .all()
    )


def valid_ad_destination(value):
    try:
        parts = urlsplit((value or "").strip())
        return (
            parts.scheme.lower() == "https"
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
        )
    except ValueError:
        return False


def valid_kenyan_phone(phone):
    return bool(PHONE_RE.fullmatch(phone or ""))


def valid_bot_secret_request():
    configured_secret = app.config["WHATSAPP_BOT_SECRET"]
    if not configured_secret:
        return False

    authorization = request.headers.get("Authorization", "").strip()
    scheme, separator, bearer_secret = authorization.partition(" ")
    candidates = [
        bearer_secret.strip()
        if separator and scheme.casefold() == "bearer"
        else "",
        request.headers.get("X-Bot-Secret", "").strip(),
    ]
    expected = configured_secret.encode("utf-8")
    return any(
        candidate
        and hmac.compare_digest(candidate.encode("utf-8"), expected)
        for candidate in candidates
    )


def valid_service_location(location):
    return bool(re.fullmatch(r"[^\x00-\x1f\x7f]{1,120}", (location or "").strip()))


def normalize_tracking_phone(phone):
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("254") and len(digits) == 12:
        return "0" + digits[3:]
    return digits


def mask_phone(phone):
    return f"{phone[:4]} *** {phone[-3:]}"


def normalize_phone(phone):
    return f"254{phone[1:]}"


def normalized_marketing_source(source):
    source = (source or "").strip().lower()
    return source if source in MARKETING_SOURCE_LABELS else ("other" if source else "direct")


def current_marketing_source():
    source = request.args.get("utm_source", "")
    if not source and request.args.get("source", "").strip().lower() == "pwa":
        source = "pwa"
    return normalized_marketing_source(source)


def current_marketing_campaign():
    value = request.args.get("utm_campaign", "").strip()
    return re.sub(r"[^a-zA-Z0-9._-]", "", value)[:100]


def visitor_hash():
    daily_salt = datetime.now(timezone.utc).date().isoformat()
    fingerprint = "|".join(
        (
            daily_salt,
            app.config["SECRET_KEY"],
            request.remote_addr or "",
            request.headers.get("User-Agent", ""),
        )
    )
    return hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()


def visitor_device_type():
    user_agent = request.headers.get("User-Agent", "")
    return "Mobile" if re.search(r"android|iphone|ipad|ipod|mobile", user_agent, re.I) else "Desktop"


def visitor_referrer():
    try:
        parts = urlsplit(request.referrer or "")
        if not parts.hostname or parts.scheme.lower() not in {"http", "https"}:
            return ""
        host = parts.hostname.lower()
        if parts.port:
            host = f"{host}:{parts.port}"
        return f"{parts.scheme.lower()}://{host}"[:255]
    except ValueError:
        return ""


def save_visit(path, source, campaign):
    db.session.add(
        VisitLog(
            path=path,
            utm_source=source,
            utm_campaign=campaign,
            device_type=visitor_device_type(),
            referrer=visitor_referrer(),
            visitor_hash=visitor_hash(),
        )
    )
    try:
        db.session.commit()
        return True
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Could not save privacy-safe visit analytics")
        return False


@app.before_request
def track_marketing_visit():
    if request.method == "GET" and request.path in TRACKED_VISIT_PATHS:
        save_visit(request.path, current_marketing_source(), current_marketing_campaign())


def parse_json_list(value, allowed_values, field_name):
    try:
        decoded = json.loads(value or "[]")
    except (TypeError, json.JSONDecodeError):
        logger.error("Invalid JSON stored in fundi.%s", field_name)
        return []
    if not isinstance(decoded, list):
        logger.error("Expected a JSON list in fundi.%s", field_name)
        return []
    return [item for item in decoded if isinstance(item, str) and item in allowed_values]


def normalized_area_phrase(value):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value.lower())).strip()


def contains_area_phrase(value, phrase):
    return bool(
        re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", value)
    )


def service_area_matches(area, zones):
    lead_area = normalized_area_phrase(area)
    if not lead_area:
        return False
    lead_parts = [
        normalized_area_phrase(part)
        for part in re.split(r"[,/·|]+", area)
        if normalized_area_phrase(part)
    ]
    for zone in zones:
        zone_area = normalized_area_phrase(zone)
        if not zone_area:
            continue
        zone_parts = [
            normalized_area_phrase(part)
            for part in re.split(r"[,/·|]+", zone)
            if normalized_area_phrase(part)
        ]
        if lead_area == zone_area:
            return True
        if any(contains_area_phrase(lead_area, part) for part in zone_parts):
            return True
        if any(contains_area_phrase(zone_area, part) for part in lead_parts):
            return True
    return False


def matching_lead_count(fundi):
    query = Lead.query.filter_by(status="open")
    if fundi.trades:
        query = query.filter(Lead.category.in_(fundi.trades))
    return sum(
        service_area_matches(lead.area, fundi.zones)
        for lead in query.all()
    )


def validate_fundi_profile(
    name, trades, training_background, certification, institution, zones
):
    return (
        bool(name)
        and len(name) <= 80
        and bool(trades)
        and all(trade in CATEGORIES for trade in trades)
        and training_background in TRAINING_BACKGROUNDS
        and (
            training_background == "On-Site / Apprenticeship Trained"
            or bool(certification)
            or bool(institution)
        )
        and len(certification) <= 120
        and len(institution) <= 120
        and bool(zones)
        and all(zone in SERVICE_ZONES for zone in zones)
    )


def fundi_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("fundi_id"):
            if request.path.startswith("/api/"):
                return jsonify(error="Please log in to your artisan account."), 401
            return redirect(url_for("fundis"))
        return view(*args, **kwargs)

    return wrapped


def admin_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin"))
        if session.get("is_demo_admin") or not app.config["ALLOW_ADMIN_ACTIONS"]:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def get_signed_in_fundi():
    fundi_id = session.get("fundi_id")
    if not fundi_id:
        return None
    fundi = db.session.get(Fundi, fundi_id)
    if fundi is None:
        session.pop("fundi_id", None)
    return fundi


def unlock_lead(fundi, lead, payment=None):
    existing = Unlock.query.filter_by(fundi_id=fundi.id, lead_id=lead.id).first()
    if existing:
        return True, "This customer is already unlocked."
    if lead.status != "open":
        return False, "This job is no longer open."
    unlocked_count = Unlock.query.filter_by(lead_id=lead.id).count()
    if unlocked_count >= MAX_UNLOCKS_PER_LEAD:
        return False, "All three artisan spots for this job have been taken."
    db.session.add(Unlock(fundi_id=fundi.id, lead_id=lead.id))
    if payment:
        payment.status = "completed"
        payment.completed_at = datetime.utcnow()
    return True, "Customer number unlocked."


@app.get("/")
def home():
    preselected_category = request.args.get("category", "").strip()
    if preselected_category not in CATEGORY_BY_NAME:
        preselected_category = ""
    reviews = (
        CustomerReview.query.filter_by(is_approved=True, is_sample=False)
        .order_by(CustomerReview.created_at.desc())
        .limit(12)
        .all()
    )
    average_rating, review_count = (
        db.session.query(
            func.avg(CustomerReview.rating),
            func.count(CustomerReview.id),
        )
        .filter_by(is_approved=True, is_sample=False)
        .one()
    )
    return render_template(
        "home.html",
        category_catalog=CATEGORY_CATALOG,
        areas=AREAS,
        urgencies=URGENCIES,
        reviews=reviews,
        review_average=round(float(average_rating), 1) if review_count else None,
        review_count=review_count,
        marketing_source=current_marketing_source(),
        preselected_category=preselected_category,
        sponsor_ads=active_sponsor_ads("home_middle"),
    )


@app.post("/reviews")
@limiter.limit("5 per hour")
def submit_customer_review():
    reviewer_name = request.form.get("reviewer_name", "").strip()
    ward = request.form.get("ward", "").strip()
    trade_name = request.form.get("trade_name", "").strip()
    comment = request.form.get("comment", "").strip()
    try:
        rating = int(request.form.get("rating", ""))
    except ValueError:
        rating = 0

    if (
        not reviewer_name
        or len(reviewer_name) > 80
        or not valid_service_location(ward)
        or trade_name not in CATEGORIES
        or rating not in range(1, 6)
        or len(comment) < 10
        or len(comment) > 1200
    ):
        error = (
            "Please check your name, location, trade, rating and review "
            "(10–1,200 characters)."
        )
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(
            error, "error"
        )
        return redirect(url_for("home") + "#reviews")

    db.session.add(
        CustomerReview(
            reviewer_name=reviewer_name,
            ward=ward,
            trade_name=trade_name,
            rating=rating,
            comment=comment,
        )
    )
    db.session.commit()
    success_message = "Thank you. Your review is saved and will appear after admin approval."
    if wants_json_response():
        return jsonify(ok=True, message=success_message)
    flash(success_message, "success")
    return redirect(url_for("home") + "#reviews")


@app.get("/privacy")
def privacy():
    return render_template("privacy.html")


@app.get("/training")
def training():
    return render_template(
        "training.html",
        training_google_form_embed_url=app.config["TRAINING_GOOGLE_FORM_EMBED_URL"],
        training_whatsapp_group_url=app.config["TRAINING_WHATSAPP_GROUP_URL"],
        training_intasend_payment_url=app.config["TRAINING_INTASEND_PAYMENT_URL"],
        training_device_types=TRAINING_DEVICE_TYPES,
        training_internet_options=TRAINING_INTERNET_OPTIONS,
        training_national_id_options=TRAINING_NATIONAL_ID_OPTIONS,
        training_experience_options=TRAINING_EXPERIENCE_OPTIONS,
        training_payout_options=TRAINING_PAYOUT_OPTIONS,
    )


@app.post("/training/register")
@limiter.limit("5 per minute")
def training_register():
    values, error = training_student_form_values()
    if error:
        return jsonify(ok=False, error=error), 400
    student = TrainingStudent(**values)
    try:
        db.session.add(student)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception("Could not save digital training registration.")
        return jsonify(
            ok=False,
            error="We could not save your registration right now. Please try again.",
        ), 500

    group_url = app.config["TRAINING_WHATSAPP_GROUP_URL"].strip()
    group_parts = urlsplit(group_url)
    if group_parts.scheme == "https" and group_parts.netloc:
        confirmation_url = group_url
        confirmation_label = "Join the WhatsApp Cohort Group"
    else:
        if group_url:
            app.logger.warning(
                "TRAINING_WHATSAPP_GROUP_URL must be an HTTPS URL; using support fallback."
            )
        confirmation_message = (
            "Habari KaziPro, I have completed my Online Micro-Gigs & AI Data Training "
            f"registration. My name is {student.full_name} (registration #{student.id})."
        )
        confirmation_url = build_whatsapp_url(
            app.config["ADMIN_WHATSAPP_PHONE"], confirmation_message
        )
        confirmation_label = "Confirm on WhatsApp"

    return jsonify(
        ok=True,
        student_id=student.id,
        message="Registration Confirmed. Your training details have been saved.",
        confirmation_url=confirmation_url,
        confirmation_label=confirmation_label,
    ), 201


def training_student_form_values():
    full_name = request.form.get("full_name", "").strip()
    phone = format_kenyan_whatsapp_phone(
        request.form.get("whatsapp_number", request.form.get("phone", "")).strip()
    )
    work_gmail = request.form.get("work_gmail", "").strip()
    device_type = request.form.get("primary_device", request.form.get("device_type", "")).strip()
    internet_access = request.form.get("internet_access", "").strip()
    national_id_status = request.form.get("national_id_status", "").strip()
    experience_level = request.form.get("experience_level", "").strip()
    payout_methods = request.form.getlist("payout_methods")
    if not payout_methods and request.form.get("payout_methods"):
        payout_methods = [request.form.get("payout_methods", "")]

    if not full_name or len(full_name) > 120:
        return None, "Enter your name (up to 120 characters)."
    if not phone:
        return None, "Enter a valid Kenyan WhatsApp number, such as 0712 345 678."
    if (
        len(work_gmail) > 254
        or not re.fullmatch(r"[^@\s]+@gmail\.com", work_gmail, re.IGNORECASE)
    ):
        return None, "Enter a valid Gmail address for your dedicated work account."
    if device_type not in TRAINING_DEVICE_TYPES:
        return None, "Choose a valid primary device."
    if internet_access not in TRAINING_INTERNET_OPTIONS:
        return None, "Choose a valid internet access option."
    if national_id_status not in TRAINING_NATIONAL_ID_OPTIONS:
        return None, "Choose a valid National ID status."
    if experience_level not in TRAINING_EXPERIENCE_OPTIONS:
        return None, "Choose a valid experience level."
    if any(method not in TRAINING_PAYOUT_OPTIONS for method in payout_methods):
        return None, "Choose only valid payout methods."
    status = request.form.get("status", "Registered").strip()
    if status not in {"Registered", "Contacted", "Enrolled", "Completed", "Withdrawn"}:
        return None, "Choose a valid student status."
    return {
        "full_name": full_name,
        "whatsapp_phone": phone,
        "work_gmail": work_gmail,
        "device_type": device_type,
        "internet_access": internet_access,
        "national_id_status": national_id_status,
        "experience_level": experience_level,
        "payout_methods": ", ".join(dict.fromkeys(payout_methods)),
        "status": status,
    }, None


@app.post("/admin/training/students")
@admin_login_required
def admin_training_student_create():
    values, error = training_student_form_values()
    if error:
        flash(error, "error")
        return redirect(url_for("admin") + "#training-students")
    db.session.add(TrainingStudent(**values))
    db.session.commit()
    flash("Training student added.", "success")
    return redirect(url_for("admin") + "#training-students")


@app.post("/admin/training/students/<int:student_id>/edit")
@admin_login_required
def admin_training_student_edit(student_id):
    student = db.session.get(TrainingStudent, student_id)
    if student is None:
        abort(404)
    values, error = training_student_form_values()
    if error:
        flash(error, "error")
        return redirect(url_for("admin") + "#training-students")
    for field, value in values.items():
        setattr(student, field, value)
    db.session.commit()
    flash("Training student updated.", "success")
    return redirect(url_for("admin") + "#training-students")


@app.post("/admin/training/students/<int:student_id>/delete")
@admin_login_required
def admin_training_student_delete(student_id):
    student = db.session.get(TrainingStudent, student_id)
    if student is None:
        abort(404)
    db.session.delete(student)
    db.session.commit()
    flash("Training student deleted.", "success")
    return redirect(url_for("admin") + "#training-students")


@app.get("/robots.txt")
def robots_txt():
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    return Response(
        f"User-agent: *\nAllow: /\nSitemap: {site_url}/sitemap.xml\n",
        mimetype="text/plain",
    )


@app.get("/sitemap.xml")
def sitemap_xml():
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
    ET.register_namespace("", namespace)
    root = ET.Element(f"{{{namespace}}}urlset")
    paths = [
        "/",
        "/directory",
        "/track",
        "/training",
        "/promo",
        "/poster",
        "/privacy",
        "/sitemap",
        *(f"/services/{slug}" for slug in TRADE_BY_SLUG),
    ]
    for path in paths:
        entry = ET.SubElement(root, f"{{{namespace}}}url")
        ET.SubElement(entry, f"{{{namespace}}}loc").text = (
            f"{site_url}/" if path == "/" else f"{site_url}{path}"
        )
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return Response(xml, mimetype="application/xml")


@app.get("/sitemap")
def html_sitemap():
    return render_template(
        "sitemap.html",
        trade_by_slug=TRADE_BY_SLUG,
        service_zones=SERVICE_ZONES,
    )


@app.get("/services/<trade_slug>")
def trade_service_page(trade_slug):
    trade = TRADE_BY_SLUG.get(trade_slug)
    if not trade:
        abort(404)
    return render_template(
        "service.html",
        trade=trade,
        trade_details=CATEGORY_BY_NAME[trade],
        booking_url=url_for("home", category=trade) + "#booking-form",
    )


@app.get("/poster")
def qr_poster():
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    return render_template(
        "poster.html",
        category_catalog=CATEGORY_CATALOG,
        poster_url=f"{site_url}/get-help?utm_source=poster_qr",
    )


@app.get("/ad-click/<int:ad_id>")
def sponsor_ad_click(ad_id):
    ad = SponsorAd.query.filter_by(id=ad_id, is_active=True).first_or_404()
    target = request.args.get("target", "whatsapp")
    if target == "whatsapp":
        destination = ad.whatsapp_url
    elif target == "website":
        destination = ad.website_url
    else:
        abort(404)
    if not valid_ad_destination(destination):
        abort(404)

    updated = db.session.execute(
        update(SponsorAd)
        .where(SponsorAd.id == ad.id, SponsorAd.is_active.is_(True))
        .values(clicks=SponsorAd.clicks + 1)
    )
    if not updated.rowcount:
        db.session.rollback()
        abort(404)
    db.session.commit()
    return redirect(destination, code=302)


@app.post("/api/ad-click/<int:ad_id>")
def record_sponsor_ad_click(ad_id):
    ad = SponsorAd.query.filter_by(id=ad_id, is_active=True).first_or_404()
    updated = db.session.execute(
        update(SponsorAd)
        .where(SponsorAd.id == ad.id, SponsorAd.is_active.is_(True))
        .values(clicks=SponsorAd.clicks + 1)
    )
    if not updated.rowcount:
        db.session.rollback()
        abort(404)
    db.session.commit()
    return jsonify(recorded=True)


@app.get("/manifest.json")
def web_manifest():
    response = jsonify(
        name="KaziPro — Ol Kalou & Nyandarua Artisans",
        short_name="KaziPro",
        description="Certified VTC and site-trained artisans in Ol Kalou and Nyandarua.",
        id="/",
        start_url="/",
        scope="/",
        display="standalone",
        orientation="portrait-primary",
        background_color="#ffffff",
        theme_color="#065f46",
        icons=[
            {
                "src": url_for("static", filename="icons/app-icon-192.png"),
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": url_for("static", filename="icons/app-icon-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
        ],
    )
    response.mimetype = "application/manifest+json"
    return response


@app.get("/sw.js")
def service_worker():
    response = send_from_directory(app.static_folder, "sw.js")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.post("/api/analytics/pwa-install")
def record_pwa_install():
    hashed_visitor = visitor_hash()
    existing = VisitLog.query.filter_by(
        path="/pwa-install", visitor_hash=hashed_visitor
    ).first()
    if existing:
        return jsonify(recorded=False)
    if not save_visit("/pwa-install", "pwa", "install"):
        return jsonify(error="Install analytics could not be saved."), 503
    return jsonify(recorded=True)


@app.get("/promo")
def promo():
    site_url = app.config["PUBLIC_SITE_URL"]
    promo_domain = site_url.removeprefix("https://").removeprefix("http://")

    def tracked_url(path, source):
        query = urlencode({"utm_source": source, "utm_campaign": "promo"})
        return f"{site_url}{path}?{query}"

    caption_specs = [
        {
            "title": "For Homeowners, Farmers & Businesses",
            "audience": "WhatsApp groups · Facebook",
            "path": "/",
            "text_template": (
                "Need a trusted plumber, electrician, welder, mechanic, or other skilled "
                "artisan in Ol Kalou or Nyandarua? KaziPro connects you with certified "
                "VTC graduates, NITA trade-tested technicians, and experienced site-trained "
                "artisans. Choose your area and post your job: {url}"
            ),
        },
        {
            "title": "For VTC Graduates & Site-Trained Artisans",
            "audience": "Welcoming local artisans",
            "path": "/fundis",
            "text_template": (
                "Are you a ready-to-work VTC graduate, NITA trade-tested technician, or "
                "hands-on artisan trained at a local job site or workshop in Ol Kalou or "
                "Nyandarua? Join KaziPro to showcase your skills and service areas. New "
                "artisans can get 2 trial credits after verification: {url}"
            ),
        },
        {
            "title": "Short Status / TikTok / X Teaser",
            "audience": "Short-form social post",
            "path": "/",
            "text_template": (
                "KaziPro connects Ol Kalou & Nyandarua with Certified VTC & Site-Trained "
                "Artisans. Find VTC graduates, NITA technicians and hands-on local talent. "
                "Book today: {url} #KaziPro #Nyandarua #SupportLocalArtisans"
            ),
        },
    ]
    captions = []
    for spec in caption_specs:
        caption = {key: value for key, value in spec.items() if key != "text_template"}
        caption["text"] = spec["text_template"].format(
            url=tracked_url(spec["path"], "whatsapp")
        )
        caption["facebook_url"] = tracked_url(spec["path"], "facebook")
        caption["x_text"] = spec["text_template"].format(url=tracked_url(spec["path"], "x"))
        captions.append(caption)
    return render_template(
        "promo.html",
        promo_captions=captions,
        promo_domain=promo_domain,
        promo_url=site_url,
        promo_video_config={
            "durations": [15, 30, 45, 60],
            "defaultDuration": 60,
            "domain": promo_domain,
            "url": site_url,
            "trades": CATEGORIES,
            "areas": SERVICE_ZONES,
        },
        sponsor_ads=active_sponsor_ads("promo_footer"),
    )


PROMO_VOICEOVER_SCRIPTS = {
    15: (
        "Looking for a trusted artisan in Ol Kalou or Nyandarua? KaziPro connects you "
        "with certified VTC graduates, NITA trade-tested technicians, and experienced "
        "site-trained artisans. Book at kazipro.elysee.co.ke today!"
    ),
    30: (
        "Welcome to KaziPro, connecting Ol Kalou and Nyandarua with certified VTC and "
        "site-trained artisans. Find ready-to-work VTC graduates, NITA trade-tested "
        "technicians, and skilled people trained hands-on at local job sites and workshops. "
        "We serve Ol Kalou Town, Rurii, Passenga, Gichungo, Captain, Kaimbaga, Mirangine, "
        "Engineer, and Nyahururu. Post a job privately and connect at kazipro.elysee.co.ke. "
        "Artisans can register and purchase lead credits through M-Pesa Paybill 522522."
    ),
    45: (
        "KaziPro connects customers with certified VTC and site-trained artisans in "
        "Ol Kalou and Nyandarua. Find ready-to-work VTC graduates, NITA trade-tested "
        "technicians, and experienced people trained hands-on at local job sites and "
        "workshops. Whether you need a plumber, electrician, welder, mechanic, or another "
        "specialist, post your request privately and choose your area. We serve Ol Kalou "
        "Town, Rurii, Passenga, Gichungo, Captain, Kaimbaga, Mirangine, Engineer, and "
        "Nyahururu. Artisans can create a profile and use M-Pesa Paybill 522522 to "
        "purchase lead credits. Book or register at kazipro.elysee.co.ke today!"
    ),
    60: (
        "Welcome to KaziPro, connecting Ol Kalou and Nyandarua with certified VTC "
        "graduates, NITA trade-tested technicians, and experienced site-trained "
        "artisans. We serve Ol Kalou Town, Rurii, Passenga, Gichungo, Captain, Kaimbaga, "
        "Mirangine, Engineer, and Nyahururu. On the home page, choose from eleven VTC "
        "trades, tap Use My Location on the interactive map, describe the job, and "
        "submit your number privately. Browse verified artisans by ward in the "
        "directory, then enter your phone and tracking code to check your live job "
        "status. In the artisan portal, review matching job alerts and unlock customer "
        "calls and WhatsApp with two free trial credits, or top up via M-Pesa Paybill "
        "522522, account 7971204. Admins approve Paybill codes, manage Ol Kalou shop "
        "sponsor banners, and send one-tap WhatsApp notifications. Print a community "
        "QR poster or install the KaziPro app for quick access. Visit "
        "kazipro.elysee.co.ke today: book a trusted artisan, or register free as a VTC "
        "graduate or site-trained artisan."
    ),
}


def generate_promo_voiceover(destination, duration):
    script = PROMO_VOICEOVER_SCRIPTS[duration]
    word_count = len(re.findall(r"\b[\w'-]+\b", script))
    target_words_per_minute = word_count * 60 / duration
    rate_percent = max(-45, min(10, round((target_words_per_minute / 155 - 1) * 100)))
    rate = f"{rate_percent:+d}%"

    try:
        import asyncio
        import edge_tts

        asyncio.run(
            edge_tts.Communicate(
                script,
                voice="en-KE-AsiliaNeural",
                rate=rate,
            ).save(destination)
        )
        if os.path.getsize(destination) > 0:
            return "edge-tts"
    except Exception:
        logger.warning("Kenyan Edge TTS voiceover failed; trying gTTS.", exc_info=True)

    try:
        if os.path.exists(destination):
            os.remove(destination)
        from gtts import gTTS

        gTTS(text=script, lang="en", tld="co.ke", slow=True).save(destination)
        if os.path.getsize(destination) > 0:
            return "gtts"
    except Exception:
        logger.exception("Promo voiceover fallback failed.")

    if os.path.exists(destination):
        os.remove(destination)
    return None


@app.get("/api/promo-voiceover")
def promo_voiceover():
    duration_value = request.args.get("duration", "")
    try:
        duration = int(duration_value)
    except ValueError:
        return jsonify(error="Choose a voiceover duration of 15, 30, 45, or 60 seconds."), 400
    if duration not in PROMO_VOICEOVER_SCRIPTS:
        return jsonify(error="Choose a voiceover duration of 15, 30, 45, or 60 seconds."), 400

    cache_path = os.path.join(
        tempfile.gettempdir(), f"kazipro-promo-voiceover-v3-{duration}.mp3"
    )
    if not os.path.isfile(cache_path) or os.path.getsize(cache_path) == 0:
        temporary_path = f"{cache_path}.{uuid.uuid4().hex}.tmp"
        try:
            engine = generate_promo_voiceover(temporary_path, duration)
            if not engine:
                return jsonify(
                    error=(
                        "Voiceover is unavailable right now. Promo video exports require "
                        "narration audio; please try again later."
                    )
                ), 503
            os.replace(temporary_path, cache_path)
        except OSError:
            logger.exception("Could not cache promo voiceover.")
            return jsonify(error="Voiceover could not be cached. Please try again."), 500
        finally:
            if os.path.exists(temporary_path):
                os.remove(temporary_path)

    response = send_file(
        cache_path,
        mimetype="audio/mpeg",
        conditional=True,
        max_age=86400,
        download_name=f"kazipro-voiceover-{duration}s.mp3",
    )
    return response


@app.post("/api/convert-promo-mp4")
@limiter.limit("10 per hour")
def convert_promo_mp4():
    upload = request.files.get("video")
    if not upload or not upload.filename:
        return jsonify(error="Choose a WebM video to convert."), 400
    if not upload.filename.lower().endswith(".webm"):
        return jsonify(error="Only WebM promo videos can be converted."), 415

    input_path = None
    output_path = None
    response_owns_files = False

    def cleanup_files():
        for path in (input_path, output_path):
            if not path:
                continue
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError:
                logger.exception("Could not remove a temporary promo conversion file.")

    try:
        with tempfile.NamedTemporaryFile(
            prefix="kazipro-promo-input-",
            suffix=".webm",
            dir=tempfile.gettempdir(),
            delete=False,
        ) as input_file:
            input_path = input_file.name
            upload.save(input_file)

        if os.path.getsize(input_path) == 0:
            return jsonify(error="The uploaded WebM video is empty."), 400
        if os.path.getsize(input_path) > PROMO_CONVERSION_MAX_BYTES:
            return jsonify(error="Promo video uploads are limited to 25 MB."), 413

        with tempfile.NamedTemporaryFile(
            prefix="kazipro-promo-output-",
            suffix=".mp4",
            dir=tempfile.gettempdir(),
            delete=False,
        ) as output_file:
            output_path = output_file.name

        import imageio_ffmpeg

        command = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-y",
            "-threads",
            "1",
            "-i",
            input_path,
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
            output_path,
        ]
        subprocess.run(
            command,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=25,
        )
        if not os.path.isfile(output_path) or os.path.getsize(output_path) == 0:
            logger.error("Promo MP4 conversion completed without producing a file.")
            return jsonify(error="Video conversion produced no MP4 output."), 500

        response = send_file(
            output_path,
            mimetype="video/mp4",
            as_attachment=True,
            download_name="kazipro-olkalou-promo.mp4",
        )
        file_stream = response.response

        def stream_converted_mp4():
            try:
                yield from file_stream
            finally:
                try:
                    file_stream.close()
                finally:
                    cleanup_files()

        response.response = stream_converted_mp4()
        response.call_on_close(cleanup_files)
        response_owns_files = True
        return response
    except subprocess.CalledProcessError as error:
        stderr = error.stderr
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        stderr = stderr or ""
        logger.error(
            "Promo MP4 conversion failed with exit code %s. FFmpeg stderr:\n%s",
            error.returncode,
            stderr,
        )
        details = stderr.strip()[-2000:]
        if not details:
            details = f"FFmpeg exited with status {error.returncode}."
        return jsonify(
            error="The uploaded WebM video could not be converted.",
            details=details,
            return_code=error.returncode,
        ), 422
    except subprocess.TimeoutExpired:
        logger.warning("Promo MP4 conversion exceeded its time limit.")
        return jsonify(error="Video conversion timed out. Please try again."), 504
    except (ImportError, OSError, RuntimeError):
        logger.exception("The promo MP4 converter is unavailable.")
        return jsonify(error="Video conversion is temporarily unavailable."), 503
    finally:
        if not response_owns_files:
            cleanup_files()


@app.post("/book")
@limiter.limit("10 per hour")
def book():
    category = request.form.get("category", "").strip()
    sub_service = request.form.get("sub_service", "").strip()
    area = request.form.get("area", "").strip()
    urgency = request.form.get("urgency", "").strip()
    description = request.form.get("description", "").strip()
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()

    if (
        category not in CATEGORY_BY_NAME
        or sub_service not in CATEGORY_BY_NAME[category]["sub_services"]
        or not valid_service_location(area)
        or urgency not in URGENCIES
    ):
        error = "Choose a trade, specific service, location, and urgency."
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(error, "error")
        return redirect(url_for("home"))
    if not name or len(name) > 80 or len(description) < 10 or len(description) > 1200:
        error = "Add your name and a job description between 10 and 1,200 characters."
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(error, "error")
        return redirect(url_for("home"))
    if not valid_kenyan_phone(phone):
        error = "Enter a valid Kenyan mobile number, for example 0712 345 678."
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(error, "error")
        return redirect(url_for("home"))

    lead, admin_message = create_customer_lead(
        category,
        sub_service,
        area,
        urgency,
        description,
        name,
        phone,
    )
    whatsapp_url = build_whatsapp_url(
        app.config["ADMIN_WHATSAPP_PHONE"],
        admin_message,
    )
    if wants_json_response():
        return jsonify(
            ok=True,
            message="Your request is confirmed. KaziPro has notified local artisans.",
            whatsapp_url=whatsapp_url,
        )
    flash_with_whatsapp(
        "Your request is confirmed. KaziPro has notified local artisans.",
        app.config["ADMIN_WHATSAPP_PHONE"],
        admin_message,
        f"Send Alert to Admin WhatsApp ({app.config['ADMIN_WHATSAPP_PHONE']})",
        "KaziPro request submitted",
        f"Your {lead.category} request in {lead.area} was submitted successfully.",
    )
    return redirect(url_for("confirmation", reference=lead.reference))


def create_customer_lead(category, sub_service, area, urgency, description, name, phone):
    lead = Lead(
        reference=uuid.uuid4().hex[:8].upper(),
        tracking_code=generate_tracking_code(),
        category=category,
        sub_service=sub_service,
        area=area,
        urgency=urgency,
        description=description,
        customer_name=name,
        customer_phone=phone,
    )
    db.session.add(lead)
    db.session.commit()
    dispatch_job_created_notifications(lead)
    admin_message = (
        f"New KaziPro job request from {lead.customer_name}.\n"
        f"Trade: {lead.category} · {lead.sub_service}\n"
        f"Area: {lead.area} · Timing: {lead.urgency}\n"
        f"Phone: {lead.customer_phone}\n"
        f"Reference: {lead.tracking_code}\n"
        f"Review requests: {app.config['PUBLIC_SITE_URL'].rstrip('/')}/admin"
    )
    notify_admin_whatsapp(admin_message)
    return lead, admin_message


@app.route("/request", methods=["GET", "POST"])
@app.route("/get-help", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def get_help():
    if request.method == "GET":
        selected_category = request.args.get("category", "").strip()
        if selected_category not in CATEGORY_BY_NAME:
            selected_category = ""
        confirmation_reference = session.pop(
            "get_help_confirmation_reference", None
        )
        confirmation = (
            Lead.query.filter_by(reference=confirmation_reference).first()
            if confirmation_reference
            else None
        )
        return render_template(
            "get_help.html",
            category_catalog=CATEGORY_CATALOG,
            service_zones=SERVICE_ZONES,
            confirmation=confirmation,
            error_message="",
            selected_category=selected_category,
        )

    category = request.form.get("category", request.form.get("trade", "")).strip()
    area = request.form.get("area", request.form.get("location", "")).strip()
    name = request.form.get("name", request.form.get("customer_name", "")).strip()
    phone_input = request.form.get(
        "phone", request.form.get("customer_phone", "")
    ).strip()
    description = request.form.get("description", "").strip()
    if category not in CATEGORY_BY_NAME:
        error = "Choose one of the service tiles to continue."
    elif not valid_service_location(area):
        error = "Enter your town or ward, or choose one of the local area buttons."
    elif not format_kenyan_whatsapp_phone(phone_input):
        error = "Enter a valid Kenyan mobile number, such as 0712 345 678."
    elif len(name) > 80:
        error = "Your name must be 80 characters or fewer."
    elif len(description) > 1200:
        error = "Your description must be 1,200 characters or fewer."
    else:
        error = ""

    if error:
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        return render_template(
            "get_help.html",
            category_catalog=CATEGORY_CATALOG,
            service_zones=SERVICE_ZONES,
            confirmation=None,
            error_message=error,
            selected_category=category,
        ), 400

    normalized_phone = format_kenyan_whatsapp_phone(phone_input)
    phone = normalize_tracking_phone(normalized_phone)
    name = name or "Local Customer"
    sub_service = CATEGORY_BY_NAME[category]["sub_services"][0]
    description = description or f"{sub_service} requested through KaziPro express booking."
    lead, admin_message = create_customer_lead(
        category,
        sub_service,
        area,
        "Today",
        description,
        name,
        phone,
    )
    if wants_json_response():
        return jsonify(
            ok=True,
            message=(
                f"Your request is live. Tracking code: {lead.tracking_code}. "
                "Verified local artisans will contact you shortly."
            ),
            tracking_code=lead.tracking_code,
            track_url=f"{app.config['PUBLIC_SITE_URL'].rstrip('/')}/track",
            whatsapp_url=build_whatsapp_url(
                app.config["ADMIN_WHATSAPP_PHONE"],
                admin_message,
            ),
        ), 201

    session["get_help_confirmation_reference"] = lead.reference
    return redirect(url_for("get_help"))


@app.post("/api/bot/create-job")
@csrf.exempt
def bot_create_job():
    if not valid_bot_secret_request():
        return jsonify(ok=False, error="Unauthorized"), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(ok=False, error="A JSON object is required."), 400

    customer_phone = data.get("customer_phone")
    if not isinstance(customer_phone, str):
        return jsonify(ok=False, error="Enter a valid Kenyan mobile number."), 400
    normalized_phone = format_kenyan_whatsapp_phone(customer_phone)
    if not normalized_phone:
        return jsonify(ok=False, error="Enter a valid Kenyan mobile number."), 400

    customer_name = data.get("customer_name")
    customer_name = (
        customer_name.strip()
        if isinstance(customer_name, str)
        else ""
    ) or "WhatsApp Customer"
    if len(customer_name) > 80:
        return jsonify(ok=False, error="Customer name must be 80 characters or fewer."), 400

    trade = data.get("trade")
    trade = trade.strip() if isinstance(trade, str) else ""
    service = data.get("service")
    service = service.strip() if isinstance(service, str) else ""
    if len(trade) > 120 or len(service) > 120:
        return jsonify(ok=False, error="Trade and service must be 120 characters or fewer."), 400
    category, sub_service = match_bot_trade_and_service(trade, service)

    location = data.get("location")
    location = (
        location.strip()
        if isinstance(location, str)
        else ""
    ) or "Ol Kalou Town"
    if not valid_service_location(location):
        return jsonify(ok=False, error="Enter a valid service location."), 400

    urgency = normalize_bot_urgency(data.get("urgency"))
    description = data.get("description")
    description = description.strip() if isinstance(description, str) else ""
    description = description or f"{service or sub_service} request booked via WhatsApp."
    if len(description) > 1200:
        return jsonify(ok=False, error="Job description must be 1,200 characters or fewer."), 400

    lead = Lead(
        reference=uuid.uuid4().hex[:8].upper(),
        tracking_code=generate_tracking_code(),
        category=category,
        sub_service=sub_service,
        area=location,
        urgency=urgency,
        description=description,
        customer_name=customer_name,
        customer_phone=normalize_tracking_phone(normalized_phone),
    )
    db.session.add(lead)
    db.session.commit()
    dispatch_new_job_lead_notifications(lead)

    track_url = f"{app.config['PUBLIC_SITE_URL'].rstrip('/')}/track"
    reply_message = (
        f"Asante {customer_name}! Your KaziPro request for {category} in "
        f"{location} is live (Ref: {lead.tracking_code}). Verified local artisans "
        f"are reviewing it and will contact you shortly. Track anytime: {track_url}"
    )
    return jsonify(
        ok=True,
        job_id=lead.id,
        reference_code=lead.tracking_code,
        track_url=track_url,
        reply_message=reply_message,
    ), 201


@app.post("/marketing-lead")
@limiter.limit("10 per hour")
def capture_marketing_lead():
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    interest = request.form.get("interest", "").strip()
    ward = request.form.get("ward", "").strip()
    source = normalized_marketing_source(request.form.get("utm_source", ""))
    if not name or len(name) > 80 or not valid_kenyan_phone(phone):
        error = "Enter your name and a valid 07/01 Kenyan phone number."
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(
            error,
            "callback_error",
        )
        return redirect(url_for("home") + "#callback-section")
    if interest not in MARKETING_INTERESTS or not valid_service_location(ward):
        error = "Choose an interest and enter a valid county, town, or ward."
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(
            error,
            "callback_error",
        )
        return redirect(url_for("home") + "#callback-section")

    marketing_lead = MarketingLead(
        name=name, phone=phone, interest=interest, ward=ward, utm_source=source
    )
    db.session.add(marketing_lead)
    db.session.commit()
    admin_message = (
        f"New KaziPro callback request from {marketing_lead.name}.\n"
        f"Phone: {marketing_lead.phone}\n"
        f"Interest: {marketing_lead.interest}\n"
        f"Area: {marketing_lead.ward}\n"
        f"Source: {marketing_lead.utm_source}"
    )
    whatsapp_url = build_whatsapp_url(
        app.config["ADMIN_WHATSAPP_PHONE"],
        admin_message,
    )
    notify_admin_whatsapp(admin_message)
    success_message = "Thanks! Your callback request was received. We’ll call or WhatsApp you soon."
    if wants_json_response():
        return jsonify(
            ok=True,
            message=success_message,
            whatsapp_url=whatsapp_url,
        )
    flash(
        {
            "text": success_message,
            "whatsapp_url": whatsapp_url,
            "button_label": (
                "Send Alert to KaziPro WhatsApp "
                f"({app.config['ADMIN_WHATSAPP_PHONE']})"
            ),
            "notification_title": "KaziPro callback request submitted",
            "notification_body": (
                f"{marketing_lead.name} requested a callback about "
                f"{marketing_lead.interest} in {marketing_lead.ward}."
            ),
        },
        "callback_success",
    )
    return redirect(url_for("home") + "#callback-section")


@app.get("/confirmation/<reference>")
def confirmation(reference):
    lead = Lead.query.filter_by(reference=reference.upper()).first_or_404()
    return render_template(
        "confirmation.html",
        lead=lead,
        tracking_whatsapp_url=tracking_whatsapp_url(lead),
    )


@app.route("/track", methods=["GET", "POST"])
def track():
    lead = None
    status_label = ""
    assigned_fundi = None
    lookup_error = False

    if request.method == "POST":
        phone = normalize_tracking_phone(request.form.get("phone", ""))
        tracking_code = request.form.get("tracking_code", "").strip().upper()
        if valid_kenyan_phone(phone) and re.fullmatch(r"OK-\d{4}", tracking_code):
            lead = Lead.query.filter_by(
                tracking_code=tracking_code,
                customer_phone=phone,
            ).first()

        if not lead:
            lookup_error = True
        else:
            assigned_fundi = (
                db.session.query(Fundi)
                .join(Unlock, Unlock.fundi_id == Fundi.id)
                .filter(Unlock.lead_id == lead.id, Fundi.verified.is_(True))
                .order_by(Unlock.created_at.asc())
                .first()
            )
            if lead.status == "completed":
                status_label = "Completed"
            elif assigned_fundi:
                status_label = "Unlocked by Verified Artisan"
            else:
                status_label = "Submitted"

    return render_template(
        "track.html",
        lead=lead,
        status_label=status_label,
        assigned_fundi=assigned_fundi,
        lookup_error=lookup_error,
        tracking_whatsapp_url=tracking_whatsapp_url(lead) if lead else "",
        sponsor_ads=active_sponsor_ads("track_middle"),
    )


@app.route("/fundis", methods=["GET", "POST"])
@limiter.limit(
    "10 per minute",
    methods=["POST"],
    exempt_when=lambda: request.form.get("action") != "login",
)
def fundis():
    if request.method == "POST":
        action = request.form.get("action")
        phone = request.form.get("phone", "").strip()
        pin = request.form.get("pin", "").strip()

        if not valid_kenyan_phone(phone) or not re.fullmatch(r"\d{4}", pin):
            flash("Use a valid 07/01 Kenyan number and a four-digit PIN.", "error")
            return redirect(url_for("fundis"))

        if action == "register":
            name = request.form.get("fundi_name", "").strip()
            trades = request.form.getlist("trade_categories")
            training_background = request.form.get("training_background", "").strip()
            certification = request.form.get("certification", "").strip()
            institution = request.form.get("institution", "").strip()
            zones = request.form.getlist("service_zones")
            referral_code = request.form.get("referral_code", "").strip().upper()
            referrer = None
            if not validate_fundi_profile(
                name, trades, training_background, certification, institution, zones
            ):
                flash(
                    "Add your name, trade, service zone, and training background. VTC/NITA and combined backgrounds also need a qualification or institution.",
                    "error",
                )
                return redirect(url_for("fundis"))
            if referral_code:
                referrer = Fundi.query.filter_by(referral_code=referral_code).first()
                if not referrer or referrer.phone == phone:
                    flash("That referral code is not valid. Check it and try again.", "error")
                    return redirect(url_for("fundis"))
            fundi = Fundi(
                phone=phone,
                fundi_name=name,
                training_background=training_background,
                certification=certification,
                institution=institution,
                pin_hash=generate_password_hash(pin),
                referral_code=generate_referral_code(),
                referred_by_id=referrer.id if referrer else None,
            )
            fundi.trades = trades
            fundi.zones = zones
            db.session.add(fundi)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("That phone number already has an account. Please log in.", "error")
                return redirect(url_for("fundis"))
            session.clear()
            session["fundi_id"] = fundi.id
            flash("Account created. Admin verification is required before unlocking leads.", "success")
            return redirect(url_for("fundis"))

        if action == "login":
            fundi = Fundi.query.filter_by(phone=phone).first()
            if not fundi or not check_password_hash(fundi.pin_hash, pin):
                flash("Phone number or PIN is incorrect.", "error")
                return redirect(url_for("fundis"))
            session.clear()
            session["fundi_id"] = fundi.id
            return redirect(url_for("fundis"))

        flash("Choose login or registration to continue.", "error")
        return redirect(url_for("fundis"))

    fundi = get_signed_in_fundi()
    share_message = ""
    referral_message = ""
    profile_url = ""
    matching_leads = 0
    unlocked_contacts = 0
    manual_payments = []
    paybill_leads = []
    if fundi:
        trades = ", ".join(fundi.trades) or "local"
        credentials = " · ".join(
            value
            for value in (fundi.training_background, fundi.credential_label)
            if value
        ) or "experienced local artisan"
        profile_url = (
            f"{request.host_url.rstrip('/')}"
            f"{url_for('public_fundi_profile', fundi_id=fundi.id)}"
        )
        share_message = (
            f"Habari! Need a trusted {trades} artisan in Ol Kalou or Nyandarua? "
            f"I am {fundi.fundi_name or 'your local artisan'} ({credentials}). "
            "Quality work, fair rates, and fast response. Book me directly on KaziPro "
            f"here: {profile_url}"
        )
        referral_url = (
            f"{request.host_url.rstrip('/')}"
            f"{url_for('fundis', referral_code=fundi.referral_code)}"
        )
        referral_message = (
            f"Habari! I am {fundi.fundi_name or 'a local artisan'}, a {trades} "
            "artisan serving Ol Kalou and Nyandarua. Join KaziPro and enter my referral "
            f"code {fundi.referral_code} when you register. I receive one free lead "
            f"credit after your profile is verified. Sign up here: {referral_url}"
        )
        matching_leads = matching_lead_count(fundi)
        unlocked_contacts = Unlock.query.filter_by(fundi_id=fundi.id).count()
        manual_payments = (
            ManualPayment.query.filter_by(fundi_id=fundi.id)
            .order_by(ManualPayment.created_at.desc())
            .limit(20)
            .all()
        )
        unlocked_lead_ids = {
            row[0] for row in db.session.query(Unlock.lead_id).filter_by(fundi_id=fundi.id)
        }
        unlock_counts = dict(
            db.session.query(Unlock.lead_id, func.count(Unlock.id))
            .group_by(Unlock.lead_id)
            .all()
        )
        open_leads = Lead.query.filter_by(status="open").order_by(Lead.created_at.desc()).all()
        paybill_leads = [
            lead
            for lead in open_leads
            if lead.id not in unlocked_lead_ids
            and unlock_counts.get(lead.id, 0) < MAX_UNLOCKS_PER_LEAD
        ]
    return render_template(
        "fundis.html",
        fundi=fundi,
        category_catalog=CATEGORY_CATALOG,
        service_zones=SERVICE_ZONES,
        areas=AREAS,
        matching_leads=matching_leads,
        unlocked_contacts=unlocked_contacts,
        share_message=share_message,
        profile_url=profile_url,
        referral_message=referral_message,
        referral_code=request.args.get("referral_code", "").strip().upper(),
        manual_payments=manual_payments,
        paybill_leads=paybill_leads,
        paybill_business_no=PAYBILL_BUSINESS_NO,
        paybill_account_no=PAYBILL_ACCOUNT_NO,
        paybill_credit_packages=PAYBILL_CREDIT_PACKAGES.items(),
        demo_mode=app.config["DEMO_MODE"],
        intasend_test_mode=app.config["INTASEND_TEST_MODE"],
    )


@app.post("/fundis/paybill")
@fundi_login_required
def submit_paybill_payment():
    fundi = get_signed_in_fundi()
    if not fundi:
        abort(401)

    mpesa_code = request.form.get("mpesa_code", "").strip().upper()
    sender_phone = request.form.get("sender_phone", "").strip()
    try:
        amount_kes = int(request.form.get("amount_kes", ""))
    except ValueError:
        amount_kes = 0
    lead_id_value = request.form.get("lead_id", "").strip()

    if not re.fullmatch(r"[A-Z0-9]{10}", mpesa_code):
        flash("Enter the 10-character M-Pesa transaction code from your receipt.", "error")
        return redirect(url_for("fundis") + "#paybill")
    if not valid_kenyan_phone(sender_phone):
        flash("Enter the Kenyan phone number used to make the Paybill payment.", "error")
        return redirect(url_for("fundis") + "#paybill")
    credits_requested = PAYBILL_CREDIT_PACKAGES.get(amount_kes)
    if not credits_requested:
        flash("Choose one of the listed Paybill credit packages.", "error")
        return redirect(url_for("fundis") + "#paybill")

    lead = None
    if lead_id_value:
        try:
            lead_id = int(lead_id_value)
        except ValueError:
            lead_id = 0
        lead = db.session.get(Lead, lead_id)
        if (
            not lead
            or lead.status != "open"
            or Unlock.query.filter_by(fundi_id=fundi.id, lead_id=lead.id).first()
            or Unlock.query.filter_by(lead_id=lead.id).count() >= MAX_UNLOCKS_PER_LEAD
        ):
            flash("That job is no longer available for a direct unlock. Choose another or buy credits.", "error")
            return redirect(url_for("fundis") + "#paybill")

    if ManualPayment.query.filter_by(mpesa_code=mpesa_code).first():
        flash("That M-Pesa transaction code has already been submitted.", "error")
        return redirect(url_for("fundis") + "#paybill")

    submission = ManualPayment(
        fundi_id=fundi.id,
        lead_id=lead.id if lead else None,
        amount_kes=amount_kes,
        mpesa_code=mpesa_code,
        sender_phone=sender_phone,
        credits_requested=credits_requested,
    )
    db.session.add(submission)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if ManualPayment.query.filter_by(mpesa_code=mpesa_code).first():
            flash("That M-Pesa transaction code has already been submitted.", "error")
            return redirect(url_for("fundis") + "#paybill")
        raise
    receipt_message = (
        "Habari Admin, please review my KaziPro M-Pesa Paybill payment.\n"
        f"Artisan: {fundi.fundi_name or 'Name not provided'}\n"
        f"Transaction code: {submission.mpesa_code}\n"
        f"Amount: KES {submission.amount_kes} · "
        f"Package: {submission.credits_requested} credit(s)\n"
        f"Paybill 522522 · Account 7971204\n"
        f"Portal: {app.config['PUBLIC_SITE_URL'].rstrip('/')}/fundis"
    )
    flash_with_whatsapp(
        "Payment code submitted. Your credits will be added after admin verification.",
        app.config["ADMIN_WHATSAPP_PHONE"] or None,
        receipt_message,
        "Notify Admin on WhatsApp for Fast Approval",
    )
    return redirect(url_for("fundis") + "#paybill")


@app.post("/fundis/profile")
@fundi_login_required
def update_fundi_profile():
    fundi = get_signed_in_fundi()
    if not fundi:
        abort(401)
    name = request.form.get("fundi_name", "").strip()
    trades = request.form.getlist("trade_categories")
    training_background = request.form.get("training_background", "").strip()
    certification = request.form.get("certification", "").strip()
    institution = request.form.get("institution", "").strip()
    zones = request.form.getlist("service_zones")
    if not validate_fundi_profile(
        name, trades, training_background, certification, institution, zones
    ):
        flash(
            "Complete your name, trades, service zones, and training background. "
            "VTC/NITA and combined backgrounds also need a qualification or institution.",
            "error",
        )
        return redirect(url_for("fundis"))
    fundi.fundi_name = name
    fundi.trades = trades
    fundi.training_background = training_background
    fundi.certification = certification
    fundi.institution = institution
    fundi.zones = zones
    db.session.commit()
    flash("Your public artisan profile has been updated.", "success")
    return redirect(url_for("fundis"))


@app.get("/fundi/<int:fundi_id>")
def public_fundi_profile(fundi_id):
    fundi = db.session.get(Fundi, fundi_id)
    if not fundi:
        abort(404)
    return render_template("profile.html", fundi=fundi)


@app.get("/directory")
def directory():
    selected_trade = request.args.get("trade", "").strip()
    selected_ward = request.args.get("ward", "").strip()
    if selected_trade not in CATEGORIES:
        selected_trade = ""
    if selected_ward not in SERVICE_ZONES:
        selected_ward = ""

    completed_job_counts = dict(
        db.session.query(Unlock.fundi_id, func.count(func.distinct(Lead.id)))
        .join(Lead, Unlock.lead_id == Lead.id)
        .filter(Lead.status == "completed")
        .group_by(Unlock.fundi_id)
        .all()
    )
    verified_fundis = Fundi.query.filter_by(verified=True).order_by(Fundi.fundi_name.asc()).all()
    verified_fundis = [
        fundi
        for fundi in verified_fundis
        if (not selected_trade or selected_trade in fundi.trades)
        and (not selected_ward or selected_ward in fundi.zones)
    ]
    return render_template(
        "directory.html",
        fundis=verified_fundis,
        categories=CATEGORY_CATALOG,
        service_zones=SERVICE_ZONES,
        selected_trade=selected_trade,
        selected_ward=selected_ward,
        completed_job_counts=completed_job_counts,
        sponsor_ads=active_sponsor_ads("directory_top"),
    )


@app.post("/fundis/logout")
def fundi_logout():
    session.pop("fundi_id", None)
    flash("You have been logged out.", "success")
    return redirect(url_for("fundis"))


@app.get("/api/leads")
@fundi_login_required
def api_leads():
    fundi = get_signed_in_fundi()
    if not fundi:
        return jsonify(error="Please log in again."), 401
    query = Lead.query.filter_by(status="open")
    category = request.args.get("category", "")
    area = request.args.get("area", "")
    alerts_only = request.args.get("alerts") == "1"
    if alerts_only:
        if fundi.verified and fundi.trades:
            query = query.filter(Lead.category.in_(fundi.trades))
        else:
            query = query.filter(Lead.id == -1)
    elif category in CATEGORIES:
        query = query.filter_by(category=category)
    if not alerts_only and area in AREAS:
        query = query.filter_by(area=area)

    leads = query.order_by(Lead.created_at.desc()).all()
    payload = []
    for lead in leads:
        unlocked = Unlock.query.filter_by(fundi_id=fundi.id, lead_id=lead.id).first()
        used_spots = Unlock.query.filter_by(lead_id=lead.id).count()
        matches_profile = (
            fundi.verified
            and lead.category in fundi.trades
            and service_area_matches(lead.area, fundi.zones)
        )
        if alerts_only and (
            not matches_profile or unlocked or used_spots >= MAX_UNLOCKS_PER_LEAD
        ):
            continue
        item = {
            "id": lead.id,
            "reference": lead.reference,
            "category": lead.category,
            "sub_service": lead.sub_service,
            "area": lead.area,
            "urgency": lead.urgency,
            "description": lead.description,
            "created_at": lead.created_at.isoformat(),
            "spots_left": max(0, MAX_UNLOCKS_PER_LEAD - used_spots),
            "unlocked": unlocked is not None,
            "customer_phone": lead.customer_phone if unlocked else mask_phone(lead.customer_phone),
            "can_unlock": fundi.verified and (unlocked is not None or used_spots < MAX_UNLOCKS_PER_LEAD),
            "matches_profile": matches_profile,
        }
        payload.append(item)
    return jsonify(leads=payload, credits=fundi.credits, verified=fundi.verified)


@app.post("/api/leads/<int:lead_id>/unlock")
@fundi_login_required
def api_unlock(lead_id):
    fundi = get_signed_in_fundi()
    lead = db.session.get(Lead, lead_id)
    if not fundi or not lead:
        return jsonify(error="This job could not be found."), 404
    if not fundi.verified:
        return jsonify(error="Your account needs admin verification before unlocking leads."), 403
    if fundi.credits < 1:
        return jsonify(error="No trial credits remain. Use M-Pesa to unlock this customer."), 402
    if Unlock.query.filter_by(fundi_id=fundi.id, lead_id=lead.id).first():
        return jsonify(error="This customer is already unlocked."), 409
    if lead.status != "open" or Unlock.query.filter_by(lead_id=lead.id).count() >= MAX_UNLOCKS_PER_LEAD:
        return jsonify(error="This job is closed or all artisan spots have been taken."), 409

    fundi.credits -= 1
    success, message = unlock_lead(fundi, lead)
    if not success:
        db.session.rollback()
        return jsonify(error=message), 409
    db.session.commit()
    dispatch_job_unlocked_notification(lead, fundi)
    return jsonify(message=message, credits=fundi.credits)


@app.post("/api/pay/stk-push")
@fundi_login_required
def stk_push():
    fundi = get_signed_in_fundi()
    data = request.get_json(silent=True) or {}
    lead = db.session.get(Lead, data.get("lead_id"))
    if not fundi or not lead:
        return jsonify(error="This job could not be found."), 404
    if not fundi.verified:
        return jsonify(error="Your account needs admin verification before unlocking leads."), 403
    if Unlock.query.filter_by(fundi_id=fundi.id, lead_id=lead.id).first():
        return jsonify(error="This customer is already unlocked."), 409
    if lead.status != "open" or Unlock.query.filter_by(lead_id=lead.id).count() >= MAX_UNLOCKS_PER_LEAD:
        return jsonify(error="This job is closed or all artisan spots have been taken."), 409
    mpesa_phone = str(data.get("mpesa_phone", "")).strip()
    simulate = data.get("simulate") is True
    if not simulate and not valid_kenyan_phone(mpesa_phone):
        return jsonify(error="Enter a valid 07/01 Kenyan M-Pesa number."), 400

    payment = Payment(
        reference=str(uuid.uuid4()),
        fundi_id=fundi.id,
        lead_id=lead.id,
        amount=LEAD_PRICE_KES,
    )
    db.session.add(payment)
    db.session.flush()

    if simulate:
        if not app.config["DEMO_MODE"] or not app.config["INTASEND_TEST_MODE"]:
            db.session.rollback()
            return jsonify(error="Payment simulation is currently disabled."), 403
        payment.simulated = True
        ok, message = unlock_lead(fundi, lead, payment)
        if not ok:
            db.session.rollback()
            return jsonify(error=message), 409
        db.session.commit()
        dispatch_job_unlocked_notification(lead, fundi)
        return jsonify(message="Test payment simulated. Customer number unlocked.", simulated=True)

    secret_key = app.config["INTASEND_SECRET_KEY"]
    if not secret_key or secret_key.startswith("your_"):
        db.session.rollback()
        return jsonify(error="IntaSend is not configured. Set INTASEND_SECRET_KEY in .env."), 503

    callback_url = f"{app.config['BASE_URL']}{url_for('payment_webhook')}"
    payload = {
        "amount": LEAD_PRICE_KES,
        "phone_number": normalize_phone(mpesa_phone),
        "api_ref": payment.reference,
        "comment": f"KaziPro lead {lead.reference}",
        "callback_url": callback_url,
    }
    try:
        response = requests.post(
            "https://api.intasend.com/api/v1/payment/mpesa-stk-push/",
            json=payload,
            headers={"Authorization": f"Bearer {secret_key}", "Content-Type": "application/json"},
            timeout=20,
        )
        response.raise_for_status()
        provider_result = response.json()
    except requests.RequestException:
        db.session.rollback()
        logger.exception("IntaSend STK push request failed")
        return jsonify(error="M-Pesa could not be reached. Please try again shortly."), 502
    except ValueError:
        db.session.rollback()
        logger.error("IntaSend returned a non-JSON response")
        return jsonify(error="M-Pesa returned an unexpected response. Please try again."), 502

    provider_invoice = provider_result.get("invoice") or {}
    invoice_id = provider_result.get("invoice_id") or provider_result.get("id")
    if isinstance(provider_invoice, dict):
        invoice_id = invoice_id or provider_invoice.get("invoice_id") or provider_invoice.get("id")
    payment.provider_invoice_id = str(invoice_id) if invoice_id else None
    db.session.commit()
    return jsonify(
        message=provider_result.get("detail", "Check your phone and enter your M-Pesa PIN."),
        payment_reference=payment.reference,
    )


@app.post("/api/pay/webhook")
@csrf.exempt
def payment_webhook():
    data = request.get_json(silent=True) or {}
    invoice = data.get("invoice")
    if not isinstance(invoice, dict):
        invoice = {}
    invoice_id = data.get("invoice_id") or invoice.get("invoice_id") or invoice.get("id")
    api_ref = data.get("api_ref")
    payment = None
    if api_ref:
        payment = Payment.query.filter_by(reference=str(api_ref)).first()
    if not payment and invoice_id:
        payment = Payment.query.filter_by(provider_invoice_id=str(invoice_id)).first()
    if not payment:
        return jsonify(error="Payment reference not found."), 404
    if payment.status == "completed":
        return jsonify(message="Already processed."), 200
    if not app.config["INTASEND_SECRET_KEY"]:
        logger.error("Rejected IntaSend webhook without configured API credentials")
        return jsonify(error="Payment verification is unavailable."), 503

    verify_id = str(invoice_id or payment.provider_invoice_id or "")
    if not verify_id:
        return jsonify(error="Payment invoice ID is missing."), 400
    try:
        verification = requests.get(
            "https://api.intasend.com/api/v1/payment/status/",
            params={"invoice_id": verify_id},
            headers={"Authorization": f"Bearer {app.config['INTASEND_SECRET_KEY']}"},
            timeout=15,
        )
        verification.raise_for_status()
        verified_data = verification.json()
    except requests.RequestException:
        logger.exception("Could not verify IntaSend payment callback")
        return jsonify(error="Could not verify payment. Please retry the callback."), 502
    except ValueError:
        logger.error("IntaSend payment status response was not JSON")
        return jsonify(error="Could not verify payment."), 502

    verified_invoice_data = verified_data.get("invoice")
    if not isinstance(verified_invoice_data, dict):
        verified_invoice_data = {}
    state = str(
        verified_data.get("state")
        or verified_data.get("status")
        or verified_invoice_data.get("state")
        or verified_invoice_data.get("status")
        or ""
    ).upper()
    verified_invoice = (
        verified_data.get("invoice_id")
        or verified_data.get("id")
        or verified_invoice_data.get("invoice_id")
        or verified_invoice_data.get("id")
    )
    try:
        verified_amount = Decimal(
            str(
                verified_data.get(
                    "value",
                    verified_data.get(
                        "amount", verified_invoice_data.get("value", verified_invoice_data.get("amount", 0))
                    ),
                )
            )
        )
    except (InvalidOperation, TypeError, ValueError):
        verified_amount = Decimal("0")
    if str(verified_invoice or verify_id) != verify_id or state not in {"COMPLETE", "COMPLETED", "SUCCESS"}:
        payment.status = "failed"
        db.session.commit()
        return jsonify(message="Payment is not complete."), 200
    if verified_amount != Decimal(payment.amount):
        logger.warning("IntaSend payment amount mismatch for reference %s", payment.reference)
        payment.status = "failed"
        db.session.commit()
        return jsonify(error="Payment amount did not match."), 400

    fundi = db.session.get(Fundi, payment.fundi_id)
    lead = db.session.get(Lead, payment.lead_id)
    if not fundi or not lead:
        payment.status = "failed"
        db.session.commit()
        return jsonify(error="Payment account or job no longer exists."), 404
    ok, message = unlock_lead(fundi, lead, payment)
    if not ok:
        payment.status = "failed"
        db.session.commit()
        return jsonify(error=message), 409
    db.session.commit()
    dispatch_job_unlocked_notification(lead, fundi)
    return jsonify(message="Payment verified and customer unlocked."), 200


def new_lead_whatsapp_message(lead):
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    return (
        f"🔔 NEW KAZIPRO LEAD: {lead.category} needed in {lead.area} "
        f"({lead.urgency}). Log in now to unlock customer contact before another "
        f"artisan takes it 👉 {site_url}/fundis"
    )


def customer_whatsapp_message(lead, fundi):
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    pro_name = fundi.fundi_name or "a verified artisan"
    return (
        f"Good news {lead.customer_name}! Verified artisan {pro_name} has accepted "
        f"your {lead.category} request (Ref: {lead.reference}) and will contact you "
        f"shortly. Track anytime: {site_url}/track"
    )


@app.route("/admin", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def admin():
    if request.method == "POST":
        if request.form.get("action") == "logout":
            session.pop("is_admin", None)
            session.pop("is_demo_admin", None)
            return redirect(url_for("admin"))
        if request.form.get("demo_login") == "true":
            if not app.config["DEMO_MODE"]:
                abort(403)
            session.clear()
            session["is_admin"] = True
            session["is_demo_admin"] = True
            return redirect(url_for("admin"))
        if request.form.get("password", "") != app.config["ADMIN_PASSWORD"]:
            flash("That admin password is incorrect.", "error")
            return redirect(url_for("admin"))
        session.clear()
        session["is_admin"] = True
        if app.config["DEMO_MODE"] and app.config["ADMIN_PASSWORD"] == "admin1234":
            session["is_demo_admin"] = True
        return redirect(url_for("admin"))
    if not session.get("is_admin"):
        return render_template("admin.html", is_admin=False, is_demo_admin=False)

    leads = (
        Lead.query.options(selectinload(Lead.unlocks).selectinload(Unlock.fundi))
        .order_by(Lead.created_at.desc())
        .all()
    )
    fundis = Fundi.query.order_by(Fundi.created_at.desc()).all()
    marketing_leads = MarketingLead.query.order_by(
        MarketingLead.created_at.desc()
    ).all()
    training_students = TrainingStudent.query.order_by(
        TrainingStudent.created_at.desc()
    ).all()
    training_stats = {
        "total": len(training_students),
        "laptop_capable": sum(
            student.device_type in {"Laptop", "Both Laptop & Phone"}
            for student in training_students
        ),
        "phone_capable": sum(
            student.device_type
            in {"Android Smartphone", "iPhone", "Both Laptop & Phone"}
            for student in training_students
        ),
    }
    can_send_whatsapp = bool(
        app.config["ALLOW_ADMIN_ACTIONS"] and not session.get("is_demo_admin")
    )
    pro_whatsapp_by_lead = {}
    customer_whatsapp_by_lead = {}
    review_whatsapp_by_lead = {}
    if can_send_whatsapp:
        for lead in leads:
            if lead.status == "open":
                pro_alerts = []
                message = new_lead_whatsapp_message(lead)
                for fundi in fundis:
                    if (
                        fundi.verified
                        and lead.category in fundi.trades
                        and service_area_matches(lead.area, fundi.zones)
                    ):
                        whatsapp_url = build_whatsapp_url(fundi.phone, message)
                        if whatsapp_url:
                            pro_alerts.append(
                                {
                                    "name": fundi.fundi_name or fundi.phone,
                                    "url": whatsapp_url,
                                }
                            )
                pro_whatsapp_by_lead[lead.id] = pro_alerts

            customer_alerts = []
            for unlock in lead.unlocks:
                fundi = unlock.fundi
                if not fundi or not fundi.verified:
                    continue
                whatsapp_url = build_whatsapp_url(
                    lead.customer_phone, customer_whatsapp_message(lead, fundi)
                )
                if whatsapp_url:
                    customer_alerts.append(
                        {
                            "name": fundi.fundi_name or "Verified artisan",
                            "url": whatsapp_url,
                        }
                    )
            customer_whatsapp_by_lead[lead.id] = customer_alerts
            if lead.unlocks or lead.status == "completed":
                site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
                review_message = (
                    f"Habari {lead.customer_name}! Thank you for using KaziPro for "
                    f"your {lead.category} request in {lead.area}. Please share a quick "
                    "5-star review to help other Ol Kalou & Nyandarua neighbors 👉 "
                    f"{site_url}/#reviews"
                )
                review_url = build_whatsapp_url(lead.customer_phone, review_message)
                if review_url:
                    review_whatsapp_by_lead[lead.id] = review_url
    pending_paybill_payments = []
    sponsors = []
    if app.config["ALLOW_ADMIN_ACTIONS"] and not session.get("is_demo_admin"):
        pending_paybill_payments = (
            ManualPayment.query.filter_by(status="pending")
            .order_by(ManualPayment.created_at.asc())
            .all()
        )
    sponsors = SponsorAd.query.order_by(SponsorAd.created_at.desc()).all()
    customer_reviews = (
        CustomerReview.query.order_by(
            CustomerReview.is_approved.asc(),
            CustomerReview.created_at.desc(),
        )
        .limit(100)
        .all()
    )
    stats = {
        "trades": len(CATEGORY_CATALOG),
        "leads": Lead.query.count(),
        "fundis": Fundi.query.count(),
        "verified_fundis": Fundi.query.filter_by(verified=True).count(),
        "unlocks": Unlock.query.count(),
        "revenue": (
            db.session.query(func.coalesce(func.sum(Payment.amount), 0))
            .filter_by(status="completed", simulated=False)
            .scalar()
            + db.session.query(func.coalesce(func.sum(ManualPayment.amount_kes), 0))
            .filter_by(status="approved")
            .scalar()
        ),
    }
    visit_counts = (
        db.session.query(
            VisitLog.utm_source,
            VisitLog.device_type,
            func.count(VisitLog.id),
        )
        .filter(VisitLog.path.in_(TRACKED_VISIT_PATHS))
        .group_by(VisitLog.utm_source, VisitLog.device_type)
        .all()
    )
    source_breakdown = {}
    for source, device, count in visit_counts:
        source_breakdown.setdefault(
            source,
            {
                "source": MARKETING_SOURCE_LABELS.get(source, "Other"),
                "total": 0,
                "mobile": 0,
                "desktop": 0,
            },
        )
        source_breakdown[source]["total"] += count
        if device == "Mobile":
            source_breakdown[source]["mobile"] += count
        else:
            source_breakdown[source]["desktop"] += count
    source_breakdown = sorted(
        source_breakdown.values(), key=lambda row: row["total"], reverse=True
    )
    marketing_stats = {
        "clicks": VisitLog.query.filter(VisitLog.path.in_(TRACKED_VISIT_PATHS)).count(),
        "unique_visitors": (
            db.session.query(func.count(func.distinct(VisitLog.visitor_hash)))
            .filter(VisitLog.path.in_(TRACKED_VISIT_PATHS))
            .scalar()
            or 0
        ),
        "installs": VisitLog.query.filter_by(path="/pwa-install").count(),
        "leads": MarketingLead.query.count(),
    }
    return render_template(
        "admin.html",
        is_admin=True,
        is_demo_admin=session.get("is_demo_admin", False),
        leads=leads,
        fundis=fundis,
        marketing_leads=marketing_leads,
        training_students=training_students,
        training_stats=training_stats,
        pending_paybill_payments=pending_paybill_payments,
        can_send_whatsapp=can_send_whatsapp,
        pro_whatsapp_by_lead=pro_whatsapp_by_lead,
        customer_whatsapp_by_lead=customer_whatsapp_by_lead,
        review_whatsapp_by_lead=review_whatsapp_by_lead,
        customer_reviews=customer_reviews,
        sponsors=sponsors,
        sponsor_placements=SPONSOR_PLACEMENTS,
        stats=stats,
        marketing_stats=marketing_stats,
        source_breakdown=source_breakdown,
        top_requested_trades=TOP_REQUESTED_TRADES,
    )


@app.post("/admin/reviews/<int:review_id>/<action>")
@admin_login_required
def admin_customer_review_action(review_id, action):
    review = db.session.get(CustomerReview, review_id)
    if review is None:
        abort(404)
    if action == "approve":
        if review.is_sample:
            abort(403)
        review.is_approved = True
        message = "Customer review approved and published."
    elif action == "delete":
        db.session.delete(review)
        message = "Customer review deleted."
    else:
        abort(404)
    db.session.commit()
    flash(message, "success")
    return redirect(url_for("admin") + "#customer-reviews")


@app.post("/admin/reviews")
@admin_login_required
def admin_customer_review_create():
    reviewer_name = request.form.get("reviewer_name", "").strip()
    ward = request.form.get("ward", "").strip()
    trade_name = request.form.get("trade_name", "").strip()
    comment = request.form.get("comment", "").strip()
    try:
        rating = int(request.form.get("rating", ""))
    except ValueError:
        rating = 0
    if (
        not reviewer_name
        or len(reviewer_name) > 80
        or not ward
        or len(ward) > 120
        or not trade_name
        or len(trade_name) > 80
        or not comment
        or len(comment) > 2000
        or rating not in range(1, 6)
    ):
        flash("Check the reviewer, location, trade, rating, and review text.", "error")
        return redirect(url_for("admin") + "#customer-reviews")
    db.session.add(
        CustomerReview(
            reviewer_name=reviewer_name,
            ward=ward,
            trade_name=trade_name,
            rating=rating,
            comment=comment,
            is_approved=request.form.get("is_approved") == "true",
        )
    )
    db.session.commit()
    flash("Customer review added.", "success")
    return redirect(url_for("admin") + "#customer-reviews")


@app.post("/admin/reviews/<int:review_id>/edit")
@admin_login_required
def admin_customer_review_edit(review_id):
    review = db.session.get(CustomerReview, review_id)
    if review is None:
        abort(404)
    reviewer_name = request.form.get("reviewer_name", "").strip()
    ward = request.form.get("ward", "").strip()
    trade_name = request.form.get("trade_name", "").strip()
    comment = request.form.get("comment", "").strip()
    try:
        rating = int(request.form.get("rating", ""))
    except ValueError:
        rating = 0
    if (
        not reviewer_name
        or len(reviewer_name) > 80
        or not ward
        or len(ward) > 120
        or not trade_name
        or len(trade_name) > 80
        or not comment
        or len(comment) > 2000
        or rating not in range(1, 6)
    ):
        flash("Check the reviewer, location, trade, rating, and review text.", "error")
        return redirect(url_for("admin") + "#customer-reviews")
    review.reviewer_name = reviewer_name
    review.ward = ward
    review.trade_name = trade_name
    review.comment = comment
    review.rating = rating
    review.is_approved = request.form.get("is_approved") == "true"
    db.session.commit()
    flash("Customer review updated.", "success")
    return redirect(url_for("admin") + "#customer-reviews")


@app.post("/admin/sponsors")
@admin_login_required
def admin_sponsor_create():
    business_name = request.form.get("business_name", "").strip()
    tagline = request.form.get("tagline", "").strip()
    phone = request.form.get("phone", "").strip()
    whatsapp_url = request.form.get("whatsapp_url", "").strip()
    website_url = request.form.get("website_url", "").strip()
    badge_text = request.form.get("badge_text", "").strip()
    placement = request.form.get("placement", "").strip()

    if (
        not business_name
        or len(business_name) > 120
        or not tagline
        or len(tagline) > 240
        or len(phone) > 16
        or (phone and not valid_kenyan_phone(phone))
        or len(whatsapp_url) > 512
        or len(website_url) > 512
        or len(badge_text) > 80
        or placement not in SPONSOR_PLACEMENTS
    ):
        error = "Check the sponsor name, tagline, phone, and placement."
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(error, "error")
        return redirect(url_for("admin") + "#sponsors")

    if phone and not whatsapp_url:
        message = urlencode({"text": f"Hello, I found {business_name} on KaziPro."})
        whatsapp_url = f"https://wa.me/{normalize_phone(phone)}?{message}"
    if (
        not whatsapp_url
        and not website_url
        or (whatsapp_url and not valid_ad_destination(whatsapp_url))
        or (website_url and not valid_ad_destination(website_url))
    ):
        error = "Add a valid HTTPS WhatsApp or website link for this sponsor."
        if wants_json_response():
            return jsonify(ok=False, error=error), 400
        flash(error, "error")
        return redirect(url_for("admin") + "#sponsors")

    db.session.add(
        SponsorAd(
            business_name=business_name,
            tagline=tagline,
            phone=phone,
            whatsapp_url=whatsapp_url,
            website_url=website_url,
            badge_text=badge_text or "Sponsored · KaziPro Partner",
            placement=placement,
        )
    )
    db.session.commit()
    success_message = f"Sponsor banner for {business_name} added."
    if wants_json_response():
        return jsonify(ok=True, message=success_message)
    flash(success_message, "success")
    return redirect(url_for("admin") + "#sponsors")


@app.post("/admin/sponsors/<int:ad_id>/edit")
@admin_login_required
def admin_sponsor_edit(ad_id):
    ad = db.session.get(SponsorAd, ad_id)
    if ad is None:
        abort(404)
    business_name = request.form.get("business_name", "").strip()
    tagline = request.form.get("tagline", "").strip()
    phone = request.form.get("phone", "").strip()
    whatsapp_url = request.form.get("whatsapp_url", "").strip()
    website_url = request.form.get("website_url", "").strip()
    badge_text = request.form.get("badge_text", "").strip()
    placement = request.form.get("placement", "").strip()
    if (
        not business_name
        or len(business_name) > 120
        or not tagline
        or len(tagline) > 240
        or len(phone) > 16
        or (phone and not valid_kenyan_phone(phone))
        or len(whatsapp_url) > 512
        or len(website_url) > 512
        or len(badge_text) > 80
        or placement not in SPONSOR_PLACEMENTS
    ):
        flash("Check the sponsor name, tagline, phone, and placement.", "error")
        return redirect(url_for("admin") + "#sponsors")
    if phone and not whatsapp_url:
        whatsapp_url = build_whatsapp_url(
            phone, f"Hello, I found {business_name} on KaziPro."
        )
    if (
        not whatsapp_url
        and not website_url
        or (whatsapp_url and not valid_ad_destination(whatsapp_url))
        or (website_url and not valid_ad_destination(website_url))
    ):
        flash("Add a valid HTTPS WhatsApp or website link for this sponsor.", "error")
        return redirect(url_for("admin") + "#sponsors")
    ad.business_name = business_name
    ad.tagline = tagline
    ad.phone = phone
    ad.whatsapp_url = whatsapp_url
    ad.website_url = website_url
    ad.badge_text = badge_text or "Sponsored · KaziPro Partner"
    ad.placement = placement
    db.session.commit()
    flash(f"Sponsor banner for {business_name} updated.", "success")
    return redirect(url_for("admin") + "#sponsors")


@app.post("/admin/sponsors/<int:ad_id>/toggle")
@admin_login_required
def admin_sponsor_toggle(ad_id):
    ad = db.session.get(SponsorAd, ad_id)
    if not ad:
        abort(404)
    ad.is_active = not ad.is_active
    db.session.commit()
    flash(f"{ad.business_name} sponsor banner {'activated' if ad.is_active else 'paused'}.", "success")
    return redirect(url_for("admin") + "#sponsors")


@app.post("/admin/sponsors/<int:ad_id>/delete")
@admin_login_required
def admin_sponsor_delete(ad_id):
    ad = db.session.get(SponsorAd, ad_id)
    if not ad:
        abort(404)
    business_name = ad.business_name
    db.session.delete(ad)
    db.session.commit()
    flash(f"{business_name} sponsor banner deleted.", "success")
    return redirect(url_for("admin") + "#sponsors")


def csv_safe(value):
    text = "" if value is None else str(value)
    if text.lstrip(" \t\r\n\ufeff").startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{text}"
    return text


@app.get("/admin/export-leads.csv")
def export_leads_csv():
    if not session.get("is_admin"):
        return redirect(url_for("admin"))
    mask_contacts = session.get("is_demo_admin") or not app.config["ALLOW_ADMIN_ACTIONS"]
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "Lead type",
            "Reference",
            "Name",
            "Phone",
            "Interest / service",
            "Area / ward",
            "Status",
            "Source",
            "Created at",
        ]
    )
    for lead in Lead.query.order_by(Lead.created_at.desc()).all():
        writer.writerow(
            [
                csv_safe("Customer booking"),
                csv_safe(lead.reference),
                csv_safe(lead.customer_name),
                csv_safe(mask_phone(lead.customer_phone) if mask_contacts else lead.customer_phone),
                csv_safe(f"{lead.category} — {lead.sub_service}"),
                csv_safe(lead.area),
                csv_safe(lead.status),
                csv_safe("Customer booking"),
                csv_safe(lead.created_at.isoformat()),
            ]
        )
    for lead in MarketingLead.query.order_by(MarketingLead.created_at.desc()).all():
        writer.writerow(
            [
                csv_safe("Marketing callback"),
                csv_safe(lead.id),
                csv_safe(lead.name),
                csv_safe(mask_phone(lead.phone) if mask_contacts else lead.phone),
                csv_safe(lead.interest),
                csv_safe(lead.ward),
                csv_safe("Captured"),
                csv_safe(MARKETING_SOURCE_LABELS.get(lead.utm_source, "Other")),
                csv_safe(lead.created_at.isoformat()),
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="ol-kalou-leads.csv"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/admin/training/export.csv")
@admin_login_required
def export_training_students_csv():
    if session.get("is_demo_admin") or not app.config["ALLOW_ADMIN_ACTIONS"]:
        abort(403)

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "Full name",
            "WhatsApp phone",
            "Work Gmail",
            "Device",
            "Internet access",
            "National ID status",
            "Experience",
            "Payout readiness",
            "Status",
            "Registered at",
        ]
    )
    for student in TrainingStudent.query.order_by(
        TrainingStudent.created_at.desc()
    ).all():
        writer.writerow(
            [
                csv_safe(student.full_name),
                csv_safe(student.whatsapp_phone),
                csv_safe(student.work_gmail),
                csv_safe(student.device_type),
                csv_safe(student.internet_access),
                csv_safe(student.national_id_status),
                csv_safe(student.experience_level),
                csv_safe(student.payout_methods or "Not specified"),
                csv_safe(student.status),
                csv_safe(student.created_at.isoformat()),
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="kazipro-training-students.csv"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/admin/paybill/<int:payment_id>/<action>")
@admin_login_required
def admin_paybill_payment(payment_id, action):
    if action not in {"approve", "reject"}:
        abort(404)
    new_status = "approved" if action == "approve" else "rejected"
    changed = ManualPayment.query.filter_by(
        id=payment_id, status="pending"
    ).update({"status": new_status}, synchronize_session=False)
    if not changed:
        db.session.rollback()
        flash("This Paybill submission was already processed or could not be found.", "error")
        return redirect(url_for("admin") + "#paybill-verification")

    payment = db.session.get(ManualPayment, payment_id)
    if action == "reject":
        db.session.commit()
        flash(f"Paybill code {payment.mpesa_code} rejected.", "success")
        return redirect(url_for("admin") + "#paybill-verification")

    fundi = db.session.get(Fundi, payment.fundi_id)
    if not fundi:
        db.session.rollback()
        abort(404)
    fundi.credits += payment.credits_requested
    job_unlocked = False
    result_message = (
        f"Approved {payment.mpesa_code}; {payment.credits_requested} credit(s) added to "
        f"{fundi.fundi_name or fundi.phone}."
    )

    if payment.lead_id:
        lead = db.session.get(Lead, payment.lead_id)
        if not fundi.verified:
            result_message += " The artisan is not verified yet, so the selected job was not unlocked; credits remain available."
        elif not lead or lead.status != "open":
            result_message += " The selected job is no longer open; the credits remain on the artisan account."
        elif Unlock.query.filter_by(fundi_id=fundi.id, lead_id=lead.id).first():
            result_message += " The artisan already has this contact; all purchased credits remain on the account."
        elif Unlock.query.filter_by(lead_id=lead.id).count() >= MAX_UNLOCKS_PER_LEAD:
            result_message += " All spots for the selected job are taken; the credits remain on the artisan account."
        else:
            fundi.credits -= 1
            db.session.add(Unlock(fundi_id=fundi.id, lead_id=lead.id))
            job_unlocked = True
            result_message += f" One credit was used to unlock lead {lead.reference}."

    db.session.commit()
    site_url = app.config["PUBLIC_SITE_URL"].rstrip("/")
    receipt_message = (
        f"Good news {fundi.fundi_name or 'artisan'}! Your M-Pesa Paybill "
        f"522522 payment of KES {payment.amount_kes} (code {payment.mpesa_code}) "
        f"has been approved. Your current KaziPro balance is {fundi.credits} "
        f"lead credit(s). Account 7971204. Log in: "
        f"{site_url}/fundis"
    )
    dispatch_whatsapp_bot_notification(
        "paybill_approved",
        fundi.phone,
        fundi.fundi_name,
        receipt_message,
        {
            "payment_id": payment.id,
            "mpesa_code": payment.mpesa_code,
            "amount_kes": payment.amount_kes,
            "credits_added": payment.credits_requested,
            "credits_balance": fundi.credits,
            "paybill": "522522",
            "account": "7971204",
        },
    )
    if job_unlocked:
        dispatch_job_unlocked_notification(lead, fundi)
    flash_with_whatsapp(
        result_message,
        fundi.phone,
        receipt_message,
        "Send WhatsApp Receipt to Pro",
    )
    return redirect(url_for("admin") + "#paybill-verification")


def admin_lead_form_values():
    category = request.form.get("category", "").strip()
    sub_service = request.form.get("sub_service", "").strip()
    area = request.form.get("area", "").strip()
    urgency = request.form.get("urgency", "").strip()
    description = request.form.get("description", "").strip()
    customer_name = request.form.get("customer_name", "").strip()
    phone = normalize_tracking_phone(request.form.get("customer_phone", ""))
    status = request.form.get("status", "open").strip()
    valid = (
        category in CATEGORY_BY_NAME
        and sub_service in CATEGORY_BY_NAME.get(category, {}).get("sub_services", [])
        and valid_service_location(area)
        and urgency in URGENCIES
        and bool(description)
        and len(description) <= 1200
        and bool(customer_name)
        and len(customer_name) <= 80
        and valid_kenyan_phone(phone)
        and status in {"open", "closed", "completed"}
    )
    if not valid:
        return None
    return {
        "category": category,
        "sub_service": sub_service,
        "area": area,
        "urgency": urgency,
        "description": description,
        "customer_name": customer_name,
        "customer_phone": phone,
        "status": status,
    }


@app.post("/admin/leads")
@admin_login_required
def admin_create_lead():
    values = admin_lead_form_values()
    if values is None:
        flash("Check the job category, service, location, customer details, and phone.", "error")
        return redirect(url_for("admin") + "#leads")
    lead, _message = create_customer_lead(
        values["category"],
        values["sub_service"],
        values["area"],
        values["urgency"],
        values["description"],
        values["customer_name"],
        values["customer_phone"],
    )
    flash(f"Lead {lead.tracking_code} added.", "success")
    return redirect(url_for("admin") + "#leads")


@app.post("/admin/leads/<int:lead_id>/edit")
@admin_login_required
def admin_edit_lead(lead_id):
    lead = db.session.get(Lead, lead_id)
    if lead is None:
        abort(404)
    values = admin_lead_form_values()
    if values is None:
        flash("Check the job category, service, location, customer details, and phone.", "error")
        return redirect(url_for("admin") + "#leads")
    for field, value in values.items():
        setattr(lead, field, value)
    db.session.commit()
    flash(f"Lead {lead.tracking_code or lead.reference} updated.", "success")
    return redirect(url_for("admin") + "#leads")


@app.post("/admin/leads/<int:lead_id>/status")
@admin_login_required
def admin_lead_status(lead_id):
    lead = db.session.get(Lead, lead_id)
    if not lead:
        abort(404)
    status = request.form.get("status")
    if status not in {"open", "closed", "completed"}:
        abort(400)
    lead.status = status
    db.session.commit()
    flash(f"Lead {lead.reference} marked {status}.", "success")
    return redirect(url_for("admin") + "#leads")


@app.post("/admin/leads/<int:lead_id>/delete")
@admin_login_required
def admin_delete_lead(lead_id):
    lead = db.session.get(Lead, lead_id)
    if not lead:
        abort(404)
    db.session.delete(lead)
    db.session.commit()
    flash("Lead deleted.", "success")
    return redirect(url_for("admin") + "#leads")


def admin_marketing_lead_values():
    name = request.form.get("name", "").strip()
    phone = normalize_tracking_phone(request.form.get("phone", ""))
    interest = request.form.get("interest", "").strip()
    ward = request.form.get("ward", "").strip()
    source = request.form.get("utm_source", "direct").strip()
    if not name or len(name) > 80 or not valid_kenyan_phone(phone):
        return None, "Enter a name and a valid Kenyan mobile number."
    if interest not in MARKETING_INTERESTS or not valid_service_location(ward):
        return None, "Choose an interest and enter a valid county, town, or ward."
    if source not in MARKETING_SOURCE_LABELS:
        return None, "Choose a valid callback source."
    return {
        "name": name,
        "phone": phone,
        "interest": interest,
        "ward": ward,
        "utm_source": source,
    }, None


@app.post("/admin/marketing-leads")
@admin_login_required
def admin_create_marketing_lead():
    values, error = admin_marketing_lead_values()
    if error:
        flash(error, "error")
        return redirect(url_for("admin") + "#marketing-leads")
    db.session.add(MarketingLead(**values))
    db.session.commit()
    flash("Marketing callback lead added.", "success")
    return redirect(url_for("admin") + "#marketing-leads")


@app.post("/admin/marketing-leads/<int:lead_id>/edit")
@admin_login_required
def admin_edit_marketing_lead(lead_id):
    lead = db.session.get(MarketingLead, lead_id)
    if lead is None:
        abort(404)
    values, error = admin_marketing_lead_values()
    if error:
        flash(error, "error")
        return redirect(url_for("admin") + "#marketing-leads")
    for field, value in values.items():
        setattr(lead, field, value)
    db.session.commit()
    flash("Marketing callback lead updated.", "success")
    return redirect(url_for("admin") + "#marketing-leads")


@app.post("/admin/marketing-leads/<int:lead_id>/delete")
@admin_login_required
def admin_delete_marketing_lead(lead_id):
    lead = db.session.get(MarketingLead, lead_id)
    if lead is None:
        abort(404)
    db.session.delete(lead)
    db.session.commit()
    flash("Marketing callback lead deleted.", "success")
    return redirect(url_for("admin") + "#marketing-leads")


@app.post("/admin/fundis/<int:fundi_id>/verify")
@admin_login_required
def admin_verify_fundi(fundi_id):
    fundi = Fundi.query.filter_by(id=fundi_id).with_for_update().first()
    if not fundi:
        abort(404)
    was_verified = fundi.verified
    verified = request.form.get("verified") == "true"
    granted_trial_credits = False
    granted_referral_credit = False
    if verified and not fundi.verified and not fundi.trial_credit_granted:
        fundi.credits += 2
        fundi.trial_credit_granted = True
        granted_trial_credits = True
    if verified and not fundi.verified and fundi.referred_by_id and not fundi.referral_credit_awarded:
        referrer = Fundi.query.filter_by(id=fundi.referred_by_id).with_for_update().first()
        if referrer:
            referrer.credits += 1
            fundi.referral_credit_awarded = True
            granted_referral_credit = True
    fundi.verified = verified
    db.session.commit()
    if verified and not was_verified:
        dispatch_whatsapp_bot_notification(
            "artisan_verified",
            fundi.phone,
            fundi.fundi_name,
            artisan_verified_bot_message(fundi),
            {
                "artisan_id": fundi.id,
                "trades": fundi.trades,
                "credits": fundi.credits,
            },
        )
    if not verified:
        message = "Artisan verification removed."
    else:
        message = "Artisan verified."
        if granted_trial_credits:
            message += " 2 trial credits granted."
        if granted_referral_credit:
            message += " The referring artisan received 1 bonus credit."
    if verified:
        receipt_message = (
            f"Habari {fundi.fundi_name or 'artisan'}! Your KaziPro artisan "
            f"profile is verified. You can now browse jobs and unlock customer contacts. "
            f"Your current balance is {fundi.credits} lead credit(s). Log in: "
            f"{app.config['PUBLIC_SITE_URL'].rstrip('/')}/fundis"
        )
        flash_with_whatsapp(
            message,
            fundi.phone,
            receipt_message,
            "Send WhatsApp Receipt to Pro",
        )
    else:
        flash(message, "success")
    return redirect(url_for("admin") + "#fundis")


def admin_fundi_form_values(fundi=None):
    name = request.form.get("fundi_name", "").strip()
    phone = normalize_tracking_phone(request.form.get("phone", ""))
    trades = request.form.getlist("trades")
    training_background = request.form.get("training_background", "").strip()
    certification = request.form.get("certification", "").strip()
    institution = request.form.get("institution", "").strip()
    zones = request.form.getlist("zones")
    pin = request.form.get("pin", "").strip()
    try:
        credits = int(request.form.get("credits", "0"))
    except ValueError:
        return None, "Credits must be a whole number."
    if not valid_kenyan_phone(phone):
        return None, "Enter a valid Kenyan mobile number."
    existing_phone = Fundi.query.filter_by(phone=phone).first()
    if existing_phone and (fundi is None or existing_phone.id != fundi.id):
        return None, "That phone number is already registered to an artisan."
    if not validate_fundi_profile(
        name, trades, training_background, certification, institution, zones
    ):
        return None, "Check the artisan name, trades, training background, credentials, and areas."
    if not 0 <= credits <= 10000:
        return None, "Credits must be between 0 and 10,000."
    if (fundi is None and not re.fullmatch(r"\d{4}", pin)) or (
        pin and not re.fullmatch(r"\d{4}", pin)
    ):
        return None, "Set a four-digit PIN."
    return {
        "fundi_name": name,
        "phone": phone,
        "trades": trades,
        "training_background": training_background,
        "certification": certification,
        "institution": institution,
        "zones": zones,
        "pin": pin,
        "credits": credits,
    }, None


@app.post("/admin/fundis")
@admin_login_required
def admin_create_fundi():
    values, error = admin_fundi_form_values()
    if error:
        flash(error, "error")
        return redirect(url_for("admin") + "#fundis")
    fundi = Fundi(
        phone=values["phone"],
        fundi_name=values["fundi_name"],
        training_background=values["training_background"],
        certification=values["certification"],
        institution=values["institution"],
        pin_hash=generate_password_hash(values["pin"]),
        credits=values["credits"],
    )
    fundi.trades = values["trades"]
    fundi.zones = values["zones"]
    db.session.add(fundi)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("That phone number is already registered to an artisan.", "error")
        return redirect(url_for("admin") + "#fundis")
    flash(f"Artisan profile for {fundi.fundi_name} added.", "success")
    return redirect(url_for("admin") + "#fundis")


@app.post("/admin/fundis/<int:fundi_id>/edit")
@admin_login_required
def admin_edit_fundi(fundi_id):
    fundi = db.session.get(Fundi, fundi_id)
    if fundi is None:
        abort(404)
    values, error = admin_fundi_form_values(fundi)
    if error:
        flash(error, "error")
        return redirect(url_for("admin") + "#fundis")
    fundi.fundi_name = values["fundi_name"]
    fundi.phone = values["phone"]
    fundi.trades = values["trades"]
    fundi.training_background = values["training_background"]
    fundi.certification = values["certification"]
    fundi.institution = values["institution"]
    fundi.zones = values["zones"]
    fundi.credits = values["credits"]
    if values["pin"]:
        fundi.pin_hash = generate_password_hash(values["pin"])
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("That phone number is already registered to another artisan.", "error")
        return redirect(url_for("admin") + "#fundis")
    flash(f"Artisan profile for {fundi.fundi_name} updated.", "success")
    return redirect(url_for("admin") + "#fundis")


@app.post("/admin/fundis/<int:fundi_id>/delete")
@admin_login_required
def admin_delete_fundi(fundi_id):
    fundi = db.session.get(Fundi, fundi_id)
    if fundi is None:
        abort(404)
    if ManualPayment.query.filter_by(fundi_id=fundi.id).first():
        flash(
            "This artisan has Paybill history; retain the account to preserve the payment audit trail.",
            "error",
        )
        return redirect(url_for("admin") + "#fundis")
    name = fundi.fundi_name or fundi.phone
    db.session.delete(fundi)
    db.session.commit()
    flash(f"Artisan profile for {name} deleted.", "success")
    return redirect(url_for("admin") + "#fundis")


@app.post("/admin/artisans/<int:artisan_id>/notify-verified")
@admin_login_required
def admin_notify_verified_artisan(artisan_id):
    fundi = db.session.get(Fundi, artisan_id)
    if not fundi:
        abort(404)
    if not fundi.verified:
        flash("Only verified artisans can receive the bot welcome alert.", "error")
        return redirect(url_for("admin") + "#fundis")

    message = artisan_verified_bot_message(fundi)
    dispatched = dispatch_whatsapp_bot_notification(
        "artisan_verified",
        fundi.phone,
        fundi.fundi_name,
        message,
        {
            "artisan_id": fundi.id,
            "trades": fundi.trades,
            "credits": fundi.credits,
            "manual": True,
        },
    )
    if dispatched:
        flash("Bot welcome notification queued.", "success")
    else:
        flash_with_whatsapp(
            "WhatsApp bot is not configured; open WhatsApp to send the welcome message.",
            fundi.phone,
            message,
            "Open WhatsApp Welcome",
        )
    return redirect(url_for("admin") + "#fundis")


@app.post("/admin/fundis/<int:fundi_id>/credits")
@admin_login_required
def admin_add_credits(fundi_id):
    fundi = db.session.get(Fundi, fundi_id)
    if not fundi:
        abort(404)
    try:
        credits = int(request.form.get("credits", ""))
    except ValueError:
        abort(400)
    if not 1 <= credits <= 100:
        abort(400)
    fundi.credits += credits
    db.session.commit()
    flash(f"Added {credits} bonus credit(s).", "success")
    return redirect(url_for("admin") + "#fundis")


@app.errorhandler(413)
def request_too_large(_error):
    if request.endpoint == "convert_promo_mp4":
        return jsonify(error="Promo video uploads are limited to 25 MB."), 413
    return "Request is too large.", 413


def migrate_schema():
    additions = {
        "lead": {
            "sub_service": "VARCHAR(120) NOT NULL DEFAULT ''",
            "tracking_code": "VARCHAR(7)",
        },
        "fundi": {
            "fundi_name": "VARCHAR(80) NOT NULL DEFAULT ''",
            "trade_categories": "TEXT NOT NULL DEFAULT '[]'",
            "training_background": "VARCHAR(80) NOT NULL DEFAULT ''",
            "certification": "VARCHAR(120) NOT NULL DEFAULT ''",
            "institution": "VARCHAR(120) NOT NULL DEFAULT ''",
            "service_zones": "TEXT NOT NULL DEFAULT '[]'",
            "referral_code": "VARCHAR(10)",
            "referred_by_id": "INTEGER REFERENCES fundi(id) ON DELETE SET NULL",
            "referral_credit_awarded": "BOOLEAN NOT NULL DEFAULT FALSE",
        },
    }
    with db.engine.begin() as connection:
        for table, columns in additions.items():
            existing_columns = {column["name"] for column in inspect(connection).get_columns(table)}
            for name, definition in columns.items():
                if name not in existing_columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE {table} ADD COLUMN {name} {definition}"
                    )
        if db.engine.dialect.name == "postgresql":
            for table, column in (("lead", "area"), ("marketing_lead", "ward")):
                existing = next(
                    item
                    for item in inspect(connection).get_columns(table)
                    if item["name"] == column
                )
                if getattr(existing["type"], "length", None) != 120:
                    connection.exec_driver_sql(
                        f"ALTER TABLE {table} ALTER COLUMN {column} TYPE VARCHAR(120)"
                    )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_lead_tracking_code "
            "ON lead (tracking_code)"
        )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_fundi_referral_code "
            "ON fundi (referral_code)"
        )

    for lead in Lead.query.filter(
        Lead.tracking_code.is_(None) | (Lead.tracking_code == "")
    ).all():
        lead.tracking_code = generate_tracking_code()
    for fundi in Fundi.query.filter(
        Fundi.referral_code.is_(None) | (Fundi.referral_code == "")
    ).all():
        fundi.referral_code = generate_referral_code()
    db.session.commit()


def seed_database():
    samples = [
        {
            "reference": "OKF102A1",
            "category": "Plumbing & Pipe Fitting",
            "sub_service": "Pipe Repairs & Leaks",
            "area": "Rurii",
            "urgency": "Emergency (Within 2 Hours)",
            "description": "A water pipe has burst under the kitchen sink and water is spreading. Need a quick repair.",
            "customer_name": "Sample Customer",
            "customer_phone": "0712345890",
        },
        {
            "reference": "OKF102A2",
            "category": "Electrical & Solar Installation",
            "sub_service": "Meter Box & Fault Troubleshooting",
            "area": "Ol Kalou Town",
            "urgency": "Today",
            "description": "One room has lost power and the breaker keeps tripping. Please check the meter box safely.",
            "customer_name": "Sample Customer",
            "customer_phone": "0723456789",
        },
        {
            "reference": "OKF102A3",
            "category": "Motor Vehicle & Motorcycle Mechanics",
            "sub_service": "Boda Boda / Motorcycle Repair",
            "area": "Captain",
            "urgency": "Within 24 Hours",
            "description": "My boda has trouble starting and needs its battery and starter checked near Kasuku.",
            "customer_name": "Sample Customer",
            "customer_phone": "0112345678",
        },
        {
            "reference": "OKVTC004",
            "category": "Building & Construction Technology",
            "sub_service": "Plastering & Tiling",
            "area": "Passenga",
            "urgency": "Flexible",
            "description": "Looking for someone to plaster and tile a small sitting room before we move in next month.",
            "customer_name": "Sample Customer",
            "customer_phone": "0713456789",
        },
        {
            "reference": "OKVTC005",
            "category": "Metalwork, Welding & Fabrication",
            "sub_service": "Water Tank Stands",
            "area": "Gichungo",
            "urgency": "Within 24 Hours",
            "description": "Need a sturdy raised steel stand made for a 2,000 litre water tank at our home.",
            "customer_name": "Sample Customer",
            "customer_phone": "0724567890",
        },
        {
            "reference": "OKVTC006",
            "category": "ICT, Electronics & Phone Repair",
            "sub_service": "Smartphone Screen & Charging Port Repair",
            "area": "Ol Kalou Town",
            "urgency": "Today",
            "description": "My Android phone screen is cracked and the charging cable only works at an angle.",
            "customer_name": "Sample Customer",
            "customer_phone": "0113456789",
        },
    ]
    for lead_data in samples:
        lead = Lead.query.filter_by(reference=lead_data["reference"]).first()
        if lead:
            for field, value in lead_data.items():
                setattr(lead, field, value)
        else:
            db.session.add(
                Lead(**lead_data, tracking_code=generate_tracking_code())
            )

    sample_fundi = Fundi.query.filter_by(phone="0700000000").first()
    if not sample_fundi:
        sample_fundi = Fundi(
            phone="0700000000",
            fundi_name="Peter Maina",
            training_background="VTC Graduate / NITA Certified",
            certification="NITA Grade II",
            institution="Nyandarua VTC",
            pin_hash=generate_password_hash("1234"),
            verified=True,
            credits=2,
            trial_credit_granted=True,
            referral_code=generate_referral_code(),
        )
        sample_fundi.trades = [
            "Plumbing & Pipe Fitting",
            "Electrical & Solar Installation",
            "Motor Vehicle & Motorcycle Mechanics",
        ]
        sample_fundi.zones = SERVICE_ZONES
        db.session.add(sample_fundi)
    else:
        sample_fundi.fundi_name = sample_fundi.fundi_name or "Peter Maina"
        sample_fundi.training_background = (
            sample_fundi.training_background or "VTC Graduate / NITA Certified"
        )
        sample_fundi.certification = sample_fundi.certification or "NITA Grade II"
        sample_fundi.institution = sample_fundi.institution or "Nyandarua VTC"
        if not sample_fundi.trades:
            sample_fundi.trades = [
                "Plumbing & Pipe Fitting",
                "Electrical & Solar Installation",
                "Motor Vehicle & Motorcycle Mechanics",
            ]
        if not sample_fundi.zones:
            sample_fundi.zones = SERVICE_ZONES

    if not CustomerReview.query.first():
        db.session.add_all(
            [
                CustomerReview(
                    reviewer_name="Sample Customer 1",
                    ward="Rurii",
                    trade_name="Plumbing & Pipe Fitting",
                    rating=5,
                    comment="A realistic sample: a plumber explains a leaking kitchen pipe repair and agrees on the work before starting.",
                    is_sample=True,
                ),
                CustomerReview(
                    reviewer_name="Sample Customer 2",
                    ward="Ol Kalou Town",
                    trade_name="Electrical & Solar Installation",
                    rating=5,
                    comment="A realistic sample: the electrician checks a tripping breaker carefully and gives a clear repair estimate.",
                    is_sample=True,
                ),
                CustomerReview(
                    reviewer_name="Sample Customer 3",
                    ward="Nyahururu",
                    trade_name="Building & Construction Technology",
                    rating=4,
                    comment="A realistic sample: the site-trained artisan completes a small plastering job neatly and on the agreed day.",
                    is_sample=True,
                ),
            ]
        )

    sample_sponsor_name = "Advertise Your Ol Kalou Shop Here"
    sample_sponsor_message = (
        "I’m interested in advertising my Ol Kalou business on KaziPro. "
        "Please share available packages and Paybill 522522, Account 7971204."
    )
    sample_sponsor = SponsorAd.query.filter_by(
        business_name=sample_sponsor_name
    ).first()
    if not sample_sponsor:
        sample_sponsor = SponsorAd(
            business_name=sample_sponsor_name,
            tagline=(
                "Reach local customers daily · Ask about sponsor packages "
                "via WhatsApp or Paybill 522522, Account 7971204."
            ),
            badge_text="Sponsored · KaziPro Partner",
            placement="home_middle",
            is_active=True,
        )
        db.session.add(sample_sponsor)
    sample_sponsor.whatsapp_url = build_whatsapp_url(
        app.config["ADMIN_WHATSAPP_PHONE"], sample_sponsor_message
    )
    db.session.commit()


with app.app_context():
    db.create_all()
    migrate_schema()
    seed_database()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
