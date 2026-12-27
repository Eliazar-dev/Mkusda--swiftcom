from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from orgs.models import Organisation, Unit
from . import services

User = get_user_model()


class ChainTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_mkusda", demo=True, verbosity=0)
        cls.org = Organisation.objects.get(slug="mkusda")
        cls.harmony = Unit.objects.get(name="7th Harmony")
        cls.head = User.objects.get(email="harmony@demo.test")
        cls.hod = User.objects.get(email="hod.music@demo.test")
        cls.elder = User.objects.get(email="elder.gravin@demo.test")
        cls.pastor = User.objects.get(email="pastor@demo.test")

    def send(self, kind="letter", extra=None):
        return services.submit_request(user=self.head, origin_unit=self.harmony, kind=kind,
                                       title="Invitation to Ruiru", event_date=timezone.localdate() + timedelta(days=20),
                                       extra=extra)

    def test_letter_starts_at_hod_and_climbs(self):
        r = self.send()
        self.assertEqual(r.level, "hod")
        services.act(r.id, self.hod, "forward")
        r.refresh_from_db()
        self.assertEqual(r.level, "elder")
        services.act(r.id, self.elder, "approve")
        r.refresh_from_db()
        self.assertEqual(r.status, "approved")
        self.assertTrue(r.reference.startswith("MKUSDA/MUS/"))

    def test_wrong_person_cannot_act(self):
        r = self.send()
        with self.assertRaises(services.WorkflowError):
            services.act(r.id, self.elder, "forward")

    def test_overdue_moves_up(self):
        r = self.send()
        r.due_at = timezone.now() - timedelta(minutes=1)
        r.save()
        self.assertEqual(services.escalate_overdue(), 1)
        r.refresh_from_db()
        self.assertEqual(r.level, "elder")

    def test_only_pastor_approves_speakers(self):
        r = self.send("speaker", extra={k: "x" for k in services.SPEAKER_FIELDS})
        services.act(r.id, self.hod, "forward")
        with self.assertRaises(services.WorkflowError):
            services.act(r.id, self.elder, "approve")

    def test_sender_never_sees_timer_fields(self):
        self.assertFalse(services.sees_timers(self.head))
        self.assertTrue(services.sees_timers(self.hod))


class PosterAndLoopTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_mkusda", demo=True, verbosity=0)
        cls.harmony = Unit.objects.get(name="7th Harmony")
        cls.head = User.objects.get(email="harmony@demo.test")
        cls.media = User.objects.get(email="hod.multimedia@demo.test")
        cls.council = User.objects.get(email="elder.gravin@demo.test")
        cls.pastor = User.objects.get(email="pastor@demo.test")
        cls.hod = User.objects.get(email="hod.music@demo.test")

    def test_late_poster_request_warns_but_is_allowed(self):
        soon = timezone.localdate() + timedelta(days=3)
        with self.assertRaises(services.WorkflowError):
            services.submit_poster_request(user=self.head, origin_unit=self.harmony, title="Cantata", event_date=soon)
        r = services.submit_poster_request(user=self.head, origin_unit=self.harmony, title="Cantata",
                                           event_date=soon, acknowledge_late=True)
        self.assertTrue(r.extra["late"])

    def test_poster_goes_multimedia_then_council_then_communication(self):
        r = services.submit_poster_request(user=self.head, origin_unit=self.harmony, title="Cantata",
                                           event_date=timezone.localdate() + timedelta(days=20))
        self.assertEqual(r.level, "media")
        services.act(r.id, self.media, "upload", file_url="https://example.org/p.png")
        r.refresh_from_db()
        self.assertEqual(r.level, "council")
        services.act(r.id, self.council, "approve")
        r.refresh_from_db()
        self.assertEqual(r.status, "approved")
        self.assertTrue(r.deliveries.filter(unit__name="Communication", mode="action").exists())

    def test_council_can_send_poster_back_to_multimedia(self):
        r = services.submit_poster_upload(user=self.media, media_unit=Unit.objects.get(name="Multimedia"), title="Retreat",
                                          event_date=None, file_url="https://example.org/a.png")
        services.act(r.id, self.council, "request_changes", "Bigger logo")
        r.refresh_from_db()
        self.assertEqual((r.level, r.status), ("media", "pending"))

    def test_pastor_approves_speaker(self):
        extra = {k: "x" for k in services.SPEAKER_FIELDS}
        r = services.submit_request(user=self.head, origin_unit=self.harmony, kind="speaker", title="Guest", extra=extra)
        services.act(r.id, self.hod, "forward")
        services.act(r.id, User.objects.get(email="elder.gravin@demo.test"), "forward")
        services.act(r.id, self.council, "forward")
        services.act(r.id, self.pastor, "approve")
        r.refresh_from_db()
        self.assertEqual(r.status, "approved")

    def test_report_builds(self):
        from . import reports
        rep = reports.build_report(Organisation.objects.get(slug="mkusda"), timezone.localdate() - timedelta(days=6),
                                   timezone.localdate(), include_speakers=False)
        self.assertEqual(len(rep["elders"]), 6)
