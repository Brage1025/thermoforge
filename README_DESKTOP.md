# ThermoForge Desktop App — first GUI prototype

This adds a Tkinter desktop interface while keeping the existing C solver and CSV format. Still being worked on

## Requirements

- Python 3.10+
- `numpy`, `matplotlib`, and `pillow`
- A built ThermoForge solver executable in this project folder (`thermoforge.exe` on Windows)

Install Python dependencies:

```bash
python -m pip install numpy matplotlib pillow
```

Build the solver in the MSYS2 UCRT64 terminal from the project root:

```bash
mingw32-make clean
mingw32-make
```

Launch the GUI from PowerShell, Command Prompt, or MSYS2:

```bash
python thermoforge_app.py
```

## Workflows

- **Simulation**: edit the numerical parameters, select an output directory, and click **Run simulation**. The GUI writes a temporary configuration file and runs the compiled C solver. The final field is previewed in the app.
- **Existing data**: open one ThermoForge temperature CSV for a heatmap, or choose a directory of `temperature_XXXXXX.csv` snapshots to export an animated GIF.

## Notes for this prototype

- The solver executable must be built separately for the target operating system and placed beside `thermoforge_app.py`.
- The current CSV format stores x coordinates in the first row; the remaining rows contain temperatures. This loader follows that format.
- The first version uses an indeterminate progress indicator while the solver runs. It does not yet report numerical step-by-step progress.
- For non-square domains, the current CSV format does not store y coordinates separately; the preview uses the x-coordinate extent for y as an interim assumption.
- This is a development prototype, not yet a standalone installer. Packaging comes after testing on the target Windows setup.
