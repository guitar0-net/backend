# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Serializers for the requests of the staff reports API."""

from rest_framework import serializers

from apps.reports.constants import ReportStatus


class StaffReportFilterSerializer(serializers.Serializer[None]):
    """Validates the query of the report list."""

    status = serializers.MultipleChoiceField(
        choices=ReportStatus.choices, required=False, default=set
    )


class StaffReportUpdateSerializer(serializers.Serializer[None]):
    """Validates a change of a report's processing state."""

    status = serializers.ChoiceField(choices=ReportStatus.choices, required=False)
    staff_note = serializers.CharField(required=False, allow_blank=True)
