"""An offline workflow through the same graph and tools as live mode."""

import json

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

DEMO_PROMPT = (
    "Save three fictional inventory records, show the electronics, and report the dataset's fields."
)
SAMPLE_RECORDS = [
    {"sku": "DEMO-001", "category": "electronics", "stock": 12},
    {"sku": "DEMO-002", "category": "office", "stock": 6},
    {"sku": "DEMO-003", "category": "electronics", "stock": 0},
]


def demo_model(messages: list[BaseMessage]) -> AIMessage:
    results = {message.name: message for message in messages if isinstance(message, ToolMessage)}
    for result in results.values():
        if result.status == "error":
            return AIMessage(content=f"Demo stopped. {result.content}")

    if "save_dataset" not in results:
        return _call("save_dataset", {"name": "inventory-demo", "records": SAMPLE_RECORDS})
    if "read_dataset" not in results:
        return _call(
            "read_dataset",
            {"name": "inventory-demo", "match": {"field": "category", "equals": "electronics"}},
        )
    if "profile_dataset" not in results:
        return _call("profile_dataset", {"name": "inventory-demo"})

    saved = json.loads(results["save_dataset"].content)
    electronics = json.loads(results["read_dataset"].content)
    profile = json.loads(results["profile_dataset"].content)
    items = ", ".join(f"{row['sku']} ({row['stock']} in stock)" for row in electronics["records"])
    return AIMessage(
        content=(
            f"Saved {saved['saved_records']} records in {saved['name']}.\n"
            f"Electronics ({electronics['total']}): {items}.\n"
            f"Fields ({profile['total']} records): {', '.join(profile['field_counts'])}."
        )
    )


def _call(name: str, args: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"demo-{name}"}])
