"""Create per-dataset average CSV files from video_benchmark logs."""

from __future__ import annotations

import argparse
import csv
import logging
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

LOGGER = logging.getLogger(__name__)

NON_NUMERIC_COLUMNS = {"Filename", "CommandLine"}
BIT_DEPTHS = {"8bit", "10bit", "Unspecified"}


@dataclass(frozen=True)
class BenchmarkCsv:
    """A benchmark CSV and the data parsed from it."""

    path: Path
    output_key: str
    headers: tuple[str, ...]
    rows: tuple[dict[str, str], ...]


def read_benchmark_csv(path: Path, video_name: str) -> BenchmarkCsv | None:
    """Read a source CSV and identify its codec/bit-depth output key."""
    prefix = f"{video_name}_"
    if not path.stem.startswith(prefix):
        LOGGER.warning("Skipping unexpected CSV filename: %s", path)
        return None

    output_key = path.stem[len(prefix):]
    if not output_key:
        LOGGER.warning("Could not determine codec name from %s", path)
        return None

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if not reader.fieldnames:
                LOGGER.warning("Skipping CSV without a header: %s", path)
                return None

            headers = tuple(header.strip() for header in reader.fieldnames)
            if len(set(headers)) != len(headers):
                LOGGER.warning("Skipping CSV with duplicate headers: %s", path)
                return None

            rows = tuple(
                {
                    (key.strip() if key else ""): (value.strip() if value else "")
                    for key, value in row.items()
                    if key is not None
                }
                for row in reader
                if row and any(value and value.strip() for value in row.values() if value)
            )
    except (OSError, UnicodeError, csv.Error) as error:
        LOGGER.warning("Could not read %s: %s", path, error)
        return None

    return BenchmarkCsv(path, output_key, headers, rows)


def ordered_union(sequences: Iterable[Iterable[str]]) -> list[str]:
    """Return unique values in the order they are first encountered."""
    result: list[str] = []
    seen: set[str] = set()
    for sequence in sequences:
        for value in sequence:
            if value not in seen:
                seen.add(value)
                result.append(value)
    return result


def average_rows(
    sources: list[BenchmarkCsv],
    headers: list[str],
) -> list[dict[str, str]]:
    """Average numeric columns by row position, aligning columns by name."""
    row_count = max((len(source.rows) for source in sources), default=0)
    numeric_columns = [
        header for header in headers if header not in NON_NUMERIC_COLUMNS
    ]
    averaged: list[dict[str, str]] = []

    for row_index in range(row_count):
        output_row = {header: "" for header in headers}
        for column in numeric_columns:
            values: list[float] = []
            for source in sources:
                if row_index >= len(source.rows):
                    continue
                raw_value = source.rows[row_index].get(column, "")
                if not raw_value:
                    continue
                try:
                    value = float(raw_value)
                except ValueError:
                    LOGGER.warning(
                        "Ignoring non-numeric value %r in %s (%s, row %d)",
                        raw_value, source.path, column, row_index + 2,
                    )
                    continue
                if math.isfinite(value):
                    values.append(value)

            if values:
                output_row[column] = format(sum(values) / len(values), ".12g")

        averaged.append(output_row)

    return averaged


def discover_sources(dataset_directory: Path) -> dict[str, list[BenchmarkCsv]]:
    """Collect CSVs from each immediate *_benchmark_log child directory."""
    grouped: dict[str, list[BenchmarkCsv]] = defaultdict(list)
    log_directories = sorted(
        path for path in dataset_directory.iterdir()
        if path.is_dir() and path.name.endswith("_benchmark_log")
    )

    for log_directory in log_directories:
        video_name = log_directory.name.removesuffix("_benchmark_log")
        for csv_path in sorted(log_directory.glob("*.csv")):
            source = read_benchmark_csv(csv_path, video_name)
            if source is not None:
                grouped[source.output_key].append(source)

    return grouped


def create_average_csvs(dataset_directory: Path) -> list[Path]:
    """Create one averaged CSV per codec/configuration/bit-depth group."""
    dataset_directory = dataset_directory.expanduser().resolve()
    if not dataset_directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {dataset_directory}")

    dataset_name = dataset_directory.name
    output_directory = dataset_directory / f"{dataset_name}_benchmark_log"
    output_directory.mkdir(parents=True, exist_ok=True)

    groups = discover_sources(dataset_directory)
    if not groups:
        LOGGER.warning(
            "No benchmark CSV files found in child *_benchmark_log directories."
        )
        return []

    created_files: list[Path] = []
    for output_key, sources in sorted(groups.items()):
        headers = ordered_union(source.headers for source in sources)
        if "bitrate" not in headers:
            LOGGER.warning("Skipping %s: no bitrate column", output_key)
            continue

        rows = average_rows(sources, headers)
        output_path = output_directory / f"{dataset_name}_{output_key}.csv"

        with output_path.open("w", encoding="utf-8", newline="") as destination:
            writer = csv.DictWriter(
                destination,
                fieldnames=headers,
                lineterminator="\n",
                extrasaction="ignore",
            )
            writer.writeheader()
            writer.writerows(rows)

        created_files.append(output_path)
        LOGGER.info(
            "Created %s (averaged %d source CSV files)",
            output_path,
            len(sources),
        )

    return created_files


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Average video_benchmark CSV results from the per-video "
            "*_benchmark_log directories in a dataset directory."
        )
    )
    parser.add_argument(
        "dataset_directory",
        type=Path,
        help="Dataset directory containing per-video benchmark log folders",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        create_average_csvs(args.dataset_directory)
    except (NotADirectoryError, PermissionError, OSError) as error:
        LOGGER.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
