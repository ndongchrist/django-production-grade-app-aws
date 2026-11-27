from django.test import SimpleTestCase


class AppTests(SimpleTestCase):
    def test_page_accueil(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Déployé avec GitHub Actions")

    def test_health(self):
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
