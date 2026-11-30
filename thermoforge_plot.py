#!/usr/bin/env python3
"""
Create a publication-quality heatmap from a ThermoForge temperature CSV.

Expected input: a CSV containing a rectangular matrix of numeric temperatures,
with one row per y-coordinate and one column per x-coordinate.

Dependencies:
    python -m pip install numpy matplotlib

Example:
    python thermoforge_plot.py
    python thermoforge_plot.py --input output/temperature_000054.csv
    python thermoforge_plot.py --cmap inferno --dpi 600 --output output/heatmap.png
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, PillowWriter


def read_temperature_csv(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Read ThermoForge CSV, separating X coordinates from temperatures."""
    if not path.is_file():
        raise FileNotFoundError(f"Input CSV does not exist: {path}")

    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = [
            row for row in csv.reader(handle)
            if row and any(cell.strip() for cell in row)
        ]

    if len(rows) < 3:
        raise ValueError("CSV does not contain enough grid data.")

    # First row contains X coordinates, not temperatures.
    x_coordinates = np.asarray(
        [float(value.strip()) for value in rows[0]],
        dtype=float
    )

    # All remaining rows contain temperature values.
    temperature = np.asarray(
        [[float(value.strip()) for value in row] for row in rows[1:]],
        dtype=float
    )

    if temperature.ndim != 2:
        raise ValueError("Temperature data must be a 2D matrix.")

    if temperature.shape[1] != len(x_coordinates):
        raise ValueError("X coordinates and temperature columns do not match.")

    if not np.isfinite(temperature).all():
        raise ValueError("Temperature data contains invalid values.")

    return temperature, x_coordinates


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Plot a ThermoForge temperature field as a heatmap."
    )
    parser.add_argument(
        "--input", "-i",
        type=Path,
        default=Path("output/temperature_000054.csv"),
        help="Input temperature CSV (default: output/temperature_000054.csv)",
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=Path("output/temperature_heatmap.png"),
        help="Output image path (default: output/temperature_heatmap.png)",
    )
    parser.add_argument(
        "--title",
        default="ThermoForge — Temperature Field",
        help="Plot title",
    )
    parser.add_argument(
        "--cmap",
        default="inferno",
        help="Matplotlib colormap (default: inferno; try viridis, magma, or plasma)",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=300,
        help="Output resolution in DPI (default: 300)",
    )
    parser.add_argument(
        "--width",
        type=float,
        default=8.0,
        help="Figure width in inches (default: 8)",
    )
    parser.add_argument(
        "--height",
        type=float,
        default=6.5,
        help="Figure height in inches (default: 6.5)",
    )
    parser.add_argument(
        "--vmin",
        type=float,
        default=None,
        help="Optional lower bound for the color scale",
    )
    parser.add_argument(
        "--vmax",
        type=float,
        default=None,
        help="Optional upper bound for the color scale",
    )
    parser.add_argument(
        "--extent",
        type=float,
        nargs=4,
        metavar=("XMIN", "XMAX", "YMIN", "YMAX"),
        default=None,
        help="Physical plot bounds; defaults to grid indices",
    )
    parser.add_argument(
        "--animate",
        action="store_true",
        help="Create an animated GIF from temperature snapshots",
    )
    parser.add_argument(
        "--animation-output",
        type=Path,
        default=Path("output/temperature_evolution.gif"),
        help="Output GIF path",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=8,
        help="Animation frames per second (default: 8)",
    )
    return parser.parse_args()

