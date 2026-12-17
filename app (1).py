"""
RedirectUrl Lambda function
GET /{short_code}  ->  HTTP 301 redirect to the original long URL

Looks up the short code in DynamoDB, increments the click counter,
and returns a 301 redirect. Returns 404 if the code is unknown.
"""

import json
import os

import boto3
from botocore.exceptions import ClientError

TABLE_NAME = os.environ.get("TABLE_NAME", "UrlMappings")

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)


def increment_clicks(short_code):
    """Atomically increment the click counter for analytics."""
    try:
        table.update_item(
            Key={"short_code": short_code},
            UpdateExpression="ADD clicks :inc",
            ExpressionAttributeValues={":inc": 1},
        )
    except ClientError as e:
        # Click counting is best-effort; never block the redirect on it.
        print(f"Failed to increment clicks: {e}")


def lambda_handler(event, context):
    """
    API Gateway Lambda Proxy handler for GET /{short_code}.
    """
    try:
        # --- Extract short code from path parameter ---
        short_code = (event.get("pathParameters") or {}).get("short_code", "").strip()

        if not short_code:
            return _redirect_response(400, "https://example.com/error?reason=missing_code")

        # --- Look up the long URL ---
        try:
            result = table.get_item(Key={"short_code": short_code})
        except ClientError as e:
            print(f"DynamoDB ClientError: {e}")
            return _json_response(500, {"error": "Internal server error"})

        item = result.get("Item")
        if not item:
            return _json_response(404, {"error": f"Short code '{short_code}' not found"})

        long_url = item["long_url"]

        # --- Increment click counter (best-effort) ---
        increment_clicks(short_code)

        # --- Return 301 redirect ---
        return _redirect_response(301, long_url)

    except Exception as e:
        print(f"Unexpected error: {e}")
        return _json_response(500, {"error": "Internal server error"})


def _redirect_response(status_code, location):
    """Build an HTTP redirect response for API Gateway proxy integration."""
    return {
        "statusCode": status_code,
        "headers": {"Location": location},
        "body": "",
    }


def _json_response(status_code, body):
    """Build a JSON error response with CORS headers."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps(body),
    }
