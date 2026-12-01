from django import forms

from .models import ProblemStatement, ProjectCategory, TechnologyTag


class ProblemStatementForm(forms.ModelForm):
    class Meta:
        model = ProblemStatement
        fields = (
            "title",
            "short_description",
            "detailed_description",
            "problem_statement",
            "proposed_solution",
            "objectives",
            "category",
            "technologies",
            "difficulty_level",
            "team_size_min",
            "team_size_max",
            "expected_duration",
            "required_skills",
            "prerequisites",
            "deliverables",
            "submission_deadline",
        )
        widgets = {
            "short_description": forms.TextInput(attrs={"maxlength": 300}),
            "detailed_description": forms.Textarea(attrs={"rows": 4}),
            "problem_statement": forms.Textarea(attrs={"rows": 5}),
            "proposed_solution": forms.Textarea(attrs={"rows": 4}),
            "objectives": forms.Textarea(attrs={"rows": 4}),
            "required_skills": forms.Textarea(attrs={"rows": 3}),
            "prerequisites": forms.Textarea(attrs={"rows": 3}),
            "deliverables": forms.Textarea(attrs={"rows": 3}),
            "submission_deadline": forms.DateInput(attrs={"type": "date"}),
            "technologies": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = ProjectCategory.objects.filter(is_active=True)
        self.fields["technologies"].queryset = TechnologyTag.objects.all()
        for name, field in self.fields.items():
            if name != "technologies":
                field.widget.attrs.setdefault("class", "form-control")
            if field.required:
                field.widget.attrs["aria-required"] = "true"

