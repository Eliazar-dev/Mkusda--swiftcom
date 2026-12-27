import time

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from .models import Heartbeat

STARTED = timezone.now()  # when this server instance woke up
VERSION = "1.0.0"


def home(request):
    """The page that shows the backend is alive. It polls /api/health/ every few seconds."""
    return render(request, "core/status.html", {"label": settings.BACKEND_LABEL, "version": VERSION})


def health(request):
    t0 = time.perf_counter()
    db_ok = True
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
    except Exception:
        db_ok = False
    db_ms = round((time.perf_counter() - t0) * 1000)
    now = timezone.now()
    timers, work = {"last_run": None, "age_seconds": None, "ok": False}, None
    if db_ok:
        try:
            hb = Heartbeat.objects.filter(name="escalation").first()
            if hb:
                age = int((now - hb.last_run).total_seconds())
                timers = {"last_run": hb.last_run.isoformat(), "age_seconds": age, "ok": age < 180}
            from workflow.models import Request
            pending = Request.objects.filter(status="pending")
            work = {"pending": pending.count(), "overdue": pending.filter(due_at__lt=now).count()}
        except Exception:  # tables may not exist before the first migrate
            pass
    data = {"status": "ok" if db_ok else "degraded", "service": "swiftcom-backend", "label": settings.BACKEND_LABEL,
            "version": VERSION, "time": now.isoformat(), "instance_started": STARTED.isoformat(),
            "database": {"ok": db_ok, "ms": db_ms}, "timers": timers, "work": work}
    return JsonResponse(data, status=200 if db_ok else 503, headers={"Cache-Control": "no-store"})
