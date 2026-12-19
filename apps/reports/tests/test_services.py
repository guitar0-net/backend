# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for reports services."""

import contextlib
import dataclasses
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from faker import Faker

from apps.accounts.models.user import User
from apps.accounts.tests.factories.user import UserFactory
from apps.lessons.models import Lesson
from apps.lessons.tests.factories import LessonFactory
from apps.ops.registry import get_registry
from apps.reports.constants import ReportReason, ReportStatus, ReportTargetType
from apps.reports.content_editors import ContentNotFoundError, StaleContentError
from apps.reports.models import Report, ReportFix
from apps.reports.selectors import get_report_by_id
from apps.reports.services import (
    ContentChange,
    FixAlreadyRevertedError,
    ReportSubmission,
    apply_report_fix,
    process_report,
    revert_report_fix,
    set_reports_status,
    submit_report,
)
from apps.reports.tests.factories import ReportFactory
from apps.songs.models import Song
from apps.songs.tests.factories import SongFactory


def _song_submission(base: ReportSubmission, song_uuid: uuid.UUID) -> ReportSubmission:
    return dataclasses.replace(
        base,
        target_type=ReportTargetType.SONG,
        target_id=str(song_uuid),
        reason=ReportReason.WRONG_CHORDS,
    )


@pytest.mark.django_db
def test_submit_report_creates_a_new_report(app_submission: ReportSubmission) -> None:
    _report, created = submit_report(app_submission, user=None)

    assert created is True


@pytest.mark.django_db
def test_submit_report_stores_the_client_generated_id(
    app_submission: ReportSubmission,
) -> None:
    report, _created = submit_report(app_submission, user=None)

    assert report.pk == app_submission.id


@pytest.mark.django_db
def test_submit_report_remembers_the_song_title(
    app_submission: ReportSubmission, fake: Faker
) -> None:
    song = SongFactory.create(title=fake.sentence())

    report, _created = submit_report(
        _song_submission(app_submission, song.uuid), user=None
    )

    assert report.target_title == song.title


@pytest.mark.django_db
def test_submit_report_stores_the_content_version_the_client_had(
    app_submission: ReportSubmission, fake: Faker
) -> None:
    version = fake.date_time(tzinfo=UTC)

    report, _created = submit_report(
        dataclasses.replace(app_submission, content_version=version), user=None
    )

    assert report.content_version == version


@pytest.mark.django_db
def test_submit_report_attaches_the_signed_in_user(
    app_submission: ReportSubmission, fake: Faker
) -> None:
    user = UserFactory.create(email=fake.email())

    report, _created = submit_report(app_submission, user=user)

    assert report.user == user


@pytest.mark.django_db
def test_submit_report_does_not_create_a_second_report_on_resubmission(
    app_submission: ReportSubmission,
) -> None:
    submit_report(app_submission, user=None)

    _report, created = submit_report(app_submission, user=None)

    assert created is False


@pytest.mark.django_db
def test_submit_report_keeps_the_original_message_on_resubmission(
    app_submission: ReportSubmission, fake: Faker
) -> None:
    submit_report(app_submission, user=None)

    report, _created = submit_report(
        dataclasses.replace(app_submission, message=fake.sentence()), user=None
    )

    assert report.message == app_submission.message


@pytest.mark.django_db
def test_submit_report_keeps_a_report_about_a_song_that_does_not_exist(
    app_submission: ReportSubmission,
) -> None:
    report, _created = submit_report(
        _song_submission(app_submission, uuid.uuid4()), user=None
    )

    assert report.target_missing is True


@pytest.mark.django_db
def test_submit_report_does_not_flag_an_existing_song_as_missing(
    app_submission: ReportSubmission, fake: Faker
) -> None:
    song = SongFactory.create(title=fake.sentence())

    report, _created = submit_report(
        _song_submission(app_submission, song.uuid), user=None
    )

    assert report.target_missing is False


