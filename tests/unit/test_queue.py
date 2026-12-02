import json
from types import SimpleNamespace

from pulseops_shared.queueing import InMemoryQueue, SqsQueue, ensure_sqs_queue


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_publish_receive_delete():
    q = InMemoryQueue()
    q.publish({"incident_id": "1"})
    (msg,) = q.receive()
    assert msg.body == {"incident_id": "1"} and msg.receive_count == 1
    assert q.receive() == []  # invisible while "in flight"
    q.delete(msg)
    assert q.depth() == 0


def test_unacked_message_is_redelivered_after_visibility_timeout():
    clock = Clock()
    q = InMemoryQueue(visibility_timeout=30, clock=clock)
    q.publish({"x": 1})
    q.receive()
    clock.t = 31
    (again,) = q.receive()
    assert again.receive_count == 2


def test_message_goes_to_dlq_after_max_receives():
    clock = Clock()
    q = InMemoryQueue(max_receive=3, visibility_timeout=10, clock=clock)
    q.publish({"x": 1})
    for _ in range(3):
        assert len(q.receive()) == 1
        clock.t += 11
    assert q.receive() == []
    assert len(q.dlq) == 1 and q.depth() == 0


def test_nack_delays_redelivery():
    clock = Clock()
    q = InMemoryQueue(visibility_timeout=100, clock=clock)
    q.publish({"x": 1})
    (msg,) = q.receive()
    q.nack(msg, 5)
    clock.t = 4
    assert q.receive() == []
    clock.t = 6
    assert len(q.receive()) == 1


class StubSqs:
    def __init__(self):
        self.calls = []

    def send_message(self, **kw):
        self.calls.append(("send", kw))

    def receive_message(self, **kw):
        self.calls.append(("receive", kw))
        return {
            "Messages": [
                {
                    "MessageId": "m1",
                    "ReceiptHandle": "r1",
                    "Body": json.dumps({"incident_id": "abc"}),
                    "Attributes": {"ApproximateReceiveCount": "2"},
                },
                {"MessageId": "m2", "ReceiptHandle": "r2", "Body": "not json"},
            ]
        }

    def delete_message(self, **kw):
        self.calls.append(("delete", kw))

    def change_message_visibility(self, **kw):
        self.calls.append(("visibility", kw))

    def create_queue(self, **kw):
        self.calls.append(("create", kw))
        return {"QueueUrl": f"http://q/{kw['QueueName']}"}

    def get_queue_attributes(self, **kw):
        return {"Attributes": {"QueueArn": "arn:aws:sqs:r:1:dlq"}}


def test_sqs_queue_maps_calls_and_handles_poison_body():
    client = StubSqs()
    q = SqsQueue(client, "http://q/main")
    q.publish({"incident_id": "abc"})
    good, poison = q.receive()
    assert good.body == {"incident_id": "abc"} and good.receive_count == 2
    assert poison.body == {"_raw": "not json"}
    q.delete(good)
    q.nack(good, 12.7)
    kinds = [c[0] for c in client.calls]
    assert kinds == ["send", "receive", "delete", "visibility"]
    assert client.calls[-1][1]["VisibilityTimeout"] == 12


def test_ensure_queue_configures_dead_letter_redrive():
    client = StubSqs()
    url = ensure_sqs_queue(client, "main", "dlq", max_receive=3)
    assert url == "http://q/main"
    main_create = client.calls[-1][1]
    redrive = json.loads(main_create["Attributes"]["RedrivePolicy"])
    assert redrive == {"deadLetterTargetArn": "arn:aws:sqs:r:1:dlq", "maxReceiveCount": 3}


def test_unused_import_guard():
    assert SimpleNamespace  # keeps the import used if the stub changes
