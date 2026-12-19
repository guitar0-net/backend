# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for accounts services."""

import contextlib
from datetime import UTC, datetime

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError
from google.auth import exceptions as google_auth_exceptions
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models.social_account import SocialAccount
from apps.accounts.models.user import User
from apps.accounts.selectors import get_social_account as real_get_social_account
from apps.accounts.services import (
    InvalidGoogleTokenError,
    StaffAccountNotAllowedError,
    authenticate_via_google,
    delete_account,
    issue_api_token,
    use_api_token,
    verify_google_id_token,
)
from apps.accounts.tests.factories.api_token import ApiTokenFactory
from apps.accounts.tests.factories.social_account import SocialAccountFactory
from apps.accounts.tests.factories.user import UserFactory
from apps.donations.models import Purchase
from apps.donations.tests.factories import PurchaseFactory


def _stub_claims(
    monkeypatch: pytest.MonkeyPatch,
    *,
    sub: str = "10203040",
    email: str = "жанна@example.com",
) -> None:
    monkeypatch.setattr(
        "apps.accounts.services.verify_google_id_token",
        lambda id_token: {
            "sub": sub,
            "email": email,
            "email_verified": True,
            "given_name": "Жанна",
            "family_name": "Кузнецова",
            "picture": "https://example.com/avatar/zhanna.jpg",
        },
    )


@pytest.mark.django_db
def test_authenticate_via_google_creates_new_user_from_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_claims(monkeypatch)

    user, _created = authenticate_via_google("stub-token")

    assert user.email == "жанна@example.com"


@pytest.mark.django_db
def test_authenticate_via_google_does_not_duplicate_known_sub(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_claims(monkeypatch, sub="55667788")
    authenticate_via_google("stub-token")

    _user, created = authenticate_via_google("stub-token")

    assert not created
    assert SocialAccount.objects.filter(provider_uid="55667788").count() == 1


@pytest.mark.django_db
def test_authenticate_via_google_links_existing_user_found_by_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    existing = UserFactory.create(
        email="давид@example.com", first_name="Давид", last_name="Орлов"
    )
    _stub_claims(monkeypatch, sub="99001122", email="давид@example.com")

    user, created = authenticate_via_google("stub-token")

    assert not created
    assert user.pk == existing.pk


@pytest.mark.django_db
def test_authenticate_via_google_does_not_overwrite_existing_users_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    UserFactory.create(email="давид@example.com", first_name="Давид", last_name="Орлов")
    _stub_claims(monkeypatch, sub="99001122", email="давид@example.com")

    user, _created = authenticate_via_google("stub-token")

    assert user.first_name == "Давид"


@pytest.mark.django_db
def test_authenticate_via_google_stores_raw_claims_in_social_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_claims(monkeypatch, sub="13579")

    authenticate_via_google("stub-token")

    account = SocialAccount.objects.get(provider_uid="13579")
    assert account.extra_data["given_name"] == "Жанна"


@pytest.mark.django_db
def test_authenticate_via_google_raises_on_invalid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise(*_args: object, **_kwargs: object) -> None:
        raise ValueError("Token used too late")

    monkeypatch.setattr(
        "apps.accounts.services.google_id_token.verify_oauth2_token", _raise
    )

    with pytest.raises(InvalidGoogleTokenError):
        authenticate_via_google("expired-token")


@pytest.mark.django_db
def test_authenticate_via_google_raises_on_wrong_issuer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise(*_args: object, **_kwargs: object) -> None:
        raise google_auth_exceptions.GoogleAuthError("Wrong issuer")  # type: ignore[no-untyped-call]

    monkeypatch.setattr(
        "apps.accounts.services.google_id_token.verify_oauth2_token", _raise
    )

    with pytest.raises(InvalidGoogleTokenError):
        authenticate_via_google("forged-token")


@pytest.mark.django_db
def test_authenticate_via_google_raises_on_unverified_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "apps.accounts.services.verify_google_id_token",
        lambda id_token: {
            "sub": "13570",
            "email": "жанна@example.com",
            "email_verified": False,
            "given_name": "Жанна",
            "family_name": "Кузнецова",
            "picture": "https://example.com/avatar/zhanna.jpg",
        },
    )

    with pytest.raises(InvalidGoogleTokenError):
        authenticate_via_google("stub-token")


@pytest.mark.django_db
def test_authenticate_via_google_refuses_to_link_a_staff_user_by_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    UserFactory.create(email="сотрудник@example.com", is_staff=True)
    _stub_claims(monkeypatch, sub="97531", email="сотрудник@example.com")

    with pytest.raises(StaffAccountNotAllowedError):
        authenticate_via_google("stub-token")


@pytest.mark.django_db
def test_authenticate_via_google_refuses_to_link_a_superuser_by_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    UserFactory.create(email="админ@example.com", is_superuser=True)
    _stub_claims(monkeypatch, sub="86420", email="админ@example.com")

    with pytest.raises(StaffAccountNotAllowedError):
        authenticate_via_google("stub-token")


@pytest.mark.django_db
def test_authenticate_via_google_refuses_a_staff_user_with_a_linked_social_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    staff = UserFactory.create(email="повышенный@example.com", is_staff=True)
    SocialAccountFactory.create(user=staff, provider_uid="75319")
    _stub_claims(monkeypatch, sub="75319", email="другой@example.com")

    with pytest.raises(StaffAccountNotAllowedError):
        authenticate_via_google("stub-token")


@pytest.mark.django_db
def test_authenticate_via_google_does_not_link_a_social_account_to_a_staff_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    UserFactory.create(email="сотрудница@example.com", is_staff=True)
    _stub_claims(monkeypatch, sub="64208", email="сотрудница@example.com")

    with contextlib.suppress(StaffAccountNotAllowedError):
        authenticate_via_google("stub-token")

    assert not SocialAccount.objects.filter(provider_uid="64208").exists()


