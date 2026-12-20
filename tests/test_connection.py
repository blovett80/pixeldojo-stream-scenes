import os
import unittest
from unittest.mock import patch

import scenes


class ConnectionTests(unittest.TestCase):
    @patch.dict(os.environ, {"OBS_WEBSOCKET_PASSWORD": "local-test"})
    @patch("obsws_python.ReqClient")
    def test_authentication_is_required(self, req):
        req.return_value.base_client.server_hello = {"d": {}}
        with self.assertRaises(scenes.UsageError):
            scenes.connect(4455)
        req.return_value.disconnect.assert_called_once()

    @patch.dict(os.environ, {"OBS_WEBSOCKET_PASSWORD": "local-test"})
    @patch("obsws_python.ReqClient")
    def test_only_connects_to_loopback(self, req):
        req.return_value.base_client.server_hello = {"d": {"authentication": {}}}
        self.assertIs(scenes.connect(14455), req.return_value)
        req.assert_called_once_with(
            host="127.0.0.1", port=14455, password="local-test", timeout=10
        )

    @patch.dict(os.environ, {}, clear=True)
    @patch("obsws_python.ReqClient")
    def test_no_connection_without_password(self, req):
        with self.assertRaises(scenes.UsageError):
            scenes.connect(4455)
        req.assert_not_called()
