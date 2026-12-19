# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Services for the reports app: accepting reports and processing them."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts.models.user import User
from apps.reports.constants import ReportTargetType
from apps.reports.content_editors import CONTENT_EDITORS
from apps.reports.metrics import reports_submitted_total, reports_target_missing_total
from apps.reports.models import Report, ReportFix
from apps.reports.selectors import (
    get_report_by_id,
    get_report_target_snapshot,
    is_fix_reverted,
)


class FixAlreadyRevertedError(Exception):
    """Raised when a fix to undo has been undone before."""


@dataclass(frozen=True, kw_only=True)
class ContentChange:
    """A replacement of one content field, based on the value seen before.

    `target_type` and `field` must be among `CONTENT_EDITORS`.
    """

    target_type: str
    target_id: str
    field: str
    old_value: str
    new_value: str
    comment: str


@dataclass(frozen=True, kw_only=True)
class ReportSubmission:
    """A report as the client sent it, already validated."""

    id: uuid.UUID
    target_type: str
    target_id: str
    content_version: datetime | None
    reason: str
    message: str
    contact_email: str
    device_id: str
    platform: str
    app_version: str
    os_version: str
    locale: str
    screen: str


def submit_report(
    submission: ReportSubmission, *, user: User | None
) -> tuple[Report, bool]:
    """Record a report, or return the one already recorded under its id.

    A known id short-circuits before the target lookup, so a retry keeps
    the snapshot taken when the report was first accepted.

    Returns:
        tuple[Report, bool]: The report, and whether it was created now.
    """
    existing = get_report_by_id(submission.id)
    if existing is not None:
        return existing, False

    title, target_updated_at, target_missing = "", None, False
    if submission.target_type != ReportTargetType.APP:
        snapshot = get_report_target_snapshot(
            submission.target_type, submission.target_id
        )
        if snapshot is None:
            target_missing = True
        else:
            title, target_updated_at = snapshot.title, snapshot.updated_at

    try:
        with transaction.atomic():
            report = Report.objects.create(
                id=submission.id,
                target_type=submission.target_type,
                target_id=submission.target_id,
                target_title=title,
                target_updated_at=target_updated_at,
                target_missing=target_missing,
                content_version=submission.content_version,
                reason=submission.reason,
                message=submission.message,
                contact_email=submission.contact_email,
                user=user,
                device_id=submission.device_id,
                platform=submission.platform,
                app_version=submission.app_version,
                os_version=submission.os_version,
                locale=submission.locale,
                screen=submission.screen,
            )
    except IntegrityError:
        concurrent = get_report_by_id(submission.id)
        if concurrent is None:
            raise
        return concurrent, False

    reports_submitted_total.labels(
        target_type=submission.target_type, reason=submission.reason
    ).inc()
    if target_missing:
        reports_target_missing_total.labels(target_type=submission.target_type).inc()
    return report, True


def set_reports_status(reports: QuerySet[Report], status: str) -> int:
    """Move reports to a new processing status.

    Returns:
        int: How many reports were updated.
    """
    return reports.update(status=status, updated_at=timezone.now())


def process_report(
    report: Report, *, status: str | None = None, staff_note: str | None = None
) -> None:
    """Record staff progress on a report; omitted values stay as they are."""
    update_fields = ["updated_at"]
    if status is not None:
        report.status = status
        update_fields.append("status")
    if staff_note is not None:
        report.staff_note = staff_note
        update_fields.append("staff_note")
    report.save(update_fields=update_fields)


def apply_report_fix(
    report: Report, change: ContentChange, *, author: User
) -> ReportFix:
    """Change content because of a report and journal the change.

    The report's status is left alone: one report may take several fixes.

    Raises:
        PermissionDenied: If the author may not change this type of content.
        ContentNotFoundError: If there is no such item.
        StaleContentError: If the field changed since it was read.
        ValidationError: If the new value breaks the content rules.
    """
    return _change_content(report, change, author=author, reverts=None)


def revert_report_fix(fix: ReportFix, *, author: User, comment: str = "") -> ReportFix:
    """Put back the value a fix replaced and journal that as another fix.

    Raises:
        FixAlreadyRevertedError: If the fix has been undone before.
        StaleContentError: If the field was changed after the fix.
        PermissionDenied, ContentNotFoundError, ValidationError: As in
            `apply_report_fix`.
    """
    if is_fix_reverted(fix):
        raise FixAlreadyRevertedError
    change = ContentChange(
        target_type=fix.target_type,
        target_id=fix.target_id,
        field=fix.field,
        old_value=fix.new_value,
        new_value=fix.old_value,
        comment=comment,
    )
    return _change_content(fix.report, change, author=author, reverts=fix)


@transaction.atomic
def _change_content(
    report: Report | None,
    change: ContentChange,
    *,
    author: User,
    reverts: ReportFix | None,
) -> ReportFix:
    editor = CONTENT_EDITORS[change.target_type]
    if not author.has_perm(editor.permission):
        raise PermissionDenied
    title = editor.replace(
        change.target_id,
        change.field,
        old_value=change.old_value,
        new_value=change.new_value,
    )
    return ReportFix.objects.create(
        report=report,
        target_type=change.target_type,
        target_id=change.target_id,
        target_title=title,
        field=change.field,
        old_value=change.old_value,
        new_value=change.new_value,
        comment=change.comment,
        created_by=author,
        reverts=reverts,
    )
