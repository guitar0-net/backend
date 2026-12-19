# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests for lessons admin."""

import pytest
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError
from django.forms.models import modelform_factory
from django.test import RequestFactory

from apps.lessons.admin import LessonAdmin
from apps.lessons.models import Lesson
from apps.lessons.tests.factories import LessonFactory


@pytest.mark.django_db
def test_lesson_admin_save_model_applies_the_lesson_rules() -> None:
    lesson = LessonFactory.create()
    lesson.title = ""
    form = modelform_factory(Lesson, fields=("title",))(instance=lesson)

    with pytest.raises(ValidationError):
        LessonAdmin(Lesson, AdminSite()).save_model(
            request=RequestFactory().post("/"), obj=lesson, form=form, change=True
        )
