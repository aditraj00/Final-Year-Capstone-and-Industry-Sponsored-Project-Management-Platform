from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from .models import AgreementDocument, AgreementStatusHistory, PaymentMilestone, PaymentStatusHistory, ProjectAgreement, SponsorCommunication, SponsorOrganization, SponsorProfile

def sponsor_profiles(user):
    if getattr(user, "role", None) != "SPONSOR": return SponsorProfile.objects.none()
    return SponsorProfile.objects.filter(user=user, is_active=True).select_related("organization")

def agreements_for_user(user):
    qs = ProjectAgreement.objects.select_related("project", "organization", "created_by__user")
    if getattr(user, "role", None) == "COORDINATOR": return qs
    if getattr(user, "role", None) == "SPONSOR": return qs.filter(organization__profiles__user=user, organization__profiles__is_active=True).distinct()
    return qs.none()

def get_agreement(user, agreement_id):
    try: return agreements_for_user(user).get(pk=agreement_id)
    except ProjectAgreement.DoesNotExist: raise PermissionDenied("Agreement is not available to this account.")

@transaction.atomic
def create_agreement(profile, project, **data):
    project_owned_by_org = project.created_by.sponsor_profiles.filter(organization_id=profile.organization_id, is_active=True).exists()
    if not profile.is_active or profile.user.role != "SPONSOR" or not project_owned_by_org:
        raise PermissionDenied("Only a member of the project's sponsor organization can create its agreement.")
    agreement = ProjectAgreement(project=project, organization=profile.organization, created_by=profile, **data)
    agreement.full_clean(); agreement.save()
    AgreementStatusHistory.objects.create(agreement=agreement, old_status=agreement.status, new_status=agreement.status, changed_by=profile.user, note="Agreement draft created")
    return agreement

def sponsor_can_access(user, agreement):
    return getattr(user, "role", None) == "SPONSOR" and agreement.organization.profiles.filter(user=user, is_active=True).exists()

@transaction.atomic
def submit_agreement(user, agreement):
    if not sponsor_can_access(user, agreement): raise PermissionDenied("An active member of the agreement sponsor organization is required.")
    if agreement.status not in {ProjectAgreement.Status.DRAFT, ProjectAgreement.Status.REJECTED}: raise ValidationError("This agreement cannot be submitted in its current state.")
    if not agreement.scope.strip(): raise ValidationError("Agreement scope is required.")
    old_status=agreement.status
    agreement.status=ProjectAgreement.Status.SUBMITTED; agreement.save(update_fields=["status", "updated_at"])
    AgreementStatusHistory.objects.create(agreement=agreement, old_status=old_status, new_status=agreement.status, changed_by=user)
    return agreement

@transaction.atomic
def review_agreement(coordinator, agreement, status, notes=""):
    if getattr(coordinator, "role", None) != "COORDINATOR": raise PermissionDenied("Coordinator access required.")
    if status not in {ProjectAgreement.Status.APPROVED, ProjectAgreement.Status.REJECTED}: raise ValidationError("Review must approve or request changes.")
    if agreement.status != ProjectAgreement.Status.SUBMITTED: raise ValidationError("Only submitted agreements can be reviewed.")
    old_status=agreement.status
    agreement.status=status; agreement.coordinator_notes=notes; agreement.reviewed_by=coordinator; agreement.reviewed_at=timezone.now()
    agreement.save(update_fields=["status", "coordinator_notes", "reviewed_by", "reviewed_at", "updated_at"])
    AgreementStatusHistory.objects.create(agreement=agreement, old_status=old_status, new_status=status, changed_by=coordinator, note=notes)
    return agreement

@transaction.atomic
def advance_agreement(coordinator, agreement, new_status, note=""):
    if getattr(coordinator, "role", None) != "COORDINATOR": raise PermissionDenied("Coordinator access required.")
    transitions = {ProjectAgreement.Status.APPROVED: ProjectAgreement.Status.ACTIVE, ProjectAgreement.Status.ACTIVE: ProjectAgreement.Status.COMPLETED}
    if transitions.get(agreement.status) != new_status: raise ValidationError("Agreement can only advance from approved to active or active to completed.")
    old_status=agreement.status; agreement.status=new_status; agreement.save(update_fields=["status", "updated_at"])
    AgreementStatusHistory.objects.create(agreement=agreement, old_status=old_status, new_status=new_status, changed_by=coordinator, note=note)
    return agreement

