
import csv
import itertools
import math
import os
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.interpolate import PchipInterpolator
from tkinterdnd2 import TkinterDnD, DND_FILES


# ============================================================
# Configuration
# ============================================================

CODECS = [
    "x264",
    "x265",
    "QSVEncC",
    "VCEEncC",
    "NVEncC",
    "FFmpeg",
    "libvpx",
    "libaom",
    "rav1e",
    "SVT-HEVC",
    "SVT-VP9",
    "SVT-AV1",
    "SVT-AV2",
    "VTM",
    "VVenC",
    "XVC",
    "AVM",
]

METRICS = [
    "PSNR_Y",
    "PSNR_Average",
    "SSIM_Y",
    "SSIM_All",
    "VMAF",
    "XPSNR_Y",
    "SSIMULACRA2",
]

BIT_DEPTH_PATTERN = re.compile(
    r"_\((?:8bit|10bit|Unspecified)\)$",
    re.IGNORECASE
)


# ============================================================
# CSV loading
# ============================================================

def read_csv_file(path):
    """Read a benchmark CSV file."""

    rows = None
    fieldnames = None

    for encoding in ("utf-8-sig", "cp932", "utf-8"):
        try:
            with open(path, "r", encoding=encoding, newline="") as f:
                reader = csv.DictReader(f)
                fieldnames = reader.fieldnames
                rows = list(reader)
            break
        except UnicodeDecodeError:
            continue

    if rows is None:
        raise ValueError(f"Unable to read CSV: {path}")

    if not fieldnames:
        raise ValueError(f"CSV header not found: {path}")

    if "bitrate" not in fieldnames:
        raise ValueError(f"'bitrate' column not found: {path}")

    available_metrics = [
        metric for metric in METRICS
        if metric in fieldnames
    ]

    data = {}

    for metric in available_metrics:
        rates = []
        qualities = []

        for row in rows:
            try:
                rate = float(row["bitrate"])
                quality = float(row[metric])

                if (
                    math.isfinite(rate)
                    and math.isfinite(quality)
                    and rate > 0
                ):
                    rates.append(rate)
                    qualities.append(quality)

            except (ValueError, TypeError, KeyError):
                continue

        data[metric] = (rates, qualities)

    return data, available_metrics


def parse_encoder(filename, video_name):
    """
    Extract encoder configuration from a CSV filename.

    Expected format:
    video_name_CODEC_configuration_(10bit).csv
    """

    base = os.path.splitext(os.path.basename(filename))[0]

    base = BIT_DEPTH_PATTERN.sub("", base)

    prefix = video_name + "_"

    if not base.startswith(prefix):
        return None

    remaining = base[len(prefix):]

    for codec in sorted(CODECS, key=len, reverse=True):
        if remaining.startswith(codec + "_"):
            return remaining

    return None


def load_dataset(root_folder):
    """Load all benchmark CSV files from the selected folder."""

    dataset = {}
    detected_metrics = set()
    warnings = []

    root_name = os.path.basename(os.path.normpath(root_folder))
    aggregate_folder = root_name + "_benchmark_log"

    for folder_name in sorted(os.listdir(root_folder)):

        folder_path = os.path.join(root_folder, folder_name)

        if not os.path.isdir(folder_path):
            continue

        if not folder_name.endswith("_benchmark_log"):
            continue

        if folder_name == aggregate_folder:
            continue

        video_name = folder_name[:-len("_benchmark_log")]

        csv_files = [
            os.path.join(folder_path, name)
            for name in os.listdir(folder_path)
            if name.lower().endswith(".csv")
        ]

        for csv_path in sorted(csv_files):

            encoder = parse_encoder(csv_path, video_name)

            if encoder is None:
                warnings.append(
                    f"Unrecognized filename: {os.path.basename(csv_path)}"
                )
                continue

            try:
                data, metrics = read_csv_file(csv_path)
            except Exception as e:
                warnings.append(
                    f"{os.path.basename(csv_path)}: {e}"
                )
                continue

            detected_metrics.update(metrics)

            dataset.setdefault(video_name, {})

            dataset[video_name][encoder] = data

    if not dataset:
        raise ValueError(
            "No benchmark CSV files were found.\n"
            "Please check the selected folder structure."
        )

    return dataset, sorted(detected_metrics), warnings


