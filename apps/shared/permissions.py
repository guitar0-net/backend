# SPDX-FileCopyrightText: 2025 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Custom permissions."""

from rest_framework.permissions import (
    SAFE_METHODS,
    BasePermission,
    DjangoModelPermissions,
)
from rest_framework.request import Request
from rest_framework.views import APIView


class IsStaffOrReadOnly(BasePermission):
    """Allow read-only access for everyone, write access for staff only."""

    def has_permission(self, request: Request, view: APIView) -> bool:  # noqa: PLR6301
        """Check if the request should be permitted.

        Args:
            request: The incoming request
            view: The view being accessed

        Returns:
            bool: True if request is allowed, False otherwise
        """
        if request.method in SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_staff)


class StaffModelPermissions(DjangoModelPermissions):
    """Let staff in according to their Django permissions on the view's model.

    Unlike the parent class, reading requires the `view` permission: the
    parent lets any authenticated user read.
    """

    perms_map = {  # noqa: RUF012
        **DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
        "OPTIONS": ["%(app_label)s.view_%(model_name)s"],
    }

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Require a staff account on top of the model permission."""
        return bool(
            request.user
            and request.user.is_staff
            and super().has_permission(request, view)
        )