@pytest.mark.django_db
def test_submit_report_counts_reports_about_missing_items_for_alerting(
    app_submission: ReportSubmission,
) -> None:
    labels: dict[str, str] = {"target_type": ReportTargetType.SONG}
    metric = "guitar0_backend_reports_target_missing_total"
    before = get_registry().get_sample_value(metric, labels) or 0.0

    submit_report(_song_submission(app_submission, uuid.uuid4()), user=None)

    assert get_registry().get_sample_value(metric, labels) == before + 1


@pytest.mark.django_db
def test_submit_report_acknowledges_a_resubmission_after_the_song_was_deleted(
    app_submission: ReportSubmission, fake: Faker
) -> None:
    song = SongFactory.create(title=fake.sentence())
    submission = _song_submission(app_submission, song.uuid)
    submit_report(submission, user=None)
    song.delete()

    report, _created = submit_report(submission, user=None)

    assert report.pk == submission.id


@pytest.mark.django_db
def test_submit_report_returns_the_report_a_concurrent_request_created_first(
    app_submission: ReportSubmission, monkeypatch: pytest.MonkeyPatch
) -> None:
    ReportFactory.create(id=app_submission.id)
    lookups: Iterator[Report | None] = iter([None, get_report_by_id(app_submission.id)])
    monkeypatch.setattr(
        "apps.reports.services.get_report_by_id", lambda _report_id: next(lookups)
    )

    _report, created = submit_report(app_submission, user=None)

    assert created is False


@pytest.mark.django_db
def test_submit_report_counts_accepted_reports_for_alerting(
    app_submission: ReportSubmission,
) -> None:
    labels = {
        "target_type": app_submission.target_type,
        "reason": app_submission.reason,
    }
    metric = "guitar0_backend_reports_submitted_total"
    before = get_registry().get_sample_value(metric, labels) or 0.0

    submit_report(app_submission, user=None)

    assert get_registry().get_sample_value(metric, labels) == before + 1


@pytest.mark.django_db
def test_set_reports_status_moves_reports_to_the_given_status() -> None:
    report = ReportFactory.create(status=ReportStatus.NEW)

    set_reports_status(Report.objects.filter(pk=report.pk), ReportStatus.RESOLVED)

    report.refresh_from_db()
    assert report.status == ReportStatus.RESOLVED


@pytest.mark.django_db
def test_set_reports_status_reports_how_many_reports_changed() -> None:
    reports = ReportFactory.create_batch(3, status=ReportStatus.NEW)

    updated = set_reports_status(
        Report.objects.filter(pk__in=[r.pk for r in reports]), ReportStatus.REJECTED
    )

    assert updated == len(reports)


@pytest.mark.django_db
def test_process_report_keeps_the_status_when_only_the_note_changes(
    fake: Faker,
) -> None:
    report = ReportFactory.create(status=ReportStatus.IN_PROGRESS)

    process_report(report, staff_note=fake.sentence())

    report.refresh_from_db()
    assert report.status == ReportStatus.IN_PROGRESS


@pytest.mark.django_db
def test_process_report_keeps_a_status_set_after_the_report_was_read(
    fake: Faker,
) -> None:
    report = ReportFactory.create(status=ReportStatus.NEW)
    set_reports_status(Report.objects.filter(pk=report.pk), ReportStatus.RESOLVED)

    process_report(report, staff_note=fake.sentence())

    report.refresh_from_db()
    assert report.status == ReportStatus.RESOLVED


@pytest.mark.django_db
def test_process_report_saves_the_note(fake: Faker) -> None:
    note = fake.sentence()
    report = ReportFactory.create()

    process_report(report, staff_note=note)

    report.refresh_from_db()
    assert report.staff_note == note


def _title_change(song: Song, new_value: str) -> ContentChange:
    return ContentChange(
        target_type=ReportTargetType.SONG,
        target_id=str(song.uuid),
        field="title",
        old_value=song.title,
        new_value=new_value,
        comment="Звірив з обкладинкою платівки",
    )


