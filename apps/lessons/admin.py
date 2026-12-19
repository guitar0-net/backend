# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later


"""Admin settings for lessons."""

from django import forms
from django.contrib import admin
from django.http import HttpRequest

from apps.lessons.models import Lesson
from apps.lessons.services import save_lesson


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Admin interface for the Lesson model."""

    list_display = ("title", "is_published")
    search_fields = ("title",)

    def save_model(  # noqa: PLR6301
        self,
        request: HttpRequest,
        obj: Lesson,
        form: forms.ModelForm[Lesson],
        change: bool,
    ) -> None:
        """Save the lesson through the service that owns its rules."""
        save_lesson(obj)
