# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for reports admin."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.admin.sites import AdminSite
from django.http import HttpRequest
from django.test import Client
from django.urls import reverse
from django.utils.html import strip_tags
from faker import Faker

from apps.reports.admin import ReportAdmin
from apps.reports.constants import ClientPlatform, ReportStatus, ReportTargetType
from apps.reports.models import Report
from apps.reports.tests.factories import ReportFactory, ReportFixFactory
from apps.songs.tests.factories import SongFactory


def test_report_admin_forbids_adding_reports_by_hand() -> None:
    can_add = ReportAdmin(Report, AdminSite()).has_add_permission(HttpRequest())

    assert can_add is False


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("mark_in_progress", ReportStatus.IN_PROGRESS),
        ("mark_resolved", ReportStatus.RESOLVED),
        ("mark_rejected", ReportStatus.REJECTED),
    ],
)
def test_report_admin_action_moves_selected_reports_to_its_status(
    admin_client: Client, action: str, expected: ReportStatus
) -> None:
    report = ReportFactory.create(status=ReportStatus.NEW)

    admin_client.post(
        reverse("admin:reports_report_changelist"),
        {"action": action, "_selected_action": [str(report.pk)]},
    )

    report.refresh_from_db()
    assert report.status == expected


@pytest.mark.django_db
def test_report_admin_lets_staff_change_the_status_from_the_form(
    admin_client: Client,
) -> None:
    report = ReportFactory.create(status=ReportStatus.NEW)

    admin_client.post(
        reverse("admin:reports_report_change", args=[report.pk]),
        {
            "status": ReportStatus.RESOLVED,
            "staff_note": "Исправил аккорды",
            "fixes-TOTAL_FORMS": "0",
            "fixes-INITIAL_FORMS": "0",
        },
    )

    report.refresh_from_db()
    assert report.status == ReportStatus.RESOLVED


@pytest.mark.django_db
def test_report_admin_lets_staff_change_the_status_from_the_list(
    admin_client: Client,
) -> None:
    report = ReportFactory.create(status=ReportStatus.NEW)

    admin_client.post(
        reverse("admin:reports_report_changelist"),
        {
            "form-TOTAL_FORMS": "1",
            "form-INITIAL_FORMS": "1",
            "form-0-id": str(report.pk),
            "form-0-status": ReportStatus.IN_PROGRESS,
            "_save": "Сохранить",
        },
    )

    report.refresh_from_db()
    assert report.status == ReportStatus.IN_PROGRESS


@pytest.mark.django_db
def test_report_admin_lists_reports_with_their_messages(
    admin_client: Client, fake: Faker
) -> None:
    message = fake.sentence()
    ReportFactory.create(message=message)

    response = admin_client.get(reverse("admin:reports_report_changelist"))

    assert message in response.content.decode()


def test_report_admin_shortens_a_long_message_in_the_list(fake: Faker) -> None:
    report = ReportFactory.build(message=" ".join(fake.words(nb=200)))

    preview = ReportAdmin(Report, AdminSite()).message_preview(report)

    assert len(strip_tags(str(preview))) < len(report.message)


def test_report_admin_keeps_the_full_message_on_hover(fake: Faker) -> None:
    report = ReportFactory.build(message=" ".join(fake.words(nb=200)))

    preview = ReportAdmin(Report, AdminSite()).message_preview(report)

    assert f'title="{report.message}"' in str(preview)


def test_report_admin_shows_no_preview_for_a_report_without_message() -> None:
    report = ReportFactory.build(message="")

    preview = ReportAdmin(Report, AdminSite()).message_preview(report)

    assert preview is None


def test_report_admin_joins_the_platform_and_its_version(fake: Faker) -> None:
    version = fake.numerify("##.#")
    report = ReportFactory.build(platform=ClientPlatform.IOS, os_version=version)

    shown = ReportAdmin(Report, AdminSite()).client_os(report)

    assert shown == f"{report.get_platform_display()} {version}"


def test_report_admin_shows_the_platform_alone_without_a_version() -> None:
    report = ReportFactory.build(platform=ClientPlatform.WEB, os_version="")

    shown = ReportAdmin(Report, AdminSite()).client_os(report)

    assert shown == report.get_platform_display()


def _outdated(target_type: str, version: datetime, edited: datetime) -> str:
    report = ReportFactory.build(
        target_type=target_type,
        target_id=str(uuid.uuid4()),
        content_version=version,
        target_updated_at=edited,
    )
    return ReportAdmin(Report, AdminSite()).client_content_outdated(report)


