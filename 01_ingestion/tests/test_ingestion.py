import json
from unittest.mock import MagicMock, patch

import pytest

from src.ingestion import TPCHIngestion
from src.publisher import PubSubPublisher


@pytest.fixture
def fake_client():
    with patch("src.publisher.pubsub_v1.PublisherClient") as client_cls:
        client = client_cls.return_value
        client.topic_path.side_effect = lambda project, topic: f"projects/{project}/topics/{topic}"
        client.publish.return_value = MagicMock()
        yield client


def test_topic_path_uses_table_and_target(config, fake_client):
    publisher = PubSubPublisher(config)

    assert (
        publisher.get_topic_path("customer")
        == "projects/test-project/topics/ingestion-tpch-customer-test"
    )


def test_publish_batch_publishes_every_message(config, fake_client):
    publisher = PubSubPublisher(config)
    messages = [f"message-{i}".encode() for i in range(250)]

    count = publisher.publish_batch("region", iter(messages))

    assert count == 250
    assert fake_client.publish.call_count == 250
    topic, body = fake_client.publish.call_args_list[0].args
    assert topic.endswith("ingestion-tpch-region-test")
    assert body == b"message-0"
    assert fake_client.publish.call_args_list[0].kwargs == {"table_name": "region"}


def test_run_single_table_publishes_valid_json(config, fake_client):
    ingestion = TPCHIngestion(config)

    count = ingestion.run_single_table("region")

    assert count == 5
    bodies = [call.args[1] for call in fake_client.publish.call_args_list]
    names = {json.loads(b)["data"]["r_name"] for b in bodies}
    assert names == {"AFRICA", "AMERICA", "ASIA", "EUROPE", "MIDDLE EAST"}


def test_run_single_table_rejects_unknown_table(config, fake_client):
    ingestion = TPCHIngestion(config)

    with pytest.raises(ValueError, match="not found"):
        ingestion.run_single_table("does_not_exist")

    fake_client.publish.assert_not_called()
