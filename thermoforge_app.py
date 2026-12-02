#!/usr/bin/env python3
"""ThermoForge desktop interface (Tkinter)."""
from __future__ import annotations

import csv
import math
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.animation import FuncAnimation, PillowWriter

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent


def read_field(path: Path):
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        rows = [r for r in csv.reader(stream) if r and any(x.strip() for x in r)]
    if len(rows) < 3:
        raise ValueError("This does not look like a ThermoForge field CSV.")
    x = np.asarray([float(v) for v in rows[0]], dtype=float)
    data = np.asarray([[float(v) for v in row] for row in rows[1:]], dtype=float)
    if data.ndim != 2 or data.shape[1] != len(x) or not np.isfinite(data).all():
        raise ValueError("Invalid or inconsistent temperature data in CSV.")
    return data, x


class ThermoForgeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ThermoForge — Heat Diffusion Studio")
        self.geometry("1120x760")
        self.minsize(900, 620)
        self.events = queue.Queue()
        self.animation = None
        self._build_ui()
        self.after(100, self._poll_events)
        self._show_message("Run a simulation or open an existing temperature CSV.")

    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        header = ttk.Frame(self, padding=(16, 12))
        header.pack(fill="x")
        ttk.Label(header, text="THERMOFORGE", font=("Segoe UI", 19, "bold")).pack(side="left")
        ttk.Label(header, text="2D heat diffusion simulator", font=("Segoe UI", 10)).pack(side="left", padx=14, pady=(7, 0))

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        controls = ttk.Frame(body, padding=10)
        viewer = ttk.Frame(body, padding=8)
        body.add(controls, weight=0)
        body.add(viewer, weight=1)

        notebook = ttk.Notebook(controls)
        notebook.pack(fill="both", expand=True)
        sim = ttk.Frame(notebook, padding=10)
        data = ttk.Frame(notebook, padding=10)
        notebook.add(sim, text="Simulation")
        notebook.add(data, text="Existing data")

        self.fields = {}
        defaults = [
            ("nx", "Grid points X", "81"), ("ny", "Grid points Y", "81"),
            ("width", "Plate width", "1.0"), ("height", "Plate height", "1.0"),
            ("diffusivity", "Diffusivity", "0.01"),
            ("initial_temperature", "Initial temperature", "20.0"),
            ("boundary_temperature", "Boundary temperature", "100.0"),
            ("source", "Internal heat source", "0.0"),
            ("final_time", "Simulation duration", "0.2"),
            ("dt", "Time step (0 = automatic)", "0.0"),
            ("steps_per_snapshot", "Steps per snapshot", "3"),
        ]
        ttk.Label(sim, text="Simulation parameters", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 8))
        for key, label, default in defaults:
            row = ttk.Frame(sim)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=label, width=25).pack(side="left")
            var = tk.StringVar(value=default)
            self.fields[key] = var
            ttk.Entry(row, textvariable=var, width=12).pack(side="right")
        ttk.Separator(sim).pack(fill="x", pady=10)
        self.out_var = tk.StringVar(value=str(ROOT / "output"))
        ttk.Label(sim, text="Output folder").pack(anchor="w")
        outrow = ttk.Frame(sim); outrow.pack(fill="x", pady=4)
        ttk.Entry(outrow, textvariable=self.out_var).pack(side="left", fill="x", expand=True)
        ttk.Button(outrow, text="Browse", command=self._choose_output).pack(side="right", padx=(5, 0))
        self.run_button = ttk.Button(sim, text="Run simulation", command=self.run_simulation)
        self.run_button.pack(fill="x", pady=(12, 5))
        self.progress = ttk.Progressbar(sim, mode="indeterminate")
        self.progress.pack(fill="x", pady=4)
        ttk.Label(sim, text="The solver executable must be beside this app.\nBuild it once with the project Makefile.", wraplength=270).pack(anchor="w", pady=8)

        ttk.Label(data, text="Open a temperature field", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 8))
        ttk.Button(data, text="Open CSV and preview heatmap…", command=self.open_csv).pack(fill="x", pady=4)
        ttk.Separator(data).pack(fill="x", pady=12)
        ttk.Label(data, text="Create animation from snapshots", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Button(data, text="Choose snapshot folder and export GIF…", command=self.create_gif).pack(fill="x", pady=6)
        ttk.Label(data, text="Looks for files named temperature_XXXXXX.csv.", wraplength=260).pack(anchor="w", pady=4)

        self.status = tk.StringVar(value="Ready")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w", padding=6).pack(fill="x", side="bottom")
        self.fig, self.ax = plt.subplots(figsize=(7.2, 5.6), constrained_layout=True)
        self.canvas = FigureCanvasTkAgg(self.fig, master=viewer)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.log = tk.Text(viewer, height=7, wrap="word", state="disabled", font=("Consolas", 9))
        self.log.pack(fill="x", pady=(8, 0))

    def _choose_output(self):
        folder = filedialog.askdirectory(initialdir=self.out_var.get() or str(ROOT))
        if folder: self.out_var.set(folder)

    def _log(self, text):
        self.log.configure(state="normal"); self.log.insert("end", text.rstrip() + "\n"); self.log.see("end"); self.log.configure(state="disabled")

    def _show_message(self, text):
        self.fig.clear()
        self.ax = self.fig.add_subplot(111)

        self.ax.text(
            0.5, 0.5, text,
            ha="center",
            va="center",
            transform=self.ax.transAxes,
            wrap=True,
        )
        self.ax.set_axis_off()
        self.canvas.draw_idle()

    def _plot(self, field, x, title="Temperature field"):
        # Start with one clean plotting axes, removing old colorbars too.
        self.fig.clear()
        self.ax = self.fig.add_subplot(111)

        extent = (float(x[0]), float(x[-1]), 0.0, float(x[-1]))
        image = self.ax.imshow(
            field,
            origin="lower",
            extent=extent,
            cmap="inferno",
            aspect="equal",
        )

        self.ax.set_title(title)
        self.ax.set_xlabel("x position")
        self.ax.set_ylabel("y position")

        self.fig.colorbar(image, ax=self.ax, label="Temperature")
        self.canvas.draw_idle()

    def open_csv(self):
        filename = filedialog.askopenfilename(title="Open ThermoForge temperature CSV", filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not filename: return
        try:
            field, x = read_field(Path(filename)); self._plot(field, x, Path(filename).name)
            self.status.set(f"Loaded {field.shape[1]} × {field.shape[0]} field")
            self._log(f"Loaded: {filename}\nMin {field.min():.4g} | Max {field.max():.4g} | Mean {field.mean():.4g}")
        except Exception as exc: messagebox.showerror("Could not open CSV", str(exc))

    def run_simulation(self):
        try:
            values = {k: v.get().strip() for k, v in self.fields.items()}
            nx, ny = int(values["nx"]), int(values["ny"])
            if nx < 3 or ny < 3 or nx > 10000 or ny > 10000: raise ValueError("Grid dimensions must be between 3 and 10000.")
            for key in ("width", "height", "diffusivity", "initial_temperature", "boundary_temperature", "source", "final_time", "dt"):
                number = float(values[key])
                if not math.isfinite(number): raise ValueError(f"{key} must be finite.")
            if float(values["width"]) <= 0 or float(values["height"]) <= 0 or float(values["diffusivity"]) <= 0: raise ValueError("Width, height, and diffusivity must be positive.")
            if float(values["final_time"]) < 0 or float(values["dt"]) < 0: raise ValueError("Duration and time step cannot be negative.")
            if int(values["steps_per_snapshot"]) < 1: raise ValueError("Snapshot interval must be at least 1.")
            out = Path(self.out_var.get()).expanduser().resolve(); out.mkdir(parents=True, exist_ok=True)
            exe = ROOT / ("thermoforge.exe" if os.name == "nt" else "thermoforge")
            if not exe.is_file(): raise FileNotFoundError(f"Solver executable not found: {exe}\nBuild it first using mingw32-make in MSYS2 UCRT64.")
            cfg = out / "thermoforge_gui.cfg"
            values["output_dir"] = str(out).replace("\\", "/")
            cfg.write_text("\n".join(f"{k} = {v}" for k, v in values.items()) + "\n", encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("Invalid simulation settings", str(exc)); return
        self.run_button.configure(state="disabled"); self.progress.start(12); self.status.set("Simulation running…"); self._log("Starting solver…")
        def worker():
            try:
                result = subprocess.run([str(exe), str(cfg)], cwd=ROOT, capture_output=True, text=True, timeout=None)
                self.events.put(("finished", result.returncode, result.stdout, result.stderr, out))
            except Exception as exc: self.events.put(("error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _poll_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                self.progress.stop(); self.run_button.configure(state="normal")
                if event[0] == "error":
                    self.status.set("Simulation failed"); messagebox.showerror("Simulation error", event[1]); continue
                _, code, stdout, stderr, out = event
                self._log(stdout)
                if stderr.strip(): self._log(stderr)
                if code != 0:
                    self.status.set("Simulation failed"); messagebox.showerror("Solver failed", f"Exit code: {code}\n{stderr or stdout}"); continue
                self.status.set("Simulation completed")
                self._log(f"Results saved to {out}")
                final = sorted(out.glob("temperature_*.csv"))
                if final:
                    field, x = read_field(final[-1]); self._plot(field, x, "Final temperature field")
        except queue.Empty: pass
        self.after(100, self._poll_events)

    def create_gif(self):
        folder = filedialog.askdirectory(title="Select folder containing temperature snapshots")
        if not folder: return
        paths = sorted(Path(folder).glob("temperature_*.csv"))
        if len(paths) < 2:
            messagebox.showerror("Not enough snapshots", "Select a folder containing at least two temperature_*.csv files."); return
        try:
            frames = [read_field(p) for p in paths]
            shape = frames[0][0].shape
            if any(f.shape != shape for f, _ in frames): raise ValueError("Snapshot dimensions do not match.")
            destination = filedialog.asksaveasfilename(title="Save animation", defaultextension=".gif", filetypes=[("Animated GIF", "*.gif")], initialfile="temperature_evolution.gif")
            if not destination: return
            vmin = min(float(f.min()) for f, _ in frames); vmax = max(float(f.max()) for f, _ in frames)
            fig, ax = plt.subplots(figsize=(7, 5.5), constrained_layout=True)
            image = ax.imshow(frames[0][0], origin="lower", cmap="inferno", vmin=vmin, vmax=vmax, aspect="equal")
            fig.colorbar(image, ax=ax, label="Temperature")
            ax.set_xlabel("x grid index"); ax.set_ylabel("y grid index")
            title = ax.set_title("ThermoForge — Temperature Evolution")
            def update(i):
                image.set_data(frames[i][0]); title.set_text(f"Temperature Evolution — {paths[i].stem}"); return image, title
            animation = FuncAnimation(fig, update, frames=len(frames), interval=125, blit=False)
            animation.save(destination, writer=PillowWriter(fps=8)); plt.close(fig)
            self._log(f"GIF saved: {destination}"); self.status.set(f"Animation exported ({len(frames)} frames)")
        except Exception as exc: messagebox.showerror("Animation export failed", str(exc))


if __name__ == "__main__":
    try:
        ThermoForgeApp().mainloop()
    except Exception as exc:
        messagebox.showerror("ThermoForge startup error", str(exc))
        raise
