#!/usr/bin/env python3

"""Read a TDMS or CSV file and optionally export TDMS groups to CSV.

Requires:
    pip install nptdms
    pip install matplotlib

Examples:
    python read_tdms.py "14042026_Dan Geneau_IMTP_121559.tdms"
    python read_tdms.py Force_3.csv
    python read_tdms.py "14042026_Dan Geneau_IMTP_121559.tdms" Force_3.csv --plot-force --plot-output force_plot.png
    python read_tdms.py "14042026_Dan Geneau_IMTP_121559.tdms" --export-csv exports/

Spyder use:
    Edit the CONFIG values below and press Run.
"""

from __future__ import annotations

import csv
import argparse
import math
import sys
from pathlib import Path
from collections import Counter

try:
    from nptdms import TdmsFile
except ImportError as exc:  # pragma: no cover - dependency error path
    raise SystemExit(
        "Missing dependency: nptdms. Install it with: pip install nptdms"
    ) from exc


PLOT_SERIES = [
    {
        "path": Path("Sum.csv"),
        "kind": "resultant",
        "fy_column": "Fy",
        "fz_column": "Fz",
        "label": "Sum.csv resultant force (Fy/Fz, body weight removed from Fz)",
        "bodyweight_newtons": 883.881,
        "downsample_factor": 20,
        "align_to_reference_peak": True,
        "reference_series_label": "Force_3.csv Raw Pin Force / cos(gate angle)",
        "peak_threshold": 150.0,
    },
    {
        "path": Path("Force_3.csv"),
        "column": "Raw Pin Force (N)",
        "label": "Force_3.csv Raw Pin Force / cos(gate angle)",
        "divide_by_cosine_angle": True,
        "angle_columns": ["Angle (deg)", "Angle"],
    },
]
PLOT_ANGLE_OVERLAY = {
    "path": Path("Force_3.csv"),
    "columns": ["Angle (deg)", "Angle"],
    "label": "Force_3.csv Angle",
}
PLOT_OUTPUT = None
EXPORT_CSV_DIR = None


def sanitize_name(name: str) -> str:
    return "".join(char if char.isalnum() or char in "._-" else "_" for char in name).strip("_")


def print_csv_summary(csv_path: Path) -> None:
    print(f"CSV file: {csv_path}")
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    print(f"Rows: {len(rows)}")
    print(f"Columns: {len(reader.fieldnames or [])}")
    if reader.fieldnames:
        print("- " + ", ".join(reader.fieldnames))

    if "Seat" in (reader.fieldnames or []):
        seat_counts = Counter(row.get("Seat", "") for row in rows if row.get("Seat"))
        for seat, count in sorted(seat_counts.items()):
            print(f"  - {seat}: {count} rows")


def compute_window_average(values: list[float], start_index: int, end_index: int) -> float:
    if not values:
        raise SystemExit("Cannot estimate a baseline from an empty series.")

    if start_index < 0 or end_index < 0:
        raise SystemExit("Baseline window indices must be non-negative.")
    if start_index >= end_index:
        raise SystemExit("Baseline window start must be less than the end.")
    if start_index >= len(values):
        raise SystemExit(
            f"Baseline window starts at {start_index}, but the series only has {len(values)} samples."
        )

    clamped_end = min(end_index, len(values) - 1)
    baseline_values = values[start_index : clamped_end + 1]
    if not baseline_values:
        raise SystemExit("Baseline window is empty after clamping to the available samples.")

    return sum(baseline_values) / len(baseline_values)


def downsample_by_mean(values: list[float], factor: int) -> list[float]:
    if factor <= 0:
        raise SystemExit("Downsample factor must be greater than zero.")

    if factor == 1:
        return list(values)

    downsampled = []
    for start_index in range(0, len(values), factor):
        chunk = values[start_index : start_index + factor]
        if not chunk:
            continue
        downsampled.append(sum(chunk) / len(chunk))

    return downsampled


def compute_resultant_force(y_values: list[float], z_values: list[float]) -> list[float]:
    if len(y_values) != len(z_values):
        raise SystemExit("Fy and Fz must have the same number of samples to compute a resultant force.")

    return [(y_value**2 + z_value**2) ** 0.5 for y_value, z_value in zip(y_values, z_values)]


