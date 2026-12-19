# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for reports API views."""

import string
import uuid
from collections.abc import Callable
from datetime import UTC, timedelta

import pytest
from django.urls import reverse
from faker import Faker
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models.user import User
from apps.accounts.tests.factories.user import UserFactory
from apps.chords.tests.factories import ChordFactory
from apps.lessons.tests.factories import LessonFactory
from apps.reports.constants import (
    REPORT_CREATE_THROTTLE_SCOPE,
    ClientPlatform,
    ReportReason,
    ReportStatus,
    ReportTargetType,
)
from apps.reports.selectors import get_report_by_id
from apps.reports.tests.factories import ReportFactory, ReportFixFactory
from apps.songs.models import Song
from apps.songs.tests.factories import SongFactory


@pytest.fixture
def payload(fake: Faker) -> dict[str, str]:
    """Return a valid, random request body reporting a bug in the app."""
    return {
        "id": str(uuid.uuid4()),
        "target_type": ReportTargetType.APP,
        "reason": ReportReason.BUG,
        "message": fake.sentence(),
        "device_id": str(uuid.uuid4()),
        "platform": ClientPlatform.ANDROID,
        "app_version": fake.numerify("#.#.#"),
    }


@pytest.fixture
def ip_rate_limit() -> int:
    """Return how many reports one IP address may send per period."""
    throttle = ScopedRateThrottle()
    throttle.scope = REPORT_CREATE_THROTTLE_SCOPE
    allowed, _duration = throttle.parse_rate(throttle.get_rate())
    if allowed is None:
        pytest.fail("the report_create scope has no configured rate")
    return allowed


