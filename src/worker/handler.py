"""SQS-triggered synthetic payment worker."""

import json
import logging
import os
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

aws_region = os.environ.get("AWS_REGION", "us-east-1")
dynamodb = boto3.resource("dynamodb", region_name=aws_region)
table = dynamodb.Table(os.environ.get("TABLE_NAME", "unit-test-table"))


def _process_payment(payment_id: str) -> None:
    record = table.get_item(Key={"paymentId": payment_id}, ConsistentRead=True).get("Item")
    if not record:
        raise ValueError("Payment record does not exist")

    # Duplicate SQS deliveries are expected. A completed record is a no-op.
    if record.get("status") != "PENDING":
        return

    # This is intentionally a simulator, not a payment gateway integration.
    # A real PSP call must use payment_id as the provider's idempotency key.
    processor_reference = f"SIM-{payment_id[:16]}"
    processed_at = datetime.now(timezone.utc).isoformat()
    try:
        table.update_item(
            Key={"paymentId": payment_id},
            UpdateExpression="SET #status = :succeeded, processorReference = :reference, processedAt = :processed",
            ConditionExpression="#status = :pending",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":pending": "PENDING",
                ":succeeded": "SUCCEEDED",
                ":reference": processor_reference,
                ":processed": processed_at,
            },
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            # Another concurrent delivery already advanced the payment state.
            return
        raise


def lambda_handler(event, context):
    failures = []
    for record in event.get("Records", []):
        message_id = record.get("messageId", "unknown")
        try:
            body = json.loads(record.get("body") or "{}")
            payment_id = body.get("paymentId")
            if not isinstance(payment_id, str) or not payment_id:
                raise ValueError("Message is missing paymentId")
            _process_payment(payment_id)
        except Exception:
            # Do not log message bodies or payment payloads.
            logger.exception("Payment message processing failed message_id=%s", message_id)
            failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}
