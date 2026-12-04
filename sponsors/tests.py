from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from accounts.models import User
from marketplace.models import ProblemStatement, ProjectCategory
from . import services
from .models import AgreementDocument, PaymentMilestone, ProjectAgreement, SponsorOrganization, SponsorProfile

class SponsorWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sponsor = User.objects.create_user("sponsor_a", password="test-pass", role="SPONSOR")
        cls.other = User.objects.create_user("sponsor_b", password="test-pass", role="SPONSOR")
        cls.coordinator = User.objects.create_user("sponsor_coord", password="test-pass", role="COORDINATOR")
        cls.student = User.objects.create_user("sponsor_student", password="test-pass", role="STUDENT")
        cls.org = SponsorOrganization.objects.create(name="Northwind Research", industry="Technology")
        cls.profile = SponsorProfile.objects.create(user=cls.sponsor, organization=cls.org)
        cls.category = ProjectCategory.objects.create(name="Sponsor Projects")
        cls.project = ProblemStatement.objects.create(title="Sponsored project", short_description="A project", problem_statement="A problem", category=cls.category, created_by=cls.sponsor, project_type=ProblemStatement.ProjectType.INDUSTRY_SPONSORED)
        cls.agreement = ProjectAgreement.objects.create(project=cls.project, organization=cls.org, created_by=cls.profile, scope="Deliver a prototype")

    def tearDown(self):
        for document in AgreementDocument.objects.all():
            if document.file and document.file.name: document.file.storage.delete(document.file.name)

    def test_agreement_scope_is_sponsor_organization_and_coordinator_only(self):
        org_colleague = SponsorProfile.objects.create(user=self.other, organization=self.org)
        self.assertEqual(services.agreements_for_user(self.sponsor).count(), 1)
        self.assertEqual(services.agreements_for_user(self.other).count(), 1)
        self.assertEqual(services.agreements_for_user(self.coordinator).count(), 1)
        self.assertEqual(services.agreements_for_user(self.student).count(), 0)
        self.assertTrue(services.sponsor_can_access(self.other, self.agreement))

    def test_foreign_sponsor_cannot_open_agreement(self):
        with self.assertRaises(PermissionDenied): services.get_agreement(self.other, self.agreement.pk)

    def test_sponsor_can_submit_and_coordinator_can_review(self):
        services.submit_agreement(self.sponsor, self.agreement)
        services.review_agreement(self.coordinator, self.agreement, ProjectAgreement.Status.APPROVED, "Terms approved")
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, ProjectAgreement.Status.APPROVED)
        self.assertEqual(self.agreement.reviewed_by, self.coordinator)
        self.assertEqual(self.agreement.status_history.count(), 2)

    def test_coordinator_advances_agreement_lifecycle_with_history(self):
        self.agreement.status = ProjectAgreement.Status.APPROVED
        self.agreement.save(update_fields=["status"])
        services.advance_agreement(self.coordinator, self.agreement, ProjectAgreement.Status.ACTIVE, "Work started")
        services.advance_agreement(self.coordinator, self.agreement, ProjectAgreement.Status.COMPLETED, "Deliverables accepted")
        self.assertEqual(self.agreement.status_history.count(), 2)
        with self.assertRaises(ValidationError): services.advance_agreement(self.coordinator, self.agreement, ProjectAgreement.Status.ACTIVE)

    def test_only_coordinator_can_review(self):
        services.submit_agreement(self.sponsor, self.agreement)
        with self.assertRaises(PermissionDenied): services.review_agreement(self.other, self.agreement, ProjectAgreement.Status.APPROVED)

    def test_agreement_rejects_cross_organization_creator(self):
        other_org = SponsorOrganization.objects.create(name="Other Org")
        other_profile = SponsorProfile.objects.create(user=self.other, organization=other_org)
        agreement = ProjectAgreement(project=self.project, organization=other_org, created_by=other_profile, scope="scope")
        with self.assertRaises(ValidationError): agreement.full_clean()

    def test_sponsor_dashboard_and_detail_exclude_other_organizations(self):
        client = Client(); client.force_login(self.other)
        self.assertEqual(client.get(reverse("sponsors:dashboard")).status_code, 200)
        self.assertEqual(client.get(reverse("sponsors:detail", args=[self.agreement.pk])).status_code, 403)

    def test_student_cannot_access_sponsor_dashboard(self):
        client = Client(); client.force_login(self.student)
        self.assertEqual(client.get(reverse("sponsors:dashboard")).status_code, 403)

    def test_sponsor_can_open_agreement_creation_page(self):
        client = Client(); client.force_login(self.sponsor)
        response = client.get(reverse("sponsors:create"))
        self.assertEqual(response.status_code, 200)

    def test_agreement_form_excludes_projects_from_other_organizations(self):
        other_org = SponsorOrganization.objects.create(name="Other Sponsor Org")
        SponsorProfile.objects.create(user=self.other, organization=other_org)
        other_project = ProblemStatement.objects.create(title="Other organization's project", short_description="A project", problem_statement="A problem", category=self.category, created_by=self.other, project_type=ProblemStatement.ProjectType.INDUSTRY_SPONSORED)
        client = Client(); client.force_login(self.sponsor)
        response = client.get(reverse("sponsors:create"))
        project_ids = set(response.context["form"].fields["project"].queryset.values_list("pk", flat=True))
        self.assertEqual(project_ids, {self.project.pk})
        self.assertNotIn(other_project.pk, project_ids)

    def test_sponsor_can_create_organization_profile(self):
        user = User.objects.create_user("new_sponsor", password="test-pass", role="SPONSOR")
        client = Client(); client.force_login(user)
        response = client.post(reverse("sponsors:profile"), {"name":"New Sponsor Co", "industry":"Health", "description":"Research partner", "contact_email":"contact@example.org", "contact_phone":"+1 555 0100", "address":"10 Campus Road", "title":"Project lead", "phone":"+1 555 0101"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(SponsorProfile.objects.filter(user=user, organization__name="New Sponsor Co").exists())

    def test_uploaded_agreement_file_is_versioned_and_download_is_scoped(self):
        upload = SimpleUploadedFile("agreement.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        document = services.add_document(self.sponsor, self.agreement, upload, "Signed draft")
        self.assertEqual(document.version, 1)
        client = Client(); client.force_login(self.other)
        self.assertEqual(client.get(reverse("sponsors:download_document", args=[document.pk])).status_code, 403)
        client.force_login(self.sponsor)
        response = client.get(reverse("sponsors:download_document", args=[document.pk]))
        self.assertEqual(response.status_code, 200)
        response._resource_closers[0]()

    def test_payment_status_change_records_history_and_rejects_sponsor(self):
        payment = PaymentMilestone.objects.create(agreement=self.agreement, title="Prototype delivery", amount="1200.00")
        with self.assertRaises(PermissionDenied): services.record_payment_status(self.sponsor, payment, PaymentMilestone.Status.INVOICED)
        services.record_payment_status(self.coordinator, payment, PaymentMilestone.Status.INVOICED, "Invoice issued")
        self.assertEqual(payment.history.count(), 1)
        self.assertEqual(payment.history.first().old_status, PaymentMilestone.Status.PLANNED)