def add_document(user, agreement, uploaded_file, description=""):
    if not (sponsor_can_access(user, agreement) or getattr(user, "role", None) == "COORDINATOR"):
        raise PermissionDenied("You cannot add documents to this agreement.")
    if uploaded_file.size > 15 * 1024 * 1024: raise ValidationError("Agreement files must be 15 MB or smaller.")
    version = (agreement.documents.order_by("-version").values_list("version", flat=True).first() or 0) + 1
    doc = AgreementDocument(agreement=agreement, uploaded_by=user, file=uploaded_file, version=version, description=description)
    doc.full_clean(); doc.save(); return doc

@transaction.atomic
def record_payment_status(user, milestone, status, note=""):
    if getattr(user, "role", None) != "COORDINATOR": raise PermissionDenied("Only coordinators can update payment tracking.")
    if status not in PaymentMilestone.Status.values: raise ValidationError("Invalid payment status.")
    old_status = milestone.status
    if old_status == status: return milestone
    transitions = {
        PaymentMilestone.Status.PLANNED: {PaymentMilestone.Status.INVOICED, PaymentMilestone.Status.WAIVED},
        PaymentMilestone.Status.INVOICED: {PaymentMilestone.Status.PAID, PaymentMilestone.Status.WAIVED},
        PaymentMilestone.Status.PAID: set(),
        PaymentMilestone.Status.WAIVED: set(),
    }
    if status not in transitions.get(old_status, set()):
        raise ValidationError("Payment status can only move from planned to invoiced or waived, then from invoiced to paid or waived.")
    milestone.status=status; milestone.updated_by=user; milestone.save(update_fields=["status", "updated_by", "updated_at"])
    if old_status != status:
        PaymentStatusHistory.objects.create(milestone=milestone, old_status=old_status, new_status=status, changed_by=user, note=note)
    return milestone

@transaction.atomic
def create_payment_milestone(user, agreement, **data):
    if getattr(user, "role", None) != "COORDINATOR": raise PermissionDenied("Only coordinators can define payment milestones.")
    milestone = PaymentMilestone(agreement=agreement, **data)
    milestone.full_clean(); milestone.save()
    PaymentStatusHistory.objects.create(milestone=milestone, old_status="PLANNED", new_status="PLANNED", changed_by=user, note="Milestone created")
    return milestone

@transaction.atomic
def create_sponsor_organization(user, organization_data, profile_data):
    if getattr(user, "role", None) != "SPONSOR": raise PermissionDenied("Sponsor access is required.")
    organization = SponsorOrganization(**organization_data)
    organization.full_clean(); organization.save()
    profile = SponsorProfile(user=user, organization=organization, **profile_data)
    profile.full_clean(); profile.save()
    return profile

@transaction.atomic
def update_sponsor_profile(user, profile, organization_data, profile_data):
    if profile.user_id != user.pk or not profile.is_active or getattr(user, "role", None) != "SPONSOR":
        raise PermissionDenied("You can only update your own active sponsor profile.")
    for field, value in organization_data.items(): setattr(profile.organization, field, value)
    profile.organization.full_clean(); profile.organization.save()
    for field, value in profile_data.items(): setattr(profile, field, value)
    profile.full_clean(); profile.save(); return profile

def post_communication(user, agreement, message):
    sponsor_ok = sponsor_can_access(user, agreement)
    if not (sponsor_ok or getattr(user, "role", None) == "COORDINATOR"): raise PermissionDenied("You cannot message on this agreement.")
    if not message.strip(): raise ValidationError("Message cannot be empty.")
    return SponsorCommunication.objects.create(agreement=agreement, author=user, message=message.strip())
