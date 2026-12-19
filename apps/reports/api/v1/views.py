# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Views for the reports API v1."""

import uuid
from collections.abc import Generator
from contextlib import contextmanager

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet
from django.http import Http404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework.generics import GenericAPIView, ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.authentication import ApiTokenAuthentication
from apps.accounts.models.user import User
from apps.reports.constants import (
    REASONS_BY_TARGET_TYPE,
    REASONS_REQUIRING_MESSAGE,
    REPORT_CREATE_THROTTLE_SCOPE,
)
from apps.reports.content_editors import ContentNotFoundError, StaleContentError
from apps.reports.models import Report, ReportFix
from apps.reports.selectors import (
    get_report_by_id,
    get_report_fix_by_id,
    get_report_fixes,
    get_reports,
)
from apps.reports.services import (
    ContentChange,
    FixAlreadyRevertedError,
    ReportSubmission,
    apply_report_fix,
    process_report,
    revert_report_fix,
    submit_report,
)
from apps.reports.throttling import ReportDeviceRateThrottle
from apps.shared.authentication import OptionalJWTAuthentication
from apps.shared.permissions import StaffModelPermissions

from .serializers.report_create_request_serializer import (
    ReportCreateRequestSerializer,
)
from .serializers.report_fix_serializer import ReportFixSerializer
from .serializers.report_reasons_serializer import (
    TargetReasonsPayload,
    TargetReasonsSerializer,
)
from .serializers.report_serializer import ReportSerializer
from .serializers.staff_report_detail_serializer import StaffReportDetailSerializer
from .serializers.staff_report_list_serializer import StaffReportListSerializer
from .serializers.staff_report_request_serializers import (
    ReportFixRequestSerializer,
    ReportFixRevertSerializer,
    StaffReportFilterSerializer,
    StaffReportUpdateSerializer,
)


