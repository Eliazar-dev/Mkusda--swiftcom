"""Load the MKUSDA organisation: 6 elders, 23 departments, Music and Master Guide ministries.

  python manage.py seed_mkusda --admin-email you@example.org --admin-password '...'
  python manage.py seed_mkusda --demo        # also creates one demo user per role (local use only)
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from orgs.models import Assignment, Organisation, Position, Unit

User = get_user_model()
ELDERS = {
    "Gravin Okello": ["Treasury", "Clerical", "Personal Ministries", "Music"],
    "Ronney Onyango": ["PCM", "VOP", "Master Guide", "Health"],
    "Kazungu Anderson": ["Sabbath School", "Deaconry", "Family Life", "ALM", "AMM"],
    "Elam Chacha": ["Nurture and Retention", "Welfare"],
    "Stephen Nzioki": ["AMR", "Associates", "Stewardship", "Chaplaincy"],
    "Seth Haguma": ["Development", "Multimedia", "Communication", "Public Address"],
}
MINISTRIES = {
    "Music": ["Church Choir", "7th Harmony", "Still Voice Acapella", "Gerizm"],
    "Master Guide": ["Ambassadors"],
}
CODES = {"Music": "MUS", "Treasury": "TRE", "Clerical": "CLE", "Multimedia": "MUL", "Communication": "COM",
         "Master Guide": "MG", "Welfare": "WEL", "Personal Ministries": "PM", "Sabbath School": "SS"}


class Command(BaseCommand):
    help = "Seed the MKUSDA organisation"

    def add_arguments(self, p):
        p.add_argument("--admin-email")
        p.add_argument("--admin-password")
        p.add_argument("--demo", action="store_true")

    @transaction.atomic
    def handle(self, *a, **o):
        org, _ = Organisation.objects.get_or_create(
            slug="mkusda", defaults=dict(name="Seventh-day Adventist Church, Mount Kenya University",
                                         display_name="MKUSDA Communication Desk", reference_prefix="MKUSDA", status="active", plan="standard"))
        if org.units.exists():
            self.stdout.write("MKUSDA already seeded.")
            return
        mk = lambda **k: Unit.objects.create(organisation=org, **k)
        pos = lambda unit, role, title: Position.objects.create(organisation=org, unit=unit, role=role, title=title)
        council = mk(kind="council", name="Elders’ Council")
        pastor = mk(kind="pastor_desk", name="Pastors’ Desk")
        patron = mk(kind="patron_desk", name="Patron")
        pos(pastor, "pastor", "Pastor")
        pos(patron, "patron", "Patron")
        pos(council, "admin", "Administrator")
        elder_pos, hod_pos, min_pos = {}, {}, {}
        for i, (elder, depts) in enumerate(ELDERS.items()):
            desk = mk(kind="elder_desk", name=f"Elder {elder}", parent=council, sort_order=i)
            elder_pos[elder] = pos(desk, "elder", f"Elder in charge, {elder}")
            pos(council, "council_member", f"Council member, {elder}")
            for d in depts:
                dept = mk(kind="department", name=d, parent=desk, code=CODES.get(d, d.replace(" ", "")[:3].upper()))
                hod_pos[d] = pos(dept, "hod", f"HOD, {d}")
                for m in MINISTRIES.get(d, []):
                    unit = mk(kind="ministry", name=m, parent=dept)
                    min_pos[m] = pos(unit, "ministry_head", f"Head, {m}")
        from workflow.models import LoopRule
        dept = lambda n: Unit.objects.get(organisation=org, kind="department", name=n)
        for name, on, kind, theme, target, mode in [
                ("Approved posters to Communication", "approved", "poster", "", "Communication", "action"),
                ("Support for a member: tell Welfare", "submitted", "", "support_member", "Welfare", "notify"),
                ("Approved letters: copy to Clerical", "approved", "letter", "", "Clerical", "copy"),
                ("Approved treasury tickets to Treasury", "approved", "treasury", "", "Treasury", "action")]:
            LoopRule.objects.create(organisation=org, name=name, on_event=on, kind=kind, theme=theme,
                                    target_unit=dept(target), mode=mode)
        self.stdout.write(f"Created {Unit.objects.filter(organisation=org, kind='department').count()} departments.")
        if o["admin_email"]:
            u = User.objects.create_superuser(o["admin_email"], o["admin_password"], full_name="Administrator", organisation=org)
            self._assign(Position.objects.get(organisation=org, role="admin"), u)
        if o["demo"]:
            self._demo(org, elder_pos, hod_pos, min_pos)

    def _assign(self, position, user):
        Assignment.objects.create(position=position, user=user, start_date=timezone.localdate())

    def _demo(self, org, elder_pos, hod_pos, min_pos):
        pw = "ChangeMe123!"
        mu = lambda email, name: User.objects.create_user(email, pw, full_name=name, organisation=org, preferred_channel="email")
        self._assign(Position.objects.get(organisation=org, role="pastor"), mu("pastor@demo.test", "Demo Pastor"))
        self._assign(Position.objects.get(organisation=org, role="patron"), mu("patron@demo.test", "Demo Patron"))
        self._assign(Position.objects.get(organisation=org, role="admin"), mu("admin@demo.test", "Demo Admin"))
        council_positions = list(Position.objects.filter(organisation=org, role="council_member").order_by("id"))
        for (elder, ep), cp in zip(elder_pos.items(), council_positions):
            u = mu(f"elder.{elder.split()[0].lower()}@demo.test", f"Elder {elder}")
            self._assign(ep, u)
            self._assign(cp, u)
        self._assign(hod_pos["Music"], mu("hod.music@demo.test", "Demo Music HOD"))
        self._assign(hod_pos["Communication"], mu("hod.communication@demo.test", "Demo Communication HOD"))
        self._assign(hod_pos["Multimedia"], mu("hod.multimedia@demo.test", "Demo Multimedia HOD"))
        self._assign(min_pos["7th Harmony"], mu("harmony@demo.test", "Demo 7th Harmony Head"))
        self.stdout.write(f"Demo users created. Password for all: {pw}")
