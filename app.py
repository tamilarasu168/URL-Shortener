"""
CreateShortUrl Lambda function
POST /shorten  ->  {"long_url": "https://example.com/very/long/path"}

Generates a unique 6-character base62 short code, stores the mapping
in DynamoDB with a conditional put (prevents collisions), and returns
the short URL.
"""

import json
import os
import random
import string
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

TABLE_NAME = os.environ.get("TABLE_NAME", "UrlMappings")
DOMAIN = os.environ.get("DOMAIN", "")  # e.g. https://abc123.execute-api.us-east-1.amazonaws.com/Prod

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)

ALPHABET = string.ascii_letters + string.digits  # base62: a-z A-Z 0-9
CODE_LENGTH = 6
MAX_RETRIES = 5


def generate_short_code():
    """Generate a random 6-character base62 short code."""
    return "".join(random.choices(ALPHABET, k=CODE_LENGTH))


def is_valid_url(url):
    """Basic URL validation: must start with http:// or https://."""
    if not isinstance(url, str):
        return False
    url = url.strip()
    return url.startswith("http://") or url.startswith("https://")


def store_mapping(short_code, long_url):
    """
    Store short_code -> long_url in DynamoDB.
    Uses ConditionExpression to fail if the short_code already exists (collision).
    Returns True on success, False on collision.
    """
    try:
        table.put_item(
            Item={
                "short_code": short_code,
                "long_url": long_url.strip(),
                "clicks": 0,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            ConditionExpression="attribute_not_exists(short_code)",
        )
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False  # collision -> caller retries with a new code
        raise


def lambda_handler(event, context):
    """
    API Gateway Lambda Proxy handler.
    """
    status_code = 200
    try:
        # --- Parse request body ---
        body = json.loads(event.get("body") or "{}")
        long_url = body.get("long_url", "").strip()

        if not is_valid_url(long_url):
            status_code = 400
            return _response(status_code, {"error": "Invalid URL. Must start with http:// or https://"})

        # --- Generate unique short code (retry on collision) ---
        for _ in range(MAX_RETRIES):
            code = generate_short_code()
            if store_mapping(code, long_url):
                short_url = f"{DOMAIN.rstrip('/')}/{code}" if DOMAIN else code
                status_code = 201
                return _response(status_code, {"short_url": short_url, "short_code": code, "long_url": long_url})

        status_code = 500
        return _response(status_code, {"error": "Could not generate a unique code. Please retry."})

    except json.JSONDecodeError:
        status_code = 400
        return _response(status_code, {"error": "Request body must be valid JSON"})
    except ClientError as e:
        print(f"DynamoDB ClientError: {e}")
        status_code = 500
        return _response(status_code, {"error": "Internal server error"})
    except Exception as e:
        print(f"Unexpected error: {e}")
        status_code = 500
        return _response(status_code, {"error": "Internal server error"})


def _response(status_code, body):
    """Build an API Gateway proxy response with CORS headers."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps(body),
    }
