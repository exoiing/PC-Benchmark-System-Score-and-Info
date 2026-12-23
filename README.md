# PC Benchmark

A Python desktop app that scores your computer's CPU, memory and disk performance.

## Features
- Five tests: CPU single-core, CPU multi-core, memory copy, disk write, disk read
- Score history chart, personal bests and run comparison
- Live CPU and RAM monitor, system information
- Dark and light themes, adjustable text size

## Run it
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
