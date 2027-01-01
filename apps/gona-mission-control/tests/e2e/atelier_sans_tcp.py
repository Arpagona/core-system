"""Rejouer les tests Atelier sur des paires anonymes, sans port ni service distant."""
import http.client
import http.server
import itertools
import os
import threading
import unittest
from unittest.mock import patch


class Pipe:
    """Transport HTTP de test sur deux tubes anonymes locaux."""

    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer

    def sendall(self, data):
        view = memoryview(data)
        while view:
            view = view[os.write(self.writer, view):]

    def makefile(self, mode, buffering=-1):
        return os.fdopen(os.dup(self.reader), mode, buffering)

    def close(self):
        if self.reader is not None:
            os.close(self.reader)
            os.close(self.writer)
            self.reader = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Banc:
    ports = itertools.count(10001)
    servers = {}

    def __init__(self, address, handler):
        assert address == ('127.0.0.1', 0)
        self.server_port = next(self.ports)
        self.server_address = ('127.0.0.1', self.server_port)
        self.servers[self.server_address] = self
        self.handler = handler
        self.stop = threading.Event()

    def serve_forever(self):
        self.stop.wait()

    def shutdown(self):
        self.stop.set()

    def server_close(self):
        self.servers.pop(self.server_address, None)

    def serve(self, sock):
        with sock:
            self.handler(sock, self.server_address, self)


def connect(client):
    server = Banc.servers.get((client.host, client.port))
    if not server:
        raise ConnectionRefusedError('Hors banc')
    a, b = os.pipe()
    c, d = os.pipe()
    client.sock, peer = Pipe(a, d), Pipe(c, b)
    threading.Thread(target=server.serve, args=(peer,), daemon=True).start()


if __name__ == '__main__':
    with patch.object(http.server, 'ThreadingHTTPServer', Banc), patch.object(http.client.HTTPConnection, 'connect', connect):
        suite = unittest.defaultTestLoader.discover('tests', pattern='test_atelier*.py')
        result = unittest.TextTestRunner().run(suite)
        raise SystemExit(not result.wasSuccessful())
