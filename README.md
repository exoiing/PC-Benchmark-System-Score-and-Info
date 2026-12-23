# PC Benchmark

A Python desktop app that scores your computer's CPU, memory and disk performance.

## Download for Windows
1. Open **Releases** on this repository's GitHub page.
2. Download `PCBenchmark.exe` from the latest release.
3. Put it in its own folder and double-click it. Python isn't needed.

Windows may show a warning because the app isn't signed. Your history and settings are saved next to the `.exe`.

## Features
- Five tests: CPU single-core, CPU multi-core, memory copy, disk write, disk read
- Score history chart, personal bests and run comparison
- Live CPU and RAM monitor, system information
- Run a single test or all five
- Performance tips
- Delete one saved run or clear all
- Dark and light themes, adjustable text size

## Run from source
```
python -m pip install -r requirements.txt
python pc_benchmark_modern.py
```

## Build a Windows .exe
```
python -m pip install pyinstaller
python -m PyInstaller --onefile --windowed --collect-all customtkinter --name PCBenchmark pc_benchmark_modern.py
```
The app appears in the `dist` folder.

## Note
Scores use this project's own baselines and aren't comparable with commercial benchmarks.
