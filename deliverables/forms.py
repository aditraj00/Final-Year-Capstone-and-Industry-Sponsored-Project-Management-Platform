from django import forms

from marketplace.models import ProjectApplication
from supervision.models import FacultyAssignment

from .models import DeliverableReview, ProjectMilestone


class ProjectMilestoneForm(forms.ModelForm):
    application = forms.ModelChoiceField(
        queryset=ProjectApplication.objects.none(),
        label="Accepted team project",
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    class Meta:
        model = ProjectMilestone
        fields = ("application", "title", "description", "start_date", "deadline", "sequence")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "start_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "deadline": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "sequence": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
        }

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        applications = ProjectApplication.objects.filter(status=ProjectApplication.Status.ACCEPTED)
        if actor.role == "FACULTY":
            applications = applications.filter(
                supervision_assignments__faculty=actor,
                supervision_assignments__status=FacultyAssignment.Status.ACTIVE,
            )
        self.fields["application"].queryset = applications.select_related("project", "team").distinct().order_by(
            "project__title", "team__name"
        )


class DeliverableSubmissionForm(forms.Form):
    file = forms.FileField(widget=forms.ClearableFileInput(attrs={
        "class": "form-control", "accept": ".pdf,.docx,.pptx,.zip"
    }))
    submission_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )


class DeliverableReviewForm(forms.ModelForm):
    class Meta:
        model = DeliverableReview
        fields = ("status", "feedback")
        widgets = {
            "status": forms.Select(attrs={"class": "form-control"}),
            "feedback": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get("status") == DeliverableReview.Status.REVISION_REQUESTED
            and not (cleaned_data.get("feedback") or "").strip()
        ):
            self.add_error("feedback", "Feedback is required when requesting revisions.")
        return cleaned_data


class MilestoneStatusForm(forms.Form):
    status = forms.ChoiceField(choices=ProjectMilestone.Status.choices, widget=forms.Select(attrs={"class": "form-control"}))
