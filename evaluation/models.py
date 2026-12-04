from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class ExaminerAssignment(models.Model):
    class Component(models.TextChoices):
        INTERNAL = "INTERNAL", "Internal"
        EXTERNAL = "EXTERNAL", "External"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    application = models.ForeignKey(
        "marketplace.ProjectApplication", on_delete=models.PROTECT, related_name="examiner_assignments"
    )
    examiner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="examiner_assignments"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_examiner_assignments"
    )
    component = models.CharField(max_length=8, choices=Component.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    assigned_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ("-assigned_at", "-pk")
        indexes = [models.Index(fields=("examiner", "status"), name="evaluation_examiner_status_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=("application", "examiner"), condition=Q(status="ACTIVE"),
                name="evaluation_unique_active_examiner",
            ),
            models.CheckConstraint(
                condition=Q(component__in=["INTERNAL", "EXTERNAL"]), name="evaluation_valid_assignment_component"
            ),
            models.CheckConstraint(
                condition=Q(status__in=["ACTIVE", "COMPLETED", "CANCELLED"]), name="evaluation_valid_assignment_status"
            ),
            models.CheckConstraint(
                condition=(Q(status="ACTIVE", ended_at__isnull=True) | Q(status__in=["COMPLETED", "CANCELLED"], ended_at__isnull=False)),
                name="evaluation_assignment_end_consistent",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.examiner_id and getattr(self.examiner, "role", None) != "EXAMINER":
            errors["examiner"] = "The assigned user must have the examiner role."
        if self.assigned_by_id and getattr(self.assigned_by, "role", None) != "COORDINATOR":
            errors["assigned_by"] = "Only coordinators can assign examiners."
        if self.application_id and self.application.status != "ACCEPTED":
            errors["application"] = "Examiners can be assigned only to accepted project applications."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.examiner} — {self.application} ({self.get_component_display()})"


class EvaluationRubric(models.Model):
    class Component(models.TextChoices):
        INTERNAL = "INTERNAL", "Internal"
        EXTERNAL = "EXTERNAL", "External"

    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    component = models.CharField(max_length=8, choices=Component.choices)
    version = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_evaluation_rubrics"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("component", "name", "-version")
        constraints = [
            models.UniqueConstraint(fields=("name", "component", "version"), name="evaluation_rubric_name_version_unique"),
            models.CheckConstraint(condition=Q(component__in=["INTERNAL", "EXTERNAL"]), name="evaluation_valid_rubric_component"),
            models.CheckConstraint(condition=Q(version__gte=1), name="evaluation_rubric_version_positive"),
        ]

    def save(self, *args, **kwargs):
        if self.pk and ExaminerEvaluation.objects.filter(rubric_id=self.pk).exists():
            raise ValidationError("A rubric used by an evaluation is immutable; create a new rubric version.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.evaluations.exists():
            raise ValidationError("A rubric with evaluations cannot be deleted.")
        return super().delete(*args, **kwargs)

    @property
    def maximum_marks(self):
        return self.criteria.aggregate(total=models.Sum("maximum_marks"))["total"] or Decimal("0.00")

    def __str__(self):
        return f"{self.name} v{self.version} ({self.get_component_display()})"


class RubricCriterion(models.Model):
    rubric = models.ForeignKey(EvaluationRubric, on_delete=models.PROTECT, related_name="criteria")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    maximum_marks = models.DecimalField(max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    sequence = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])

    class Meta:
        ordering = ("sequence", "pk")
        constraints = [
            models.UniqueConstraint(fields=("rubric", "sequence"), name="evaluation_unique_criterion_sequence"),
            models.CheckConstraint(condition=Q(maximum_marks__gt=0), name="evaluation_criterion_marks_positive"),
            models.CheckConstraint(condition=Q(sequence__gte=1), name="evaluation_criterion_sequence_positive"),
        ]

    def save(self, *args, **kwargs):
        if self.rubric_id and ExaminerEvaluation.objects.filter(rubric_id=self.rubric_id).exists():
            raise ValidationError("Criteria for an evaluation rubric are immutable after use.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.rubric_id and ExaminerEvaluation.objects.filter(rubric_id=self.rubric_id).exists():
            raise ValidationError("Criteria for an evaluation rubric are immutable after use.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.sequence}. {self.title} ({self.maximum_marks})"


class ExaminerEvaluation(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"

    assignment = models.ForeignKey(ExaminerAssignment, on_delete=models.PROTECT, related_name="evaluations")
    rubric = models.ForeignKey(EvaluationRubric, on_delete=models.PROTECT, related_name="evaluations")
    feedback = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("assignment",), name="evaluation_one_per_assignment"),
            models.CheckConstraint(condition=Q(status__in=["DRAFT", "SUBMITTED"]), name="evaluation_valid_status"),
            models.CheckConstraint(
                condition=(Q(status="DRAFT", submitted_at__isnull=True) | Q(status="SUBMITTED", submitted_at__isnull=False)),
                name="evaluation_submission_timestamp_consistent",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.assignment_id and self.rubric_id:
            if self.assignment.component != self.rubric.component:
                errors["rubric"] = "The rubric component must match the examiner assignment."
            if not self.rubric.is_active and self._state.adding:
                errors["rubric"] = "Choose an active rubric."
        if self.status == self.Status.SUBMITTED and self.pk:
            required = self.rubric.criteria.count()
            scored = self.scores.count()
            if required == 0 or scored != required:
                errors["status"] = "Score every rubric criterion before submitting the evaluation."
        if self._state.adding and self.status == self.Status.SUBMITTED:
            errors["status"] = "Create and complete an evaluation draft before submitting it."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            current_status = type(self).objects.filter(pk=self.pk).values_list("status", flat=True).first()
            if current_status == self.Status.SUBMITTED:
                raise ValidationError("Submitted examiner evaluations are immutable.")
        if self.status == self.Status.SUBMITTED:
            self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status == self.Status.SUBMITTED:
            raise ValidationError("Submitted examiner evaluations cannot be deleted.")
        return super().delete(*args, **kwargs)

    @property
    def marks_awarded(self):
        return self.scores.aggregate(total=models.Sum("marks_awarded"))["total"] or Decimal("0.00")

    @property
    def maximum_marks(self):
        return self.rubric.maximum_marks

    @property
    def normalized_score(self):
        maximum = self.maximum_marks
        if not maximum:
            return Decimal("0.00")
        return (self.marks_awarded * Decimal("100") / maximum).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.assignment} — {self.rubric}"


class CriterionScore(models.Model):
    evaluation = models.ForeignKey(ExaminerEvaluation, on_delete=models.PROTECT, related_name="scores")
    criterion = models.ForeignKey(RubricCriterion, on_delete=models.PROTECT, related_name="scores")
    marks_awarded = models.DecimalField(max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    maximum_marks_snapshot = models.DecimalField(max_digits=7, decimal_places=2)
    feedback = models.TextField(blank=True)

    class Meta:
        ordering = ("criterion__sequence", "pk")
        constraints = [
            models.UniqueConstraint(fields=("evaluation", "criterion"), name="evaluation_unique_criterion_score"),
            models.CheckConstraint(condition=Q(marks_awarded__gte=0), name="evaluation_score_nonnegative"),
            models.CheckConstraint(condition=Q(maximum_marks_snapshot__gt=0), name="evaluation_score_maximum_positive"),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.evaluation_id and self.evaluation.status == ExaminerEvaluation.Status.SUBMITTED:
            errors["evaluation"] = "Scores cannot change after an evaluation is submitted."
        if self.evaluation_id and self.criterion_id and self.evaluation.rubric_id != self.criterion.rubric_id:
            errors["criterion"] = "The criterion must belong to this evaluation's rubric."
        if self.criterion_id:
            if self.marks_awarded is not None and self.marks_awarded > self.criterion.maximum_marks:
                errors["marks_awarded"] = "Awarded marks cannot exceed this criterion's maximum."
            self.maximum_marks_snapshot = self.criterion.maximum_marks
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.evaluation.status == ExaminerEvaluation.Status.SUBMITTED:
            raise ValidationError("Scores for submitted evaluations cannot be deleted.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.criterion.title}: {self.marks_awarded}/{self.maximum_marks_snapshot}"


class EvaluationModeration(models.Model):
    class Status(models.TextChoices):
        FINALIZED = "FINALIZED", "Finalized"

    application = models.ForeignKey(
        "marketplace.ProjectApplication", on_delete=models.PROTECT, related_name="evaluation_moderations"
    )
    version = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    source_average = models.DecimalField(max_digits=7, decimal_places=2)
    score_spread = models.DecimalField(max_digits=7, decimal_places=2)
    final_score = models.DecimalField(max_digits=7, decimal_places=2)
    adjustment_reason = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.FINALIZED)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="evaluation_moderations"
    )
    moderated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(fields=("application", "version"), name="evaluation_moderation_version_unique"),
            models.CheckConstraint(condition=Q(source_average__gte=0, source_average__lte=100), name="evaluation_average_range"),
            models.CheckConstraint(condition=Q(score_spread__gte=0, score_spread__lte=100), name="evaluation_spread_range"),
            models.CheckConstraint(condition=Q(final_score__gte=0, final_score__lte=100), name="evaluation_final_score_range"),
            models.CheckConstraint(condition=Q(version__gte=1), name="evaluation_moderation_version_positive"),
            models.CheckConstraint(condition=Q(status="FINALIZED"), name="evaluation_valid_moderation_status"),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.moderated_by_id and getattr(self.moderated_by, "role", None) != "COORDINATOR":
            errors["moderated_by"] = "Only a coordinator can moderate project evaluations."
        if self.application_id and self.application.status != "ACCEPTED":
            errors["application"] = "Only accepted project applications can be moderated."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Moderation records are immutable; create a new moderation version.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Moderation history cannot be deleted through the application.")

    def __str__(self):
        return f"{self.application} moderation v{self.version}: {self.final_score}"
