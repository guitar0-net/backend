# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for the accounts authentication classes."""

import pytest
from faker import Faker
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.accounts.authentication import ApiTokenAuthentication
from apps.accounts.models.user import User
from apps.accounts.services import issue_api_token
from apps.accounts.tests.factories.api_token import ApiTokenFactory


@pytest.mark.django_db
def test_api_token_authentication_identifies_the_owner_of_the_token(
    api_request_factory: APIRequestFactory, staff_user: User
) -> None:
    raw_token = issue_api_token(
        ApiTokenFactory.build(user=staff_user, name="Мак на кухне")
    )
    request = api_request_factory.get("/", HTTP_AUTHORIZATION=f"Bearer {raw_token}")

    identified = ApiTokenAuthentication().authenticate(Request(request))

    assert identified is not None and identified[0] == staff_user


@pytest.mark.django_db
def test_api_token_authentication_rejects_an_unknown_token(
    api_request_factory: APIRequestFactory,
) -> None:
    request = api_request_factory.get(
        "/", HTTP_AUTHORIZATION=f"Bearer {Faker().sha256()}"
    )

    with pytest.raises(AuthenticationFailed):
        ApiTokenAuthentication().authenticate(Request(request))


@pytest.mark.django_db
def test_api_token_authentication_rejects_a_token_with_non_ascii_bytes(
    api_request_factory: APIRequestFactory,
) -> None:
    request = api_request_factory.get("/", HTTP_AUTHORIZATION="Bearer clé-ñ")

    with pytest.raises(AuthenticationFailed):
        ApiTokenAuthentication().authenticate(Request(request))


def test_api_token_authentication_ignores_other_schemes(
    api_request_factory: APIRequestFactory,
) -> None:
    request = api_request_factory.get(
        "/", HTTP_AUTHORIZATION=f"Basic {Faker().sha256()}"
    )

    assert ApiTokenAuthentication().authenticate(Request(request)) is None
