# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Which content fields a report fix may change, and how.

A content app owns its validation, saving and propagation; this module only
maps a report target type to that app's functions. To make another field or
target type fixable, extend `CONTENT_EDITORS`.
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

from apps.lessons.models import Lesson
from apps.lessons.selectors import get_lesson_for_update
from apps.lessons.services import save_lesson
from apps.reports.constants import ReportTargetType
from apps.songs.models import Song
from apps.songs.selectors import get_songs_by_uuids
from apps.songs.services import save_song


class ContentNotFoundError(Exception):
    """Raised when the item to fix does not exist."""


class StaleContentError(Exception):
    """Raised when a field no longer holds the value the fix was based on."""


@dataclass(frozen=True, kw_only=True)
class ContentEditor[T: (Song, Lesson)]:
    """Replaces single field values of one type of content."""

    permission: str
    fields: frozenset[str]
    lock: Callable[[uuid.UUID], T | None]
    save: Callable[[T], None]

    def replace(
        self, target_id: str, field: str, *, old_value: str, new_value: str
    ) -> str:
        """Change a field if it still holds `old_value`.

        Must run in a transaction: the row stays locked until it ends, so an
        admin edit cannot slip in between the comparison and the write.

        Returns:
            str: The item's title after the change.

        Raises:
            ContentNotFoundError: If there is no such item.
            StaleContentError: If the field holds another value.
            ValidationError: If the content app rejects the new value.
        """
        item = self.lock(uuid.UUID(target_id))
        if item is None:
            raise ContentNotFoundError
        if getattr(item, field) != old_value:
            raise StaleContentError
        setattr(item, field, new_value)
        self.save(item)
        return item.title


CONTENT_EDITORS: Final[Mapping[str, ContentEditor[Song] | ContentEditor[Lesson]]] = {
    ReportTargetType.SONG: ContentEditor(
        permission="songs.change_song",
        fields=frozenset({"title", "chord_text"}),
        lock=lambda key: get_songs_by_uuids([key], for_update=True).first(),
        save=save_song,
    ),
    ReportTargetType.LESSON: ContentEditor(
        permission="lessons.change_lesson",
        fields=frozenset({"title", "description"}),
        lock=get_lesson_for_update,
        save=save_lesson,
    ),
}
