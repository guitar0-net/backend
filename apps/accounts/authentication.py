# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Authentication classes backed by the accounts app."""

from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request

from apps.accounts.models.api_token import ApiToken
from apps.accounts.models.user import User
from apps.accounts.services import use_api_token


class ApiTokenAuthentication(BaseAuthentication):
    """Identify the caller by an `ApiToken` sent as a bearer credential.

    Not a default class: only the staff API lists it, so a leaked token opens
    nothing else.
    """

    def authenticate(  # noqa: PLR6301
        self, request: Request
    ) -> tuple[User, ApiToken] | None:
        """Return the token's user, or None when no bearer token is sent.

        Raises:
            AuthenticationFailed: If the token is unknown, expired, or belongs
                to a deactivated user.
        """
        scheme, _, raw_token = (
            get_authorization_header(request).decode("latin-1").partition(" ")
        )
        if scheme.lower() != "bearer":
            return None
        token = use_api_token(raw_token.strip())
        if token is None:
            raise AuthenticationFailed("Invalid or expired token.")
        return token.user, token

    def authenticate_header(self, request: Request) -> str:  # noqa: PLR6301
        """Make DRF answer 401 rather than 403 to an unauthenticated caller."""
        return "Bearer"
