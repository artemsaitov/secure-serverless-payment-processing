import json
from decimal import Decimal

import pytest
from botocore.exceptions import ClientError

from src.api import handler


class FakeTable:
    def __init__(self):
        self.items = {}
        self.fail_put_if_exists = True

    def put_item(self, Item, ConditionExpression):
        key = Item["paymentId"]
        if key in self.items and self.fail_put_if_exists:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.items[key] = Item

    def get_item(self, Key, ConsistentRead=False):
        item = self.items.get(Key["paymentId"])
        return {"Item": item} if item else {}


class FakeSqs:
    def __init__(self):
        self.messages = []

    def send_message(self, **kwargs):
        self.messages.append(kwargs)


@pytest.fixture(autouse=True)
def fake_aws(monkeypatch):
    table = FakeTable()
    sqs = FakeSqs()
    monkeypatch.setattr(handler, "table", table)
    monkeypatch.setattr(handler, "sqs", sqs)
    monkeypatch.setattr(handler, "queue_url", "https://sqs.example.test/queue")
    return table, sqs


def make_event(body=None, key="portfolio-key-0001"):
    return {
        "headers": {"idempotency-key": key},
        "requestContext": {"http": {"method": "POST"}, "authorizer": {"jwt": {"claims": {"sub": "test-customer"}}}},
        "body": json.dumps(body or {"orderId": "order-123", "amountMinor": 1250, "currency": "USD"}),
    }


def test_accepts_valid_request_and_queues_only_payment_id(fake_aws):
    table, sqs = fake_aws
    result = handler.lambda_handler(make_event(), None)
    payload = json.loads(result["body"])

    assert result["statusCode"] == 202
    assert payload["status"] == "PENDING"
    assert payload["paymentId"] in table.items
    assert json.loads(sqs.messages[0]["MessageBody"]) == {"paymentId": payload["paymentId"]}


def test_same_idempotency_key_and_payload_returns_same_payment(fake_aws):
    _, sqs = fake_aws
    first = handler.lambda_handler(make_event(), None)
    second = handler.lambda_handler(make_event(), None)

    assert json.loads(first["body"])["paymentId"] == json.loads(second["body"])["paymentId"]
    assert len(sqs.messages) == 2  # Worker-side conditional update makes redelivery safe.


def test_reusing_idempotency_key_with_different_payload_returns_conflict(fake_aws):
    _, sqs = fake_aws
    handler.lambda_handler(make_event(), None)
    result = handler.lambda_handler(
        make_event({"orderId": "order-456", "amountMinor": 1250, "currency": "USD"}), None
    )

    assert result["statusCode"] == 409
    assert len(sqs.messages) == 1


def test_rejects_cardholder_fields(fake_aws):
    result = handler.lambda_handler(
        make_event({"orderId": "order-123", "amountMinor": 1250, "currency": "USD", "cardNumber": "4111111111111111"}),
        None,
    )
    assert result["statusCode"] == 400


def test_requires_idempotency_key(fake_aws):
    event = make_event()
    event["headers"] = {}
    assert handler.lambda_handler(event, None)["statusCode"] == 400


def test_get_payment_is_scoped_to_authenticated_customer(fake_aws):
    table, _ = fake_aws
    created = handler.lambda_handler(make_event(), None)
    payment_id = json.loads(created["body"])["paymentId"]
    event = {
        "requestContext": {"http": {"method": "GET"}, "authorizer": {"jwt": {"claims": {"sub": "test-customer"}}}},
        "pathParameters": {"paymentId": payment_id},
    }
    result = handler.lambda_handler(event, None)
    assert result["statusCode"] == 200
    assert json.loads(result["body"])["paymentId"] == payment_id


def test_get_payment_does_not_disclose_another_customer_record(fake_aws):
    _, _ = fake_aws
    created = handler.lambda_handler(make_event(), None)
    payment_id = json.loads(created["body"])["paymentId"]
    event = {
        "requestContext": {"http": {"method": "GET"}, "authorizer": {"jwt": {"claims": {"sub": "different-customer"}}}},
        "pathParameters": {"paymentId": payment_id},
    }
    assert handler.lambda_handler(event, None)["statusCode"] == 404


def test_get_payment_serializes_dynamodb_decimal(fake_aws):
    table, _ = fake_aws

    created = handler.lambda_handler(make_event(), None)
    payment_id = json.loads(created["body"])["paymentId"]

    # Simulate numeric attributes returned by real DynamoDB.
    table.items[payment_id]["amountMinor"] = Decimal("1250")
    table.items[payment_id]["status"] = "SUCCEEDED"

    event = {
        "requestContext": {
            "http": {"method": "GET"},
            "authorizer": {
                "jwt": {
                    "claims": {"sub": "test-customer"}
                }
            },
        },
        "pathParameters": {
            "paymentId": payment_id
        },
    }

    result = handler.lambda_handler(event, None)
    payload = json.loads(result["body"])

    assert result["statusCode"] == 200
    assert payload["paymentId"] == payment_id
    assert payload["status"] == "SUCCEEDED"
    assert payload["amountMinor"] == 1250
    assert type(payload["amountMinor"]) is int
    assert payload["currency"] == "USD"