# ============================================================
# BD-Rate calculation (Gemini-compatible PCHIP method)
# ============================================================

def bd_rate_pchip(r1, q1, r2, q2):
    """
    Calculate BD-Rate of curve 2 relative to curve 1.

    - PCHIP interpolation
    - log(bitrate) vs quality
    - Duplicate quality values: keep the lowest bitrate
    - Integration over the common quality range

    Negative values indicate bitrate savings.
    """

    r1 = np.asarray(r1, dtype=float)
    r2 = np.asarray(r2, dtype=float)
    q1 = np.asarray(q1, dtype=float)
    q2 = np.asarray(q2, dtype=float)

    valid1 = (
        np.isfinite(r1)
        & np.isfinite(q1)
        & (r1 > 0)
    )

    valid2 = (
        np.isfinite(r2)
        & np.isfinite(q2)
        & (r2 > 0)
    )

    r1, q1 = r1[valid1], q1[valid1]
    r2, q2 = r2[valid2], q2[valid2]

    if len(q1) < 2 or len(q2) < 2:
        return np.nan

    # Sort by quality
    idx1 = np.argsort(q1)
    idx2 = np.argsort(q2)

    q1, r1 = q1[idx1], r1[idx1]
    q2, r2 = q2[idx2], r2[idx2]

    # Remove duplicate quality values.
    # Keep the lowest bitrate for each quality value.
    def unique_quality(q, r):
        unique_q = np.unique(q)

        unique_r = np.array([
            r[q == value].min()
            for value in unique_q
        ])

        return unique_q, unique_r

    q1, r1 = unique_quality(q1, r1)
    q2, r2 = unique_quality(q2, r2)

    if len(q1) < 2 or len(q2) < 2:
        return np.nan

    # Common quality range
    min_int = max(q1.min(), q2.min())
    max_int = min(q1.max(), q2.max())

    if min_int >= max_int:
        return np.nan

    # PCHIP interpolation
    f1 = PchipInterpolator(q1, np.log(r1))
    f2 = PchipInterpolator(q2, np.log(r2))

    int1 = f1.integrate(min_int, max_int)
    int2 = f2.integrate(min_int, max_int)

    avg_exp_diff = (
        (int2 - int1) / (max_int - min_int)
    )

    return (np.exp(avg_exp_diff) - 1.0) * 100.0


# ============================================================
# Comparison
# ============================================================

def calculate_all(dataset, metrics):
    """Calculate every directed encoder pair for every metric."""

    encoders = sorted({
        encoder
        for video_data in dataset.values()
        for encoder in video_data
    })

    # Calculate both directions for every encoder pair
    comparisons = list(itertools.permutations(encoders, 2))

    results = []

    for anchor, test in comparisons:

        for metric in metrics:

            video_results = []

            for video_name, video_data in dataset.items():

                if anchor not in video_data:
                    continue

                if test not in video_data:
                    continue

                anchor_data = video_data[anchor].get(metric)
                test_data = video_data[test].get(metric)

                if anchor_data is None or test_data is None:
                    continue

                r1, q1 = anchor_data
                r2, q2 = test_data

                value = bd_rate_pchip(r1, q1, r2, q2)

                if np.isfinite(value):
                    video_results.append(value)

            average = (
                float(np.mean(video_results))
                if video_results else np.nan
            )

            results.append({
                "Anchor": anchor,
                "Test": test,
                "Metric": metric,
                "BD-Rate (%)": average,
                "Videos": len(video_results),
            })

    return results, encoders


# ============================================================
# CSV export
# ============================================================

