from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from data_automation_agent import web

client = TestClient(web.app)


def test_web_demo_returns_dataset_and_trace():
    assert client.get("/").status_code == 200
    assert client.get("/assets/workspace.js").status_code == 200

    result = client.post("/api/demo")
    assert result.status_code == 200
    payload = result.json()
    assert list(payload["created"]) == ["inventory-demo"]
    assert len(payload["created"]["inventory-demo"]) == 3
    assert [tool["name"] for tool in payload["tools"]] == [
        "save_dataset",
        "read_dataset",
        "profile_dataset",
    ]


def test_live_run_reads_browser_snapshot(monkeypatch):
    def model(messages):
        previous = messages[-1]
        if isinstance(previous, ToolMessage):
            assert '"stock": 12' in previous.content
            return AIMessage(content="There are 12 in stock.")
        return AIMessage(
            content="",
            tool_calls=[
                {"name": "read_dataset", "args": {"name": "inventory"}, "id": "read-inventory"}
            ],
        )

    def live_model(api_key):
        assert api_key == "fake-key"
        return RunnableLambda(model)

    monkeypatch.setattr(web, "_live_model", live_model)

    result = client.post(
        "/api/run",
        headers={"Authorization": "Bearer fake-key"},
        json={"prompt": "Read inventory.", "datasets": {"inventory": [{"stock": 12}]}},
    )

    assert result.status_code == 200
    assert result.json() == {
        "response": "There are 12 in stock.",
        "tools": [{"name": "read_dataset", "status": "success"}],
        "created": {},
    }


def test_live_run_requires_key_and_rejects_invalid_dataset(monkeypatch):
    assert client.post("/api/run", json={"prompt": "List my datasets."}).status_code == 401

    monkeypatch.setattr(web, "_live_model", lambda _: None)
    result = client.post(
        "/api/run",
        headers={"Authorization": "Bearer fake-key"},
        json={"prompt": "List my datasets.", "datasets": {"../invalid": [{"stock": 12}]}},
    )

    assert result.status_code == 422
    assert "dataset name" in result.json()["detail"]
