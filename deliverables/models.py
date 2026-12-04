from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .validators import validate_deliverable_file


def deliverable_upload_path(instance, filename):
    """Use an opaque, generated storage name instead of user-controlled paths."""
    extension = Path(filename).suffix.lower()
    return f"deliverables/{uuid4().hex}{extension}"


class ProjectMilestone(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    application = models.ForeignKey(
        "marketplace.ProjectApplication", on_delete=models.PROTECT, related_name="milestones"
    )
    team = models.ForeignKey("teams.Team", on_delete=models.PROTECT, related_name="project_milestones")
    project = models.ForeignKey(
        "marketplace.ProblemStatement", on_delete=models.PROTECT, related_name="project_milestones"
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    start_date = models.DateField()
    deadline = models.DateField()
    sequence = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_project_milestones"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("sequence", "pk")
        constraints = [
            models.UniqueConstraint(fields=("application", "sequence"), name="deliverables_unique_milestone_order"),
            models.CheckConstraint(condition=Q(sequence__gte=1), name="deliverables_milestone_sequence_positive"),
            models.CheckConstraint(condition=Q(start_date__lte=models.F("deadline")), name="deliverables_milestone_dates_ordered"),
            models.CheckConstraint(
                condition=Q(status__in=["PENDING", "IN_PROGRESS", "COMPLETED", "CANCELLED"]),
                name="deliverables_valid_milestone_status",
            ),
        ]
        indexes = [models.Index(fields=("team", "status", "deadline"), name="deliverables_team_deadline_idx")]

    @property
    def is_overdue(self):
        return self.status not in {self.Status.COMPLETED, self.Status.CANCELLED} and self.deadline < timezone.localdate()

    def clean(self):
        super().clean()
        errors = {}
        if self.application_id:
            if self.application.status != "ACCEPTED":
                errors["application"] = "Milestones require an accepted project application."
            if self.team_id and self.team_id != self.application.team_id:
                errors["team"] = "The milestone team must match the accepted application."
            if self.project_id and self.project_id != self.application.project_id:
                errors["project"] = "The milestone project must match the accepted application."
        if self.start_date and self.deadline and self.start_date > self.deadline:
            errors["deadline"] = "The deadline cannot come before the milestone start date."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.sequence}. {self.title} — {self.team}"


class Deliverable(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        REVISION_REQUESTED = "REVISION_REQUESTED", "Revision requested"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"

    milestone = models.ForeignKey(ProjectMilestone, on_delete=models.PROTECT, related_name="deliverables")
    team = models.ForeignKey("teams.Team", on_delete=models.PROTECT, related_name="deliverables")
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submitted_deliverables"
    )
    submitted_at = models.DateTimeField(default=timezone.now)
    current_version = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-submitted_at", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("milestone", "team"), name="deliverables_one_record_per_milestone_team"),
            models.CheckConstraint(condition=Q(current_version__gte=0), name="deliverables_version_nonnegative"),
            models.CheckConstraint(
                condition=Q(status__in=["SUBMITTED", "REVISION_REQUESTED", "ACCEPTED", "REJECTED"]),
                name="deliverables_valid_submission_status",
            ),
        ]
        indexes = [models.Index(fields=("team", "status", "submitted_at"), name="dlv_submit_status_idx")]

    def clean(self):
        super().clean()
        if self.milestone_id and self.team_id != self.milestone.team_id:
            raise ValidationError({"team": "The deliverable team must match the milestone team."})

    def __str__(self):
        return f"{self.milestone} — version {self.current_version}"


class DeliverableVersion(models.Model):
    deliverable = models.ForeignKey(Deliverable, on_delete=models.PROTECT, related_name="versions")
    version_number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    file = models.FileField(upload_to=deliverable_upload_path, validators=[validate_deliverable_file])
    original_filename = models.CharField(max_length=255)
    submission_notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="uploaded_deliverable_versions"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-version_number",)
        constraints = [
            models.UniqueConstraint(fields=("deliverable", "version_number"), name="deliverables_unique_version_number"),
            models.CheckConstraint(condition=Q(version_number__gte=1), name="deliverables_version_number_positive"),
        ]

    @property
    def is_late(self):
        from django.utils import timezone

        return timezone.localtime(self.uploaded_at).date() > self.deliverable.milestone.deadline

    def clean(self):
        super().clean()
        if self.file and self.original_filename:
            self.original_filename = Path(self.original_filename).name[:255]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Submission versions are immutable; upload a new version instead.")
        if self.file and not self.original_filename:
            self.original_filename = Path(self.file.name).name[:255]
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Submission versions cannot be deleted through the application.")

    def __str__(self):
        return f"{self.deliverable} v{self.version_number}"


class DeliverableReview(models.Model):
    class Status(models.TextChoices):
        ACCEPTED = "ACCEPTED", "Accepted"
        REVISION_REQUESTED = "REVISION_REQUESTED", "Revision requested"
        REJECTED = "REJECTED", "Rejected"

    version = models.ForeignKey(DeliverableVersion, on_delete=models.PROTECT, related_name="reviews")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="deliverable_reviews"
    )
    feedback = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices)
    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-reviewed_at", "-pk")
        indexes = [models.Index(fields=("reviewed_by", "status"), name="deliverables_review_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["ACCEPTED", "REVISION_REQUESTED", "REJECTED"]),
                name="deliverables_valid_review_status",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Reviews are immutable; create a new review record.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Deliverable reviews cannot be deleted through the application.")

    def __str__(self):
        return f"Review of {self.version} — {self.get_status_display()}"
