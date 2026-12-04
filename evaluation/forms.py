from decimal import Decimal

from django import forms
from django.forms import formset_factory

from accounts.models import User
from marketplace.models import ProjectApplication

from .models import EvaluationRubric, ExaminerAssignment


class ExaminerAssignmentForm(forms.Form):
    application = forms.ModelChoiceField(queryset=ProjectApplication.objects.none(), widget=forms.Select(attrs={"class": "form-control"}))
    examiner = forms.ModelChoiceField(queryset=User.objects.none(), widget=forms.Select(attrs={"class": "form-control"}))
    component = forms.ChoiceField(choices=ExaminerAssignment.Component.choices, widget=forms.Select(attrs={"class": "form-control"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["application"].queryset = ProjectApplication.objects.filter(
            status=ProjectApplication.Status.ACCEPTED
        ).select_related("project", "team").order_by("project__title", "team__name")
        self.fields["examiner"].queryset = User.objects.filter(
            role="EXAMINER", is_active=True
        ).order_by("last_name", "first_name", "username")


class EvaluationRubricForm(forms.Form):
    name = forms.CharField(max_length=160, widget=forms.TextInput(attrs={"class": "form-control"}))
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))
    component = forms.ChoiceField(choices=EvaluationRubric.Component.choices, widget=forms.Select(attrs={"class": "form-control"}))


class CriterionDefinitionForm(forms.Form):
    title = forms.CharField(max_length=180, widget=forms.TextInput(attrs={"class": "form-control"}))
    description = forms.CharField(required=False, widget=forms.TextInput(attrs={"class": "form-control"}))
    maximum_marks = forms.DecimalField(
        min_value=Decimal("0.01"), max_digits=7, decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
    )


RubricCriteriaFormSet = formset_factory(
    CriterionDefinitionForm,
    extra=3,
    min_num=1,
    max_num=12,
    validate_min=True,
    validate_max=True,
)


class EvaluationModerationForm(forms.Form):
    application = forms.ModelChoiceField(
        queryset=ProjectApplication.objects.none(), widget=forms.Select(attrs={"class": "form-control"})
    )
    final_score = forms.DecimalField(
        min_value=Decimal("0.00"), max_value=Decimal("100.00"), max_digits=7, decimal_places=2,
        required=False, widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "max": "100", "step": "0.01"}),
    )
    adjustment_reason = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"class": "form-control", "rows": 3})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["application"].queryset = ProjectApplication.objects.filter(
            status=ProjectApplication.Status.ACCEPTED
        ).select_related("project", "team").order_by("project__title", "team__name")


class EvaluationDraftForm(forms.Form):
    feedback = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "form-control", "rows": 4}))

    def __init__(self, *args, rubric, existing_scores=None, **kwargs):
        super().__init__(*args, **kwargs)
        existing_scores = existing_scores or {}
        for criterion in rubric.criteria.all():
            saved = existing_scores.get(criterion.pk)
            self.fields[f"score_{criterion.pk}"] = forms.DecimalField(
                label=f"{criterion.sequence}. {criterion.title} (maximum {criterion.maximum_marks})",
                min_value=Decimal("0.00"),
                max_value=criterion.maximum_marks,
                max_digits=7,
                decimal_places=2,
                initial=saved.marks_awarded if saved else None,
                required=False,
                widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "max": str(criterion.maximum_marks), "step": "0.01"}),
            )
            self.fields[f"criterion_feedback_{criterion.pk}"] = forms.CharField(
                label=f"Feedback: {criterion.title}",
                required=False,
                initial=saved.feedback if saved else "",
                widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            )

    def score_data(self):
        scores = {}
        feedback = {}
        for key, value in self.cleaned_data.items():
            if key.startswith("score_"):
                criterion_id = key.removeprefix("score_")
                if value is not None:
                    scores[criterion_id] = value
            elif key.startswith("criterion_feedback_"):
                criterion_id = key.removeprefix("criterion_feedback_")
                feedback[criterion_id] = value
        return scores, feedback
