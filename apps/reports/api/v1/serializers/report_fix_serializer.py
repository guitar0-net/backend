# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Serializer for a journaled report fix."""

from rest_framework import serializers

from apps.reports.models import ReportFix


class ReportFixSerializer(serializers.ModelSerializer[ReportFix]):
    """A content change made because of a report."""

    class Meta:
        """Metadata for ReportFixSerializer."""

        model = ReportFix
        fields = (
            "id",
            "report",
            "target_type",
            "target_id",
            "target_title",
            "field",
            "old_value",
            "new_value",
            "comment",
            "reverts",
            "created_at",
        )
        read_only_fields = fields
