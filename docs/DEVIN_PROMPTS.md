# Prompts for Devin: from unzip to live

Paste Prompt 0 first in every new Devin session, then the numbered prompt. Give secrets (database URL, Vercel token,
passwords) through Devin's secrets feature, never in plain chat.

## Prompt 0: project context
This is "swiftcom-backend", a Django 5 + Django REST Framework API for Swiftcom, first deployed for the MKUSDA church
as "MKUSDA Communication Desk". It will be deployed on Vercel (serverless Python) with Postgres on Neon. A separate
React/Next.js frontend, including the admin screens, comes later, so Django admin is off. There are no background
workers: Vercel Cron calls /api/cron/escalate/ every minute. Read README.md first. The code was written without being
run, so expect some bugs. Fix bugs with the smallest change. Do NOT change business rules: letters go Ministry ->
HOD (7h) -> Elder (5h) -> Council (3h); only the Pastor approves speakers; senders never see timers; posters go
Multimedia -> Council -> Communication; timers pause 22:00-06:00. If a rule seems wrong, stop and ask me.

## Prompt 1: install, migrate, make the tests pass
Create a virtualenv, install requirements.txt, copy .env.example to .env (DEBUG=1). Run
`python manage.py makemigrations accounts orgs workflow core`, then `migrate`, then `seed_mkusda --demo`.
Run `python manage.py test workflow` and `python -m unittest workflow.test_timing`. Fix every failure or error until all
tests pass. Commit the migrations folders. Give me a list of each fix and why.

## Prompt 2: run it locally and prove it works
Start `python manage.py runserver`. Open http://127.0.0.1:8000/ : it must show the pulsing "MKUSDA · Swiftcom backend"
status page saying "Backend running", refreshing every 5 seconds. Then write scripts/smoke_test.py (using requests) that
does this against a base URL: GET /api/health/; sign in as harmony@demo.test (password ChangeMe123!, the 6-digit code is
printed in the server console); as that user create a letter for unit "7th Harmony"; sign in as hod.music@demo.test and
forward it; sign in as elder.gravin@demo.test and approve it; download /api/requests/<id>/stamped/ (must be a PDF); GET the
public /api/verify/<reference>/ ; confirm the sender never sees due_at. Run it and show me the output.

## Prompt 3: put it on GitHub, Neon and Vercel
Create a private GitHub repo and push. Create a Neon Postgres project and use the POOLED connection string. Create a Vercel
project from the repo (framework: Other; root: repo root). Set environment variables from .env.example with DEBUG=0, a new
random SECRET_KEY and CRON_SECRET, DATABASE_URL, ALLOWED_HOSTS (.vercel.app plus the final domain), FRONTEND_URL and
FRONTEND_ORIGINS (use http://localhost:3000 for now). Deploy. From your machine, with DATABASE_URL pointing to Neon, run
`python manage.py migrate` and `python manage.py seed_mkusda --admin-email <my email> --admin-password <from secrets>`.
Open the production URL: the status page must show "Backend running" with the database connected.

## Prompt 4: check the timers and security in production
In Vercel check the Cron Jobs tab. `GET /api/cron/escalate/` with header `Authorization: Bearer <CRON_SECRET>` must return 200
and without it 401. Wait two minutes: the status page "Timer engine" must say "Running, last ran ...s ago". If it says
"Waiting" or "Stale" and we are on Vercel Hobby, tell me: per-minute cron needs Pro, and do not change the timers.
Confirm HTTPS only, that DEBUG is off, that /admin/ returns 404, and that login is rate limited. Write docs/DEPLOYMENT_NOTES.md
with the live URLs, the environment variable NAMES (no values), how to run migrations, and how to roll back.

## If something fails
Paste the full error and ask: "Find the root cause, fix it with the smallest change, add a test if possible, and explain."
