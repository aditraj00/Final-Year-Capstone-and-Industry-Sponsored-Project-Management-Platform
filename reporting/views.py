import csv
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from .forms import ReportingFilterForm
from .services import dashboard_data, export_rows

@login_required
def dashboard(request):
    if request.user.role != "COORDINATOR": raise PermissionDenied
    form = ReportingFilterForm(request.GET or None)
    filters = form.cleaned_data if form.is_valid() else {}
    data = dashboard_data(request.user, **filters)
    return render(request, "reporting/dashboard.html", {"data": data, "filter_form": form})

@login_required
def export_csv(request):
    if request.user.role != "COORDINATOR": raise PermissionDenied
    form = ReportingFilterForm(request.GET or None)
    filters = form.cleaned_data if form.is_valid() else {}
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="capstonehub-report.csv"'
    writer = csv.writer(response); writer.writerows(export_rows(request.user, **filters))
    return response