def find_first_peak_index(values: list[float], threshold: float) -> int:
    if len(values) < 3:
        raise SystemExit("Need at least 3 samples to detect a peak.")

    # Peak = local maximum above threshold.
    for index in range(1, len(values) - 1):
        if values[index] > threshold and values[index] >= values[index - 1] and values[index] >= values[index + 1]:
            return index

    # Fallback to first sample above threshold if no local maximum is found.
    for index, value in enumerate(values):
        if value > threshold:
            return index

    raise SystemExit(f"No samples found above {threshold} N.")


def load_csv_series(
    csv_path: Path,
    value_column: str,
    baseline_window: tuple[int, int] | None = None,
    downsample_factor: int = 1,
):
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    fieldnames = reader.fieldnames or []
    if value_column not in fieldnames:
        raise SystemExit(f"CSV file does not contain a {value_column} column: {csv_path}")

    y_values = []
    for row in rows:
        series_value = row.get(value_column)
        if series_value in (None, ""):
            continue
        y_values.append(float(series_value))

    if baseline_window is not None:
        start_index, end_index = baseline_window
        baseline = compute_window_average(y_values, start_index, end_index)
        print(
            f"{csv_path.name} {value_column} body weight baseline: {baseline:.6f} "
            f"(samples {start_index} to {min(end_index, len(y_values) - 1)})"
        )
        y_values = [value - baseline for value in y_values]

    if downsample_factor != 1:
        original_count = len(y_values)
        y_values = downsample_by_mean(y_values, downsample_factor)
        print(
            f"{csv_path.name} {value_column} downsampled from {original_count} to {len(y_values)} samples "
            f"using {downsample_factor}-sample means"
        )

    x_values = list(range(len(y_values)))
    return x_values, y_values, "Sample Index", f"{csv_path.stem}:{value_column}"


def resolve_csv_column(csv_path: Path, candidate_columns: list[str]) -> str:
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []

    for candidate in candidate_columns:
        if candidate in fieldnames:
            return candidate

    raise SystemExit(
        f"CSV file does not contain any of the supported columns ({', '.join(candidate_columns)}): {csv_path}"
    )


def load_csv_series_divided_by_cos_angle(
    csv_path: Path,
    force_column: str,
    angle_column: str,
    baseline_window: tuple[int, int] | None = None,
    downsample_factor: int = 1,
):
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    fieldnames = reader.fieldnames or []
    if force_column not in fieldnames:
        raise SystemExit(f"CSV file does not contain a {force_column} column: {csv_path}")
    if angle_column not in fieldnames:
        raise SystemExit(f"CSV file does not contain a {angle_column} column: {csv_path}")

    y_values = []
    for row_index, row in enumerate(rows):
        force_value = row.get(force_column)
        angle_value = row.get(angle_column)
        if force_value in (None, "") or angle_value in (None, ""):
            continue

        angle_radians = math.radians(float(angle_value))
        cosine = math.cos(angle_radians)
        if abs(cosine) < 1e-6:
            raise SystemExit(
                f"Cannot divide by cos({angle_column}) near zero at CSV row {row_index + 2}: {csv_path}"
            )

        y_values.append(float(force_value) / cosine)

    if baseline_window is not None:
        start_index, end_index = baseline_window
        baseline = compute_window_average(y_values, start_index, end_index)
        print(
            f"{csv_path.name} {force_column}/cos({angle_column}) baseline: {baseline:.6f} "
            f"(samples {start_index} to {min(end_index, len(y_values) - 1)})"
        )
        y_values = [value - baseline for value in y_values]

    if downsample_factor != 1:
        original_count = len(y_values)
        y_values = downsample_by_mean(y_values, downsample_factor)
        print(
            f"{csv_path.name} {force_column}/cos({angle_column}) downsampled from {original_count} "
            f"to {len(y_values)} samples using {downsample_factor}-sample means"
        )

    x_values = list(range(len(y_values)))
    return x_values, y_values, "Sample Index", f"{csv_path.stem}:{force_column}/cos({angle_column})"


