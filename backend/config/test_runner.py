"""Lanceur de tests : tout appel réseau sortant fait échouer le test (règle « Tests sans appel
externe »). Chaque client d'API tierce (Stripe, SumUp, Google, Microsoft, IGN, storage…) doit être
remplacé par un double. La base PostgreSQL passe par libpq (code C) et n'est pas concernée."""
import socket

from django.test.runner import DiscoverRunner


class AppelReseauInterdit(RuntimeError):
    pass


def _refus(*args, **kwargs):
    raise AppelReseauInterdit('Appel réseau sortant pendant un test : remplacez ce client par un double.')


class SansReseauRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._connect = socket.socket.connect
        self._connect_ex = socket.socket.connect_ex
        self._create = socket.create_connection
        self._getaddrinfo = socket.getaddrinfo
        socket.socket.connect = _refus
        socket.socket.connect_ex = _refus
        socket.create_connection = _refus
        socket.getaddrinfo = _refus

    def teardown_test_environment(self, **kwargs):
        socket.socket.connect = self._connect
        socket.socket.connect_ex = self._connect_ex
        socket.create_connection = self._create
        socket.getaddrinfo = self._getaddrinfo
        super().teardown_test_environment(**kwargs)
