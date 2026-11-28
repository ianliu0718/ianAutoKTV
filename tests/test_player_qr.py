import unittest
from unittest.mock import patch

import main


class PlayerQrRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = main.app.test_client()

    @patch.object(main, 'IANAUTOKTV_CLOUD_MODE', False)
    def test_lan_player_qr_uses_remote_page_url(self):
        response = self.client.get('/player', base_url='https://192.168.0.68:5000')
        html = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn('text: "https://192.168.0.68:5000/remote"', html)
        self.assertNotIn('text: ""', html)
        self.assertIn('id="remote-qr-label">掃描加入遙控器', html)
        response.close()

    @patch.object(main, 'IANAUTOKTV_CLOUD_MODE', True)
    def test_cloud_player_qr_uses_room_join_url(self):
        with self.client.session_transaction() as session:
            session['room_code'] = '1234'

        response = self.client.get('/player')
        html = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn('text: "http://localhost/join/1234"', html)
        self.assertIn('id="remote-qr-label">房號 1234<br>掃描加入遙控器', html)
        response.close()
