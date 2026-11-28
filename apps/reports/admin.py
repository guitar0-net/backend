# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Admin settings for the reports app."""

from typing import ClassVar, Final

from django.contrib import admin, messages
from django.contrib.admin.utils import flatten_fieldsets
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.text import Truncator

from apps.reports.constants import CONTENT_VERSIONED_TARGET_TYPES, ReportStatus
from apps.reports.models import Report
from apps.reports.services import set_reports_status

MESSAGE_PREVIEW_LENGTH: Final = 150


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Admin interface for the Report model.

    What the user submitted is read-only; staff only move the report through
    its statuses — right in the list, or in bulk with the actions — and keep
    a note. Deleting stays allowed so a user's request to erase their data
    can be honoured.
    """

    list_display = (
        "target_type",
        "target_title",
        "reason",
        "message_preview",
        "created_at",
        "client_os",
        "status",
    )
    list_display_links = ("target_type",)
    list_editable = ("status",)
    list_filter = ("status", "target_type", "reason", "platform")
    search_fields = (
        "target_id",
        "target_title",
        "message",
        "contact_email",
        "device_id",
        "user__email",
    )
    empty_value_display = "—"
    fieldsets = (
        ("Обработка", {"fields": ("status", "staff_note")}),
        (
            "Обращение",
            {
                "fields": (
                    "target_type",
                    "target_title",
                    "reason",
                    "message",
                    "contact_email",
                    "created_at",
                )
            },
        ),
        (
            "Объект",
            {
                "fields": (
                    "target_id",
                    "target_updated_at",
                    "target_missing_label",
                    "content_version",
                    "client_content_outdated",
                )
            },
        ),
        (
            "Устройство",
            {
                "fields": (
                    "client_os",
                    "app_version",
                    "locale",
                    "screen",
                    "device_id",
                    "user",
                )
            },
        ),
        ("Служебное", {"fields": ("id", "updated_at"), "classes": ("collapse",)}),
    )
    readonly_fields: ClassVar[tuple[str, ...]] = tuple(
        field
        for field in flatten_fieldsets(fieldsets)
        if field not in {"status", "staff_note"}
    )
    actions = ("mark_in_progress", "mark_resolved", "mark_rejected")

    @admin.display(description="Сообщение")
    def message_preview(self, report: Report) -> SafeString | None:  # noqa: PLR6301
        """Show the start of the message, with the full text on hover."""
        if not report.message:
            return None
        preview = Truncator(report.message).chars(MESSAGE_PREVIEW_LENGTH)
        return format_html('<span title="{}">{}</span>', report.message, preview)

    @admin.display(description="ОС", ordering="platform")
    def client_os(self, report: Report) -> str:  # noqa: PLR6301
        """Join the platform and its version, e.g. "Android 14"."""
        return f"{report.get_platform_display()} {report.os_version}".strip()

    @admin.display(description="Объект не найден")
    def target_missing_label(self, report: Report) -> str:  # noqa: PLR6301
        """Spell the flag out, as `client_content_outdated` does."""
        return "Да" if report.target_missing else "Нет"

    @admin.display(description="У клиента старая версия")
    def client_content_outdated(self, report: Report) -> str:  # noqa: PLR6301
        """Tell whether the item was edited after the client last synced.

        Such a report may already be fixed and can be closed. It cannot be
        told when the client sent no version or the target type does not move
        the sync version. Spelled out rather than shown as the admin's icons:
        a red cross reads as a fault, though "no" is the normal case here.
        """
        if (
            report.target_type not in CONTENT_VERSIONED_TARGET_TYPES
            or report.content_version is None
            or report.target_updated_at is None
        ):
            return "Неизвестно"
        return "Да" if report.content_version < report.target_updated_at else "Нет"

    def has_add_permission(self, request: HttpRequest) -> bool:  # noqa: PLR6301
        """Disallow creating reports by hand; they come from users only."""
        return False

    def _set_status(
        self, request: HttpRequest, queryset: QuerySet[Report], status: str
    ) -> None:
        updated = set_reports_status(queryset, status)
        self.message_user(
            request, f"Обновлено обращений: {updated}", level=messages.SUCCESS
        )

    @admin.action(description="Взять в работу")
    def mark_in_progress(
        self, request: HttpRequest, queryset: QuerySet[Report]
    ) -> None:
        """Move the selected reports to IN_PROGRESS."""
        self._set_status(request, queryset, ReportStatus.IN_PROGRESS)

    @admin.action(description="Отметить исправленными")
    def mark_resolved(self, request: HttpRequest, queryset: QuerySet[Report]) -> None:
        """Move the selected reports to RESOLVED."""
        self._set_status(request, queryset, ReportStatus.RESOLVED)

    @admin.action(description="Отклонить")
    def mark_rejected(self, request: HttpRequest, queryset: QuerySet[Report]) -> None:
        """Move the selected reports to REJECTED."""
        self._set_status(request, queryset, ReportStatus.REJECTED)