def load_csv_resultant_series(
    csv_path: Path,
    fy_column: str,
    fz_column: str,
    baseline_window: tuple[int, int] | None = None,
    bodyweight_newtons: float | None = None,
    downsample_factor: int = 1,
):
    with csv_path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    fieldnames = reader.fieldnames or []
    if fy_column not in fieldnames:
        raise SystemExit(f"CSV file does not contain a {fy_column} column: {csv_path}")
    if fz_column not in fieldnames:
        raise SystemExit(f"CSV file does not contain a {fz_column} column: {csv_path}")

    fy_values = []
    fz_values = []
    for row in rows:
        fy_value = row.get(fy_column)
        fz_value = row.get(fz_column)
        if fy_value in (None, "") or fz_value in (None, ""):
            continue
        fy_values.append(float(fy_value))
        fz_values.append(float(fz_value))

    if bodyweight_newtons is not None:
        baseline = float(bodyweight_newtons)
        print(f"{csv_path.name} {fz_column} hardcoded body weight: {baseline:.6f} N")
        fz_values = [value - baseline for value in fz_values]
    elif baseline_window is not None:
        start_index, end_index = baseline_window
        baseline = compute_window_average(fz_values, start_index, end_index)
        print(
            f"{csv_path.name} {fz_column} body weight baseline: {baseline:.6f} "
            f"(samples {start_index} to {min(end_index, len(fz_values) - 1)})"
        )
        fz_values = [value - baseline for value in fz_values]

    y_values = compute_resultant_force(fy_values, fz_values)

    if downsample_factor != 1:
        original_count = len(y_values)
        y_values = downsample_by_mean(y_values, downsample_factor)
        print(
            f"{csv_path.name} resultant force downsampled from {original_count} to {len(y_values)} samples "
            f"using {downsample_factor}-sample means"
        )

    x_values = list(range(len(y_values)))
    return x_values, y_values, "Sample Index", f"{csv_path.stem}:resultant({fy_column},{fz_column})"


def load_force_csv_series(csv_path: Path):
    return load_csv_series_with_candidates(csv_path, ["Raw Pin Force (N)", "Force"])


def load_csv_series_with_candidates(csv_path: Path, candidate_columns: list[str]):
    selected_column = resolve_csv_column(csv_path, candidate_columns)
    return load_csv_series(csv_path, selected_column)


def import_matplotlib():
    try:
        import matplotlib

        # If matplotlib is on a non-interactive backend, try common interactive ones.
        if "agg" in matplotlib.get_backend().lower():
            for candidate in ("Qt5Agg", "TkAgg", "MacOSX"):
                try:
                    matplotlib.use(candidate, force=True)
                    break
                except Exception:
                    continue

        import matplotlib.pyplot as plt
    except ImportError as exc:  # pragma: no cover - dependency error path
        raise SystemExit(
            "Missing dependency: matplotlib. Install it with: pip install matplotlib"
        ) from exc

    return plt


def render_plot(
    plt,
    series: list[tuple[list[float], list[float], str]],
    output_path: Path | None,
    angle_series: tuple[list[float], list[float], str] | None = None,
) -> None:
    figure, force_axis = plt.subplots(figsize=(11, 6))
    for x_values, y_values, label in series:
        force_axis.plot(x_values, y_values, linewidth=1.5, label=label)

    angle_axis = None
    if angle_series is not None:
        angle_x_values, angle_y_values, angle_label = angle_series
        angle_axis = force_axis.twinx()
        angle_axis.plot(angle_x_values, angle_y_values, linestyle="--", linewidth=1.5, color="tab:red", label=angle_label)
        angle_axis.set_ylabel("Angle (deg)", color="tab:red")
        angle_axis.tick_params(axis="y", colors="tab:red")

    force_axis.set_title("Force Comparison")
    force_axis.set_xlabel("Sample Index")
    force_axis.set_ylabel("Force")
    force_axis.grid(True, alpha=0.3)

    force_handles, force_labels = force_axis.get_legend_handles_labels()
    if angle_axis is not None:
        angle_handles, angle_labels = angle_axis.get_legend_handles_labels()
        force_axis.legend(force_handles + angle_handles, force_labels + angle_labels, loc="best")
    else:
        force_axis.legend(loc="best")

    figure.tight_layout()

    if output_path is not None:
        figure.savefig(output_path, dpi=200)
        print(f"Wrote plot to {output_path}")
        plt.close()
        return

    # Keep plotting behavior as simple as possible for Spyder and local runs.
    plt.show(block=True)


def print_summary(tdms_path: Path) -> None:
    print(f"TDMS file: {tdms_path}")
    tdms_file = TdmsFile.read(tdms_path)
    groups = tdms_file.groups()
    print(f"Groups: {len(groups)}")
    for group in groups:
        channels = group.channels()
        print(f"- {group.name}: {len(channels)} channels")
        for channel in channels:
            sample_count = len(channel) if hasattr(channel, "__len__") else "unknown"
            print(f"  - {channel.name} ({sample_count} samples)")


