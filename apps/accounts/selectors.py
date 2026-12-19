# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Selectors for the accounts app."""

from django.db.models import QuerySet
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from apps.accounts.models.api_token import ApiToken
from apps.accounts.models.social_account import SocialAccount
from apps.accounts.models.user import User


def get_user_by_email(email: str) -> User | None:
    """Get a user by email, case-insensitively.

    Args:
        email: Email address to look up.

    Returns:
        User | None: The matching user, or None if no user has this email.
    """
    return User.objects.filter(email__iexact=email).first()


def get_staff_users() -> QuerySet[User]:
    """Get the users who may hold an API token."""
    return User.objects.filter(is_staff=True).order_by("email")


def get_usable_api_token(token_hash: str) -> ApiToken | None:
    """Get an unexpired API token of an active user by the token's hash.

    Returns:
        ApiToken | None: The token with its user, or None if there is none.
    """
    return (
        ApiToken.objects
        .filter(
            token_hash=token_hash,
            expires_at__gt=timezone.now(),
            user__is_active=True,
        )
        .select_related("user")
        .first()
    )


def get_social_account(provider: str, provider_uid: str) -> SocialAccount | None:
    """Get a social account by provider and provider-issued UID.

    Args:
        provider: Provider name (e.g. "google-oauth2").
        provider_uid: The unique identifier issued by the provider.

    Returns:
        SocialAccount | None: The matching social account, or None if not found.
    """
    return (
        SocialAccount.objects
        .filter(provider=provider, provider_uid=provider_uid)
        .select_related("user")
        .first()
    )


def get_active_refresh_tokens(user: User) -> QuerySet[OutstandingToken]:
    """Get the user's issued refresh tokens that are not blacklisted yet.

    Args:
        user: The owner of the tokens.

    Returns:
        QuerySet[OutstandingToken]: Tokens that can still be used to refresh.
    """
    return OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