def create_animation(
    input_dir: Path,
    output_path: Path,
    fps: int,
    cmap: str,
) -> int:
    """Create a GIF from the temperature snapshots in input_dir."""
    snapshot_paths = sorted(input_dir.glob("temperature_*.csv"))

    if len(snapshot_paths) < 2:
        raise ValueError(
            f"Need at least two temperature snapshots in {input_dir}. "
            "Run the C solver first."
        )

    snapshots = []
    for path in snapshot_paths:
        temperature, x_coordinates = read_temperature_csv(path)
        snapshots.append((path, temperature, x_coordinates))

    expected_shape = snapshots[0][1].shape
    if any(data.shape != expected_shape for _, data, _ in snapshots):
        raise ValueError("Snapshot files have inconsistent grid dimensions.")

    if fps <= 0:
        raise ValueError("--fps must be positive.")

    all_min = min(float(np.min(data)) for _, data, _ in snapshots)
    all_max = max(float(np.max(data)) for _, data, _ in snapshots)

    x_coordinates = snapshots[0][2]
    extent = (
        x_coordinates[0],
        x_coordinates[-1],
        x_coordinates[0],
        x_coordinates[-1],
    )

    fig, ax = plt.subplots(figsize=(8, 6.5), constrained_layout=True)

    image = ax.imshow(
        snapshots[0][1],
        origin="lower",
        extent=extent,
        cmap=cmap,
        interpolation="nearest",
        aspect="equal",
        vmin=all_min,
        vmax=all_max,
    )

    colorbar = fig.colorbar(image, ax=ax, pad=0.025, shrink=0.92)
    colorbar.set_label("Temperature")
    ax.set_xlabel("x position")
    ax.set_ylabel("y position")

    title = ax.set_title("ThermoForge — Temperature Evolution", weight="bold")
    frame_text = ax.text(
        0.02, 0.02, "",
        transform=ax.transAxes,
        color="white",
        bbox={
            "boxstyle": "round,pad=0.35",
            "facecolor": "black",
            "alpha": 0.55,
            "edgecolor": "none",
        },
    )

    def update(frame_index: int):
        path, temperature, _ = snapshots[frame_index]
        step = int(path.stem.rsplit("_", 1)[-1])

        image.set_data(temperature)
        frame_text.set_text(f"Step: {step}")
        return image, title, frame_text

    animation = FuncAnimation(
        fig,
        update,
        frames=len(snapshots),
        interval=1000 / fps,
        blit=False,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    animation.save(output_path, writer=PillowWriter(fps=fps))
    plt.close(fig)

    print(f"Snapshots: {len(snapshots)}")
    print(f"Saved animation: {output_path}")
    return 0


def main() -> int:
    args = parse_args()

    if args.animate:
        try:
            return create_animation(
                input_dir=args.input.parent,
                output_path=args.animation_output,
                fps=args.fps,
                cmap=args.cmap,
            )
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    try:
        temperature, x_coordinates = read_temperature_csv(args.input)
        if args.dpi <= 0 or args.width <= 0 or args.height <= 0:
            raise ValueError("DPI and figure dimensions must be positive.")
        if args.vmin is not None and args.vmax is not None:
            if args.vmin >= args.vmax:
                raise ValueError("--vmin must be smaller than --vmax.")

        rows, columns = temperature.shape

        extent = args.extent or (
            x_coordinates[0],
            x_coordinates[-1],
            x_coordinates[0],
            x_coordinates[-1]
        )

        x_label = "x position"
        y_label = "y position"

        # Use a clean, vector-friendly layout; save PNG at high resolution.
        fig, ax = plt.subplots(figsize=(args.width, args.height), constrained_layout=True)
        image = ax.imshow(
            temperature,
            origin="lower",
            extent=extent,
            cmap=args.cmap,
            interpolation="nearest",
            aspect="equal",
            vmin=args.vmin,
            vmax=args.vmax,
        )

        colorbar = fig.colorbar(image, ax=ax, pad=0.025, shrink=0.92)
        colorbar.set_label("Temperature", rotation=90, labelpad=14)

        ax.set_title(args.title, fontsize=15, weight="bold", pad=14)
        ax.set_xlabel(x_label, labelpad=8)
        ax.set_ylabel(y_label, labelpad=8)
        ax.tick_params(direction="out", length=4, width=0.8)
        for spine in ax.spines.values():
            spine.set_linewidth(0.8)

        minimum = float(np.min(temperature))
        maximum = float(np.max(temperature))
        mean = float(np.mean(temperature))
        ax.text(
            0.02, 0.02,
            f"Grid: {columns} × {rows}    "
            f"Min: {minimum:.3f}    Max: {maximum:.3f}    Mean: {mean:.3f}",
            transform=ax.transAxes,
            ha="left",
            va="bottom",
            fontsize=8.5,
            color="white",
            bbox={"boxstyle": "round,pad=0.35", "facecolor": "black", "alpha": 0.55, "edgecolor": "none"},
        )

        args.output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(args.output, dpi=args.dpi, bbox_inches="tight", facecolor="white")
        plt.close(fig)

        print(f"Loaded: {args.input}")
        print(f"Grid:   {columns} columns × {rows} rows")
        print(f"Range:  {minimum:.6g} to {maximum:.6g}")
        print(f"Mean:   {mean:.6g}")
        print(f"Saved:  {args.output} ({args.dpi} DPI)")
        return 0

    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