def export_csv(results, output_path):

    with open(
        output_path,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=[
                "Anchor",
                "Test",
                "Metric",
                "BD-Rate (%)",
                "Videos",
            ]
        )

        writer.writeheader()

        for row in results:
            output_row = row.copy()

            if not np.isfinite(row["BD-Rate (%)"]):
                output_row["BD-Rate (%)"] = ""

            writer.writerow(output_row)


# ============================================================
# PNG export
# ============================================================

def export_png(results, encoders, metrics, output_folder):
    """
    Create one comparison table per anchor encoder.

    Each image contains all other encoder configurations
    and all available quality metrics.
    """

    os.makedirs(output_folder, exist_ok=True)

    plt.rcParams["font.family"] = [
        "DejaVu Sans",
        "Meiryo",
        "Yu Gothic",
    ]

    for anchor in encoders:

        tests = [
            encoder for encoder in encoders
            if encoder != anchor
        ]

        if not tests:
            continue

        fig_width = max(12, 3.0 * (len(tests) + 1))
        fig_height = max(5, 0.75 * len(metrics) + 2.5)

        fig, ax = plt.subplots(
            figsize=(fig_width, fig_height)
        )

        fig.patch.set_facecolor("#101010")
        ax.set_facecolor("#101010")
        ax.axis("off")

        title = f"BD-Rate vs {anchor}"

        fig.suptitle(
            title,
            color="white",
            fontsize=19,
            fontweight="bold",
            x=0.03,
            y=0.96,
            ha="left",
        )

        fig.text(
            0.03,
            0.88,
            "Negative = Bitrate Savings",
            color="#66cc88",
            fontsize=11,
            ha="left",
        )

        columns = ["Quality Metric"] + tests
        table_data = []

        for metric in metrics:

            row = [metric]

            for test in tests:

                result = next(
                    (
                        item for item in results
                        if item["Anchor"] == anchor
                        and item["Test"] == test
                        and item["Metric"] == metric
                    ),
                    None
                )

                if (
                    result is None
                    or not np.isfinite(result["BD-Rate (%)"])
                ):
                    cell = "N/A"
                else:
                    value = result["BD-Rate (%)"]
                    count = result["Videos"]

                    cell = f"{value:+.2f}%\n(n={count})"

                row.append(cell)

            table_data.append(row)

        table = ax.table(
            cellText=table_data,
            colLabels=columns,
            cellLoc="center",
            colLoc="center",
            loc="center",
            bbox=[0.02, 0.03, 0.96, 0.75],
        )

        table.auto_set_font_size(False)
        table.set_fontsize(10)

        for (row, col), cell in table.get_celld().items():

            cell.set_edgecolor("#333333")
            cell.set_linewidth(0.8)

            if row == 0:
                cell.set_facecolor("#222222")
                cell.set_text_props(
                    color="white",
                    weight="bold"
                )
            elif col == 0:
                cell.set_facecolor("#181818")
                cell.set_text_props(
                    color="white",
                    weight="normal"
                )
            else:
                cell.set_facecolor("#101010")

                text_value = cell.get_text().get_text()

                if text_value == "N/A":
                    cell.set_text_props(color="#888888")
                elif text_value.startswith("-"):
                    cell.set_text_props(
                        color="#66cc88",
                        weight="bold"
                    )
                else:
                    cell.set_text_props(
                        color="#eeeeee",
                        weight="bold"
                    )

        fig.tight_layout(rect=[0, 0, 1, 0.82])

        safe_name = re.sub(
            r'[\\/:*?"<>|]',
            "_",
            anchor
        )

        output_path = os.path.join(
            output_folder,
            f"BD-Rate_{safe_name}.png"
        )

        fig.savefig(
            output_path,
            dpi=180,
            facecolor=fig.get_facecolor(),
            bbox_inches="tight"
        )

        plt.close(fig)


# ============================================================
# GUI
# ============================================================

