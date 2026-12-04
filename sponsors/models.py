import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models import Q


def agreement_upload_path(instance, filename):
    return f"sponsor-agreements/{uuid.uuid4().hex}/{filename.rsplit('.', 1)[-1].lower()}"


class SponsorOrganization(models.Model):
    name = models.CharField(max_length=180, unique=True)
    website = models.URLField(blank=True)
    industry = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class SponsorProfile(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sponsor_profiles")
    organization = models.ForeignKey(SponsorOrganization, on_delete=models.PROTECT, related_name="profiles")
    title = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    is_active = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "organization"), name="sponsor_user_org_unique")]
    def clean(self):
        if self.user_id and getattr(self.user, "role", None) != "SPONSOR":
            raise ValidationError({"user": "Sponsor profiles require a sponsor account."})
    def __str__(self): return f"{self.user} — {self.organization}"


class ProjectAgreement(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted for review"
        APPROVED = "APPROVED", "Approved"
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        REJECTED = "REJECTED", "Changes required"
    project = models.ForeignKey("marketplace.ProblemStatement", on_delete=models.PROTECT, related_name="sponsor_agreements")
    organization = models.ForeignKey(SponsorOrganization, on_delete=models.PROTECT, related_name="agreements")
    created_by = models.ForeignKey(SponsorProfile, on_delete=models.PROTECT, related_name="agreements")
    scope = models.TextField()
    terms = models.TextField(blank=True)
    intellectual_property_terms = models.TextField(blank=True)
    confidentiality_terms = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    coordinator_notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="reviewed_sponsor_agreements")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    def clean(self):
        errors = {}
        if self.created_by_id and self.organization_id and self.created_by.organization_id != self.organization_id:
            errors["created_by"] = "The agreement creator must belong to its organization."
        if self.project_id and self.created_by_id:
            if not self.project.created_by.sponsor_profiles.filter(organization_id=self.organization_id, is_active=True).exists():
                errors["project"] = "The selected project must belong to an active sponsor member of this organization."
        if self.start_date and self.end_date and self.end_date < self.start_date:
            errors["end_date"] = "End date cannot precede start date."
        if errors: raise ValidationError(errors)
    def __str__(self): return f"{self.organization}: {self.project}"


class AgreementStatusHistory(models.Model):
    agreement = models.ForeignKey(ProjectAgreement, on_delete=models.PROTECT, related_name="status_history")
    old_status = models.CharField(max_length=12, choices=ProjectAgreement.Status.choices)
    new_status = models.CharField(max_length=12, choices=ProjectAgreement.Status.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    note = models.TextField(blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ("-changed_at", "-pk")
    def save(self, *args, **kwargs):
        if self.pk: raise ValidationError("Agreement status history is immutable.")
        return super().save(*args, **kwargs)
    def delete(self, *args, **kwargs):
        raise ValidationError("Agreement status history cannot be deleted.")


class AgreementDocument(models.Model):
    agreement = models.ForeignKey(ProjectAgreement, on_delete=models.PROTECT, related_name="documents")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    file = models.FileField(upload_to=agreement_upload_path, validators=[FileExtensionValidator(["pdf", "docx"])])
    version = models.PositiveIntegerField()
    description = models.CharField(max_length=250, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ("-version",)
        constraints = [models.UniqueConstraint(fields=("agreement", "version"), name="sponsor_agreement_document_version_unique")]
    def clean(self):
        if self.file and self.file.size > 15 * 1024 * 1024:
            raise ValidationError({"file": "Agreement files must be 15 MB or smaller."})
    def save(self, *args, **kwargs):
        if self.pk: raise ValidationError("Agreement document versions are immutable; upload a new version.")
        return super().save(*args, **kwargs)
    def delete(self, *args, **kwargs):
        raise ValidationError("Agreement document versions cannot be deleted through the application.")


class PaymentMilestone(models.Model):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planned"
        INVOICED = "INVOICED", "Invoiced"
        PAID = "PAID", "Paid"
        WAIVED = "WAIVED", "Waived"
    agreement = models.ForeignKey(ProjectAgreement, on_delete=models.PROTECT, related_name="payment_milestones")
    title = models.CharField(max_length=160)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, default="INR")
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PLANNED)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ("due_date", "pk")
        constraints = [models.CheckConstraint(condition=Q(amount__gte=0), name="sponsor_payment_amount_nonnegative")]


class PaymentStatusHistory(models.Model):
    milestone = models.ForeignKey(PaymentMilestone, on_delete=models.PROTECT, related_name="history")
    old_status = models.CharField(max_length=10, choices=PaymentMilestone.Status.choices)
    new_status = models.CharField(max_length=10, choices=PaymentMilestone.Status.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    note = models.CharField(max_length=250, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ("-changed_at", "-pk")
    def save(self, *args, **kwargs):
        if self.pk: raise ValidationError("Payment status history is immutable.")
        return super().save(*args, **kwargs)
    def delete(self, *args, **kwargs):
        raise ValidationError("Payment status history cannot be deleted.")


class SponsorCommunication(models.Model):
    agreement = models.ForeignKey(ProjectAgreement, on_delete=models.PROTECT, related_name="communications")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ("created_at", "pk")
