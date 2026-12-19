# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Serializers for the requests of the staff reports API."""

from typing import Any

from rest_framework import serializers

from apps.reports.constants import ReportStatus
from apps.reports.content_editors import CONTENT_EDITORS


class StaffReportFilterSerializer(serializers.Serializer[None]):
    """Validates the query of the report list."""

    status = serializers.MultipleChoiceField(
        choices=ReportStatus.choices, required=False, default=set
    )


class StaffReportUpdateSerializer(serializers.Serializer[None]):
    """Validates a change of a report's processing state."""

    status = serializers.ChoiceField(choices=ReportStatus.choices, required=False)
    staff_note = serializers.CharField(required=False, allow_blank=True)


class ReportFixRequestSerializer(serializers.Serializer[None]):
    """Validates a content change proposed for a report.

    Values keep their surrounding whitespace: `old_value` is compared with
    the stored one exactly.
    """

    target_type = serializers.ChoiceField(choices=tuple(CONTENT_EDITORS))
    target_id = serializers.UUIDField()
    field = serializers.CharField()
    old_value = serializers.CharField(allow_blank=True, trim_whitespace=False)
    new_value = serializers.CharField(allow_blank=True, trim_whitespace=False)
    comment = serializers.CharField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: PLR6301
        """Reject a field that may not be fixed and a change of nothing."""
        if attrs["field"] not in CONTENT_EDITORS[attrs["target_type"]].fields:
            raise serializers.ValidationError({"field": "This field is not editable."})
        if attrs["old_value"] == attrs["new_value"]:
            raise serializers.ValidationError({"new_value": "Nothing changes."})
        return {**attrs, "target_id": str(attrs["target_id"])}


class ReportFixRevertSerializer(serializers.Serializer[None]):
    """Validates a request to undo a fix."""

    comment = serializers.CharField(required=False, allow_blank=True, default="")