def load_tdms_force_series(tdms_path: Path):
    tdms_file = TdmsFile.read(tdms_path)
    for group in tdms_file.groups():
        channels = group.channels()
        force_channel = next((channel for channel in channels if "force" in channel.name.lower()), None)
        if force_channel is None:
            continue
        y_values = [float(value) for value in force_channel[:]]
        x_values = list(range(len(y_values)))

        return x_values, y_values, "Sample Index", f"{tdms_path.stem}:{group.name}:{force_channel.name}"

    raise SystemExit(f"Could not find a force channel in TDMS file: {tdms_path}")


def plot_force_series(input_files: list[Path], output_path: Path | None) -> None:
    plt = import_matplotlib()
    series = []
    for input_file in input_files:
        suffix = input_file.suffix.lower()
        if suffix == ".csv":
            x_values, y_values, x_label, label = load_force_csv_series(input_file)
        elif suffix == ".tdms":
            x_values, y_values, x_label, label = load_tdms_force_series(input_file)
        else:
            raise SystemExit(f"Unsupported file type for plotting: {input_file.suffix}")

        series.append((x_values, y_values, label))

    render_plot(plt, series, output_path)


def plot_csv_series(
    series_specs: list[dict[str, Path | str]],
    output_path: Path | None,
    angle_overlay_spec: dict[str, Path | str] | None = None,
) -> None:
    plt = import_matplotlib()
    series = []
    series_by_label = {}
    for spec in series_specs:
        csv_path = Path(spec["path"])
        if spec.get("kind") == "resultant":
            fy_column = str(spec["fy_column"])
            fz_column = str(spec["fz_column"])
            label = str(spec.get("label", f"{csv_path.stem}:resultant({fy_column},{fz_column})"))
            x_values, y_values, _, _ = load_csv_resultant_series(
                csv_path,
                fy_column,
                fz_column,
                baseline_window=spec.get("baseline_window"),
                bodyweight_newtons=spec.get("bodyweight_newtons"),
                downsample_factor=int(spec.get("downsample_factor", 1)),
            )
        else:
            if "columns" in spec:
                candidate_columns = [str(value) for value in spec["columns"]]
                column_name = resolve_csv_column(csv_path, candidate_columns)
            else:
                column_name = str(spec["column"])
            label = str(spec.get("label", f"{csv_path.stem}:{column_name}"))
            if bool(spec.get("divide_by_cosine_angle", False)):
                angle_columns = [str(value) for value in spec.get("angle_columns", ["Angle (deg)", "Angle"])]
                angle_column = resolve_csv_column(csv_path, angle_columns)
                x_values, y_values, _, _ = load_csv_series_divided_by_cos_angle(
                    csv_path,
                    column_name,
                    angle_column,
                    baseline_window=spec.get("baseline_window"),
                    downsample_factor=int(spec.get("downsample_factor", 1)),
                )
            else:
                x_values, y_values, _, _ = load_csv_series(
                    csv_path,
                    column_name,
                    baseline_window=spec.get("baseline_window"),
                    downsample_factor=int(spec.get("downsample_factor", 1)),
                )
        series.append((x_values, y_values, label, spec))
        series_by_label[label] = (x_values, y_values)

    aligned_series = []
    for x_values, y_values, label, spec in series:
        if bool(spec.get("align_to_reference_peak", False)):
            reference_label = str(spec.get("reference_series_label", ""))
            if reference_label not in series_by_label:
                raise SystemExit(f"Reference series not found for alignment: {reference_label}")

            reference_x, reference_y = series_by_label[reference_label]
            threshold = float(spec.get("peak_threshold", 150.0))
            reference_peak_index = find_first_peak_index(reference_y, threshold)
            current_peak_index = find_first_peak_index(y_values, threshold)

            shift = reference_peak_index - current_peak_index
            x_values = [x + shift for x in x_values]
            print(
                f"Aligned {label}: shifted by {shift} samples "
                f"(peak>{threshold} at {current_peak_index} -> {reference_peak_index})"
            )

        aligned_series.append((x_values, y_values, label))

    angle_series = None
    if angle_overlay_spec is not None:
        angle_path = Path(angle_overlay_spec["path"])
        angle_label = str(angle_overlay_spec.get("label", f"{angle_path.stem}:Angle"))
        if "columns" in angle_overlay_spec:
            angle_columns = [str(value) for value in angle_overlay_spec["columns"]]
            angle_x_values, angle_y_values, _, _ = load_csv_series_with_candidates(angle_path, angle_columns)
        else:
            angle_column = str(angle_overlay_spec["column"])
            angle_x_values, angle_y_values, _, _ = load_csv_series(angle_path, angle_column)
        angle_series = (angle_x_values, angle_y_values, angle_label)

    render_plot(plt, aligned_series, output_path, angle_series=angle_series)


