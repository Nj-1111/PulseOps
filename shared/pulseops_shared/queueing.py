"""Queue abstraction: SQS (ElasticMQ locally, real SQS on AWS) or an in-memory fake for tests.

SQS semantics that matter and are mirrored by InMemoryQueue:
- at-least-once delivery: a message is only gone after delete()
- a received message is invisible for the visibility timeout, then redelivered
- after `max_receive` failed receives it is moved to the dead-letter queue (DLQ)
"""

import json
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class Message:
    id: str
    body: dict
    receipt: str
    receive_count: int = 1


class Queue(Protocol):
    def publish(self, body: dict) -> None: ...
    def receive(self, max_messages: int = 1, wait_s: int = 10) -> list[Message]: ...
    def delete(self, msg: Message) -> None: ...
    def nack(self, msg: Message, delay_s: float) -> None: ...


class InMemoryQueue:
    def __init__(
        self,
        max_receive: int = 3,
        visibility_timeout: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._items: list[dict] = []
        self.dlq: list[dict] = []
        self._max_receive = max_receive
        self._visibility_timeout = visibility_timeout
        self._clock = clock

    def publish(self, body: dict) -> None:
        item = {"id": uuid.uuid4().hex, "body": body, "count": 0, "visible_at": 0.0}
        self._items.append(item)

    def receive(self, max_messages: int = 1, wait_s: int = 0) -> list[Message]:
        now = self._clock()
        out: list[Message] = []
        for item in list(self._items):
            if len(out) >= max_messages:
                break
            if item["visible_at"] > now:
                continue
            if item["count"] >= self._max_receive:  # failed too many times -> DLQ
                self._items.remove(item)
                self.dlq.append(item)
                continue
            item["count"] += 1
            item["visible_at"] = now + self._visibility_timeout
            out.append(Message(item["id"], item["body"], item["id"], item["count"]))
        return out

    def delete(self, msg: Message) -> None:
        self._items = [i for i in self._items if i["id"] != msg.receipt]

    def nack(self, msg: Message, delay_s: float) -> None:
        for item in self._items:
            if item["id"] == msg.receipt:
                item["visible_at"] = self._clock() + delay_s

    def depth(self) -> int:
        return len(self._items)


class SqsQueue:
    def __init__(self, client: Any, queue_url: str):
        self._c = client
        self._url = queue_url

    def publish(self, body: dict) -> None:
        self._c.send_message(QueueUrl=self._url, MessageBody=json.dumps(body))

    def receive(self, max_messages: int = 1, wait_s: int = 10) -> list[Message]:
        resp = self._c.receive_message(
            QueueUrl=self._url,
            MaxNumberOfMessages=max_messages,
            WaitTimeSeconds=wait_s,
            AttributeNames=["ApproximateReceiveCount"],
        )
        out = []
        for m in resp.get("Messages", []):
            try:
                body = json.loads(m["Body"])
            except ValueError:
                body = {"_raw": m["Body"]}  # poison message: the worker will reject it -> DLQ
            count = int(m.get("Attributes", {}).get("ApproximateReceiveCount", 1))
            out.append(Message(m["MessageId"], body, m["ReceiptHandle"], count))
        return out

    def delete(self, msg: Message) -> None:
        self._c.delete_message(QueueUrl=self._url, ReceiptHandle=msg.receipt)

    def nack(self, msg: Message, delay_s: float) -> None:
        self._c.change_message_visibility(
            QueueUrl=self._url, ReceiptHandle=msg.receipt, VisibilityTimeout=int(delay_s)
        )


def ensure_sqs_queue(
    client: Any,
    name: str,
    dlq_name: str,
    max_receive: int = 3,
    visibility_timeout: int = 60,
) -> str:
    """Create the main queue + DLQ (redrive policy). Terraform does this on AWS."""
    dlq_url = client.create_queue(QueueName=dlq_name)["QueueUrl"]
    dlq_arn = client.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])[
        "Attributes"
    ]["QueueArn"]
    redrive = {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": max_receive}
    return client.create_queue(
        QueueName=name,
        Attributes={
            "VisibilityTimeout": str(visibility_timeout),
            "RedrivePolicy": json.dumps(redrive),
        },
    )["QueueUrl"]


def build_queue_from_env() -> Queue:
    """QUEUE_BACKEND=sqs (default) | memory.

    Local defaults point at ElasticMQ (http://localhost:9324). On AWS set SQS_ENDPOINT_URL to an
    empty string and use a normal IAM role instead of keys.
    """
    if os.getenv("QUEUE_BACKEND", "sqs") == "memory":
        return InMemoryQueue()

    import boto3

    endpoint = os.getenv("SQS_ENDPOINT_URL", "http://localhost:9324") or None
    kwargs: dict[str, Any] = {"region_name": os.getenv("AWS_DEFAULT_REGION", "us-east-1")}
    if endpoint:
        kwargs.update(
            endpoint_url=endpoint,
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "local"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "local"),
        )
    client = boto3.client("sqs", **kwargs)
    url = ensure_sqs_queue(
        client,
        os.getenv("SQS_QUEUE_NAME", "pulseops-incidents"),
        os.getenv("SQS_DLQ_NAME", "pulseops-incidents-dlq"),
    )
    return SqsQueue(client, url)
