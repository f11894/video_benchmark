"""Create metric graphs from video_benchmark CSV files."""

from __future__ import annotations

import argparse
import csv
import logging
import re
from dataclasses import dataclass
from itertools import cycle
from pathlib import Path
from typing import Iterable

import matplotlib.pyplot as plt
import numpy as np
from adjustText import adjust_text
from matplotlib.ticker import ScalarFormatter

LOGGER = logging.getLogger(__name__)

MARKERS = (
    "o", "v", "^", "<", ">", "s", "D", "d", "p", "*", "h", "H",
    "+", "x", "|", "_", ".", ",", "8", "1", "2", "3", "4",
)

# These columns describe the encoded file or command, rather than a metric.
NON_METRIC_COLUMNS = {"Filename", "bitrate", "bpp", "CommandLine"}
BIT_DEPTH_SUFFIX = re.compile(r"^(?P<name>.+)_\((?P<bit_depth>[^()]*)\)$")


@dataclass(frozen=True)
class CsvData:
    """CSV content and metadata loaded once from disk."""

    path: Path
    bit_depth: str
    codec_name: str
    headers: tuple[str, ...]
    rows: tuple[dict[str, str], ...]

    @property
    def metrics(self) -> tuple[str, ...]:
        return tuple(
            column for column in self.headers
            if column not in NON_METRIC_COLUMNS
        )


def parse_csv_name(path: Path, dataset_name: str) -> tuple[str, str]:
    """Return (codec name, bit depth) from a benchmark CSV filename."""
    match = BIT_DEPTH_SUFFIX.match(path.stem)
    if match:
        file_prefix = match.group("name")
        bit_depth = match.group("bit_depth")
    else:
        file_prefix = path.stem
        bit_depth = "Unspecified"

    dataset_prefix = f"{dataset_name}_"
    codec_name = (
        file_prefix[len(dataset_prefix):]
        if file_prefix.startswith(dataset_prefix)
        else file_prefix
    )
    return codec_name or path.stem, bit_depth


def load_csv(path: Path, dataset_name: str) -> CsvData | None:
    """Read one CSV file and retain its header and rows for all plots."""
    codec_name, bit_depth = parse_csv_name(path, dataset_name)

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            if not reader.fieldnames:
                LOGGER.warning("Skipping CSV with no header: %s", path.name)
                return None

            headers = tuple(header.strip() for header in reader.fieldnames)
            if "bitrate" not in headers:
                LOGGER.warning(
                    "Skipping CSV without a bitrate column: %s", path.name
                )
                return None

            rows = tuple(
                {
                    (key.strip() if key else ""): (value.strip() if value else "")
                    for key, value in row.items()
                    if key is not None
                }
                for row in reader
                if row and any(
                    value and value.strip() for value in row.values() if value
                )
            )
    except (OSError, UnicodeError, csv.Error) as error:
        LOGGER.warning("Could not read %s: %s", path.name, error)
        return None

    return CsvData(path, bit_depth, codec_name, headers, rows)


def numeric_points(data: CsvData, metric: str) -> tuple[np.ndarray, np.ndarray]:
    """Extract finite bitrate/metric pairs, ignoring missing or invalid cells."""
    points: list[tuple[float, float]] = []
    for row in data.rows:
        try:
            bitrate = float(row["bitrate"])
            value = float(row[metric])
        except (KeyError, TypeError, ValueError):
            continue

        if np.isfinite(bitrate) and np.isfinite(value):
            points.append((bitrate, value))

    if not points:
        return np.array([], dtype=float), np.array([], dtype=float)

    values = np.asarray(points, dtype=float)
    return values[:, 0], values[:, 1]


def metric_label(metric: str) -> str:
    if metric in {"PSNR_Y", "PSNR_Average"}:
        return f"{metric} (dB)"
    if metric == "Sec":
        return "Elapsed Time (sec)"
    return metric


def output_path(
    directory: Path,
    dataset_name: str,
    metric: str,
    bit_depth: str,
    *,
    logarithmic: bool = False,
) -> Path:
    suffix = "_log_Graph.png" if logarithmic else "_Graph.png"
    return directory / f"{dataset_name}_{metric}({bit_depth}){suffix}"


def plot_metric(
    datasets: Iterable[CsvData],
    metric: str,
    bit_depth: str,
    dataset_name: str,
    output_directory: Path,
) -> None:
    """Create the standard graph (and log/linear pair for fps and Sec)."""
    fig, ax = plt.subplots(figsize=(12, 8))
    annotation_x: list[float] = []
    annotation_y: list[float] = []
    has_data = False

    for data, marker in zip(datasets, cycle(MARKERS)):
        x_values, y_values = numeric_points(data, metric)
        if not x_values.size:
            continue

        ax.plot(x_values, y_values, label=data.codec_name, marker=marker)
        has_data = True
        if metric in {"fps", "Sec"}:
            annotation_x.extend(x_values.tolist())
            annotation_y.extend(y_values.tolist())

    if not has_data:
        plt.close(fig)
        return

    ax.set_title(dataset_name)
    ax.set_xlabel("bitrate (kbps)")
    ax.set_ylabel(metric_label(metric))
    ax.grid(True, linestyle="dashed")

    if metric in {"fps", "Sec"}:
        ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left", borderaxespad=0)
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(ScalarFormatter())

        annotations = [
            ax.text(x, y, f"{y:.3f}", ha="center", va="center")
            for x, y in zip(annotation_x, annotation_y)
            if y > 0
        ]
        if annotations:
            adjust_text(
                annotations,
                ax=ax,
                arrowprops={"arrowstyle": "->", "color": "red"},
            )

        fig.savefig(
            output_path(
                output_directory, dataset_name, metric, bit_depth,
                logarithmic=True,
            ),
            bbox_inches="tight",
        )
        ax.set_yscale("linear")
    else:
        ax.legend(loc="lower right")

    fig.savefig(
        output_path(output_directory, dataset_name, metric, bit_depth),
        bbox_inches="tight",
    )
    plt.close(fig)


def create_plots(input_directory: Path) -> None:
    """Load each benchmark CSV once and plot every metric found in its header."""
    input_directory = input_directory.expanduser().resolve()
    if not input_directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {input_directory}")

    dataset_name = input_directory.name.removesuffix("_benchmark_log")
    csv_files = sorted(input_directory.glob("*.csv"))
    if not csv_files:
        LOGGER.warning("No CSV files found in %s", input_directory)
        return

    # Each file is parsed exactly once. All subsequent plotting uses cached rows.
    datasets = [
        data for path in csv_files
        if (data := load_csv(path, dataset_name)) is not None
    ]
    if not datasets:
        LOGGER.warning("No usable CSV files found in %s", input_directory)
        return

    bit_depths = dict.fromkeys(data.bit_depth for data in datasets)
    for bit_depth in bit_depths:
        depth_datasets = [
            data for data in datasets if data.bit_depth == bit_depth
        ]
        metrics = dict.fromkeys(
            metric for data in depth_datasets for metric in data.metrics
        )
        for metric in metrics:
            plot_metric(
                (data for data in depth_datasets if metric in data.metrics),
                metric,
                bit_depth,
                dataset_name,
                input_directory,
            )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create metric graphs from video_benchmark CSV files."
    )
    parser.add_argument(
        "input_directory",
        type=Path,
        help="Path to the *_benchmark_log directory",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        create_plots(args.input_directory)
    except (NotADirectoryError, PermissionError) as error:
        LOGGER.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
