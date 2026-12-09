"""Command-line entry point for the dataset agent."""

import argparse
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langgraph.errors import GraphRecursionError
from openai import OpenAIError

from data_automation_agent.agent import MAX_GRAPH_STEPS, build_agent
from data_automation_agent.demo import DEMO_PROMPT, demo_model
from data_automation_agent.storage import JsonDatasetStore
from data_automation_agent.tools import make_tools


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate and manage local JSON datasets.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Run a natural-language request using OpenAI.")
    run.add_argument("prompt", help="The request for the agent.")
    run.add_argument("--data-dir", type=Path, default=Path("data"), help="Local dataset directory.")
    run.add_argument("--show-tools", action="store_true", help="Print the tool names and status.")
    commands.add_parser("demo", help="Run an offline example with a scripted model.")
    args = parser.parse_args(argv)

    if args.command == "demo":
        with TemporaryDirectory(prefix="data-agent-") as directory:
            store = JsonDatasetStore(Path(directory))
            return _run_workflow(
                RunnableLambda(demo_model), make_tools(store), DEMO_PROMPT, show_tools=True
            )

    if not args.prompt.strip():
        run.error("provide a non-empty prompt")

    load_dotenv(Path.cwd() / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        print("Set OPENAI_API_KEY in the environment or in .env to use live mode.", file=sys.stderr)
        return 2

    tools = make_tools(JsonDatasetStore(args.data_dir))
    model = ChatOpenAI(
        model=os.getenv("OPENAI_MODEL") or "gpt-4.1-mini", timeout=45, max_retries=1
    ).bind_tools(tools, parallel_tool_calls=False)
    return _run_workflow(model, tools, args.prompt, args.show_tools)


def _run_workflow(
    model: Runnable[list[BaseMessage], AIMessage],
    tools: list[BaseTool],
    prompt: str,
    show_tools: bool,
) -> int:
    try:
        graph = build_agent(model, tools)
        messages = graph.invoke(
            {"messages": [HumanMessage(content=prompt)]},
            config={"recursion_limit": MAX_GRAPH_STEPS},
        )["messages"]
    except GraphRecursionError:
        print("The agent reached its step limit. Completed writes remain on disk.", file=sys.stderr)
        return 1
    except OpenAIError as error:
        status = getattr(error, "status_code", None)
        detail = f", HTTP {status}" if status else ""
        print(f"OpenAI request failed ({type(error).__name__}{detail}).", file=sys.stderr)
        return 1
    return _report(messages, show_tools)


def _report(messages: list[BaseMessage], show_tools: bool) -> int:
    tool_results = [message for message in messages if isinstance(message, ToolMessage)]
    if show_tools:
        for result in tool_results:
            print(f"[{result.status}] {result.name}", file=sys.stderr)
    final = messages[-1].text.strip()
    if not final:
        print("The model returned no text response.", file=sys.stderr)
        return 1
    print(final)

    return int(any(result.status == "error" for result in tool_results))
