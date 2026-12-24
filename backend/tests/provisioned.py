"""Feature fixtures specify the final password. Exercise the real temporary password flow."""
from fastapi.testclient import TestClient as Client
import secrets


class TestClient(Client):
    __test__ = False

    def post(self, url, **kwargs):
        data = kwargs.get('json') or {}
        if url == '/api/admin/users':
            temporary = secrets.token_urlsafe(20)
            response = super().post(url, **dict(kwargs, json=dict(data, password=temporary)))
            if response.is_success:
                if not hasattr(self, '_pending_staff'):
                    self._pending_staff = {}
                self._pending_staff[data['email']] = (temporary, data['password'])
            return response
        if url == '/api/auth/login':
            pending = getattr(self, '_pending_staff', {})
            pair = pending.get(data.get('email'))
            if pair and data['password'] == pair[1] and (not data.get('browser') or self.base_url.scheme == 'https'):
                kwargs['json'] = dict(data, password=pair[0], new_password=pair[1])
                del pending[data['email']]
        return super().post(url, **kwargs)
