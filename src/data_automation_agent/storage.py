"""Local JSON storage with atomic, create-only writes."""

import json
import os
import re
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, NoReturn

MAX_RECORDS = 250
MAX_DATASET_BYTES = 256 * 1024

Record = dict[str, Any]
JsonScalar = str | int | float | bool | None
_DATASET_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class DatasetError(ValueError):
    """An error the agent can explain to the user."""


class JsonDatasetStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _path(self, name: str) -> Path:
        if not _DATASET_NAME.fullmatch(name):
            raise DatasetError(
                "Use a dataset name of 1–64 lowercase letters, digits, underscores, or "
                "hyphens, starting with a letter or digit."
            )
        return self.directory / f"{name}.json"

    def save(self, name: str, records: list[Record]) -> int:
        path = self._path(name)
        _validate_records(records)
        try:
            payload = (
                json.dumps(records, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as error:
            raise DatasetError("Records must contain valid JSON values.") from error

        if len(payload) > MAX_DATASET_BYTES:
            raise DatasetError("A dataset may be at most 256 KiB.")

        # Publish a fully written file without overwriting an existing dataset.
        temporary_path = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                dir=self.directory, prefix=".dataset-", suffix=".tmp", delete=False
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(payload)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.link(temporary_path, path)
        except FileExistsError as error:
            raise DatasetError(f"Dataset '{name}' already exists. Choose a new name.") from error
        except OSError as error:
            raise DatasetError(f"Could not save dataset '{name}'.") from error
        finally:
            if temporary_path is not None:
                with suppress(OSError):
                    temporary_path.unlink(missing_ok=True)

        return len(records)

    def read(self, name: str) -> list[Record]:
        path = self._path(name)
        try:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise DatasetError(f"Dataset '{name}' must be a regular JSON file.")
            with path.open("rb") as dataset:
                payload = dataset.read(MAX_DATASET_BYTES + 1)
        except FileNotFoundError as error:
            raise DatasetError(f"Dataset '{name}' was not found.") from error
        except OSError as error:
            raise DatasetError(f"Could not read dataset '{name}'.") from error

        if len(payload) > MAX_DATASET_BYTES:
            raise DatasetError(f"Dataset '{name}' exceeds 256 KiB.")
        try:
            records = json.loads(payload.decode("utf-8"), parse_constant=_reject_constant)
            _validate_records(records)
        except (ValueError, RecursionError) as error:
            raise DatasetError(
                f"Dataset '{name}' does not contain a valid JSON record array."
            ) from error
        return records

    def names(self) -> list[str]:
        try:
            return sorted(
                path.stem
                for path in self.directory.iterdir()
                if path.suffix == ".json"
                and _DATASET_NAME.fullmatch(path.stem)
                and not path.is_symlink()
                and path.is_file()
            )
        except FileNotFoundError:
            return []
        except OSError as error:
            raise DatasetError("Could not list datasets.") from error


def _validate_records(records: Any) -> None:
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS:
        raise DatasetError(f"Provide between 1 and {MAX_RECORDS} records.")
    if not all(isinstance(record, dict) for record in records):
        raise DatasetError("Every record must be a JSON object.")


def _reject_constant(value: str) -> NoReturn:
    raise ValueError(f"Invalid JSON constant: {value}")
