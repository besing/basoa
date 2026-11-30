from django.test import SimpleTestCase


class ProcessHealthTests(SimpleTestCase):
    # SimpleTestCase forbids database access, including middleware/session SQL.
    def test_process_health_never_uses_database(self):
        for _ in range(5):
            response = self.client.get('/process-health/')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'process': 'ready'})
            self.assertNotIn('sessionid', response.cookies)
            self.assertEqual(response['Cache-Control'], 'no-store')
