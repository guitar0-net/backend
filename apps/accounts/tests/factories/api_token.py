# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Factory for creating ApiToken instances in tests."""

from datetime import timedelta

from django.utils import timezone
from factory import Faker, LazyFunction, SubFactory  # type: ignore[attr-defined]
from factory.django import DjangoModelFactory

from apps.accounts.models.api_token import ApiToken
from apps.accounts.tests.factories.user import UserFactory


class ApiTokenFactory(DjangoModelFactory[ApiToken]):
    """Factory for creating ApiToken instances whose raw token is unknown."""

    user = SubFactory(UserFactory, is_staff=True, email=Faker("email"))
    name = Faker("sentence", locale="ru_RU", nb_words=2)
    token_hash = Faker("sha256")
    expires_at = LazyFunction(lambda: timezone.now() + timedelta(days=1))

    class Meta:
        model = ApiToken
