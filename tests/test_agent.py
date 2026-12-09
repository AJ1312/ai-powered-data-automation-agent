import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from data_automation_agent.agent import MAX_GRAPH_STEPS, build_agent
from data_automation_agent.demo import DEMO_PROMPT, demo_model
from data_automation_agent.storage import DatasetError, JsonDatasetStore
from data_automation_agent.tools import make_tools


def test_graph_saves_reads_and_profiles_across_tool_turns(tmp_path):
    store = JsonDatasetStore(tmp_path)
    graph = build_agent(RunnableLambda(demo_model), make_tools(store))

    messages = graph.invoke(
        {"messages": [HumanMessage(content=DEMO_PROMPT)]},
        config={"recursion_limit": MAX_GRAPH_STEPS},
    )["messages"]

    results = [message for message in messages if isinstance(message, ToolMessage)]
    assert [result.name for result in results] == [
        "save_dataset",
        "read_dataset",
        "profile_dataset",
    ]
    assert [row["sku"] for row in json.loads(results[1].content)["records"]] == [
        "DEMO-001",
        "DEMO-003",
    ]
    assert "Saved 3 records" in messages[-1].text
    assert JsonDatasetStore(tmp_path).read("inventory-demo")[2]["stock"] == 0


def test_filter_distinguishes_boolean_zero_null_and_missing(tmp_path):
    store = JsonDatasetStore(tmp_path)
    store.save("mixed", [{"stock": False}, {"stock": 0}, {"stock": 0.0}, {"stock": None}, {}])
    read = next(tool for tool in make_tools(store) if tool.name == "read_dataset")

    first = read.invoke({"name": "mixed", "match": {"field": "stock", "equals": 0}, "limit": 1})
    assert first["total"] == 2
    assert first["records"] == [{"stock": 0}]
    assert first["next_offset"] == 1

    second = read.invoke(
        {"name": "mixed", "match": {"field": "stock", "equals": 0}, "offset": 1, "limit": 1}
    )
    assert type(second["records"][0]["stock"]) is float
    assert second["next_offset"] is None

    nulls = read.invoke({"name": "mixed", "match": {"field": "stock", "equals": None}})
    assert nulls["records"] == [{"stock": None}]


def test_concurrent_writes_keep_the_winning_dataset(tmp_path):
    store = JsonDatasetStore(tmp_path)

    def save(value):
        try:
            store.save("shared", [{"value": value}])
        except DatasetError:
            return None
        return value

    with ThreadPoolExecutor(max_workers=8) as executor:
        writes = list(executor.map(save, range(8)))

    winners = [value for value in writes if value is not None]
    assert len(winners) == 1
    assert store.read("shared") == [{"value": winners[0]}]
    assert [path.name for path in tmp_path.iterdir()] == ["shared.json"]


@pytest.mark.parametrize("name", ["../outside", "/tmp/outside", "nested/file", "UPPER"])
def test_rejects_invalid_dataset_names(tmp_path, name):
    store = JsonDatasetStore(tmp_path)

    with pytest.raises(DatasetError, match="dataset name"):
        store.save(name, [{"value": 1}])

    assert store.names() == []


def test_missing_and_malformed_datasets(tmp_path):
    store = JsonDatasetStore(tmp_path)

    with pytest.raises(DatasetError, match="not found"):
        store.read("missing")

    (tmp_path / "invalid.json").write_text('[{"value": NaN}]', encoding="utf-8")
    with pytest.raises(DatasetError, match="valid JSON"):
        store.read("invalid")
