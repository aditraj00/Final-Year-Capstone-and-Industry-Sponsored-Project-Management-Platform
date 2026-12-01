from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.text import slugify


class SluggedNameModel(models.Model):
    """Shared slug generation for admin-managed categories and technologies."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)

    class Meta:
        abstract = True

    def _set_slug(self):
        if self.slug:
            return
        base_slug = slugify(self.name)[:110] or "item"
        candidate = base_slug
        suffix = 2
        queryset = type(self).objects.all()
        if self.pk:
            queryset = queryset.exclude(pk=self.pk)
        while queryset.filter(slug=candidate).exists():
            candidate = f"{base_slug[:108]}-{suffix}"
            suffix += 1
        self.slug = candidate


class ProjectCategory(SluggedNameModel):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(Lower("name"), name="marketplace_category_name_ci_unique"),
        ]

    def save(self, *args, **kwargs):
        self._set_slug()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class TechnologyTag(SluggedNameModel):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(Lower("name"), name="marketplace_technology_name_ci_unique"),
        ]

    def save(self, *args, **kwargs):
        self._set_slug()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class ProblemStatement(models.Model):
    class ProjectType(models.TextChoices):
        FACULTY_PROJECT = "FACULTY_PROJECT", "Faculty Project"
        INDUSTRY_SPONSORED = "INDUSTRY_SPONSORED", "Industry Sponsored"

    class Difficulty(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PENDING_APPROVAL = "PENDING_APPROVAL", "Pending Approval"
        PUBLISHED = "PUBLISHED", "Published"
        CLOSED = "CLOSED", "Closed"
        REJECTED = "REJECTED", "Rejected"
        ARCHIVED = "ARCHIVED", "Archived"

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    short_description = models.CharField(max_length=300)
    detailed_description = models.TextField(blank=True)
    problem_statement = models.TextField()
    proposed_solution = models.TextField(blank=True)
    objectives = models.TextField(blank=True)
    category = models.ForeignKey(
        ProjectCategory, on_delete=models.PROTECT, related_name="problem_statements"
    )
    technologies = models.ManyToManyField(
        TechnologyTag, blank=True, related_name="problem_statements"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="marketplace_submissions"
    )
    project_type = models.CharField(max_length=20, choices=ProjectType.choices)
    difficulty_level = models.CharField(max_length=12, choices=Difficulty.choices, default=Difficulty.INTERMEDIATE)
    team_size_min = models.PositiveSmallIntegerField(
        default=2, validators=[MinValueValidator(2), MaxValueValidator(5)]
    )
    team_size_max = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(2), MaxValueValidator(5)]
    )
    expected_duration = models.CharField(max_length=100, blank=True)
    required_skills = models.TextField(blank=True)
    prerequisites = models.TextField(blank=True)
    deliverables = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    submission_deadline = models.DateField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(blank=True, null=True)
    # Approval is recorded separately so approval and publication remain distinct
    # workflow steps without adding a status outside the approved status choices.
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approved_marketplace_submissions",
        blank=True,
        null=True,
    )
    approved_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ("-created_at", "title")
        constraints = [
            models.CheckConstraint(
                condition=~Q(title="") & ~Q(short_description="") & ~Q(problem_statement=""),
                name="marketplace_required_project_text",
            ),
            models.CheckConstraint(
                condition=Q(team_size_min__gte=2)
                & Q(team_size_min__lte=5)
                & Q(team_size_max__gte=2)
                & Q(team_size_max__lte=5)
                & Q(team_size_min__lte=F("team_size_max")),
                name="marketplace_team_size_2_5_ordered",
            ),
            models.CheckConstraint(
                condition=Q(project_type__in=["FACULTY_PROJECT", "INDUSTRY_SPONSORED"]),
                name="marketplace_valid_project_type",
            ),
            models.CheckConstraint(
                condition=Q(difficulty_level__in=["BEGINNER", "INTERMEDIATE", "ADVANCED"]),
                name="marketplace_valid_difficulty",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["DRAFT", "PENDING_APPROVAL", "PUBLISHED", "CLOSED", "REJECTED", "ARCHIVED"]),
                name="marketplace_valid_project_status",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.created_by_id:
            role = getattr(self.created_by, "role", None)
            if role not in {"FACULTY", "SPONSOR"}:
                errors["created_by"] = "Only faculty and sponsors can submit project opportunities."
            elif self.project_type == self.ProjectType.FACULTY_PROJECT and role != "FACULTY":
                errors["project_type"] = "Only faculty can submit faculty project opportunities."
            elif self.project_type == self.ProjectType.INDUSTRY_SPONSORED and role != "SPONSOR":
                errors["project_type"] = "Only sponsors can submit industry-sponsored projects."
        if self.team_size_min is not None and self.team_size_min < 2:
            errors["team_size_min"] = "Teams must contain at least two students."
        if self.team_size_max is not None and self.team_size_max > 5:
            errors["team_size_max"] = "Teams may contain no more than five students."
        if self.team_size_min is not None and self.team_size_max is not None:
            if self.team_size_min > self.team_size_max:
                errors["team_size_min"] = "Minimum team size cannot exceed maximum team size."
        if self.submission_deadline:
            reference_date = (
                timezone.localtime(self.created_at).date()
                if self.created_at
                else timezone.localdate()
            )
            if self.submission_deadline < reference_date:
                errors["submission_deadline"] = "Submission deadline cannot be earlier than the creation date."
        if not self.slug and self.title:
            self.slug = slugify(self.title)[:220] or "project"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.slug and self.title:
            base_slug = slugify(self.title)[:210] or "project"
            candidate = base_slug
            suffix = 2
            queryset = type(self).objects.all()
            if self.pk:
                queryset = queryset.exclude(pk=self.pk)
            while queryset.filter(slug=candidate).exists():
                candidate = f"{base_slug[:210]}-{suffix}"
                suffix += 1
            self.slug = candidate
        return super().save(*args, **kwargs)

    @property
    def accepts_applications(self):
        """Application eligibility for the future team application workflow."""
        if self.status != self.Status.PUBLISHED:
            return False
        return not self.submission_deadline or self.submission_deadline >= timezone.localdate()

    def __str__(self):
        return self.title


class ProjectApplication(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    project = models.ForeignKey(
        ProblemStatement, on_delete=models.PROTECT, related_name="applications"
    )
    team = models.ForeignKey(
        "teams.Team", on_delete=models.PROTECT, related_name="project_applications"
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submitted_project_applications"
    )
    application_message = models.TextField()
    proposed_approach = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SUBMITTED)
    coordinator_notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviewed_project_applications",
        blank=True,
        null=True,
    )
    reviewed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["SUBMITTED", "UNDER_REVIEW", "ACCEPTED", "REJECTED", "WITHDRAWN"]),
                name="marketplace_valid_application_status",
            ),
            models.CheckConstraint(
                condition=~Q(application_message=""),
                name="marketplace_application_message_required",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=["UNDER_REVIEW", "ACCEPTED", "REJECTED"])
                | (Q(reviewed_by__isnull=False) & Q(reviewed_at__isnull=False)),
                name="marketplace_reviewed_application_has_reviewer",
            ),
            models.UniqueConstraint(
                fields=("project", "team"),
                condition=Q(status__in=["SUBMITTED", "UNDER_REVIEW", "ACCEPTED"]),
                name="marketplace_active_team_project_application",
            ),
            models.UniqueConstraint(
                fields=("team",),
                condition=Q(status="ACCEPTED"),
                name="marketplace_team_one_accepted_project",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self._state.adding and self.status != self.Status.SUBMITTED:
            errors["status"] = "New applications must begin in submitted status."
        if not (self.application_message or "").strip():
            errors["application_message"] = "An application message is required."
        if self.submitted_by_id:
            if getattr(self.submitted_by, "role", None) != "STUDENT":
                errors["submitted_by"] = "Only students can submit team applications."
            if self.team_id and self.team.leader_id != self.submitted_by_id:
                errors["submitted_by"] = "Applications must be submitted by the current team leader."
        if self.team_id:
            from teams.models import Team, TeamMember

            if self.team.status not in {Team.Status.FORMING, Team.Status.READY}:
                errors["team"] = "This team is not in an eligible status to apply."
            member_count = self.team.members.filter(is_active=True).count()
            if self.project_id and not (
                self.project.team_size_min <= member_count <= self.project.team_size_max
            ):
                errors["team"] = "The active team size does not meet this project's requirements."
            if not self.team.members.filter(
                user_id=self.team.leader_id,
                role=TeamMember.Role.LEADER,
                is_active=True,
            ).exists():
                errors["team"] = "The team leader must be an active team member."
            if self.status == self.Status.ACCEPTED and self.team.status != Team.Status.ALLOCATED:
                errors["team"] = "An accepted project application must have an allocated team."
        if self.project_id and not self.project.accepts_applications:
            errors["project"] = "This project is not currently accepting applications."
        if self.reviewed_by_id:
            is_coordinator = getattr(self.reviewed_by, "role", None) == "COORDINATOR"
            is_project_owner = (
                self.project_id
                and self.reviewed_by_id == self.project.created_by_id
                and getattr(self.reviewed_by, "role", None) in {"FACULTY", "SPONSOR"}
            )
            if not (is_coordinator or is_project_owner):
                errors["reviewed_by"] = "The reviewer must be the project owner or a coordinator."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.team} â†’ {self.project} ({self.get_status_display()})"