@pytest.mark.django_db
def test_apply_report_fix_changes_the_song(superuser: User) -> None:
    song = SongFactory.create(title="Стежка до мря")

    apply_report_fix(
        ReportFactory.create(), _title_change(song, "Стежка до моря"), author=superuser
    )

    song.refresh_from_db()
    assert song.title == "Стежка до моря"


@pytest.mark.django_db
def test_apply_report_fix_delivers_the_change_to_synced_clients(
    superuser: User,
) -> None:
    stale = datetime(2026, 4, 4, tzinfo=UTC)
    song = SongFactory.create(title="Ой у гаю прі Дунаю")
    lesson = LessonFactory.create(songs=[song])
    Lesson.objects.filter(pk=lesson.pk).update(updated_at=stale)

    apply_report_fix(
        ReportFactory.create(),
        _title_change(song, "Ой у гаю при Дунаю"),
        author=superuser,
    )

    lesson.refresh_from_db()
    assert lesson.updated_at > stale


@pytest.mark.django_db
def test_apply_report_fix_changes_an_unpublished_lesson(superuser: User) -> None:
    lesson = LessonFactory.create(description="Учим перибор", is_published=False)
    change = ContentChange(
        target_type=ReportTargetType.LESSON,
        target_id=str(lesson.uuid),
        field="description",
        old_value=lesson.description,
        new_value="Учим перебор",
        comment="Опечатка",
    )

    apply_report_fix(ReportFactory.create(), change, author=superuser)

    lesson.refresh_from_db()
    assert lesson.description == "Учим перебор"


@pytest.mark.django_db
def test_apply_report_fix_refuses_to_overwrite_a_newer_value(superuser: User) -> None:
    song = SongFactory.create(title="Місяць на небі")
    change = dataclasses.replace(
        _title_change(song, "Місяць"), old_value="Місяц на небі"
    )

    with pytest.raises(StaleContentError):
        apply_report_fix(ReportFactory.create(), change, author=superuser)


@pytest.mark.django_db
def test_apply_report_fix_refuses_an_author_who_may_not_change_songs(
    staff_user: User,
) -> None:
    change = _title_change(SongFactory.create(), "Чужа пісня")

    with pytest.raises(PermissionDenied):
        apply_report_fix(ReportFactory.create(), change, author=staff_user)


@pytest.mark.django_db
def test_apply_report_fix_refuses_a_song_that_does_not_exist(superuser: User) -> None:
    change = _title_change(SongFactory.build(), "Загублена пісня")

    with pytest.raises(ContentNotFoundError):
        apply_report_fix(ReportFactory.create(), change, author=superuser)


@pytest.mark.django_db
def test_apply_report_fix_dont_journal_a_value_the_song_rules_reject(
    superuser: User,
) -> None:
    song = SongFactory.create(chord_text="[Am]Ніч")
    change = ContentChange(
        target_type=ReportTargetType.SONG,
        target_id=str(song.uuid),
        field="chord_text",
        old_value=song.chord_text,
        new_value="[Am Ніч",
        comment="Зайва дужка",
    )

    with contextlib.suppress(ValidationError):
        apply_report_fix(ReportFactory.create(), change, author=superuser)

    assert not ReportFix.objects.exists()


@pytest.mark.django_db
def test_revert_report_fix_puts_the_old_value_back(superuser: User) -> None:
    song = SongFactory.create(title="Черемшина")
    fix = apply_report_fix(
        ReportFactory.create(), _title_change(song, "Черемшына"), author=superuser
    )

    revert_report_fix(fix, author=superuser)

    song.refresh_from_db()
    assert song.title == "Черемшина"


@pytest.mark.django_db
def test_revert_report_fix_refuses_to_undo_a_fix_twice(superuser: User) -> None:
    song = SongFactory.create(title="Несе Галя воду")
    fix = apply_report_fix(
        ReportFactory.create(), _title_change(song, "Несе Галя вду"), author=superuser
    )
    revert_report_fix(fix, author=superuser)

    with pytest.raises(FixAlreadyRevertedError):
        revert_report_fix(fix, author=superuser)
