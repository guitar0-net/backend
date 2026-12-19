# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Serializer for the staff view of one report."""

from rest_framework import serializers

from apps.chords.api.v1.serializers.chord_detail_serializer import (
    ChordDetailSerializer,
)
from apps.chords.models import Chord
from apps.courses.api.v1.serializers.course_detail_serializer import (
    CourseDetailSerializer,
)
from apps.courses.models import Course
from apps.lessons.api.v1.serializers.lesson_detail_serializer import (
    LessonDetailSerializer,
)
from apps.lessons.models import Lesson
from apps.reports.models import Report
from apps.reports.selectors import get_report_target
from apps.schemes.api.v1.serializers.image_scheme_serializer import (
    ImageSchemeSerializer,
)
from apps.schemes.models import ImageScheme
from apps.songs.api.v1.serializers.song_detail_serializer import SongDetailSerializer
from apps.songs.models import Song

from .report_fix_serializer import ReportFixSerializer
from .staff_report_list_serializer import StaffReportListSerializer


class StaffReportDetailSerializer(StaffReportListSerializer):
    """A report with the reported item as it is now and the fixes made.

    The item has the same shape as in its public detail endpoint, but is read
    past the response cache and includes unpublished content.
    """

    target = serializers.SerializerMethodField()
    fixes = ReportFixSerializer(many=True, read_only=True)

    class Meta(StaffReportListSerializer.Meta):
        """Metadata for StaffReportDetailSerializer."""

        fields = (*StaffReportListSerializer.Meta.fields, "target", "fixes")

    def get_target(self, report: Report) -> dict[str, object] | None:
        """Return the current item, or None if there is none."""
        match get_report_target(report.target_type, report.target_id):
            case Song() as song:
                return SongDetailSerializer(song, context=self.context).data
            case Lesson() as lesson:
                return LessonDetailSerializer(lesson, context=self.context).data
            case Course() as course:
                return CourseDetailSerializer(course, context=self.context).data
            case Chord() as chord:
                return ChordDetailSerializer(chord, context=self.context).data
            case ImageScheme() as scheme:
                return ImageSchemeSerializer(scheme, context=self.context).data
            case None:
                return None
