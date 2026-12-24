import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_messaging import app
from app import main


class PasskeyTests(unittest.TestCase):
    def test_challenge_and_session(self):
        headers = {"Origin": "https://testserver", "X-PPA-Client": "web"}
        with patch.object(main, "FRONTEND_ORIGIN", headers["Origin"]), TestClient(
                app, base_url=headers["Origin"], headers=headers) as client:
            start = "/api/auth/passkey/options"
            finish = "/api/auth/passkey/login"
            self.assertEqual(client.post(start, headers={"Origin": "https://other.example"}).status_code, 403)
            self.assertEqual(client.post("/api/security/passkeys/register", json={"password":"a"}).status_code, 401)
            options = client.post(start).json()
            self.assertEqual(options["userVerification"], "required")
            self.assertEqual(options["rpId"], "testserver")
            self.assertEqual(client.post(finish, json={"id":"unregistered"}).status_code, 400)
            self.assertIn("berakhir", client.post(finish, json={}).json()["detail"])
            self.assertEqual(client.get("/api/auth/me").status_code, 401)
            data = {"email": "admin@ppa.local", "password":"TestOnlyAdmin123!", "browser": True}
            self.assertEqual(client.post("/api/auth/login", json=data).status_code, 200)
            route = "/api/security/passkeys/register"
            self.assertEqual(client.post(route, json={"password":"wrong"}).status_code, 400)
            response = client.post(route, json={"password":data["password"]})
            self.assertEqual(response.status_code, 200, response.text)
            selection = response.json()["authenticatorSelection"]
            self.assertEqual(selection["residentKey"], "required")
            self.assertEqual(selection["userVerification"], "required")
            self.assertEqual(client.post("/api/security/passkeys/confirm", json={}).status_code, 400)

    def test_mobile_offer_bound_to_fresh_session(self):
        headers = {"Origin": "https://testserver", "X-PPA-Client": "web"}
        with patch.object(main, "FRONTEND_ORIGIN", headers["Origin"]), TestClient(
                app, base_url=headers["Origin"], headers=headers) as client:
            data = {"email":"admin@ppa.local", "password":"TestOnlyAdmin123!", "browser":True}
            login = "/api/auth/login"
            self.assertNotIn("passkey_options", client.post(login, json=data).json())
            result = client.post(login, json=dict(data, offer_passkey=True))
            options = result.json()["passkey_options"]
            self.assertEqual(options["authenticatorSelection"]["userVerification"], "required")
            self.assertEqual(options["rp"]["id"], "testserver")
            self.assertEqual(client.post(login, json=data).status_code, 200)
            confirm = client.post("/api/security/passkeys/confirm", json={})
            self.assertIn("berakhir", confirm.json()["detail"])
            self.assertEqual(client.get("/api/auth/me").status_code, 200)
