# KaziPro

**Ol Kalou & Nyandarua Certified VTC & Site-Trained Artisans**

A mobile-first service marketplace connecting customers with ready-to-work VTC graduates, NITA trade-tested technicians, and experienced artisans trained hands-on at local job sites and workshops. KaziPro serves Ol Kalou Town, Rurii, Passenga, Gichungo, Captain, Kaimbaga, Mirangine, Engineer, and Nyahururu. The public site is [https://kazipro.elysee.co.ke](https://kazipro.elysee.co.ke). Built with Flask, SQLAlchemy, SQLite/PostgreSQL, responsive templates, vanilla JavaScript, and Tailwind CSS via CDN.

## Local setup

Python 3.10+ is recommended.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). To run with the production WSGI server locally instead, use `venv/bin/gunicorn --bind 127.0.0.1:5000 app:app`.

The app creates `olkalou.db`, applies schema updates to existing local databases, and seeds six example jobs plus a sample verified artisan on startup when records are missing. Seed records are updated by stable references and are not duplicated on restarts; existing customer data is not deleted.

- Sample artisan portal: [http://127.0.0.1:5000/fundis](http://127.0.0.1:5000/fundis)
- Artisan phone: `0700000000`
- Artisan PIN: `1234`
- Admin dashboard: [http://127.0.0.1:5000/admin](http://127.0.0.1:5000/admin)
- Local admin password: `admin1234`

Local `.env` uses `DEMO_MODE=true` and `INTASEND_TEST_MODE=true`. The artisan and admin sign-in pages include one-click demo login buttons. The sample artisan starts with two trial credits; use the **Simulate M-Pesa Payment (Test Mode)** button for further test unlocks without charging money. The default demo admin view is read-only and masks customer numbers. New accounts receive two credits after admin verification.

The customer landing page uses one responsive Unsplash WebP hero and four small WebP trade thumbnails loaded remotely; the eleven service-category icons remain inline SVG. No photos or front-end framework files are bundled in the project. SQLAlchemy, Flask-WTF, and Psycopg 3's binary PostgreSQL driver support database access, CSRF protection, and Render PostgreSQL deployments.

## Tests

Run the application workflow tests with:

```bash
venv/bin/python -m unittest discover -s tests -v
```

## VTC service catalog

Customers can choose a trade and a specific service from an 11-category catalog with inline SVG icons and category taglines:

- Building & Construction Technology
- Plumbing & Pipe Fitting
- Electrical & Solar Installation
- Metalwork, Welding & Fabrication
- Carpentry & Joinery
- Motor Vehicle & Motorcycle Mechanics
- Fashion Design & Garment Making
- Hairdressing & Beauty Therapy
- Catering, Bakery & Hospitality
- ICT, Electronics & Phone Repair
- Agribusiness & Farm Support

Artisan profiles support multiple trades, a training background (VTC/NITA, on-site/apprenticeship, or both), optional credentials and institutions, and service areas across Ol Kalou and Nyandarua. KaziPro-verified providers get a public profile with call/WhatsApp actions and a pre-written WhatsApp/SMS promotion message. Customer phone numbers remain masked until a provider unlocks the lead with a trial credit or verified M-Pesa payment.

The public `/directory` lists verified artisans with trade and location filters, credentials, completed-job counts, and a request link that preselects a trade on the booking form. After booking, customers receive a short `OK-####` tracking code they can use with their phone number at `/track` to check submission, artisan connection, or completion status. Artisans have a unique referral code to share; an inviter gets one credit only after the new artisan is verified.

The admin dashboard includes provider verification and lead management, summary cards, and an indicative local trade-demand breakdown. The displayed percentages are static example analytics, not calculated from live lead volume.

## Social promotion

The shared page layout includes Open Graph and Twitter Card metadata with the compressed hero image. Visit `/promo` for ready-to-share local captions, tagged WhatsApp/Facebook/X links, a 1080 × 1080 PNG flyer, and an animated 720 × 1280 (9:16) video. The default **Full Platform Walkthrough (60s)** follows six steps: KaziPro's mission and service areas, customer booking and map pin, the verified artisan directory and job tracker, artisan lead unlocks and M-Pesa Paybill, admin and sponsor tools with PWA/QR poster access, and booking/registration calls to action. The 15-, 30-, and 45-second formats remain available. Each export includes synchronized Kenyan-English narration and soft ambient music; the recording runs through the full narration and a clean ending hold. The browser records at 24 fps with a compact bitrate, and WebM recordings are converted server-side to a mobile-compatible H.264/AAC MP4. Canvas and browser APIs render the video without bundled video assets or external JavaScript libraries. Promo copy and graphics use `PUBLIC_SITE_URL`, which defaults to `https://kazipro.elysee.co.ke`.

## Local SEO and QR poster

`/robots.txt` allows crawlers and points to the generated `/sitemap.xml`, which lists the public marketplace pages and all 11 `/services/<trade_slug>` landing pages. Each trade page has a trade-specific title and description, LocalBusiness JSON-LD serving Ol Kalou and Nyandarua, and a booking link preselecting that trade. `/poster` renders a print-ready A4 community poster; its QR code is generated as a client-side SVG and tracks scans with `utm_source=poster_qr`. Use **Print / Save as PDF** to print it or save a PDF from the browser.

## PWA and marketing analytics

The app serves an installable web manifest at `/manifest.json`, a root-scoped service worker at `/sw.js`, and lightweight 192×192, 512×512, and Apple touch icons. A dismissible install card appears after six seconds; Android/Chromium can use the install prompt, while iPhone visitors get the Safari **Share → Add to Home Screen** instructions. The service worker caches only static files and a small offline page; admin, artisan, API, and other dynamic/private pages are never cached.

Logged-in artisans can optionally enable job and lead alerts. The portal checks matching open trade/area leads on load and while the page is visible, then asks the service worker to display a local notification. Admins can enable browser notification permission in their dashboard. Customers who have already granted notification permission receive a local confirmation after submitting a booking or callback. Browsers do not deliver background alerts while the app is fully closed; no push subscription or paid SMS service is used.

Visits to `/`, `/fundis`, and `/promo` are recorded with UTM source/campaign, a mobile/desktop classification, a referrer origin, and a daily salted SHA-256 visitor hash. Raw IP addresses and browser identifiers are not stored. Promo share links use channel-specific `utm_source` values. Visitors can also submit a CSRF-protected callback request from the home page; admins can review traffic totals and source/device breakdowns and download customer/callback contacts at `/admin/export-leads.csv`. Read-only demo admins receive masked phone numbers in that CSV.

Authentication and public submission endpoints are rate-limited per client IP. The default `RATELIMIT_STORAGE_URI=memory://` is suitable for a single app process; use a shared Redis URI when running multiple workers or instances so counters are shared across them.

## Local sponsors and advertising

Admin users with management actions enabled can add, pause, or remove local sponsor banners and review each banner’s tracked clicks from the **Ads & Local Sponsors** dashboard section. Banners can appear on the home page, artisan directory, job tracker, and promo page. New deployments create the `sponsor_ad` table automatically without changing existing records. Sponsor destination links must use HTTPS.

Optional ad network settings are `ADSENSE_CLIENT_ID` (for example `ca-pub-1234567890123456`) and `ADSENSE_SLOT_ID` for responsive AdSense slots, or `CUSTOM_AD_SCRIPT` for a trusted provider snippet such as Adsterra. Configure these only in the private Render environment settings; `CUSTOM_AD_SCRIPT` is inserted as executable markup. The app does not load third-party ad code when these values are blank. See `/privacy` for the data, cookie, and third-party advertising disclosures.

## IntaSend M-Pesa

To accept live STK Push payments, set `DEV_MODE=false` and `INTASEND_TEST_MODE=false`, then provide real `INTASEND_PUBLISHABLE_KEY`, `INTASEND_SECRET_KEY`, a public HTTPS `BASE_URL` (defaults to `https://kazipro.elysee.co.ke`), a unique `SECRET_KEY` (at least 32 characters), and a unique `ADMIN_PASSWORD` (at least 12 characters). The app requests an STK Push and checks the payment status with IntaSend before revealing the customer’s number. `DEMO_MODE=true` keeps the public demo login available; demo admin sessions are read-only and customer numbers are masked. Use a private, strong `ADMIN_PASSWORD` for full admin access.

## Manual M-Pesa Paybill

Artisans can pay through Safaricom Lipa na M-Pesa **Paybill 522522**, **Account 7971204**, then submit the 10-character transaction code and sender phone in the artisan portal. Packages are KES 50 for 1 credit, KES 100 for 2 credits, or KES 200 for 5 credits. An artisan may optionally attach an available job; after approval, one purchased credit unlocks that job if the profile is verified and a spot remains. Any unused credits stay in the account balance.

After submission, the portal offers a pre-filled WhatsApp message to send the receipt details to the admin. `ADMIN_WHATSAPP_PHONE` accepts a Kenyan mobile number (`07...`, `01...`, or `254...`) and defaults to `254729576473`; links open that direct chat instead of the WhatsApp contact picker. Booking and callback confirmations also provide a one-tap admin WhatsApp alert.

Submissions remain pending until an administrator matches the code and amount against the Safaricom Paybill statement. Use the private admin password to approve or reject them; the public demo-admin login stays read-only. Set `ALLOW_ADMIN_ACTIONS=true` to enable authenticated admin actions. The Render Blueprint enables this toggle while keeping demo logins read-only. Never approve a code based only on the artisan's submission.

## Form alerts and automatic WhatsApp notifications

Booking, callback, review, and sponsor creation forms use JSON/fetch submissions when JavaScript is available and show a closable Smart Alert Toast without navigating away. Standard POST/redirect/flash responses remain available when JavaScript is disabled. To send a server-side admin notification for new bookings and callbacks, configure either `CALLMEBOT_API_KEY` or `ADMIN_WEBHOOK_URL` in the private environment. CallMeBot is preferred when both are set; the webhook must use HTTPS and receives a JSON object with `phone` and `message`. Delivery runs asynchronously with a four-second request timeout and does not delay or fail form submissions. The notification includes submitted contact details, so configure only a trusted provider and handle customer data according to the privacy policy.

### WhatsApp bot job creation API

Set a private `WHATSAPP_BOT_SECRET` before enabling the incoming bot endpoint. Send a JSON `POST` to `/api/bot/create-job` with either `Authorization: Bearer <secret>` or `X-Bot-Secret: <secret>`. The endpoint accepts `customer_name`, `customer_phone`, `trade`, `service`, `location`, `urgency`, and `description`; Kenyan phone numbers may use `07...`, `01...`, or `254...`. Trade and service names are matched to the local catalog with a general construction fallback. A successful response is HTTP 201 and includes `job_id`, `reference_code`, `track_url`, and a ready-to-send `reply_message`.

When `WHATSAPP_BOT_WEBHOOK_URL` is configured, each created job asynchronously sends `new_job_lead` notifications to verified artisans matching the trade and to `ADMIN_WHATSAPP_PHONE`. The configured secret is sent as a Bearer token to that outgoing webhook. Without the webhook URL, the job is still saved and the API still returns its confirmation, but no bot lead alerts are sent.

Configure this callback URL in your IntaSend integration:

```
https://your-service.onrender.com/api/pay/webhook
```

Never deploy the local `.env` defaults or commit `.env` to source control. Use Render environment variables for production secrets.

## Deploy to Render

1. Push the project to GitHub, then choose **New → Blueprint** in Render and connect the repository.
2. Render reads [`render.yaml`](./render.yaml), creating the `olkalou-fundi` free Python web service with the configured build/start commands and health check.
3. The Blueprint generates unique `SECRET_KEY` and `ADMIN_PASSWORD` values instead of committing credentials to the repository. Find the generated admin password in the Render service's environment settings. The one-click demo admin login remains read-only.
4. The Blueprint enables `DEMO_MODE` and `INTASEND_TEST_MODE` for the public demo and sets `PYTHON_VERSION=3.10.14`. Keep IntaSend credentials unset unless you intend to accept real payments.
5. `BASE_URL` and `PUBLIC_SITE_URL` default to `https://kazipro.elysee.co.ke`; set them explicitly in Render if the public domain changes. `BASE_URL` is used for payment callbacks and secure-cookie configuration.
6. Free web-service storage is ephemeral, so its SQLite database can reset on restart or redeploy. For persistent customer leads, attach PostgreSQL and set `DATABASE_URL` to its connection string. The app normalizes PostgreSQL URLs to SQLAlchemy's Psycopg 3 driver, preserves supported options such as `sslmode=require`, and uses connection health/recycle settings for Neon.
7. Tables and any missing profile columns initialize automatically; six reference-keyed demo leads are seeded when missing without deleting existing customer data.

For production, use PostgreSQL rather than an ephemeral local SQLite file. Tailwind is loaded from its CDN as requested; a compiled local stylesheet is preferable if you later remove the CDN dependency for a strict production asset pipeline.
