"""Explicit web hosting configuration and shared workspace authentication."""

import base64
import hashlib
import os
import secrets
from urllib.parse import urlsplit


class WebAccess:
    def __init__(self, environ=None):
        env = os.environ if environ is None else environ
        self.bind = env.get('PIN_STUDIO_BIND', '127.0.0.1')
        self.public_url = (env.get('PIN_STUDIO_PUBLIC_URL') or
                           env.get('RENDER_EXTERNAL_URL', '')).rstrip('/')
        password = env.get('PIN_STUDIO_PASSWORD', '')
        username = env.get('PIN_STUDIO_USERNAME', 'studio')
        remote = self.bind not in ('127.0.0.1', '::1', 'localhost') or bool(self.public_url)
        if remote and not self.public_url:
            raise ValueError('Web hosting requires PIN_STUDIO_PUBLIC_URL (the HTTPS address).')
        if self.public_url:
            parsed = urlsplit(self.public_url)
            if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or
                    parsed.password or parsed.path or parsed.query or parsed.fragment):
                raise ValueError('PIN_STUDIO_PUBLIC_URL must be an HTTPS address without a path.')
            # Validate the port now, before accepting any requests.
            parsed.port
        if remote and len(password) < 16:
            raise ValueError('Web hosting requires PIN_STUDIO_PASSWORD with at least 16 characters.')
        if not username or ':' in username:
            raise ValueError('PIN_STUDIO_USERNAME must be nonempty and cannot contain a colon.')
        self.username = username
        self.required = bool(password)
        self._credential_digest = hashlib.sha256(f'{username}:{password}'.encode()).digest()

    def allows_host(self, host, port):
        allowed = {f'localhost:{port}', f'127.0.0.1:{port}'}
        if self.public_url:
            allowed.add(urlsplit(self.public_url).netloc.lower())
        return (host or '').lower() in allowed

    def authenticated(self, authorization):
        if not self.required:
            return True
        try:
            scheme, encoded = (authorization or '').split(' ', 1)
            if scheme.lower() != 'basic' or len(encoded) > 8192:
                return False
            credentials = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            return False
        return secrets.compare_digest(hashlib.sha256(credentials).digest(), self._credential_digest)
