import unittest
from unittest.mock import patch

from app.services import secrets_store as ss


_ENV = {
    "SUPABASE_URL": "https://example.supabase.co",
    "SUPABASE_SECRET_KEY": "sb_secret_fake",
}


class TestIsConfigured(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    def test_is_configured_false_when_env_missing(self):
        self.assertFalse(ss.is_configured())

    @patch.dict("os.environ", {"SUPABASE_URL": "https://x.supabase.co"}, clear=True)
    def test_is_configured_false_when_only_url_set(self):
        self.assertFalse(ss.is_configured())

    @patch.dict("os.environ", _ENV, clear=True)
    def test_is_configured_true_when_both_set(self):
        self.assertTrue(ss.is_configured())


class TestLoadInto(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    def test_no_op_when_not_configured(self):
        sections = {"app": {"openai_api_key": "local-value"}}
        result = ss.load_into(sections)
        self.assertEqual(result, 0)
        self.assertEqual(sections["app"]["openai_api_key"], "local-value")

    @patch("app.services.secrets_store.requests.get")
    @patch.dict("os.environ", _ENV, clear=True)
    def test_overlays_matching_fields(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = [
            {"key": "app.openai_api_key", "value": "remote-key"},
            {"key": "elevenlabs.api_key", "value": "remote-el-key"},
            {"key": "app.unknown_field", "value": "ignored"},
        ]
        sections = {
            "app": {"openai_api_key": "local-key"},
            "elevenlabs": {"api_key": "local-el-key"},
        }
        result = ss.load_into(sections)
        self.assertEqual(result, 2)
        self.assertEqual(sections["app"]["openai_api_key"], "remote-key")
        self.assertEqual(sections["elevenlabs"]["api_key"], "remote-el-key")
        call_kwargs = mock_get.call_args
        self.assertIn("apikey", call_kwargs.kwargs.get("headers", {}))

    @patch("app.services.secrets_store.requests.get")
    @patch.dict("os.environ", _ENV, clear=True)
    def test_http_error_returns_zero(self, mock_get):
        mock_get.return_value.status_code = 401
        mock_get.return_value.text = "Unauthorized"
        sections = {"app": {"openai_api_key": "local-key"}}
        result = ss.load_into(sections)
        self.assertEqual(result, 0)
        self.assertEqual(sections["app"]["openai_api_key"], "local-key")

    @patch("app.services.secrets_store.requests.get")
    @patch.dict("os.environ", _ENV, clear=True)
    def test_network_error_returns_zero(self, mock_get):
        import requests as req_lib
        mock_get.side_effect = req_lib.exceptions.ConnectionError("timeout")
        sections = {"app": {"openai_api_key": "local-key"}}
        result = ss.load_into(sections)
        self.assertEqual(result, 0)


class TestSaveFrom(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    def test_no_op_when_not_configured(self):
        result = ss.save_from({"app": {"openai_api_key": "x"}})
        self.assertEqual(result, 0)

    @patch("app.services.secrets_store.requests.post")
    @patch.dict("os.environ", _ENV, clear=True)
    def test_sends_only_tracked_fields_present(self, mock_post):
        mock_post.return_value.status_code = 201
        sections = {
            "app": {
                "openai_api_key": "local-key",
                "some_untracked_field": "should not be sent",
            },
            "lmnt": {"api_key": "lmnt-key"},
        }
        result = ss.save_from(sections)
        self.assertEqual(result, 2)
        sent_body = mock_post.call_args.kwargs.get("data")
        self.assertIn("app.openai_api_key", sent_body)
        self.assertIn("lmnt.api_key", sent_body)
        self.assertNotIn("some_untracked_field", sent_body)

    @patch("app.services.secrets_store.requests.post")
    @patch.dict("os.environ", _ENV, clear=True)
    def test_http_error_returns_zero(self, mock_post):
        mock_post.return_value.status_code = 500
        mock_post.return_value.text = "boom"
        result = ss.save_from({"app": {"openai_api_key": "x"}})
        self.assertEqual(result, 0)

    @patch("app.services.secrets_store.requests.post")
    @patch.dict("os.environ", _ENV, clear=True)
    def test_network_error_returns_zero(self, mock_post):
        import requests as req_lib
        mock_post.side_effect = req_lib.exceptions.ConnectionError("timeout")
        result = ss.save_from({"app": {"openai_api_key": "x"}})
        self.assertEqual(result, 0)

    @patch("app.services.secrets_store.requests.post")
    @patch.dict("os.environ", _ENV, clear=True)
    def test_empty_sections_returns_zero_without_network_call(self, mock_post):
        result = ss.save_from({"app": {}})
        self.assertEqual(result, 0)
        mock_post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
