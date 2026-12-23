"""PC Benchmark: CPU, memory and disk tests with a score. Standard library only."""
import hashlib
import multiprocessing as mp
import os
import platform
import sys
import tempfile
import threading
import time

# Speeds that earn 1000 points. These are arbitrary baselines: tune them.
REFERENCE = {
    "CPU single-core": 10.0,  # million loop operations/s
    "CPU multi-core": 60.0,
    "Memory copy": 5.0,       # GB/s
    "Disk write": 500.0,      # MB/s
}
UNITS = {
    "CPU single-core": "Mops/s",
    "CPU multi-core": "Mops/s",
    "Memory copy": "GB/s",
    "Disk write": "MB/s",
}


def cpu_work(seconds=3.0):
    """Run integer math and hashing for a set time; return million ops/s."""
    ops, x, data = 0, 1, b"x" * 1024
    start = time.perf_counter()
    while time.perf_counter() - start < seconds:
        for i in range(10_000):
            x = (x * 31 + i) % 1_000_003
        hashlib.sha256(data).digest()
        ops += 10_000
    return ops / (time.perf_counter() - start) / 1e6


def cpu_single():
    return cpu_work()


def cpu_multi():
    cores = os.cpu_count() or 1
    with mp.Pool(cores) as pool:
        return sum(pool.map(cpu_work, [3.0] * cores))


def memory_copy():
    size = 128 * 1024 * 1024
    src, dst = bytearray(size), bytearray(size)
    view = memoryview(dst)
    copied, start = 0, time.perf_counter()
    while time.perf_counter() - start < 2.0:
        view[:] = src
        copied += size
    return copied / (time.perf_counter() - start) / 1e9


def disk_write():
    block = os.urandom(4 * 1024 * 1024)
    blocks = 64  # 256 MB
    fd, path = tempfile.mkstemp(prefix="bench_", dir=".")
    try:
        with os.fdopen(fd, "wb") as f:
            start = time.perf_counter()
            for _ in range(blocks):
                f.write(block)
            f.flush()
            os.fsync(f.fileno())
            elapsed = time.perf_counter() - start
    finally:
        os.remove(path)
    return len(block) * blocks / elapsed / 1e6


TESTS = [
    ("CPU single-core", cpu_single),
    ("CPU multi-core", cpu_multi),
    ("Memory copy", memory_copy),
    ("Disk write", disk_write),
]


def run_benchmark(report):
    """Run every test, sending each result line to report(). Returns total score."""
    scores = []
    for name, test in TESTS:
        report(f"Testing {name}...")
        try:
            value = test()
        except Exception as error:
            report(f"  failed: {error}")
            continue
        score = round(value / REFERENCE[name] * 1000)
        scores.append(score)
        report(f"  {value:,.1f} {UNITS[name]}  ->  {score} points")
    # Only give a total when every test ran, so totals stay comparable.
    if len(scores) != len(TESTS):
        report("\nNo total: some tests failed.")
        return None
    total = round(sum(scores) / len(scores))
    report(f"\nTOTAL SCORE: {total}")
    return total


def run_gui():
    import queue
    import tkinter as tk

    root = tk.Tk()
    root.title("PC Benchmark")
    root.geometry("520x420")
    tk.Label(root, text="PC Benchmark", font=("Segoe UI", 18, "bold")).pack(pady=8)
    tk.Label(root, text=f"{platform.system()} {platform.release()} | "
                        f"{os.cpu_count()} logical cores").pack()
    output = tk.Text(root, height=15, font=("Consolas", 10), state="disabled")
    messages = queue.Queue()

    def worker():
        run_benchmark(messages.put)
        messages.put(None)  # finished

    def start():
        button.config(state="disabled", text="Running...")
        output.config(state="normal")
        output.delete("1.0", "end")
        output.config(state="disabled")
        threading.Thread(target=worker, daemon=True).start()

    def poll():
        # Only the main thread may touch Tkinter widgets.
        while not messages.empty():
            line = messages.get()
            if line is None:
                button.config(state="normal", text="Run benchmark")
            else:
                output.config(state="normal")
                output.insert("end", line + "\n")
                output.see("end")
                output.config(state="disabled")
        root.after(100, poll)

    button = tk.Button(root, text="Run benchmark", command=start)
    button.pack(pady=8)
    output.pack(fill="both", expand=True, padx=10, pady=10)
    poll()
    root.mainloop()


if __name__ == "__main__":
    mp.freeze_support()
    if "--cli" in sys.argv:
        run_benchmark(print)
    else:
        run_gui()
