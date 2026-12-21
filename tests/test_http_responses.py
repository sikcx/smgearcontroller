import socket
import unittest
from unittest.mock import Mock, patch

from app.server import Handler


def make_handler():
    handler = Handler.__new__(Handler)
    handler.close_connection = False
    handler.send_response = Mock()
    handler.send_header = Mock()
    handler.end_headers = Mock()
    handler.wfile = Mock()
    return handler


class ResponseTests(unittest.TestCase):
    def test_disconnected_client_during_body_write(self):
        for error in (BrokenPipeError, ConnectionResetError):
            with self.subTest(error=error):
                handler = make_handler()
                handler.wfile.write.side_effect = error()
                handler.send_json({"state": "online"})
                self.assertTrue(handler.close_connection)

    def test_disconnected_client_during_headers(self):
        handler = make_handler()
        handler.end_headers.side_effect = BrokenPipeError()
        handler.send_json({"state": "online"})
        self.assertTrue(handler.close_connection)
        handler.wfile.write.assert_not_called()

    def test_closed_socket_during_response(self):
        sender, peer = socket.socketpair()
        try:
            try:
                sender.send(b"x")
            except PermissionError:
                self.skipTest("Socket writes are blocked in this environment")
            peer.close()
            handler = Handler.__new__(Handler)
            handler.wfile = sender.makefile("wb", buffering=0)
            handler.request_version = "HTTP/1.0"
            handler.requestline = "GET /api/status HTTP/1.0"
            handler.command = "GET"
            handler.close_connection = False
            handler.send_json({"state": "online"})
            self.assertTrue(handler.close_connection)
        finally:
            if "handler" in locals():
                handler.wfile.close()
            peer.close()
            sender.close()

    def test_unrelated_write_errors_propagate(self):
        handler = make_handler()
        handler.wfile.write.side_effect = ValueError("invalid response stream")
        with self.assertRaisesRegex(ValueError, "invalid response stream"):
            handler.send_json({})

    def test_serialization_errors_propagate(self):
        handler = make_handler()
        with self.assertRaises(TypeError):
            handler.send_json({"invalid": object()})
        handler.send_response.assert_not_called()

    def test_normal_response_preserves_headers_and_body(self):
        handler = make_handler()
        handler.send_json({"ok": True}, 201)
        handler.send_response.assert_called_once_with(201)
        handler.send_header.assert_any_call("Cache-Control", "no-store")
        handler.wfile.write.assert_called_once_with(b'{"ok": true}')
        self.assertFalse(handler.close_connection)

    def test_error_response_handles_disconnect(self):
        handler = make_handler()
        with patch("http.server.BaseHTTPRequestHandler.send_error", side_effect=ConnectionResetError):
            handler.send_error(404)
        self.assertTrue(handler.close_connection)
