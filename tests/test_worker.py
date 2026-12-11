from botocore.exceptions import ClientError

from src.worker import handler


class FakeTable:
    def __init__(self, status="PENDING"):
        self.item = {"paymentId": "abc123456789", "status": status}
        self.updates = 0

    def get_item(self, Key, ConsistentRead=False):
        return {"Item": self.item}

    def update_item(self, **kwargs):
        if self.item["status"] != "PENDING":
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
        self.item["status"] = "SUCCEEDED"
        self.item["processorReference"] = "SIM-abc123456789"
        self.updates += 1


def test_worker_marks_pending_payment_succeeded(monkeypatch):
    table = FakeTable()
    monkeypatch.setattr(handler, "table", table)
    result = handler.lambda_handler(
        {"Records": [{"messageId": "msg-1", "body": '{"paymentId":"abc123456789"}'}]}, None
    )
    assert result == {"batchItemFailures": []}
    assert table.item["status"] == "SUCCEEDED"
    assert table.updates == 1


def test_worker_skips_already_processed_payment(monkeypatch):
    table = FakeTable(status="SUCCEEDED")
    monkeypatch.setattr(handler, "table", table)
    result = handler.lambda_handler(
        {"Records": [{"messageId": "msg-1", "body": '{"paymentId":"abc123456789"}'}]}, None
    )
    assert result == {"batchItemFailures": []}
    assert table.updates == 0


def test_worker_returns_partial_batch_failure_for_bad_message(monkeypatch):
    monkeypatch.setattr(handler, "table", FakeTable())
    result = handler.lambda_handler(
        {"Records": [{"messageId": "msg-bad", "body": '{"notPaymentId":"x"}'}]}, None
    )
    assert result == {"batchItemFailures": [{"itemIdentifier": "msg-bad"}]}
