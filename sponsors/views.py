from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from marketplace.models import ProblemStatement
from . import services
from .forms import AgreementAdvanceForm, AgreementDocumentForm, AgreementForm, CommunicationForm, PaymentMilestoneForm, PaymentStatusForm, ReviewForm, SponsorOrganizationForm, SponsorProfileForm
from .models import AgreementDocument, PaymentMilestone, ProjectAgreement
from deliverables.models import ProjectMilestone

@login_required
def dashboard(request):
    if request.user.role not in {"SPONSOR", "COORDINATOR"}: raise PermissionDenied
    profiles = services.sponsor_profiles(request.user)
    projects = ProblemStatement.objects.none()
    if request.user.role == "SPONSOR" and profiles.exists():
        projects = ProblemStatement.objects.filter(created_by__sponsor_profiles__organization_id__in=profiles.values("organization_id"), project_type=ProblemStatement.ProjectType.INDUSTRY_SPONSORED).distinct().prefetch_related("applications__team")
    return render(request, "sponsors/dashboard.html", {"agreements": services.agreements_for_user(request.user), "projects": projects, "profiles": profiles, "can_create": request.user.role == "SPONSOR" and profiles.exists()})

@login_required
def profile(request):
    if request.user.role != "SPONSOR": raise PermissionDenied
    current = services.sponsor_profiles(request.user).first()
    org_form = SponsorOrganizationForm(request.POST or None, instance=current.organization if current else None)
    profile_form = SponsorProfileForm(request.POST or None, instance=current)
    if request.method == "POST" and org_form.is_valid() and profile_form.is_valid():
        try:
            org_data = org_form.cleaned_data
            profile_data = profile_form.cleaned_data
            if current:
                services.update_sponsor_profile(request.user, current, org_data, profile_data)
            else:
                services.create_sponsor_organization(request.user, org_data, profile_data)
            messages.success(request, "Sponsor organization profile saved.")
            return redirect("sponsors:dashboard")
        except (ValidationError, PermissionDenied) as exc:
            org_form.add_error(None, exc)
    return render(request, "sponsors/profile_form.html", {"org_form": org_form, "profile_form": profile_form, "is_edit": current is not None})

@login_required
def create(request):
    profile = services.sponsor_profiles(request.user).first()
    if not profile: raise PermissionDenied("An active sponsor organization profile is required.")
    form = AgreementForm(request.POST or None)
    form.fields["project"].queryset = ProblemStatement.objects.filter(created_by__sponsor_profiles__organization_id=profile.organization_id, created_by__sponsor_profiles__is_active=True, project_type=ProblemStatement.ProjectType.INDUSTRY_SPONSORED).distinct()
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data.copy(); project = data.pop("project")
        try:
            agreement = services.create_agreement(profile, project, **data)
            messages.success(request, "Agreement draft created."); return redirect("sponsors:detail", agreement_id=agreement.pk)
        except (ValidationError, PermissionDenied) as exc: form.add_error(None, exc)
    return render(request, "sponsors/form.html", {"form": form})

@login_required
def detail(request, agreement_id):
    agreement = services.get_agreement(request.user, agreement_id)
    comm_form = CommunicationForm(request.POST or None)
    if request.method == "POST" and "message" in request.POST and comm_form.is_valid():
        try: services.post_communication(request.user, agreement, comm_form.cleaned_data["message"]); return redirect("sponsors:detail", agreement_id=agreement.pk)
        except (ValidationError, PermissionDenied) as exc: comm_form.add_error(None, exc)
    doc_form = AgreementDocumentForm()
    payment_form = PaymentMilestoneForm()
    milestones = ProjectMilestone.objects.filter(project=agreement.project).prefetch_related("deliverables")
    return render(request, "sponsors/detail.html", {"agreement": agreement, "milestones": milestones, "documents": agreement.documents.all(), "payments": agreement.payment_milestones.prefetch_related("history__changed_by"), "payment_status_choices": PaymentMilestone.Status.choices, "status_history": agreement.status_history.select_related("changed_by"), "communications": agreement.communications.select_related("author"), "comm_form": comm_form, "doc_form": doc_form, "payment_form": payment_form, "review_form": ReviewForm(), "advance_form": AgreementAdvanceForm(), "can_sponsor_manage": services.sponsor_can_access(request.user, agreement), "can_review": request.user.role == "COORDINATOR" and agreement.status == ProjectAgreement.Status.SUBMITTED, "can_advance": request.user.role == "COORDINATOR" and agreement.status in (ProjectAgreement.Status.APPROVED, ProjectAgreement.Status.ACTIVE), "can_manage_payments": request.user.role == "COORDINATOR"})

