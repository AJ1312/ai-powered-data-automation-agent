"""LangChain tools for dataset creation, retrieval, and inspection."""

from typing import Annotated

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from data_automation_agent.storage import JsonDatasetStore, JsonScalar, Record


class RecordFilter(BaseModel):
    field: str = Field(description="Exact top-level field name.")
    equals: JsonScalar = Field(
        description="Exact JSON scalar to match. A missing field is skipped."
    )


Offset = Annotated[int, Field(ge=0)]
RecordLimit = Annotated[int, Field(ge=1, le=25)]
NameLimit = Annotated[int, Field(ge=1, le=100)]


def make_tools(store: JsonDatasetStore) -> list[BaseTool]:
    @tool
    def save_dataset(name: str, records: list[Record]) -> dict:
        """Save 1–250 JSON objects as a new dataset. Use a short lowercase slug for the name."""
        count = store.save(name, records)
        return {"name": name, "saved_records": count}

    @tool
    def list_datasets(offset: Offset = 0, limit: NameLimit = 25) -> dict:
        """List saved dataset names in alphabetical order, with optional pagination."""
        names = store.names()
        return {
            "names": names[offset : offset + limit],
            "total": len(names),
            "next_offset": _next_offset(offset, limit, len(names)),
        }

    @tool
    def read_dataset(
        name: str,
        offset: Offset = 0,
        limit: RecordLimit = 10,
        match: RecordFilter | None = None,
    ) -> dict:
        """Return one page of records, optionally filtered by exact equality on one field."""
        records = store.read(name)
        if match is not None:
            records = [
                record
                for record in records
                if match.field in record and _same_scalar(record[match.field], match.equals)
            ]
        return {
            "name": name,
            "records": records[offset : offset + limit],
            "total": len(records),
            "next_offset": _next_offset(offset, limit, len(records)),
        }

    @tool
    def profile_dataset(name: str) -> dict:
        """Count all records and report how many records contain each top-level field."""
        records = store.read(name)
        field_counts: dict[str, int] = {}
        for record in records:
            for field in record:
                field_counts[field] = field_counts.get(field, 0) + 1
        return {
            "name": name,
            "total": len(records),
            "field_counts": dict(sorted(field_counts.items())),
        }

    return [save_dataset, list_datasets, read_dataset, profile_dataset]


def _same_scalar(left: object, right: JsonScalar) -> bool:
    # JSON numbers can be compared across integer and float representations.
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right
    return type(left) is type(right) and left == right


def _next_offset(offset: int, limit: int, total: int) -> int | None:
    next_offset = offset + limit
    return next_offset if next_offset < total else None