@extend_schema(
    request=ReportCreateRequestSerializer,
    responses={
        status.HTTP_201_CREATED: ReportSerializer,
        status.HTTP_200_OK: OpenApiResponse(
            ReportSerializer, description="A report with this id already exists."
        ),
        status.HTTP_400_BAD_REQUEST: OpenApiResponse(description="Invalid payload."),
    },
)
class ReportCreateView(APIView):
    """Submit a report about a content item, an app bug, or a feature idea.

    Unauthenticated, because signing in is optional; a signed-in caller is
    recorded as the report's user. A report replayed from the offline queue
    may carry a token that has since expired, so an unusable token makes the
    report anonymous instead of failing it with 401. Idempotent on the
    client-generated `id`, so an offline queue can safely resend.
    """

    authentication_classes = (OptionalJWTAuthentication,)
    permission_classes = (AllowAny,)
    throttle_classes = (ReportDeviceRateThrottle, ScopedRateThrottle)
    throttle_scope = REPORT_CREATE_THROTTLE_SCOPE

    def post(self, request: Request) -> Response:  # noqa: PLR6301
        """Validate the report and record it."""
        serializer = ReportCreateRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user: User | None = None
        if request.user.is_authenticated:
            assert isinstance(request.user, User)
            user = request.user

        report, created = submit_report(
            ReportSubmission(**serializer.validated_data), user=user
        )

        return Response(
            ReportSerializer(report).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


@extend_schema(responses=TargetReasonsSerializer(many=True))
class ReportReasonsView(APIView):
    """List the reasons a client may offer for each target type.

    Lets a reason be added or reordered without an app release.
    """

    permission_classes = (AllowAny,)

    def get(self, request: Request) -> Response:  # noqa: PLR6301
        """Return reasons grouped by target type."""
        payload: list[TargetReasonsPayload] = [
            {
                "target_type": target_type,
                "reasons": [
                    {
                        "code": reason.value,
                        "title": str(reason.label),
                        "requires_message": reason in REASONS_REQUIRING_MESSAGE,
                    }
                    for reason in reasons
                ],
            }
            for target_type, reasons in REASONS_BY_TARGET_TYPE.items()
        ]
        return Response([TargetReasonsSerializer(item).data for item in payload])


@extend_schema(exclude=True)
class StaffReportListView(ListAPIView[Report]):
    """List reports for staff tools, optionally by `?status=` (repeatable)."""

    authentication_classes = (ApiTokenAuthentication,)
    permission_classes = (StaffModelPermissions,)
    serializer_class = StaffReportListSerializer

    def get_queryset(self) -> QuerySet[Report]:
        """Return the reports in the requested statuses."""
        query = StaffReportFilterSerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return get_reports(query.validated_data["status"])


@extend_schema(exclude=True)
class StaffReportDetailView(GenericAPIView[Report]):
    """Show one report with the reported item, or move it through its statuses."""

    authentication_classes = (ApiTokenAuthentication,)
    permission_classes = (StaffModelPermissions,)
    serializer_class = StaffReportDetailSerializer

    def get_queryset(self) -> QuerySet[Report]:  # noqa: PLR6301
        """Return all reports; permissions are checked against their model."""
        return get_reports(())

    def get(self, request: Request, pk: uuid.UUID) -> Response:
        """Return the report."""
        return Response(self.get_serializer(_get_report_or_404(pk)).data)

    def patch(self, request: Request, pk: uuid.UUID) -> Response:
        """Change the status, the staff note, or both."""
        report = _get_report_or_404(pk)
        changes = StaffReportUpdateSerializer(data=request.data)
        changes.is_valid(raise_exception=True)
        process_report(report, **changes.validated_data)
        return Response(self.get_serializer(report).data)


@extend_schema(exclude=True)
class ReportFixCreateView(GenericAPIView[ReportFix]):
    """Change a content field because of a report.

    The caller sends the value it based the change on; if the field holds
    something else by now, nothing is written and the answer is 409.
    """

    authentication_classes = (ApiTokenAuthentication,)
    permission_classes = (StaffModelPermissions,)
    serializer_class = ReportFixSerializer

    def get_queryset(self) -> QuerySet[ReportFix]:  # noqa: PLR6301
        """Return all fixes; permissions are checked against their model."""
        return get_report_fixes()

    def post(self, request: Request, pk: uuid.UUID) -> Response:
        """Apply the change and journal it."""
        report = _get_report_or_404(pk)
        change = ReportFixRequestSerializer(data=request.data)
        change.is_valid(raise_exception=True)
        assert isinstance(request.user, User)
        with _fix_errors_as_responses():
            fix = apply_report_fix(
                report, ContentChange(**change.validated_data), author=request.user
            )
        return Response(self.get_serializer(fix).data, status=status.HTTP_201_CREATED)


@extend_schema(exclude=True)
class ReportFixRevertView(GenericAPIView[ReportFix]):
    """Undo a fix, unless the field was changed after it."""

    authentication_classes = (ApiTokenAuthentication,)
    permission_classes = (StaffModelPermissions,)
    serializer_class = ReportFixSerializer

    def get_queryset(self) -> QuerySet[ReportFix]:  # noqa: PLR6301
        """Return all fixes; permissions are checked against their model."""
        return get_report_fixes()

    def post(self, request: Request, pk: int) -> Response:
        """Put the old value back and journal it as a new fix."""
        fix = get_report_fix_by_id(pk)
        if fix is None:
            raise Http404
        options = ReportFixRevertSerializer(data=request.data)
        options.is_valid(raise_exception=True)
        assert isinstance(request.user, User)
        with _fix_errors_as_responses():
            undo = revert_report_fix(
                fix, author=request.user, comment=options.validated_data["comment"]
            )
        return Response(self.get_serializer(undo).data, status=status.HTTP_201_CREATED)


class _Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT


@contextmanager
def _fix_errors_as_responses() -> Generator[None]:
    try:
        yield
    except ContentNotFoundError as exc:
        raise serializers.ValidationError({"target_id": "No such item."}) from exc
    except StaleContentError as exc:
        raise _Conflict("The field has changed since it was read.") from exc
    except FixAlreadyRevertedError as exc:
        raise _Conflict("The fix has already been reverted.") from exc
    except DjangoValidationError as exc:
        raise serializers.ValidationError(serializers.as_serializer_error(exc)) from exc


def _get_report_or_404(report_id: uuid.UUID) -> Report:
    report = get_report_by_id(report_id)
    if report is None:
        raise Http404
    return report
