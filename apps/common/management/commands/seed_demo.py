"""Seed a minimal demo dataset so the caseload/sync/content endpoints have
something to show immediately after `docker compose up`. Not for prod."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.children.models import Child, ChildAccess
from apps.clinical.models import Assignment, SessionNote
from apps.content.models import ContentPack, Exercise
from apps.progress.models import Answer, Assessment, IntakeBand, Reward, Session


class Command(BaseCommand):
    help = "Seed a demo parent, logoped, child, grant, content pack and a few sessions."

    def handle(self, **options):
        # Creates a superuser with a published password — never on a real server.
        if not settings.DEBUG:
            raise CommandError("seed_demo faqat DEBUG=True (dev) muhitida ishlaydi.")
        admin, _ = User.objects.get_or_create(
            email="admin@example.com",
            defaults={
                "role": Role.LOGOPED,
                "full_name": "Admin",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        admin.is_staff = True
        admin.is_superuser = True
        admin.set_password("admin-pass-12345")
        admin.save()

        parent, _ = User.objects.get_or_create(
            phone="+998901234567", defaults={"role": Role.PARENT, "full_name": "Ona Nilufar"}
        )
        logoped, _ = User.objects.get_or_create(
            email="logoped@example.com",
            defaults={"role": Role.LOGOPED, "full_name": "Dr. Aziza"},
        )
        logoped.set_password("demo-pass-12345")
        logoped.save(update_fields=["password"])

        child, _ = Child.objects.get_or_create(
            owner=parent,
            full_name="Sardor",
            defaults={"starting_level": 2, "birth_date": "2020-05-14"},
        )

        ChildAccess.objects.get_or_create(child=child, grantee=logoped, defaults={"can_edit": True})

        pack, _ = ContentPack.objects.get_or_create(
            version="1.0.0", channel="stable", defaults={"is_current": True}
        )
        exercise, _ = Exercise.objects.get_or_create(
            slug="greeting-1",
            defaults={
                "pack": pack,
                "document": {
                    "module_code": "greetings",
                    "level": 1,
                    "diagnoses": ["apraxia"],
                    "age_months": {"min": 36, "max": 60},
                    "title": "Salomlashish",
                },
            },
        )

        now = timezone.now()
        session, _ = Session.objects.get_or_create(
            child=child,
            exercise_slug=exercise.slug,
            started_at=now - timezone.timedelta(days=1),
            defaults={"finished_at": now - timezone.timedelta(days=1, minutes=-10)},
        )
        for i in range(3):
            Answer.objects.get_or_create(
                session=session,
                round_index=i,
                defaults={"is_correct": i != 1, "response": {"picked": "a"}, "answered_at": now},
            )

        Reward.objects.get_or_create(
            child=child, session=session, kind="star", defaults={"awarded_at": now}
        )

        Assessment.objects.get_or_create(
            child=child,
            intake_band=IntakeBand.FOUNDATION,
            defaults={"assessed_at": now, "assessed_by": logoped},
        )

        Assignment.objects.get_or_create(
            child=child,
            exercise_slug=exercise.slug,
            assigned_by=logoped,
            defaults={"note": "Har kuni takrorlang."},
        )

        SessionNote.objects.get_or_create(
            child=child,
            author=logoped,
            session=session,
            defaults={"body": "Sardor bu hafta yaxshi ishtirok etdi."},
        )

        self.stdout.write(self.style.SUCCESS("Demo ma'lumotlar tayyor:"))
        self.stdout.write(f"  Admin (/admin/): email={admin.email} password=admin-pass-12345")
        self.stdout.write(f"  Ota-ona (parent): phone={parent.phone}")
        self.stdout.write(f"  Logoped: email={logoped.email} password=demo-pass-12345")
        self.stdout.write(f"  Bola: {child.full_name} ({child.id})")
