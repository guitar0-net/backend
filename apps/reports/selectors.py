# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Selectors for the reports app."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from django.db.models import QuerySet

from apps.chords.models import Chord
from apps.courses.models import Course
from apps.lessons.models import Lesson
from apps.reports.constants import ReportTargetType
from apps.reports.models import Report, ReportFix
from apps.schemes.models import ImageScheme
from apps.songs.models import Song

type ReportTarget = Song | Lesson | Course | Chord | ImageScheme


@dataclass(frozen=True, kw_only=True)
class ReportTargetSnapshot:
    """What a report remembers about its target at submission time."""

    title: str
    updated_at: datetime | None


def get_report_by_id(report_id: uuid.UUID) -> Report | None:
    """Get a report by its client-generated id.

    Returns:
        Report | None: The report, or None if it was never submitted.
    """
    return Report.objects.filter(pk=report_id).first()


def get_reports(statuses: Collection[str]) -> QuerySet[Report]:
    """Get reports in any of the given statuses, or all if none are given."""
    reports = Report.objects.order_by("-created_at", "pk")
    return reports.filter(status__in=statuses) if statuses else reports


def get_report_fixes() -> QuerySet[ReportFix]:
    """Get all journaled fixes, newest first."""
    return ReportFix.objects.all()


def get_report_fix_by_id(fix_id: int) -> ReportFix | None:
    """Get a journaled fix by its id, or None if there is none."""
    return ReportFix.objects.filter(pk=fix_id).select_related("report").first()


def is_fix_reverted(fix: ReportFix) -> bool:
    """Tell whether a later fix has already undone this one."""
    return ReportFix.objects.filter(reverts=fix).exists()


def get_report_target(target_type: str, target_id: str) -> ReportTarget | None:
    """Look up the item a report points at.

    Unpublished lessons and courses are found too: an item can be
    unpublished after the user saw it, and the report still applies.

    Args:
        target_type: A `ReportTargetType`.
        target_id: The id the client knows the item by.

    Returns:
        ReportTarget | None: The item, or None if the type has no items, no
            such item exists, or the id is malformed for this target type.
    """
    by_uuid: dict[str, QuerySet[Song] | QuerySet[Lesson] | QuerySet[Course]] = {
        ReportTargetType.SONG: Song.objects.all(),
        ReportTargetType.LESSON: Lesson.objects.all(),
        ReportTargetType.COURSE: Course.objects.all(),
    }
    by_pk: dict[str, QuerySet[Chord] | QuerySet[ImageScheme]] = {
        ReportTargetType.CHORD: Chord.objects.all(),
        ReportTargetType.SCHEME: ImageScheme.objects.all(),
    }

    if target_type in by_uuid:
        try:
            key = uuid.UUID(target_id)
        except ValueError:
            return None
        return by_uuid[target_type].filter(uuid=key).first()
    if target_type in by_pk and target_id.isdecimal():
        return by_pk[target_type].filter(pk=int(target_id)).first()
    return None


def get_report_target_snapshot(
    target_type: str, target_id: str
) -> ReportTargetSnapshot | None:
    """Capture what identifies the reported item at submission time.

    Returns:
        ReportTargetSnapshot | None: The snapshot, or None if
            `get_report_target` finds no item.
    """
    target = get_report_target(target_type, target_id)
    match target:
        case None:
            return None
        case ImageScheme():
            return ReportTargetSnapshot(title=target.code, updated_at=None)
        case Chord():
            return ReportTargetSnapshot(title=target.title, updated_at=None)
        case _:
            return ReportTargetSnapshot(
                title=target.title, updated_at=target.updated_at
            )
