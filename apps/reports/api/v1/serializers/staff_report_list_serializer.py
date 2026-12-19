# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Serializer for the staff list of reports."""

from rest_framework import serializers

from apps.reports.models import Report


class StaffReportListSerializer(serializers.ModelSerializer[Report]):
    """A report as staff tools see it.

    Who sent it is left out on purpose: checking a report does not need the
    email, the device or the account, so a leaked staff token must not
    disclose them. `has_contact_email` tells whether a reply is possible.
    """

    client_content_outdated = serializers.BooleanField(allow_null=True, read_only=True)
    has_contact_email = serializers.SerializerMethodField()

    class Meta:
        """Metadata for StaffReportListSerializer."""

        model = Report
        fields: tuple[str, ...] = (
            "id",
            "target_type",
            "target_id",
            "target_title",
            "target_missing",
            "target_updated_at",
            "content_version",
            "client_content_outdated",
            "reason",
            "message",
            "has_contact_email",
            "platform",
            "app_version",
            "os_version",
            "locale",
            "screen",
            "status",
            "staff_note",
            "created_at",
            "updated_at",
        )

    def get_has_contact_email(self, report: Report) -> bool:  # noqa: PLR6301
        """Tell whether the user left an address to reply to."""
        return bool(report.contact_email)