class BDRateGUI:

    def __init__(self, root):

        self.root = root
        self.root.title("BD-Rate Calculator")
        self.root.geometry("1050x680")
        self.root.minsize(800, 500)

        self.dataset = None
        self.metrics = []
        self.results = []
        self.encoders = []
        self.root_folder = None

        self.create_widgets()

    def create_widgets(self):

        style = ttk.Style()

        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "Treeview",
            rowheight=25
        )

        style.configure(
            "Treeview.Heading",
            font=("Arial", 10, "bold")
        )

        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        title = ttk.Label(
            main,
            text="BD-Rate Calculator",
            font=("Arial", 18, "bold")
        )
        title.pack(anchor="w", pady=(0, 10))

        folder_frame = ttk.LabelFrame(
            main,
            text="Benchmark Folder",
            padding=10
        )
        folder_frame.pack(fill="x", pady=5)

        self.folder_var = tk.StringVar(
            value="Drop a folder here or click Browse..."
        )

        self.folder_label = ttk.Label(
            folder_frame,
            textvariable=self.folder_var,
            anchor="w"
        )
        self.folder_label.pack(
            side="left",
            fill="x",
            expand=True,
            padx=5
        )

        ttk.Button(
            folder_frame,
            text="Browse...",
            command=self.browse_folder
        ).pack(side="right", padx=5)

        self.folder_label.drop_target_register(DND_FILES)
        self.folder_label.dnd_bind(
            "<<Drop>>",
            self.on_drop
        )

        action_frame = ttk.Frame(main)
        action_frame.pack(fill="x", pady=10)

        ttk.Button(
            action_frame,
            text="Calculate BD-Rate",
            command=self.calculate
        ).pack(side="left", padx=3)

        ttk.Button(
            action_frame,
            text="Export CSV",
            command=self.save_csv
        ).pack(side="left", padx=3)

        ttk.Button(
            action_frame,
            text="Export PNG",
            command=self.save_png
        ).pack(side="left", padx=3)

        result_frame = ttk.LabelFrame(
            main,
            text="Results",
            padding=8
        )
        result_frame.pack(
            fill="both",
            expand=True,
            pady=5
        )

        columns = (
            "anchor",
            "test",
            "metric",
            "rate",
            "videos"
        )

        self.tree = ttk.Treeview(
            result_frame,
            columns=columns,
            show="headings"
        )

        headings = {
            "anchor": "Anchor",
            "test": "Test",
            "metric": "Metric",
            "rate": "BD-Rate (%)",
            "videos": "Videos",
        }

        widths = {
            "anchor": 240,
            "test": 240,
            "metric": 150,
            "rate": 130,
            "videos": 80,
        }

        for column in columns:
            self.tree.heading(
                column,
                text=headings[column]
            )
            self.tree.column(
                column,
                width=widths[column],
                anchor="center"
            )

        scrollbar_y = ttk.Scrollbar(
            result_frame,
            orient="vertical",
            command=self.tree.yview
        )

        scrollbar_x = ttk.Scrollbar(
            result_frame,
            orient="horizontal",
            command=self.tree.xview
        )

        self.tree.configure(
            yscrollcommand=scrollbar_y.set,
            xscrollcommand=scrollbar_x.set
        )

        self.tree.grid(
            row=0,
            column=0,
            sticky="nsew"
        )

        scrollbar_y.grid(
            row=0,
            column=1,
            sticky="ns"
        )

        scrollbar_x.grid(
            row=1,
            column=0,
            sticky="ew"
        )

        result_frame.rowconfigure(0, weight=1)
        result_frame.columnconfigure(0, weight=1)

        self.status_var = tk.StringVar(
            value="Ready."
        )

        ttk.Label(
            main,
            textvariable=self.status_var,
            anchor="w"
        ).pack(fill="x", pady=(8, 0))

    def browse_folder(self):

        folder = filedialog.askdirectory(
            title="Select Benchmark Folder"
        )

        if folder:
            self.set_folder(folder)

    def on_drop(self, event):

        try:
            paths = self.root.tk.splitlist(event.data)

            if paths:
                folder = paths[0]

                if os.path.isdir(folder):
                    self.set_folder(folder)

        except Exception as e:
            messagebox.showerror(
                "Error",
                str(e)
            )

    def set_folder(self, folder):

        self.root_folder = folder
        self.folder_var.set(folder)

        self.dataset = None
        self.results = []
        self.encoders = []
        self.metrics = []

        for item in self.tree.get_children():
            self.tree.delete(item)

        self.status_var.set("Folder selected. Ready to calculate.")

    def calculate(self):

        if not self.root_folder:
            messagebox.showwarning(
                "Warning",
                "Please select a benchmark folder first."
            )
            return

        try:
            self.status_var.set("Loading CSV files...")
            self.root.update_idletasks()

            dataset, metrics, warnings = load_dataset(
                self.root_folder
            )

            self.dataset = dataset
            self.metrics = metrics

            if not metrics:
                raise ValueError(
                    "No supported quality metrics were found."
                )

            self.status_var.set("Calculating BD-Rate...")
            self.root.update_idletasks()

            results, encoders = calculate_all(
                dataset,
                metrics
            )

            self.results = results
            self.encoders = encoders

            for item in self.tree.get_children():
                self.tree.delete(item)

            for row in results:

                value = row["BD-Rate (%)"]

                rate_text = (
                    f"{value:+.2f}%"
                    if np.isfinite(value)
                    else "N/A"
                )

                self.tree.insert(
                    "",
                    "end",
                    values=(
                        row["Anchor"],
                        row["Test"],
                        row["Metric"],
                        rate_text,
                        row["Videos"],
                    )
                )

            video_count = len(dataset)

            self.status_var.set(
                f"Completed. "
                f"{video_count} videos, "
                f"{len(encoders)} encoder configurations, "
                f"{len(results)} results."
            )

            if warnings:
                messagebox.showwarning(
                    "Warnings",
                    "\n".join(warnings[:20])
                )

            messagebox.showinfo(
                "Completed",
                f"BD-Rate calculation completed.\n\n"
                f"Videos: {video_count}\n"
                f"Encoders: {len(encoders)}\n"
                f"Metrics: {len(metrics)}\n"
                f"Comparisons: {len(encoders) * (len(encoders) - 1) // 2}"
            )

        except Exception as e:

            self.status_var.set("Calculation failed.")

            messagebox.showerror(
                "Error",
                str(e)
            )

    def save_csv(self):

        if not self.results:
            messagebox.showwarning(
                "Warning",
                "Please calculate BD-Rate first."
            )
            return

        path = filedialog.asksaveasfilename(
            title="Save BD-Rate Results",
            defaultextension=".csv",
            initialfile="BD-Rate_Results.csv",
            filetypes=[
                ("CSV files", "*.csv")
            ]
        )

        if not path:
            return

        try:
            export_csv(self.results, path)

            messagebox.showinfo(
                "Export Completed",
                f"CSV file saved:\n{path}"
            )

        except Exception as e:
            messagebox.showerror(
                "Export Error",
                str(e)
            )

    def save_png(self):

        if not self.results:
            messagebox.showwarning(
                "Warning",
                "Please calculate BD-Rate first."
            )
            return

        folder = filedialog.askdirectory(
            title="Select PNG Output Folder"
        )

        if not folder:
            return

        try:
            export_png(
                self.results,
                self.encoders,
                self.metrics,
                folder
            )

            messagebox.showinfo(
                "Export Completed",
                f"PNG images saved to:\n{folder}"
            )

        except Exception as e:
            messagebox.showerror(
                "Export Error",
                str(e)
            )


# ============================================================
# Main
# ============================================================

if __name__ == "__main__":

    root = TkinterDnD.Tk()

    app = BDRateGUI(root)

    root.mainloop()
