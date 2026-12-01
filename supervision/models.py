from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models
from django.db.models import Q


class FacultyAssignment(models.Model):
    """A supervisor assignment tied to the team's accepted project application."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    application = models.ForeignKey(
        "marketplace.ProjectApplication",
        on_delete=models.PROTECT,
        related_name="supervision_assignments",
    )
    team = models.ForeignKey("teams.Team", on_delete=models.PROTECT, related_name="faculty_assignments")
    project = models.ForeignKey(
        "marketplace.ProblemStatement", on_delete=models.PROTECT, related_name="faculty_assignments"
    )
    faculty = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="supervision_assignments"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_supervision_assignments"
    )
    is_primary = models.BooleanField(default=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    assigned_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ("-assigned_at", "-pk")
        indexes = [models.Index(fields=("faculty", "status"), name="supervision_fac_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["ACTIVE", "COMPLETED", "CANCELLED"]),
                name="supervision_valid_assignment_status",
            ),
            models.CheckConstraint(
                condition=(Q(status="ACTIVE", ended_at__isnull=True) | Q(status__in=["COMPLETED", "CANCELLED"], ended_at__isnull=False)),
                name="supervision_assignment_end_consistent",
            ),
            models.UniqueConstraint(
                fields=("team",), condition=Q(status="ACTIVE", is_primary=True),
                name="supervision_one_active_primary_team",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.faculty_id and getattr(self.faculty, "role", None) != "FACULTY":
            errors["faculty"] = "The supervisor must have a faculty account."
        if self.assigned_by_id and getattr(self.assigned_by, "role", None) != "COORDINATOR":
            errors["assigned_by"] = "Only a coordinator can assign a supervisor."
        if self.application_id:
            if self.application.status != "ACCEPTED":
                errors["application"] = "Supervision requires an accepted project application."
            if self.team_id and self.team_id != self.application.team_id:
                errors["team"] = "The team must match the accepted application."
            if self.project_id and self.project_id != self.application.project_id:
                errors["project"] = "The project must match the accepted application."
        if self.status == self.Status.ACTIVE and self.ended_at:
            errors["ended_at"] = "An active assignment cannot have an end date."
        if self.status in {self.Status.COMPLETED, self.Status.CANCELLED} and not self.ended_at:
            errors["ended_at"] = "A closed assignment must have an end date."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.faculty} supervising {self.team} — {self.get_status_display()}"


class SupervisionMeeting(models.Model):
    class Mode(models.TextChoices):
        ONLINE = "ONLINE", "Online"
        OFFLINE = "OFFLINE", "Offline"
        HYBRID = "HYBRID", "Hybrid"

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Scheduled"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    assignment = models.ForeignKey(FacultyAssignment, on_delete=models.PROTECT, related_name="meetings")
    title = models.CharField(max_length=200)
    agenda = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    mode = models.CharField(max_length=8, choices=Mode.choices)
    location = models.CharField(max_length=255, blank=True)
    meeting_link = models.URLField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SCHEDULED)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_supervision_meetings"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("starts_at", "pk")
        indexes = [models.Index(fields=("assignment", "starts_at"), name="supervision_meeting_time_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(mode__in=["ONLINE", "OFFLINE", "HYBRID"]), name="supervision_valid_meeting_mode"
            ),
            models.CheckConstraint(
                condition=Q(status__in=["SCHEDULED", "COMPLETED", "CANCELLED"]),
                name="supervision_valid_meeting_status",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.mode == self.Mode.ONLINE and not self.meeting_link:
            errors["meeting_link"] = "Online meetings require a meeting link."
        if self.mode == self.Mode.OFFLINE and not self.location:
            errors["location"] = "Offline meetings require a location."
        if self.mode == self.Mode.HYBRID and not (self.location or self.meeting_link):
            errors["location"] = "Hybrid meetings require a location, a meeting link, or both."
        if self.meeting_link:
            try:
                URLValidator()(self.meeting_link)
            except ValidationError:
                errors["meeting_link"] = "Enter a valid meeting URL."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.title} — {self.starts_at:%Y-%m-%d %H:%M}"


class MeetingNote(models.Model):
    meeting = models.ForeignKey(SupervisionMeeting, on_delete=models.PROTECT, related_name="notes")
    discussion_summary = models.TextField()
    decisions = models.TextField(blank=True)
    concerns = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_meeting_notes"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")

    def __str__(self):
        return f"Notes for {self.meeting}"


class MeetingActionItem(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"

    meeting = models.ForeignKey(SupervisionMeeting, on_delete=models.PROTECT, related_name="action_items")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    assigned_student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="supervision_action_items"
    )
    due_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    completion_note = models.TextField(blank=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assigned_supervision_action_items"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ("due_date", "pk")
        indexes = [models.Index(fields=("assigned_student", "status", "due_date"), name="supervision_action_due_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["PENDING", "IN_PROGRESS", "COMPLETED"]),
                name="supervision_valid_action_status",
            ),
            models.CheckConstraint(
                condition=(Q(status="COMPLETED", completed_at__isnull=False) | (~Q(status="COMPLETED") & Q(completed_at__isnull=True))),
                name="supervision_action_completion_consistent",
            ),
        ]

    @property
    def is_overdue(self):
        from django.utils import timezone

        return self.status != self.Status.COMPLETED and self.due_date < timezone.localdate()

    def clean(self):
        super().clean()
        if self.assigned_student_id and getattr(self.assigned_student, "role", None) != "STUDENT":
            raise ValidationError({"assigned_student": "Action items must be assigned to a student."})
        if self.meeting_id and self.assigned_student_id and not self.meeting.assignment.team.members.filter(
            user_id=self.assigned_student_id, is_active=True
        ).exists():
            raise ValidationError({"assigned_student": "The student must be an active member of the assigned team."})
        if self.status == self.Status.COMPLETED and not self.completed_at:
            raise ValidationError({"completed_at": "Completed action items must have a completion timestamp."})

    def __str__(self):
        return self.title
