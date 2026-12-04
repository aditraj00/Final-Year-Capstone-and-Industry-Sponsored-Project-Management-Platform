from django.test import Client, TestCase
from django.urls import reverse


class RootUrlTests(TestCase):
    def test_root_redirects_to_named_login_route(self):
        response = Client().get("/")

        self.assertRedirects(
            response,
            reverse("accounts:login"),
            fetch_redirect_response=False,
        )
