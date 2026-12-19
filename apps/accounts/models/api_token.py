# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""ApiToken model."""

from django.conf import settings
from django.db import models


class ApiToken(models.Model):
    """A long-lived credential for a program acting through the staff API.

    Only a hash of the token is stored, so the token itself can be shown once,
    when it is issued. Deleting the row revokes it. What the token allows is
    decided by its user's permissions.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="api_tokens",
        verbose_name="Пользователь",
    )
    name = models.CharField(
        "Название", max_length=100, help_text="Где используется, например «Claude, Mac»"
    )
    token_hash = models.CharField(
        "SHA-256 токена", max_length=64, unique=True, editable=False
    )
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    expires_at = models.DateTimeField("Действует до", editable=False)
    last_used_at = models.DateTimeField(
        "Последнее использование", null=True, blank=True, editable=False
    )

    class Meta:
        verbose_name = "Токен API"
        verbose_name_plural = "Токены API"

    def __str__(self) -> str:
        return self.name
