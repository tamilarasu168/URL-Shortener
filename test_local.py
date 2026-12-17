"""
Local unit tests for both Lambda handlers with mocked DynamoDB.
Run:  python3 tests/test_local.py
"""

import json
import os
import sys
import unittest
import importlib.util
from unittest.mock import MagicMock

# Real boto3 is installed; ensure client creation won't fail on missing region.
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def load_module(name, rel_path):
    """Load a handler module by file path to avoid 'app' name collisions."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(BASE, rel_path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# Import handlers with real boto3, then swap their module-level table
# with a shared mock. (Patching sys.modules is avoided: unittest's
# patch.dict restores the whole dict on exit, which would evict
# botocore.exceptions and break ClientError class identity.)
create_app = load_module("create_app", "src/create_url/app.py")
redirect_app = load_module("redirect_app", "src/redirect/app.py")

mock_table = MagicMock()
create_app.table = mock_table
redirect_app.table = mock_table

from botocore.exceptions import ClientError  # noqa: E402  (real, shared class)


class TestCreateShortUrl(unittest.TestCase):
    def setUp(self):
        mock_table.reset_mock(return_value=True, side_effect=True)

    def test_valid_url_creates_short_code(self):
        mock_table.put_item.return_value = {"ResponseMetadata": {}}
        event = {"body": json.dumps({"long_url": "https://example.com/very/long/path"})}
        resp = create_app.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 201)
        body = json.loads(resp["body"])
        self.assertIn("short_url", body)
        self.assertEqual(len(body["short_code"]), 6)
        mock_table.put_item.assert_called_once()

    def test_invalid_url_rejected(self):
        event = {"body": json.dumps({"long_url": "ftp://not-allowed"})}
        resp = create_app.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 400)

    def test_missing_url_rejected(self):
        event = {"body": json.dumps({})}
        resp = create_app.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 400)

    def test_collision_retries_then_succeeds(self):
        # First 2 puts collide, third succeeds
        collision = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException", "Message": "exists"}}, "PutItem"
        )
        mock_table.put_item.side_effect = [collision, collision, {"ResponseMetadata": {}}]
        event = {"body": json.dumps({"long_url": "https://example.com"})}
        resp = create_app.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 201)
        self.assertEqual(mock_table.put_item.call_count, 3)

    def test_short_code_alphanumeric(self):
        mock_table.put_item.return_value = {}
        event = {"body": json.dumps({"long_url": "https://example.com"})}
        resp = create_app.lambda_handler(event, None)
        code = json.loads(resp["body"])["short_code"]
        self.assertTrue(all(c.isalnum() for c in code))

    def test_cors_header_present(self):
        mock_table.put_item.return_value = {}
        event = {"body": json.dumps({"long_url": "https://example.com"})}
        resp = create_app.lambda_handler(event, None)
        self.assertIn("Access-Control-Allow-Origin", resp["headers"])


class TestRedirectUrl(unittest.TestCase):
    def setUp(self):
        mock_table.reset_mock(return_value=True, side_effect=True)

    def test_known_code_redirects_301(self):
        mock_table.get_item.return_value = {
            "Item": {"short_code": "abc123", "long_url": "https://example.com/target"}
        }
        event = {"pathParameters": {"short_code": "abc123"}}
        resp = redirect_app.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 301)
        self.assertEqual(resp["headers"]["Location"], "https://example.com/target")

    def test_unknown_code_returns_404(self):
        mock_table.get_item.return_value = {}
        event = {"pathParameters": {"short_code": "zzzzzz"}}
        resp = redirect_app.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 404)

    def test_missing_path_param_returns_400(self):
        event = {"pathParameters": None}
        resp = redirect_app.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 400)

    def test_clicks_incremented(self):
        mock_table.get_item.return_value = {
            "Item": {"short_code": "abc123", "long_url": "https://example.com"}
        }
        event = {"pathParameters": {"short_code": "abc123"}}
        redirect_app.lambda_handler(event, None)
        mock_table.update_item.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
