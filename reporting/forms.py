from django import forms
from marketplace.models import ProblemStatement
from accounts.models import User

class ReportingFilterForm(forms.Form):
    start_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type":"date"}))
    end_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type":"date"}))
    department = forms.ChoiceField(required=False)
    project_status = forms.ChoiceField(required=False)
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        departments = User.objects.exclude(department="").values_list("department", flat=True).distinct().order_by("department")
        self.fields["department"].choices = [("", "All departments")] + [(d, d) for d in departments]
        self.fields["project_status"].choices = [("", "All project statuses")] + list(ProblemStatement.Status.choices)
    def clean(self):
        cleaned = super().clean()
        if cleaned.get("start_date") and cleaned.get("end_date") and cleaned["start_date"] > cleaned["end_date"]:
            self.add_error("end_date", "End date must be on or after the start date.")
        return cleaned
