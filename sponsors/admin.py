from django.contrib import admin
from .models import AgreementDocument, PaymentMilestone, ProjectAgreement, SponsorCommunication, SponsorOrganization, SponsorProfile

admin.site.register(SponsorOrganization)
admin.site.register(SponsorProfile)
admin.site.register(ProjectAgreement)
admin.site.register(AgreementDocument)
admin.site.register(PaymentMilestone)
admin.site.register(SponsorCommunication)
