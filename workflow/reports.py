"""Weekly and monthly numbers. Plain functions so they can be reused by the API and the email cron."""
from collections import defaultdict
from datetime import timedelta

from orgs.models import Unit
from .models import Request, RequestEvent


def _counts(qs):
    c = {"approved": 0, "rejected": 0, "referred": 0, "pending": 0}
    for status in qs.values_list("status", flat=True):
        c["pending" if status in ("pending", "changes") else status] += 1
    c["total"] = sum(c.values())
    return c


def _elder_stats(org, start, end, reqs):
    out = []
    for desk in Unit.objects.filter(organisation=org, kind="elder_desk", is_active=True):
        ids = desk.descendant_ids()
        mine = reqs.filter(origin_unit_id__in=ids)
        entered = RequestEvent.objects.filter(request__organisation=org, request__origin_unit_id__in=ids,
                                              to_level="elder", created_at__date__gte=start, created_at__date__lte=end)
        on_time, late, total_secs, human = 0, 0, 0, 0
        for e in entered:
            nxt = (RequestEvent.objects.filter(request_id=e.request_id, from_level="elder", created_at__gt=e.created_at)
                   .exclude(action="reminder").order_by("created_at").first())
            if not nxt:
                continue
            if nxt.action == "auto_escalated":
                late += 1
            else:
                on_time += 1
                human += 1
                total_secs += (nxt.created_at - e.created_at).total_seconds()
        done = on_time + late
        out.append({"unit_id": desk.id, "name": desk.name, "counts": _counts(mine),
                    "on_time_pct": round(100 * on_time / done) if done else None,
                    "avg_response_minutes": round(total_secs / human / 60) if human else None})
    return out


def build_report(org, start, end, include_speakers=True):
    reqs = Request.objects.filter(organisation=org, created_at__date__gte=start, created_at__date__lte=end)
    if not include_speakers:
        reqs = reqs.exclude(kind="speaker")
    per_dept = defaultdict(int)
    for oid in reqs.values_list("origin_unit_id", flat=True):
        d = Unit.objects.get(pk=oid).department()
        if d:
            per_dept[d.id] += 1
    depts = list(Unit.objects.filter(organisation=org, kind="department", is_active=True))
    ranked = sorted(depts, key=lambda d: (-per_dept.get(d.id, 0), d.name))
    elders = _elder_stats(org, start, end, reqs)
    timed = [e for e in elders if e["on_time_pct"] is not None]
    pick = lambda e: {"name": e["name"], "on_time_pct": e["on_time_pct"], "avg_response_minutes": e["avg_response_minutes"]}
    return {
        "period": {"start": start, "end": end},
        "overall": _counts(reqs),
        "elders": elders,
        "most_active_department": {"name": ranked[0].name, "requests": per_dept.get(ranked[0].id, 0)} if ranked else None,
        "most_dormant_department": {"name": ranked[-1].name, "requests": per_dept.get(ranked[-1].id, 0)} if ranked else None,
        "most_timely_elder": pick(max(timed, key=lambda e: (e["on_time_pct"], -(e["avg_response_minutes"] or 0)))) if timed else None,
        "slowest_elder": pick(min(timed, key=lambda e: (e["on_time_pct"], -(e["avg_response_minutes"] or 0)))) if timed else None,
        "late_poster_requests": reqs.filter(kind="poster", extra__late=True).count(),
    }


def period_dates(period, today, month=None):
    if period == "month":
        first = (today.replace(day=1) - timedelta(days=1)).replace(day=1) if not month else today.replace(year=int(month[:4]), month=int(month[5:7]), day=1)
        nxt = (first + timedelta(days=32)).replace(day=1)
        return first, nxt - timedelta(days=1)
    return today - timedelta(days=6), today


def as_text(rep, title):
    o = rep["overall"]
    lines = [title, f"{rep['period']['start']} to {rep['period']['end']}", "",
             f"Letters and requests: {o['total']} (approved {o['approved']}, rejected {o['rejected']}, "
             f"referred {o['referred']}, pending {o['pending']})"]
    for k, label in [("most_active_department", "Most active department"), ("most_dormant_department", "Most dormant department")]:
        if rep[k]:
            lines.append(f"{label}: {rep[k]['name']} ({rep[k]['requests']})")
    for k, label in [("most_timely_elder", "Most timely elder"), ("slowest_elder", "Slowest elder")]:
        if rep[k]:
            lines.append(f"{label}: {rep[k]['name']} ({rep[k]['on_time_pct']}% on time)")
    return "\n".join(lines)
