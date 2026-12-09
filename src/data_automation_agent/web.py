"""Run the agent on temporary JSON files seeded by the browser."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_openai import ChatOpenAI
from langgraph.errors import GraphRecursionError
from openai import OpenAIError
from pydantic import BaseModel, Field

from data_automation_agent.agent import build_agent
from data_automation_agent.demo import DEMO_PROMPT, demo_model
from data_automation_agent.storage import DatasetError, JsonDatasetStore, Record
from data_automation_agent.tools import make_tools

ASSETS = Path(__file__).with_name("web_assets")
MAX_BROWSER_DATASETS = 8
WEB_GRAPH_STEPS = 12
MODEL_TIME_BUDGET_SECONDS = 50

app = FastAPI(
    title="Data Automation Agent",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")


class RunRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=3000)
    datasets: dict[str, list[Record]] = Field(default_factory=dict, max_length=MAX_BROWSER_DATASETS)


class ToolResult(BaseModel):
    name: str
    status: Literal["success", "error"]


class RunResult(BaseModel):
    response: str
    tools: list[ToolResult]
    created: dict[str, list[Record]]


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, __: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": "The request contains invalid dataset or prompt fields."}, 422)


@app.get("/", response_class=FileResponse)
def index() -> FileResponse:
    return FileResponse(ASSETS / "index.html")


@app.post("/api/demo", response_model=RunResult)
def demo() -> RunResult:
    return _run(DEMO_PROMPT, {}, RunnableLambda(demo_model))


@app.post("/api/run", response_model=RunResult)
def run(
    request: RunRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> RunResult:
    scheme, _, api_key = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not api_key.strip() or len(api_key) > 512:
        raise HTTPException(401, "Enter your OpenAI API key to run a live request.")
    prompt = request.prompt.strip()
    if not prompt:
        raise HTTPException(422, "Enter a prompt to run.")

    try:
        return _run(prompt, request.datasets, _live_model(api_key.strip()))
    except OpenAIError as error:
        if getattr(error, "status_code", None) in (401, 403):
            raise HTTPException(
                401, "OpenAI rejected this API key or denied model access."
            ) from error
        if getattr(error, "status_code", None) == 429:
            raise HTTPException(
                429, "OpenAI reached a rate limit or the key has no available quota."
            ) from error
        raise HTTPException(502, "OpenAI could not complete the request. Try again.") from error


def _live_model(api_key: str) -> ChatOpenAI:
    return ChatOpenAI(
        api_key=api_key,
        base_url="https://api.openai.com/v1",
        model="gpt-4.1-mini",
        timeout=MODEL_TIME_BUDGET_SECONDS,
        max_retries=0,
    )


def _run(
    prompt: str,
    datasets: dict[str, list[Record]],
    model: ChatOpenAI | Runnable[list[BaseMessage], AIMessage],
) -> RunResult:
    with TemporaryDirectory(prefix="data-agent-") as directory:
        store = JsonDatasetStore(Path(directory))
        try:
            for name, records in datasets.items():
                store.save(name, records)
        except DatasetError as error:
            raise HTTPException(422, str(error)) from error

        dataset_tools = make_tools(store)
        if isinstance(model, ChatOpenAI):
            bound_model = model.bind_tools(dataset_tools, parallel_tool_calls=False)
            deadline = monotonic() + MODEL_TIME_BUDGET_SECONDS

            def invoke_live(messages: list[BaseMessage]) -> AIMessage:
                remaining = deadline - monotonic()
                if remaining < 1:
                    raise HTTPException(504, "The workflow timed out. Try a smaller request.")
                return bound_model.invoke(messages, timeout=remaining)

            model = RunnableLambda(invoke_live)
        graph = build_agent(model, dataset_tools)
        try:
            messages = graph.invoke(
                {"messages": [HumanMessage(content=prompt)]},
                config={"recursion_limit": WEB_GRAPH_STEPS},
            )["messages"]
        except GraphRecursionError as error:
            raise HTTPException(
                422, "The workflow reached its step limit. Try a smaller request."
            ) from error

        names = store.names()
        if len(names) > MAX_BROWSER_DATASETS:
            raise HTTPException(422, "This workspace can hold up to eight datasets.")
        response = messages[-1].text.strip()
        if not response:
            raise HTTPException(502, "The agent did not return a text response.")

        return RunResult(
            response=response,
            tools=[
                ToolResult(name=message.name or "tool", status=message.status)
                for message in messages
                if isinstance(message, ToolMessage)
            ],
            created={name: store.read(name) for name in names if name not in datasets},
        )
