# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for the editors of fixable content."""

from apps.reports.constants import ReportTargetType
from apps.reports.content_editors import CONTENT_EDITORS


def test_content_editors_dont_offer_the_deprecated_song_text() -> None:
    assert "text" not in CONTENT_EDITORS[ReportTargetType.SONG].fields