@pytest.mark.django_db
def test_report_create_answers_created_for_a_new_report(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    response = api_client.post(reverse("report-create"), payload, format="json")

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_report_create_answers_ok_for_a_resubmitted_report(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    api_client.post(reverse("report-create"), payload, format="json")

    response = api_client.post(reverse("report-create"), payload, format="json")

    assert response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_report_create_does_not_echo_the_submitted_message(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    response = api_client.post(reverse("report-create"), payload, format="json")

    assert set(response.data) == {"id", "status", "created_at"}


@pytest.mark.django_db
def test_report_create_records_the_signed_in_user(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    user = UserFactory.create(email=fake.email())
    api_client.force_authenticate(user)

    api_client.post(reverse("report-create"), payload, format="json")

    report = get_report_by_id(uuid.UUID(payload["id"]))
    assert report is not None and report.user == user


@pytest.mark.django_db
def test_report_create_accepts_a_report_carrying_an_expired_token(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    token = AccessToken.for_user(UserFactory.create(email=fake.email()))
    token.set_exp(lifetime=-timedelta(minutes=fake.pyint(1, 1000)))
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    response = api_client.post(reverse("report-create"), payload, format="json")

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_report_create_accepts_a_report_about_an_existing_song(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    song = SongFactory.create(title=fake.sentence())
    body = {
        **payload,
        "target_type": ReportTargetType.SONG,
        "target_id": str(song.uuid),
        "reason": ReportReason.WRONG_LYRICS,
    }

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_report_create_accepts_a_report_about_a_song_that_does_not_exist(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    body = {
        **payload,
        "target_type": ReportTargetType.SONG,
        "target_id": str(uuid.uuid4()),
        "reason": ReportReason.WRONG_CHORDS,
    }

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_report_create_stores_an_uppercase_song_uuid_in_canonical_form(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    song = SongFactory.create(title=fake.sentence())
    body = {
        **payload,
        "target_type": ReportTargetType.SONG,
        "target_id": str(song.uuid).upper(),
        "reason": ReportReason.WRONG_LYRICS,
    }

    api_client.post(reverse("report-create"), body, format="json")

    report = get_report_by_id(uuid.UUID(payload["id"]))
    assert report is not None and report.target_id == str(song.uuid)


@pytest.mark.django_db
def test_report_create_stores_a_chord_id_in_ascii_digits(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    chord = ChordFactory.create(title=fake.lexify("??"))
    arabic_indic = str.maketrans(string.digits, "٠١٢٣٤٥٦٧٨٩")
    body = {
        **payload,
        "target_type": ReportTargetType.CHORD,
        "target_id": f"0{chord.pk}".translate(arabic_indic),
        "reason": ReportReason.WRONG_FINGERING,
    }

    api_client.post(reverse("report-create"), body, format="json")

    report = get_report_by_id(uuid.UUID(payload["id"]))
    assert report is not None and report.target_id == str(chord.pk)


@pytest.mark.django_db
def test_report_create_stores_the_content_version_the_client_had(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    version = fake.date_time(tzinfo=UTC)

    api_client.post(
        reverse("report-create"),
        {**payload, "content_version": version.isoformat()},
        format="json",
    )

    report = get_report_by_id(uuid.UUID(payload["id"]))
    assert report is not None and report.content_version == version


@pytest.mark.django_db
def test_report_create_accepts_a_client_that_never_synced(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    response = api_client.post(
        reverse("report-create"), {**payload, "content_version": None}, format="json"
    )

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_report_create_rejects_a_song_id_that_is_not_a_uuid(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    body = {
        **payload,
        "target_type": ReportTargetType.SONG,
        "target_id": fake.word(),
        "reason": ReportReason.WRONG_CHORDS,
    }

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_report_create_rejects_a_chord_id_that_is_not_an_integer(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    body = {
        **payload,
        "target_type": ReportTargetType.CHORD,
        "target_id": str(uuid.uuid4()),
        "reason": ReportReason.WRONG_FINGERING,
    }

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_report_create_rejects_an_unknown_reason_code(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    body = {**payload, "reason": f"{fake.word()}_ё"}

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_report_create_accepts_a_reason_not_offered_for_the_target_type(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    body = {**payload, "reason": ReportReason.WRONG_CHORDS}

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_report_create_rejects_a_target_id_for_the_app_itself(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    body = {**payload, "target_id": str(uuid.uuid4())}

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_report_create_requires_a_target_id_for_a_song(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    body = {
        **payload,
        "target_type": ReportTargetType.SONG,
        "reason": ReportReason.WRONG_LYRICS,
    }

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_report_create_requires_a_message_for_a_feature_request(
    api_client: APIClient, payload: dict[str, str]
) -> None:
    body = {**payload, "reason": ReportReason.FEATURE_REQUEST, "message": "  "}

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_report_create_rejects_a_malformed_contact_email(
    api_client: APIClient, payload: dict[str, str], fake: Faker
) -> None:
    body = {**payload, "contact_email": fake.word()}

    response = api_client.post(reverse("report-create"), body, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_report_create_throttles_a_flood_from_one_device(
    api_client: APIClient, payload: dict[str, str], device_rate_limit: int
) -> None:
    for _ in range(device_rate_limit):
        api_client.post(
            reverse("report-create"),
            {**payload, "id": str(uuid.uuid4())},
            format="json",
        )

    response = api_client.post(reverse("report-create"), payload, format="json")

    assert response.status_code == status.HTTP_429_TOO_MANY_REQUESTS


@pytest.mark.django_db
def test_report_create_throttles_a_flood_from_one_ip_across_devices(
    api_client: APIClient, payload: dict[str, str], ip_rate_limit: int
) -> None:
    for _ in range(ip_rate_limit):
        api_client.post(
            reverse("report-create"),
            {**payload, "id": str(uuid.uuid4()), "device_id": str(uuid.uuid4())},
            format="json",
        )

    response = api_client.post(
        reverse("report-create"),
        {**payload, "device_id": str(uuid.uuid4())},
        format="json",
    )

    assert response.status_code == status.HTTP_429_TOO_MANY_REQUESTS


def test_report_reasons_lists_every_target_type(api_client: APIClient) -> None:
    response = api_client.get(reverse("report-reasons"))

    assert {entry["target_type"] for entry in response.data} == set(
        ReportTargetType.values
    )


def test_report_reasons_flags_feature_requests_as_needing_a_message(
    api_client: APIClient,
) -> None:
    response = api_client.get(reverse("report-reasons"))

    app_reasons = next(
        entry["reasons"]
        for entry in response.data
        if entry["target_type"] == ReportTargetType.APP
    )
    assert next(
        reason["requires_message"]
        for reason in app_reasons
        if reason["code"] == ReportReason.FEATURE_REQUEST
    )


@pytest.mark.django_db
def test_staff_report_list_refuses_an_anonymous_caller(api_client: APIClient) -> None:
    response = api_client.get(reverse("staff-report-list"))

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_staff_report_list_refuses_a_jwt_of_a_superuser(
    api_client: APIClient, superuser: User
) -> None:
    api_client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(superuser)}"
    )

    response = api_client.get(reverse("staff-report-list"))

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_staff_report_list_refuses_staff_without_the_view_permission(
    token_client: Callable[..., APIClient],
) -> None:
    response = token_client("change_song").get(reverse("staff-report-list"))

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_staff_report_list_refuses_a_token_of_a_user_who_is_not_staff(
    token_client: Callable[..., APIClient], staff_user: User
) -> None:
    client = token_client("view_report")
    staff_user.is_staff = False
    staff_user.save()

    response = client.get(reverse("staff-report-list"))

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_staff_report_list_returns_only_the_requested_statuses(
    token_client: Callable[..., APIClient],
) -> None:
    for report_status in ReportStatus.values:
        ReportFactory.create(status=report_status)

    response = token_client("view_report").get(
        reverse("staff-report-list"), {"status": ["new", "in_progress"]}
    )

    assert {item["status"] for item in response.json()["results"]} == {
        "new",
        "in_progress",
    }


@pytest.mark.django_db
def test_staff_report_list_rejects_an_unknown_status(
    token_client: Callable[..., APIClient], fake: Faker
) -> None:
    response = token_client("view_report").get(
        reverse("staff-report-list"), {"status": fake.word()}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_staff_report_detail_dont_disclose_who_sent_the_report(
    token_client: Callable[..., APIClient], fake: Faker
) -> None:
    reporter = UserFactory.create(email=fake.unique.email())
    report = ReportFactory.create(contact_email=fake.unique.email(), user=reporter)

    body = (
        token_client("view_report")
        .get(reverse("staff-report-detail", args=[report.pk]))
        .content.decode()
    )

    assert not [
        secret
        for secret in (report.contact_email, report.device_id, reporter.email)
        if secret in body
    ]


@pytest.mark.django_db
def test_staff_report_detail_shows_the_current_text_of_the_song(
    token_client: Callable[..., APIClient],
) -> None:
    song = SongFactory.create(chord_text="Ніч яка [Am]місячна,\r\nзоряна")
    report = ReportFactory.create(
        target_type=ReportTargetType.SONG, target_id=str(song.uuid)
    )

    response = token_client("view_report").get(
        reverse("staff-report-detail", args=[report.pk])
    )

    assert response.json()["target"]["chord_text"] == song.chord_text


@pytest.mark.django_db
def test_staff_report_detail_shows_an_unpublished_lesson(
    token_client: Callable[..., APIClient],
) -> None:
    lesson = LessonFactory.create(title="Чернетка уроку", is_published=False)
    report = ReportFactory.create(
        target_type=ReportTargetType.LESSON, target_id=str(lesson.uuid)
    )

    response = token_client("view_report").get(
        reverse("staff-report-detail", args=[report.pk])
    )

    assert response.json()["target"]["title"] == lesson.title


@pytest.mark.django_db
def test_staff_report_detail_has_no_target_for_a_report_about_the_app(
    token_client: Callable[..., APIClient],
) -> None:
    report = ReportFactory.create(target_type=ReportTargetType.APP)

    response = token_client("view_report").get(
        reverse("staff-report-detail", args=[report.pk])
    )

    assert response.json()["target"] is None


@pytest.mark.django_db
def test_staff_report_detail_answers_not_found_for_an_unknown_report(
    token_client: Callable[..., APIClient],
) -> None:
    response = token_client("view_report").get(
        reverse("staff-report-detail", args=[uuid.uuid4()])
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_staff_report_detail_changes_the_status(
    token_client: Callable[..., APIClient],
) -> None:
    report = ReportFactory.create(status=ReportStatus.NEW)

    token_client("change_report").patch(
        reverse("staff-report-detail", args=[report.pk]),
        {"status": ReportStatus.RESOLVED},
        format="json",
    )

    report.refresh_from_db()
    assert report.status == ReportStatus.RESOLVED


@pytest.mark.django_db
def test_staff_report_detail_dont_let_a_reader_change_the_status(
    token_client: Callable[..., APIClient],
) -> None:
    report = ReportFactory.create(status=ReportStatus.NEW)

    response = token_client("view_report").patch(
        reverse("staff-report-detail", args=[report.pk]),
        {"status": ReportStatus.REJECTED},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_public_schema_dont_mention_the_staff_api(api_client: APIClient) -> None:
    response = api_client.get(reverse("schema"))

    assert "/staff/" not in response.content.decode()


def _fix_payload(song: Song, **changes: str) -> dict[str, str]:
    return {
        "target_type": ReportTargetType.SONG,
        "target_id": str(song.uuid),
        "field": "chord_text",
        "old_value": song.chord_text,
        "new_value": f"{song.chord_text}\r\n[Em]Кінець ",
        "comment": "Бракувало останнього рядка",
    } | changes


@pytest.mark.django_db
def test_report_fix_create_saves_the_new_value_to_the_letter(
    token_client: Callable[..., APIClient],
) -> None:
    song = SongFactory.create(chord_text="[Am]Початок")
    payload = _fix_payload(song)

    token_client("add_reportfix", "change_song").post(
        reverse("staff-report-fix-create", args=[ReportFactory.create().pk]),
        payload,
        format="json",
    )

    song.refresh_from_db()
    assert song.chord_text == payload["new_value"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, status.HTTP_201_CREATED),
        ({"old_value": "[Dm]Інший текст"}, status.HTTP_409_CONFLICT),
        ({"new_value": "[Am Зламана дужка"}, status.HTTP_400_BAD_REQUEST),
        ({"new_value": "[Am]Початок"}, status.HTTP_400_BAD_REQUEST),
        ({"field": "text"}, status.HTTP_400_BAD_REQUEST),
        ({"target_type": "course"}, status.HTTP_400_BAD_REQUEST),
        ({"target_id": str(uuid.uuid4())}, status.HTTP_400_BAD_REQUEST),
        ({"comment": ""}, status.HTTP_400_BAD_REQUEST),
    ],
)
def test_report_fix_create_answers_with_the_outcome(
    token_client: Callable[..., APIClient], changes: dict[str, str], expected: int
) -> None:
    song = SongFactory.create(chord_text="[Am]Початок")

    response = token_client("add_reportfix", "change_song").post(
        reverse("staff-report-fix-create", args=[ReportFactory.create().pk]),
        _fix_payload(song, **changes),
        format="json",
    )

    assert response.status_code == expected


@pytest.mark.django_db
@pytest.mark.parametrize("codename", ["add_reportfix", "change_song"])
def test_report_fix_create_needs_both_the_journal_and_the_content_permission(
    token_client: Callable[..., APIClient], codename: str
) -> None:
    song = SongFactory.create(chord_text="[Am]Початок")

    response = token_client(codename).post(
        reverse("staff-report-fix-create", args=[ReportFactory.create().pk]),
        _fix_payload(song),
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_report_fix_revert_puts_the_old_value_back(
    token_client: Callable[..., APIClient],
) -> None:
    song = SongFactory.create(title="Ой на горі")
    fix = ReportFixFactory.create(
        target_id=str(song.uuid), old_value="Ой на горі два дубки", new_value=song.title
    )

    token_client("add_reportfix", "change_song").post(
        reverse("staff-report-fix-revert", args=[fix.pk]), format="json"
    )

    song.refresh_from_db()
    assert song.title == fix.old_value


@pytest.mark.django_db
def test_report_fix_revert_answers_conflict_when_the_fix_was_undone(
    token_client: Callable[..., APIClient],
) -> None:
    fix = ReportFixFactory.create()
    ReportFixFactory.create(reverts=fix)

    response = token_client("add_reportfix", "change_song").post(
        reverse("staff-report-fix-revert", args=[fix.pk]), format="json"
    )

    assert response.status_code == status.HTTP_409_CONFLICT


@pytest.mark.django_db
def test_report_fix_revert_answers_not_found_for_an_unknown_fix(
    token_client: Callable[..., APIClient], fake: Faker
) -> None:
    response = token_client("add_reportfix").post(
        reverse("staff-report-fix-revert", args=[fake.random_int()]), format="json"
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_staff_report_detail_lists_the_fixes_made(
    token_client: Callable[..., APIClient],
) -> None:
    fix = ReportFixFactory.create()

    response = token_client("view_report").get(
        reverse("staff-report-detail", args=[fix.report_id])
    )

    assert [item["id"] for item in response.json()["fixes"]] == [fix.pk]
