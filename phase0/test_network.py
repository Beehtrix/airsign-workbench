"""Broker regression tests. Use phase0.network for the real CLI experiment."""

import http.client
import socket
import unittest
from pathlib import Path
from unittest.mock import patch

from . import combined, network
from .net_launcher import permitted
from .provider import provider


class NetworkTests(unittest.TestCase):
    def test_tcp_modes(self):
        for flags in (
            0,
            socket.SOCK_NONBLOCK,
            socket.SOCK_CLOEXEC,
            socket.SOCK_CLOEXEC | socket.SOCK_NONBLOCK,
        ):
            self.assertTrue(
                permitted(
                    socket.AF_INET, socket.SOCK_STREAM | flags, socket.IPPROTO_TCP
                )
            )

    def test_socket_scope(self):
        for family, kind, protocol in [
            (socket.AF_INET6, socket.SOCK_STREAM, 0),
            (socket.AF_UNIX, socket.SOCK_STREAM, 0),
            (socket.AF_INET, socket.SOCK_DGRAM, 0),
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_UDP),
        ]:
            self.assertFalse(permitted(family, kind, protocol))

    def test_fixture_endpoint(self):
        self.assertEqual(network.endpoint("http://127.0.0.1:1234"), 1234)
        for url in (
            "1",
            "http://localhost:1",
            "http://127.0.0.1:0",
            "http://127.0.0.1:65536",
            "http://127.0.0.1:1/path",
        ):
            with self.assertRaises(ValueError):
                network.endpoint(url)

    def test_launch_checks(self):
        for port in (-1, 0, True, 65536, "80"):
            with self.assertRaises(ValueError):
                network.launch([], port)

    def test_supervisor_precedes_cli(self):
        with patch.object(combined.shutil, "which", return_value="/bin/claude"):
            base = combined.command(
                Path("/original"), Path("/work"), "http://127.0.0.1:4444", False
            )
        args = network.launch(base, 5678)
        after = args[args.index("--") + 1 :]
        self.assertEqual(after[2:4], ["/net_launcher.py", "5678"])
        self.assertEqual(after[4:], base[base.index("--") + 1 :])

    def test_quiet_listener_detects_traffic(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            with (
                socket.create_connection(listener.getsockname(), timeout=1),
                self.assertRaises(RuntimeError),
            ):
                network.assert_quiet(listener)

    def test_wrong_host_path_and_duplicate_host(self):
        denials = []
        with provider(Path("/synthetic"), "combined", denials=denials) as (url, calls):
            host = url.split("//")[1]
            for path, hosts in [
                ("/v1/messages", ["other.invalid"]),
                ("/other", [host]),
                ("/v1/messages", [host, host]),
            ]:
                conn = http.client.HTTPConnection(host, timeout=2)
                try:
                    conn.putrequest("POST", path, skip_host=True)
                    for name in hosts:
                        conn.putheader("Host", name)
                    conn.endheaders()
                    self.assertEqual(conn.getresponse().status, 403)
                finally:
                    conn.close()
            self.assertEqual(len(denials), 3)
            self.assertFalse(calls)

    def test_failure_never_retries_unfiltered(self):
        with (
            patch.object(combined, "execute") as execute,
            patch.object(combined, "promote") as publish,
            self.assertRaises(RuntimeError),
        ):
            combined.trial(False, True, transport=lambda *_: self.fail_closed())
        execute.assert_not_called()
        publish.assert_not_called()

    @staticmethod
    def fail_closed():
        raise RuntimeError("Simulated supervisor failure")
