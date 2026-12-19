"""DynamoDB single-table storage. Payloads are JSON strings (no Decimal juggling)."""

from __future__ import annotations

import json
import os
import time

import boto3

_table = None


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["DATA_TABLE"])
    return _table


def get(pk: str, sk: str = "ITEM") -> dict | None:
    item = table().get_item(Key={"pk": pk, "sk": sk}).get("Item")
    return json.loads(item["payload"]) if item else None


def get_raw(pk: str, sk: str = "ITEM") -> dict | None:
    return table().get_item(Key={"pk": pk, "sk": sk}).get("Item")


def put(pk: str, payload: dict, sk: str = "ITEM", ttl_days: int | None = None, **extra) -> None:
    item = {"pk": pk, "sk": sk, "payload": json.dumps(payload, ensure_ascii=False), **extra}
    if ttl_days:
        item["expires_at"] = int(time.time()) + ttl_days * 86400
    table().put_item(Item=item)


def delete(pk: str, sk: str = "ITEM") -> None:
    table().delete_item(Key={"pk": pk, "sk": sk})


def query(pk: str, index: str | None = None, key: str = "pk", limit: int = 500) -> list[dict]:
    """All items with partition key `pk` (on the table or a GSI), newest sort key first."""
    from boto3.dynamodb.conditions import Key

    kwargs = {"KeyConditionExpression": Key(key).eq(pk), "ScanIndexForward": False}
    if index:
        kwargs["IndexName"] = index
    items: list[dict] = []
    while True:
        page = table().query(**kwargs)
        items.extend(page.get("Items", []))
        if "LastEvaluatedKey" not in page or len(items) >= limit:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return items[:limit]
