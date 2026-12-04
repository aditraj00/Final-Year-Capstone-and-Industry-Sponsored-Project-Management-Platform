from django import forms
from .models import PaymentMilestone, ProjectAgreement, SponsorOrganization, SponsorProfile

class AgreementForm(forms.ModelForm):
    class Meta:
        model = ProjectAgreement
        fields = ("project", "scope", "terms", "intellectual_property_terms", "confidentiality_terms", "start_date", "end_date")
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}), "end_date": forms.DateInput(attrs={"type": "date"})}

class CommunicationForm(forms.Form):
    message = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))

class ReviewForm(forms.Form):
    status = forms.ChoiceField(choices=(("APPROVED", "Approve"), ("REJECTED", "Request changes")))
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))

class AgreementAdvanceForm(forms.Form):
    status = forms.ChoiceField(choices=(("ACTIVE", "Mark active"), ("COMPLETED", "Mark completed")))
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))

class SponsorOrganizationForm(forms.ModelForm):
    class Meta:
        model = SponsorOrganization
        fields = ("name", "website", "industry", "description", "contact_email", "contact_phone", "address")

class SponsorProfileForm(forms.ModelForm):
    class Meta:
        model = SponsorProfile
        fields = ("title", "phone")

class AgreementDocumentForm(forms.Form):
    file = forms.FileField()
    description = forms.CharField(required=False, max_length=250)

class PaymentMilestoneForm(forms.ModelForm):
    class Meta:
        model = PaymentMilestone
        fields = ("title", "amount", "currency", "due_date")
        widgets = {"due_date": forms.DateInput(attrs={"type": "date"})}

class PaymentStatusForm(forms.Form):
    status = forms.ChoiceField(choices=PaymentMilestone.Status.choices)
    note = forms.CharField(required=False, max_length=250)
