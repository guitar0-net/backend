# SPDX-FileCopyrightText: 2025-2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for the admin interface of users' accounts."""

import re

import pytest
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import Client, RequestFactory
from django.urls import reverse
from faker import Faker

from apps.accounts.admin import SocialAccountAdmin, UserAdmin
from apps.accounts.models.api_token import ApiToken
from apps.accounts.models.social_account import SocialAccount
from apps.accounts.models.user import User
from apps.accounts.selectors import get_user_by_email
from apps.accounts.services import use_api_token
from apps.accounts.tests.factories.api_token import ApiTokenFactory


@pytest.fixture
def admin_site() -> admin.AdminSite:
    return admin.site


@pytest.fixture
def user_admin(admin_site: admin.AdminSite) -> UserAdmin:
    return UserAdmin(User, admin_site)


def test_list_display_configuration(user_admin: UserAdmin) -> None:
    expected = ("id", "email", "is_active", "is_staff", "is_superuser", "date_joined")
    assert user_admin.list_display == expected


def test_search_fields_configuration(user_admin: UserAdmin) -> None:
    expected = ("email",)
    assert user_admin.search_fields == expected


def test_fieldsets_configuration(user_admin: UserAdmin) -> None:
    expected = (
        (None, {"fields": ("email", "password")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    assert user_admin.fieldsets == expected


def test_add_fieldsets_configuration(user_admin: UserAdmin) -> None:
    expected = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "usable_password",
                    "password1",
                    "password2",
                    "is_active",
                    "is_staff",
                ),
            },
        ),
    )
    assert user_admin.add_fieldsets == expected


@pytest.mark.django_db
def test_model_registration(admin_site: admin.AdminSite) -> None:
    assert isinstance(admin_site._registry[User], UserAdmin)


@pytest.mark.django_db
def test_admin_list_view_access_user(
    common_user: User,
) -> None:
    factory = RequestFactory()
    request = factory.get(reverse("admin:accounts_user_changelist"))
    request.user = common_user
    with pytest.raises(PermissionDenied):
        _ = UserAdmin(User, admin.site).changelist_view(request)


@pytest.mark.django_db
def test_admin_list_view_access_superuser(
    superuser: User,
) -> None:
    factory = RequestFactory()
    request = factory.get(reverse("admin:accounts_user_changelist"))
    request.user = superuser
    response = UserAdmin(User, admin.site).changelist_view(request)
    assert response.status_code == HttpResponse.status_code


@pytest.mark.django_db
def test_social_account_model_registration(admin_site: admin.AdminSite) -> None:
    assert isinstance(admin_site._registry[SocialAccount], SocialAccountAdmin)


@pytest.mark.django_db
def test_user_admin_creates_a_user_without_a_password(admin_client: Client) -> None:
    email = Faker().email()

    admin_client.post(
        reverse("admin:accounts_user_add"),
        {"email": email, "usable_password": "false", "is_active": "on"},
    )

    user = get_user_by_email(email)
    assert user is not None and not user.has_usable_password()


@pytest.mark.django_db
def test_api_token_admin_shows_a_working_token_after_issuing_it(
    admin_client: Client, staff_user: User
) -> None:
    response = admin_client.post(
        reverse("admin:accounts_apitoken_add"),
        {"user": staff_user.pk, "name": "Ноутбук Жанны"},
        follow=True,
    )

    shown = " ".join(str(message) for message in response.context["messages"])
    assert any(use_api_token(word) for word in re.findall(r"[\w-]{40,}", shown))


@pytest.mark.django_db
def test_api_token_admin_dont_expose_the_stored_hash(
    admin_client: Client,
) -> None:
    token = ApiTokenFactory.create(name="Сервер «Чайка»")

    response = admin_client.get(
        reverse("admin:accounts_apitoken_change", args=[token.pk])
    )

    assert token.token_hash not in response.content.decode()


@pytest.mark.django_db
def test_api_token_admin_dont_offer_tokens_to_ordinary_users(
    admin_client: Client, common_user: User
) -> None:
    admin_client.post(
        reverse("admin:accounts_apitoken_add"),
        {"user": common_user.pk, "name": "Чужой ключ"},
    )

    assert not ApiToken.objects.exists()


@pytest.mark.django_db
def test_api_token_admin_revokes_a_token_by_deleting_it(admin_client: Client) -> None:
    token = ApiTokenFactory.create(name="Старый ключ")

    admin_client.post(
        reverse("admin:accounts_apitoken_delete", args=[token.pk]), {"post": "yes"}
    )

    assert not ApiToken.objects.filter(pk=token.pk).exists()