@login_required
@require_POST
def submit(request, agreement_id):
    agreement = services.get_agreement(request.user, agreement_id)
    try: services.submit_agreement(request.user, agreement); messages.success(request, "Agreement submitted for coordinator review.")
    except (ValidationError, PermissionDenied) as exc: messages.error(request, str(exc))
    return redirect("sponsors:detail", agreement_id=agreement.pk)

@login_required
@require_POST
def review(request, agreement_id):
    agreement = services.get_agreement(request.user, agreement_id)
    form = ReviewForm(request.POST)
    if form.is_valid():
        try: services.review_agreement(request.user, agreement, **form.cleaned_data); messages.success(request, "Agreement review saved.")
        except (ValidationError, PermissionDenied) as exc: messages.error(request, str(exc))
    return redirect("sponsors:detail", agreement_id=agreement.pk)

@login_required
@require_POST
def upload_document(request, agreement_id):
    agreement = services.get_agreement(request.user, agreement_id)
    form = AgreementDocumentForm(request.POST, request.FILES)
    if form.is_valid():
        try: services.add_document(request.user, agreement, **form.cleaned_data); messages.success(request, "Agreement document uploaded.")
        except (ValidationError, PermissionDenied) as exc: messages.error(request, str(exc))
    else: messages.error(request, "Choose a valid agreement document to upload.")
    return redirect("sponsors:detail", agreement_id=agreement.pk)

@login_required
def download_document(request, document_id):
    document = get_object_or_404(AgreementDocument.objects.select_related("agreement"), pk=document_id)
    agreement = services.get_agreement(request.user, document.agreement_id)
    return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.file.name.rsplit("/", 1)[-1])

@login_required
@require_POST
def create_payment(request, agreement_id):
    agreement = services.get_agreement(request.user, agreement_id)
    form = PaymentMilestoneForm(request.POST)
    if form.is_valid():
        try: services.create_payment_milestone(request.user, agreement, **form.cleaned_data); messages.success(request, "Payment milestone created.")
        except (ValidationError, PermissionDenied) as exc: messages.error(request, str(exc))
    else: messages.error(request, "Correct the payment milestone details and try again.")
    return redirect("sponsors:detail", agreement_id=agreement.pk)

@login_required
@require_POST
def update_payment(request, agreement_id, milestone_id):
    agreement = services.get_agreement(request.user, agreement_id)
    milestone = get_object_or_404(PaymentMilestone, pk=milestone_id, agreement=agreement)
    form = PaymentStatusForm(request.POST)
    if form.is_valid():
        try: services.record_payment_status(request.user, milestone, **form.cleaned_data); messages.success(request, "Payment status updated.")
        except (ValidationError, PermissionDenied) as exc: messages.error(request, str(exc))
    return redirect("sponsors:detail", agreement_id=agreement.pk)

@login_required
@require_POST
def advance(request, agreement_id):
    agreement = services.get_agreement(request.user, agreement_id)
    form = AgreementAdvanceForm(request.POST)
    if form.is_valid():
        try: services.advance_agreement(request.user, agreement, **form.cleaned_data); messages.success(request, "Agreement status advanced.")
        except (ValidationError, PermissionDenied) as exc: messages.error(request, str(exc))
    return redirect("sponsors:detail", agreement_id=agreement.pk)