def export_to_csv(tdms_path: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    tdms_file = TdmsFile.read(tdms_path)
    for group in tdms_file.groups():
        channels = group.channels()
        output_file = output_dir / f"{sanitize_name(group.name)}.csv"

        column_names = [channel.name for channel in channels]
        column_data = [channel[:] for channel in channels]
        row_count = max((len(values) for values in column_data), default=0)

        with output_file.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(column_names)
            for row_index in range(row_count):
                row = [values[row_index] if row_index < len(values) else "" for values in column_data]
                writer.writerow(row)

        print(f"Wrote {output_file}")


def convert_tdms_to_csv(tdms_path: Path, output_csv: Path) -> None:
    tdms_file = TdmsFile.read(tdms_path)
    groups = tdms_file.groups()

    if not groups:
        raise SystemExit(f"No groups found in TDMS file: {tdms_path}")

    if len(groups) == 1:
        group = groups[0]
        channels = group.channels()
        column_names = [channel.name for channel in channels]
        column_data = [channel[:] for channel in channels]
        row_count = max((len(values) for values in column_data), default=0)

        output_csv.parent.mkdir(parents=True, exist_ok=True)
        with output_csv.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(column_names)
            for row_index in range(row_count):
                row = [values[row_index] if row_index < len(values) else "" for values in column_data]
                writer.writerow(row)

        print(f"Wrote {output_csv}")
        return

    output_dir = output_csv.parent if output_csv.suffix else output_csv
    export_to_csv(tdms_path, output_dir)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read a TDMS or CSV file.")
    parser.add_argument("input_file", nargs="+", type=Path, help="Path to one or more .tdms or .csv files")
    parser.add_argument(
        "--export-csv",
        type=Path,
        metavar="DIR",
        help="Export each TDMS group to a CSV file in DIR",
    )
    parser.add_argument(
        "--convert-csv",
        type=Path,
        metavar="FILE",
        help="Convert the TDMS file to a single CSV file when the TDMS has one group",
    )
    parser.add_argument(
        "--plot-force",
        action="store_true",
        help="Plot the force series from the provided files",
    )
    parser.add_argument(
        "--plot-output",
        type=Path,
        metavar="FILE",
        help="Write the force plot to FILE instead of showing it interactively",
    )
    return parser.parse_args(argv)


def run(input_paths: list[Path], plot_force: bool = False, plot_output: Path | None = None, export_csv_dir: Path | None = None) -> None:
    if plot_force and len(input_paths) < 1:
        raise SystemExit("Provide at least one input file to plot.")

    if plot_force:
        plot_force_series(input_paths, plot_output)
        return

    if len(input_paths) != 1:
        raise SystemExit("Provide exactly one input file unless --plot-force is used.")

    input_path = input_paths[0]

    if not input_path.exists():
        raise SystemExit(f"File not found: {input_path}")

    suffix = input_path.suffix.lower()
    if suffix == ".tdms":
        print_summary(input_path)

        if export_csv_dir is not None:
            export_to_csv(input_path, export_csv_dir)
    elif suffix == ".csv":
        print_csv_summary(input_path)
    else:
        raise SystemExit(f"Unsupported file type: {input_path.suffix}")


def main(argv: list[str] | None = None) -> None:
    if argv is None and len(sys.argv) == 1:
        plot_csv_series(PLOT_SERIES, PLOT_OUTPUT, angle_overlay_spec=PLOT_ANGLE_OVERLAY)
        return

    args = parse_args(argv)

    if args.convert_csv is not None:
        if len(args.input_file) != 1:
            raise SystemExit("Provide exactly one TDMS file with --convert-csv.")
        input_path = args.input_file[0]
        if input_path.suffix.lower() != ".tdms":
            raise SystemExit("--convert-csv only works with a TDMS input file.")
        if not input_path.exists():
            raise SystemExit(f"File not found: {input_path}")
        convert_tdms_to_csv(input_path, args.convert_csv)
        return

    run(
        args.input_file,
        plot_force=args.plot_force,
        plot_output=args.plot_output,
        export_csv_dir=args.export_csv,
    )


if __name__ == "__main__":
    main()