from django import forms

from marketplace.models import ProjectApplication

from .models import FacultyAssignment, MeetingActionItem, MeetingNote, SupervisionMeeting


class FacultyAssignmentForm(forms.Form):
    application = forms.ModelChoiceField(
        queryset=ProjectApplication.objects.none(),
        label="Accepted project application",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    faculty = forms.ModelChoiceField(
        queryset=None,
        label="Faculty supervisor",
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, **kwargs):
        from accounts.models import User

        super().__init__(*args, **kwargs)
        self.fields["faculty"].queryset = User.objects.filter(role="FACULTY", is_active=True).order_by("last_name", "first_name", "username")
        self.fields["application"].queryset = ProjectApplication.objects.filter(
            status=ProjectApplication.Status.ACCEPTED
        ).exclude(
            supervision_assignments__status=FacultyAssignment.Status.ACTIVE,
            supervision_assignments__is_primary=True,
        ).select_related("team", "project").order_by("project__title", "team__name")


class SupervisionMeetingForm(forms.ModelForm):
    class Meta:
        model = SupervisionMeeting
        fields = ("title", "agenda", "starts_at", "mode", "location", "meeting_link")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "agenda": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "starts_at": forms.DateTimeInput(attrs={"class": "form-control", "type": "datetime-local"}),
            "mode": forms.Select(attrs={"class": "form-control"}),
            "location": forms.TextInput(attrs={"class": "form-control"}),
            "meeting_link": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://"}),
        }


class MeetingNoteForm(forms.ModelForm):
    class Meta:
        model = MeetingNote
        fields = ("discussion_summary", "decisions", "concerns")
        widgets = {
            "discussion_summary": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "decisions": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "concerns": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }


class MeetingActionItemForm(forms.ModelForm):
    class Meta:
        model = MeetingActionItem
        fields = ("title", "description", "assigned_student", "due_date")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "assigned_student": forms.Select(attrs={"class": "form-control"}),
            "due_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }


class ActionItemProgressForm(forms.Form):
    status = forms.ChoiceField(choices=MeetingActionItem.Status.choices, widget=forms.Select(attrs={"class": "form-control"}))
    completion_note = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "Progress update"}),
    )


class MeetingStatusForm(forms.Form):
    status = forms.ChoiceField(
        choices=((SupervisionMeeting.Status.COMPLETED, "Completed"), (SupervisionMeeting.Status.CANCELLED, "Cancelled")),
        widget=forms.Select(attrs={"class": "form-control"}),
    )