def test_verify_google_id_token_raises_when_client_id_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("apps.accounts.services.settings.GOOGLE_CLIENT_ID", None)

    with pytest.raises(ImproperlyConfigured):
        verify_google_id_token("irrelevant-token")


def _miss_first_lookup_then_delegate(
    monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    """Make the first call to `target` return None, then behave normally.

    Simulates a concurrent request having already committed by the time a
    later step (e.g. the DB insert) runs, even though the initial read
    missed it — without needing a second real DB connection.
    """
    calls: list[object] = []

    def _stub(provider: str, provider_uid: str) -> SocialAccount | None:
        calls.append(1)
        if len(calls) == 1:
            return None
        return real_get_social_account(provider, provider_uid)

    monkeypatch.setattr(target, _stub)


@pytest.mark.django_db
def test_authenticate_via_google_returns_winners_user_when_social_account_create_races(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_claims(monkeypatch, sub="24681012", email="запрос@example.com")
    winner = UserFactory.create(email="победитель@example.com")
    SocialAccountFactory.create(
        user=winner, provider="google-oauth2", provider_uid="24681012"
    )
    _miss_first_lookup_then_delegate(
        monkeypatch, "apps.accounts.services.get_social_account"
    )

    user, _created = authenticate_via_google("stub-token")

    assert user.pk == winner.pk


@pytest.mark.django_db
def test_authenticate_via_google_returns_winners_user_when_new_user_email_races(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_claims(monkeypatch, sub="99887766", email="гонка@example.com")
    winner = UserFactory.create(email="гонка@example.com")
    SocialAccountFactory.create(
        user=winner, provider="google-oauth2", provider_uid="99887766"
    )
    _miss_first_lookup_then_delegate(
        monkeypatch, "apps.accounts.services.get_social_account"
    )
    monkeypatch.setattr("apps.accounts.services.get_user_by_email", lambda email: None)

    user, _created = authenticate_via_google("stub-token")

    assert user.pk == winner.pk


@pytest.mark.django_db
def test_authenticate_via_google_reraises_integrity_error_without_a_winner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_claims(monkeypatch, sub="11223344")

    def _raise(**_kwargs: object) -> None:
        raise IntegrityError("unexpected constraint violation")

    monkeypatch.setattr("apps.accounts.services.SocialAccount.objects.create", _raise)

    with pytest.raises(IntegrityError):
        authenticate_via_google("stub-token")


@pytest.mark.django_db
def test_delete_account_removes_the_user() -> None:
    user = UserFactory.create(email="удаляемый@example.com")

    delete_account(user)

    assert not User.objects.filter(email="удаляемый@example.com").exists()


@pytest.mark.django_db
def test_delete_account_blacklists_the_users_refresh_tokens() -> None:
    user = UserFactory.create(email="сессия@example.com")
    refresh = RefreshToken.for_user(user)

    delete_account(user)

    assert BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists()


@pytest.mark.django_db
def test_delete_account_succeeds_when_a_token_is_already_blacklisted() -> None:
    user = UserFactory.create(email="вышедший@example.com")
    RefreshToken.for_user(user).blacklist()
    RefreshToken.for_user(user)

    delete_account(user)

    assert not User.objects.filter(email="вышедший@example.com").exists()


@pytest.mark.django_db
def test_delete_account_removes_the_users_social_accounts() -> None:
    account = SocialAccountFactory.create(provider_uid="uid-Ё-delete")

    delete_account(account.user)

    assert not SocialAccount.objects.filter(provider_uid="uid-Ё-delete").exists()


@pytest.mark.django_db
def test_delete_account_keeps_the_users_purchases_without_an_owner() -> None:
    user = UserFactory.create(email="донатер@example.com")
    purchase = PurchaseFactory.create(user=user, store_transaction_id="транзакция-1")

    delete_account(user)

    assert Purchase.objects.get(pk=purchase.pk).user is None


@pytest.mark.django_db
def test_issue_api_token_dont_store_the_raw_token(staff_user: User) -> None:
    token = ApiTokenFactory.build(user=staff_user, name="Ключ от чердака")

    raw_token = issue_api_token(token)

    assert raw_token not in {str(value) for value in vars(token).values()}


@pytest.mark.django_db
def test_use_api_token_finds_the_issued_token(staff_user: User) -> None:
    token = ApiTokenFactory.build(user=staff_user, name="Ключ от подвала")

    raw_token = issue_api_token(token)

    assert use_api_token(raw_token) == token


@pytest.mark.django_db
def test_use_api_token_records_the_time_of_use(staff_user: User) -> None:
    token = ApiTokenFactory.build(user=staff_user, name="Ключ от гаража")

    use_api_token(issue_api_token(token))

    token.refresh_from_db()
    assert token.last_used_at is not None


@pytest.mark.django_db
def test_use_api_token_refuses_an_expired_token(staff_user: User) -> None:
    token = ApiTokenFactory.build(user=staff_user, name="Просроченный ключ")
    raw_token = issue_api_token(token)
    token.expires_at = datetime(2026, 1, 9, tzinfo=UTC)
    token.save()

    assert use_api_token(raw_token) is None


@pytest.mark.django_db
def test_use_api_token_refuses_a_token_of_a_deactivated_user(
    staff_user: User,
) -> None:
    raw_token = issue_api_token(
        ApiTokenFactory.build(user=staff_user, name="Ключ уволенного")
    )
    staff_user.is_active = False
    staff_user.save()

    assert use_api_token(raw_token) is None
