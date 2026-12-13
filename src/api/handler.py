"""HTTP API handler for the synthetic payment-processing portfolio project."""

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

aws_region = os.environ.get("AWS_REGION", "us-east-1")
dynamodb = boto3.resource("dynamodb", region_name=aws_region)
sqs = boto3.client("sqs", region_name=aws_region)
table = dynamodb.Table(os.environ.get("TABLE_NAME", "unit-test-table"))
queue_url = os.environ.get("QUEUE_URL", "https://sqs.example.test/unit-test-queue")

_ALLOWED_FIELDS = {"orderId", "amountMinor", "currency"}
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def _response(status_code: int, payload: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(payload),
    }


def _request_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _payment_id(subject: str, idempotency_key: str) -> str:
    scoped_key = f"{subject}:{idempotency_key}"
    return hashlib.sha256(scoped_key.encode("utf-8")).hexdigest()


def lambda_handler(event, context):
    """Accept an order reference and queue a synthetic payment request.

    Cardholder data is deliberately not accepted by this demo endpoint.
    """
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        return _response(401, {"message": "Authentication is required."})

    method = event.get("requestContext", {}).get("http", {}).get("method", "POST")
    if method == "GET":
        payment_id = (event.get("pathParameters") or {}).get("paymentId", "")
        if not re.fullmatch(r"[a-f0-9]{64}", payment_id):
            return _response(404, {"message": "Payment not found."})
        record = table.get_item(Key={"paymentId": payment_id}, ConsistentRead=True).get("Item")
        if not record or record.get("customerId") != subject:
            return _response(404, {"message": "Payment not found."})
        result = {
            key: record[key]
            for key in ("paymentId", "status", "orderId", "amountMinor", "currency", "createdAt", "processedAt", "processorReference")
            if key in record
        }

        # DynamoDB returns numeric attributes as Decimal.
        # Payment amounts are stored as integer minor units.
        if "amountMinor" in result:
            result["amountMinor"] = int(result["amountMinor"])

        return _response(200, result)

    if method != "POST":
        return _response(405, {"message": "Method not allowed."})

    headers = event.get("headers") or {}
    idempotency_key = next(
        (value for key, value in headers.items() if key.lower() == "idempotency-key"),
        None,
    )
    if not isinstance(idempotency_key, str) or not 8 <= len(idempotency_key) <= 128:
        return _response(400, {"message": "A valid Idempotency-Key header is required."})

    try:
        body = json.loads(event.get("body") or "{}")
    except (TypeError, json.JSONDecodeError):
        return _response(400, {"message": "Request body must be valid JSON."})

    if not isinstance(body, dict) or set(body) != _ALLOWED_FIELDS:
        return _response(400, {"message": "Expected orderId, amountMinor, and currency only."})

    order_id = body.get("orderId")
    amount_minor = body.get("amountMinor")
    currency = body.get("currency")
    if not isinstance(order_id, str) or not 1 <= len(order_id) <= 100:
        return _response(400, {"message": "orderId must be a non-empty string of at most 100 characters."})
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int) or not 1 <= amount_minor <= 10_000_000:
        return _response(400, {"message": "amountMinor must be an integer between 1 and 10000000."})
    if not isinstance(currency, str) or not _CURRENCY_RE.fullmatch(currency):
        return _response(400, {"message": "currency must be a three-letter uppercase ISO currency code."})

    clean_payload = {"orderId": order_id, "amountMinor": amount_minor, "currency": currency}
    request_hash = _request_hash(clean_payload)
    payment_id = _payment_id(subject, idempotency_key)
    now = datetime.now(timezone.utc).isoformat()

    item = {
        "paymentId": payment_id,
        "customerId": subject,
        "requestHash": request_hash,
        "orderId": order_id,
        "amountMinor": amount_minor,
        "currency": currency,
        "status": "PENDING",
        "createdAt": now,
    }

    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(paymentId)")
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            logger.exception("Could not create payment record payment_id=%s", payment_id)
            return _response(503, {"message": "Payment request could not be accepted. Retry with the same Idempotency-Key."})
        existing = table.get_item(Key={"paymentId": payment_id}, ConsistentRead=True).get("Item")
        if not existing:
            return _response(503, {"message": "Payment request is being reconciled. Retry with the same Idempotency-Key."})
        if existing.get("requestHash") != request_hash:
            return _response(409, {"message": "Idempotency-Key was already used with a different request."})

    try:
        # Only the internal payment identifier is placed on the queue.
        # No cardholder data or payment credentials are accepted or enqueued.
        sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps({"paymentId": payment_id}))
    except Exception:
        logger.exception("Could not enqueue payment payment_id=%s", payment_id)
        return _response(503, {"message": "Payment request could not be queued. Retry with the same Idempotency-Key."})

    return _response(202, {"paymentId": payment_id, "status": "PENDING"})