def test_report_admin_flags_a_song_edited_after_the_client_synced(
    fake: Faker,
) -> None:
    synced = fake.date_time(tzinfo=UTC)

    outdated = _outdated(
        ReportTargetType.SONG, synced, synced + timedelta(minutes=fake.pyint(1))
    )

    assert outdated == "Да"


def test_report_admin_does_not_flag_a_song_the_client_already_had(
    fake: Faker,
) -> None:
    edited = fake.date_time(tzinfo=UTC)

    outdated = _outdated(
        ReportTargetType.LESSON, edited + timedelta(minutes=fake.pyint(1)), edited
    )

    assert outdated == "Нет"


def test_report_admin_says_staleness_is_unknown_for_a_course(fake: Faker) -> None:
    synced = fake.date_time(tzinfo=UTC)

    outdated = _outdated(
        ReportTargetType.COURSE, synced, synced + timedelta(minutes=fake.pyint(1))
    )

    assert outdated == "Неизвестно"


def test_report_admin_says_staleness_is_unknown_without_a_client_version() -> None:
    report = ReportFactory.build(
        target_type=ReportTargetType.SONG,
        target_id=str(uuid.uuid4()),
        target_updated_at=datetime.now(UTC),
    )

    outdated = ReportAdmin(Report, AdminSite()).client_content_outdated(report)

    assert outdated == "Неизвестно"


def test_report_admin_spells_out_a_missing_target() -> None:
    report = ReportFactory.build(target_missing=True)

    shown = ReportAdmin(Report, AdminSite()).target_missing_label(report)

    assert shown == "Да"


@pytest.mark.django_db
def test_report_admin_shows_the_message_on_the_request_page(
    admin_client: Client, fake: Faker
) -> None:
    report = ReportFactory.create(message=fake.sentence())

    response = admin_client.get(
        reverse("admin:reports_report_change", args=[report.pk])
    )

    assert report.message in response.content.decode()


@pytest.mark.django_db
def test_report_admin_lays_the_request_page_out_in_two_columns(
    admin_client: Client,
) -> None:
    report = ReportFactory.create()

    response = admin_client.get(
        reverse("admin:reports_report_change", args=[report.pk])
    )

    assert "admin/reports/report/change_form.html" in [
        template.name for template in response.templates
    ]


@pytest.mark.django_db
def test_report_fix_admin_action_puts_the_old_value_back(
    admin_client: Client,
) -> None:
    song = SongFactory.create(title="Червона рута")
    fix = ReportFixFactory.create(
        target_type=ReportTargetType.SONG,
        target_id=str(song.uuid),
        field="title",
        old_value="Червона рутта",
        new_value=song.title,
    )

    admin_client.post(
        reverse("admin:reports_reportfix_changelist"),
        {"action": "revert_fixes", "_selected_action": [str(fix.pk)]},
    )

    song.refresh_from_db()
    assert song.title == fix.old_value


@pytest.mark.django_db
def test_report_fix_admin_action_keeps_a_value_changed_after_the_fix(
    admin_client: Client,
) -> None:
    song = SongFactory.create(title="Два кольори (дует)")
    fix = ReportFixFactory.create(
        target_type=ReportTargetType.SONG,
        target_id=str(song.uuid),
        field="title",
        new_value="Два кольори",
    )

    admin_client.post(
        reverse("admin:reports_reportfix_changelist"),
        {"action": "revert_fixes", "_selected_action": [str(fix.pk)]},
    )

    song.refresh_from_db()
    assert song.title == "Два кольори (дует)"


@pytest.mark.django_db
def test_report_admin_shows_the_fixes_made_for_the_report(
    admin_client: Client,
) -> None:
    fix = ReportFixFactory.create(comment="Звірив із двома джерелами")

    response = admin_client.get(
        reverse("admin:reports_report_change", args=[fix.report_id])
    )

    assert fix.comment in response.content.decode()


@pytest.mark.django_db
def test_report_admin_keeps_the_journal_when_a_report_is_deleted(
    admin_client: Client,
) -> None:
    fix = ReportFixFactory.create()

    admin_client.post(
        reverse("admin:reports_report_delete", args=[fix.report_id]), {"post": "yes"}
    )

    fix.refresh_from_db()
    assert fix.report is None
