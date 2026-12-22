from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse, reverse_lazy

from django_webtest import WebTest
from maykin_2fa.test import disable_admin_mfa
from maykin_common.vcr import VCRMixin

from nrc.accounts.tests.factories import StaffUserFactory, SuperUserFactory, UserFactory


@disable_admin_mfa()
class ViewConfigTestCase(VCRMixin, WebTest):
    url = reverse_lazy("view-config")
    api_root = "http://notifications.local/api/v1/"

    def setUp(self):
        super().setUp()

        # django-solo caches the singleton (and its resolved FK) in SOLO_CACHE,
        # which is process-wide and outlives this test's DB transaction, so
        # stale, pre-mutation Service objects can leak in from earlier tests.
        cache.clear()

        # Access to view config page need to have staff=True or superadmin
        staff_user = StaffUserFactory.create()
        self.app.set_user(staff_user)

    def test_get_domain(self):
        """
        SITE_DOMAIN > django.contrib.sites
        """
        from django.contrib.sites.models import Site

        site = Site.objects.get_current()
        site.domain = "testserver.nl"
        site.save()

        with self.subTest("domain_from_DJANGO_SITES"):
            with override_settings(SITE_DOMAIN=""):
                response = self.app.get(self.url)
                self.assertEqual(response.status_code, 200)
                rows = response.html.findAll("tr")
                self.assertTrue("testserver.nl" in rows[1].text)

        with self.subTest("domain_from_SITE_DOMAIN"):
            with override_settings(SITE_DOMAIN="site.nl"):
                response = self.app.get(self.url)
                self.assertEqual(response.status_code, 200)
                rows = response.html.findAll("tr")
                self.assertTrue("site.nl" in rows[1].text)


@disable_admin_mfa()
class ViewConfigPageAccessTestCase(WebTest):
    url = reverse_lazy("view-config")

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.staff_user = StaffUserFactory.create()
        cls.superadmin_user = SuperUserFactory.create()
        cls.normal_user = UserFactory()

    def test_accessing_view_config_page_requires_staff_login(self):
        with self.subTest(
            "Test view config page cannot be access if has no logged in user."
        ):
            response = self.client.get(self.url)
            self.assertRedirects(
                response,
                f"{reverse('admin:login')}?next={self.url}",
                fetch_redirect_response=False,
            )
        with self.subTest("View config page cannot be access if user staff=False."):
            self.client.force_login(self.normal_user)
            response = self.client.get(self.url)
            self.assertRedirects(
                response,
                f"{reverse('admin:login')}?next={self.url}",
                fetch_redirect_response=False,
            )

        with self.subTest("Test view config page can be access if user staff=True."):
            self.client.force_login(self.staff_user)
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, "view_config.html")

        with self.subTest(
            "Test view config page can be access if user superuser=True."
        ):
            self.client.force_login(self.superadmin_user)
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, "view_config.html")

    def test_homepage_view_config_button_required_staff_login(self):
        with self.subTest(
            "Test homepage view config button redirects to admin login if staff=False"
        ):
            self.app.set_user(self.normal_user)
            response = self.app.get(reverse("home"))
            self.assertEqual(response.status_code, 200)
            response = response.click(href=reverse("view-config"))
            self.assertRedirects(
                response,  # pyright: ignore[reportArgumentType]
                f"{reverse('admin:login')}?next={self.url}",
                fetch_redirect_response=False,
            )

        with self.subTest(
            "Test homepage view config button redirects to config view page if staff=True"
        ):
            self.app.set_user(self.staff_user)
            response = self.app.get(reverse("home"))
            response = response.click(href=reverse("view-config"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.request.path, reverse("view-config"))

        with self.subTest(
            "Test homepage view config button redirects to config view page if superuser=True"
        ):
            self.app.set_user(self.superadmin_user)
            response = self.app.get(reverse("home"))
            response = response.click(href=reverse("view-config"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.request.path, reverse("view-config"))
