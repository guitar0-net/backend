# SPDX-FileCopyrightText: 2025-2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Admin interface for users' accounts."""

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.db.models import ForeignKey
from django.forms import ModelChoiceField
from django.http import HttpRequest

from apps.accounts.models.api_token import ApiToken
from apps.accounts.models.social_account import SocialAccount
from apps.accounts.models.user import User
from apps.accounts.selectors import get_staff_users
from apps.accounts.services import issue_api_token


@admin.register(User)
class UserAdmin(DjangoUserAdmin):  # type: ignore[type-arg]
    """Users admin interface."""

    list_display = (
        "id",
        "email",
        "is_active",
        "is_staff",
        "is_superuser",
        "date_joined",
    )
    list_display_links = ("email",)
    list_filter = ("is_active",)
    search_fields = ("email",)
    ordering = ("date_joined",)
    filter_horizontal = ("groups", "user_permissions")
    fieldsets = (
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
    add_fieldsets = (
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


@admin.register(SocialAccount)
class SocialAccountAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """SocialAccount admin interface."""

    list_display = ("id", "user", "provider", "provider_uid", "created_at")
    list_filter = ("provider",)
    search_fields = ("provider_uid", "user__email")


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Issue and revoke API tokens.

    A token is never edited: it is issued here, shown once, and revoked by
    deleting it.
    """

    list_display = ("name", "user", "created_at", "expires_at", "last_used_at")
    fields = ("user", "name", "created_at", "expires_at", "last_used_at")
    readonly_fields = ("created_at", "expires_at", "last_used_at")

    def has_change_permission(  # noqa: PLR6301
        self, request: HttpRequest, obj: ApiToken | None = None
    ) -> bool:
        """Disallow editing; a token is replaced, not changed."""
        return False

    def formfield_for_foreignkey(
        self,
        db_field: ForeignKey[User, User],
        request: HttpRequest,
        **kwargs: object,
    ) -> ModelChoiceField[User] | None:
        """Offer staff only: the staff API refuses everyone else."""
        if db_field.name == "user":
            kwargs["queryset"] = get_staff_users()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(
        self,
        request: HttpRequest,
        obj: ApiToken,
        form: forms.ModelForm[ApiToken],
        change: bool,
    ) -> None:
        """Issue the token and show it to the admin this one time."""
        raw_token = issue_api_token(obj)
        self.message_user(
            request,
            f"Скопируйте токен сейчас, больше он не появится: {raw_token}",
            level=messages.WARNING,
        )
