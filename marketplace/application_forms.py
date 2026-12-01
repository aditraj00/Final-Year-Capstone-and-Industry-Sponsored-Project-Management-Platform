from django import forms


class TeamApplicationForm(forms.Form):
    application_message = forms.CharField(
        label="Introduce your team",
        min_length=20,
        max_length=3000,
        widget=forms.Textarea(attrs={"rows": 5, "placeholder": "Tell the project owner who your team is and why this challenge interests you."}),
    )
    proposed_approach = forms.CharField(
        label="Proposed technical approach",
        required=False,
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 5, "placeholder": "Share your initial ideas, tools, or methods (optional)."}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
