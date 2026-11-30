"""Shared test factories and helpers (factory-boy)."""

import itertools

import factory
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Role, User
from apps.children.models import Child, ChildAccess

_phone_counter = itertools.count(1_000_000)


class ParentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    role = Role.PARENT
    full_name = "Ona Test"
    phone = factory.LazyFunction(lambda: f"+99890{next(_phone_counter):07d}")


class LogopedFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    role = Role.LOGOPED
    full_name = "Logoped Test"
    email = factory.Sequence(lambda n: f"logoped{n}@example.com")


class ChildFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Child

    owner = factory.SubFactory(ParentFactory)
    full_name = "Test Bola"
    starting_level = 1


def grant(child, user, can_edit=False):
    return ChildAccess.objects.create(child=child, grantee=user, can_edit=can_edit)


def auth(client, user):
    """Authenticate ``client`` as ``user`` (or clear credentials for None)."""
    if user is None:
        client.credentials()
    else:
        access = RefreshToken.for_user(user).access_token
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return client
