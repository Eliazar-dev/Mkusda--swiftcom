# Swiftcom backend (complete)

Django REST API for Swiftcom, first deployed as the **MKUSDA Communication Desk**. Runs on **Vercel**.
The React/Next.js frontend and admin are separate projects that call this API.

## See that it is running
Open the backend address in a browser (for example `http://127.0.0.1:8000/`). It shows a pulsing status page
("Backend running"), refreshing every 5 seconds, with response time, database, timer engine and pending/overdue counts.
The same data is at `/api/health/`. Django admin is off: the admin screens are in the React app. Prompts for
Devin are in `docs/DEVIN_PROMPTS.md`.

## What is included
- **Organisations (multi-tenant SaaS):** every record belongs to an organisation. Each has its own name, logo,
  units, people, timers, loop rules, plan and status. Swiftcom staff create customers via `/api/platform/organisations/`.
- **Units and people:** Council, elder desks, departments, ministries; positions with term dates; replace a holder
  or end a term (pending items follow the position, history is kept, old login is shut). Bulk import of units.
- **Sign-in:** password, then a 6-digit code (WhatsApp, SMS or email), then JWT.
- **Requests:** letters, speakers, treasury tickets, posters.
  - Letter and treasury: Ministry -> HOD (7h) -> Elder (5h) -> Council (3h). Timers pause 22:00-06:00, halve for urgent events.
  - Council can refer to the Churchboard. Events next month are flagged.
  - Speaker: elders and Council only forward; the **Pastor alone approves**, on the portal or by WhatsApp button.
  - Poster: requested from Multimedia (warning but allowed under 7 days) or uploaded by Multimedia -> Council -> Communication.
    The Council can send a poster back to Multimedia.
- **Timers are hidden from senders.** Only approvers receive timer fields.
- **Loop rules:** notify, copy, or action-with-deadline deliveries to other departments (poster -> Communication,
  support -> Welfare, approved letter -> Clerical, treasury -> Treasury). Editable by the administrator.
- **Stamped PDF** with APPROVED stamp, approver, time, reference and QR code; emailed on approval.
- **Public verify** endpoint for host churches.
- **Reports:** weekly and monthly numbers (pie-chart data, most active and dormant department, most timely and
  slowest elder). Emailed by cron. The Patron's report excludes speaker figures.
- **Treasury hand-off:** approved tickets POST to your treasury system (`TREASURY_WEBHOOK_URL`).
- **Announcements**, audit trail, message log (for billing SMS and WhatsApp costs).

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py makemigrations accounts orgs workflow core
python manage.py migrate
python manage.py seed_mkusda --demo        # demo users, password ChangeMe123!
python manage.py test workflow
python manage.py runserver
```
Sign-in codes print in the terminal locally. `python -m unittest workflow.test_timing` runs the pure timing tests.

## Deploy on Vercel
1. Create a Postgres database (Neon). Use the **pooled** connection string.
2. Commit the migrations created above, push to GitHub, import the repo in Vercel.
3. Set the variables from `.env.example` (`DEBUG=0`, long `SECRET_KEY`, `DATABASE_URL`, `CRON_SECRET`, `FRONTEND_URL`, `FRONTEND_ORIGINS`).
4. From your computer, with the production `DATABASE_URL`: `python manage.py migrate`, then
   `python manage.py seed_mkusda --admin-email you@example.org --admin-password '...'`, and create a Swiftcom staff
   account with `python manage.py createsuperuser` (superusers can use `/api/platform/`).
5. `vercel.json` runs escalation every minute and emails reports. **Per-minute cron needs Vercel Pro.**
6. Django admin needs static files: run `collectstatic` and commit `staticfiles/`, or skip `/admin/`.
7. WhatsApp: set `WA_PHONE_ID`, `WA_TOKEN`, `WA_VERIFY_TOKEN`, `WA_APP_SECRET`, and point the Meta webhook to
   `https://<api-domain>/api/whatsapp/webhook/`. Uploaded files (letters, posters, logos) are stored as URLs; the frontend
   uploads to Vercel Blob (or S3) and sends the link.

## API summary
Auth: `POST /api/auth/login/`, `/api/auth/verify/`, `/api/auth/refresh/`, `GET /api/me/`.
Org: `GET/PATCH /api/org/` (public GET with `?slug=` or `?domain=`), `/api/units/` (+ `POST /import/`), `/api/positions/`
(`POST /{id}/replace/`, `/{id}/end_term/`), `/api/users/`.
Requests: `/api/requests/` create with `kind` = letter, speaker, treasury, poster_request, poster_upload.
`POST /{id}/act/` `{action, note, file_url}`; actions: forward, send_back, approve, reject, request_changes,
refer_churchboard, upload. `POST /{id}/resubmit/`, `GET /{id}/stamped/` (PDF).
Other: `/api/loop-rules/`, `/api/deliveries/` (+ `POST /{id}/acknowledge/`), `/api/announcements/`, `/api/reports/?period=week|month`,
`GET /api/verify/<reference>/` (public), `/api/platform/organisations/` (Swiftcom staff), cron and WhatsApp endpoints.

## Known limits
- Written without being able to run Django in the build environment: run the tests first and fix anything they flag.
- "Portal visits" are not tracked; timeliness is measured from response times to requests.
- Plan names and limits in `orgs/plans.py` are placeholders. Billing (M-Pesa or card) is not built; use the
  `status` and `plan` fields and the `MessageLog` table to charge manually at first.
