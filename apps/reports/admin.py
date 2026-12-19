# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Admin settings for the reports app."""

from typing import ClassVar, Final

from django.contrib import admin, messages
from django.contrib.admin.utils import flatten_fieldsets
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.text import Truncator

from apps.accounts.models.user import User
from apps.reports.constants import ReportStatus
from apps.reports.content_editors import ContentNotFoundError, StaleContentError
from apps.reports.models import Report, ReportFix
from apps.reports.services import (
    FixAlreadyRevertedError,
    revert_report_fix,
    set_reports_status,
)

MESSAGE_PREVIEW_LENGTH: Final = 150


class ReportFixInline(admin.TabularInline):  # type: ignore[type-arg]
    """Fixes made because of a report, read-only."""

    model = ReportFix
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ("target_title", "field", "comment", "created_by", "created_at")
    readonly_fields = fields

    def has_add_permission(  # noqa: PLR6301
        self, request: HttpRequest, obj: Report | None = None
    ) -> bool:
        """Disallow journaling a fix that was not applied."""
        return False

    def has_change_permission(  # noqa: PLR6301
        self, request: HttpRequest, obj: Report | None = None
    ) -> bool:
        """Disallow rewriting the journal."""
        return False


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
    inlines = (ReportFixInline,)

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
        """Spell the answer out rather than show the admin's icons.

        A red cross reads as a fault, though "no" is the normal case here.
        """
        if report.client_content_outdated is None:
            return "Неизвестно"
        return "Да" if report.client_content_outdated else "Нет"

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


@admin.register(ReportFix)
class ReportFixAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Journal of content fixes: read-only, with an action to undo them."""

    list_display = (
        "target_title",
        "target_type",
        "field",
        "comment",
        "created_by",
        "created_at",
        "reverts",
    )
    list_filter = ("target_type", "field", "created_by")
    search_fields = ("target_title", "target_id", "comment")
    list_select_related = ("created_by", "reverts")
    actions = ("revert_fixes",)

    def has_add_permission(self, request: HttpRequest) -> bool:  # noqa: PLR6301
        """Disallow journaling a fix that was not applied."""
        return False

    def has_change_permission(  # noqa: PLR6301
        self, request: HttpRequest, obj: ReportFix | None = None
    ) -> bool:
        """Disallow rewriting the journal."""
        return False

    def has_delete_permission(  # noqa: PLR6301
        self, request: HttpRequest, obj: ReportFix | None = None
    ) -> bool:
        """Disallow removing the only copy of a replaced value."""
        return False

    def has_revert_permission(self, request: HttpRequest) -> bool:  # noqa: PLR6301
        """Let those undo a fix who may make one."""
        return request.user.has_perm("reports.add_reportfix")

    @admin.action(description="Откатить", permissions=["revert"])
    def revert_fixes(self, request: HttpRequest, queryset: QuerySet[ReportFix]) -> None:
        """Undo the selected fixes, newest first, reporting each failure."""
        assert isinstance(request.user, User)
        for fix in queryset.order_by("-created_at", "-pk"):
            try:
                revert_report_fix(fix, author=request.user)
            except FixAlreadyRevertedError:
                problem = "уже откатили раньше"
            except StaleContentError:
                problem = "поле изменили после исправления"
            except ContentNotFoundError:
                problem = "объект удалён"
            except PermissionDenied:
                problem = "нет прав на изменение объекта"
            except ValidationError as error:
                problem = " ".join(error.messages)
            else:
                self.message_user(request, f"{fix}: откатили", messages.SUCCESS)
                continue
            self.message_user(request, f"{fix}: {problem}", messages.ERROR)
