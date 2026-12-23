"""Modern PC Benchmark window. Keep pc_benchmark.py in the same folder."""
import json
import multiprocessing as mp
import os
import platform
import queue
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
import psutil

from pc_benchmark import REFERENCE, TESTS, UNITS

# Save data beside the .exe when packaged, otherwise beside this script.
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False)
               else __file__).resolve().parent
MAX_SCORE = 10_000
ACCENT, HOVER = "#3b82f6", "#2563eb"
BACK = ("#f4f6fa", "#0b0f17")
PANEL = ("#ffffff", "#141a26")
TRACK = ("#e2e8f0", "#252e40")
SOFT = ("#e8f0fe", "#1b2740")
TEXT = ("#0f172a", "#f8fafc")
MUTED = ("#64748b", "#94a3b8")
HISTORY = APP_DIR / "history.json"

SETTINGS = APP_DIR / "settings.json"


def disk_read():
    """Read a 256 MB temp file, bypassing the OS cache where possible."""
    size = 4 * 1024 * 1024
    fd, path = tempfile.mkstemp(prefix="bench_", dir=".")
    try:
        with os.fdopen(fd, "wb") as f:
            for _ in range(64):
                f.write(os.urandom(size))
            f.flush()
            os.fsync(f.fileno())
        if platform.system() == "Windows":
            return read_uncached_windows(path, size)
        with open(path, "rb", buffering=0) as f:
            if hasattr(os, "posix_fadvise"):
                os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            done, start = 0, time.perf_counter()
            while chunk := f.read(size):
                done += len(chunk)
            return done / (time.perf_counter() - start) / 1e6
    finally:
        os.remove(path)


def read_uncached_windows(path, size):
    import ctypes
    import mmap
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                              wintypes.HANDLE]
    k.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                           ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    # GENERIC_READ, share read, OPEN_EXISTING, FILE_FLAG_NO_BUFFERING
    handle = k.CreateFileW(path, 0x80000000, 1, None, 3, 0x20000000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    memory = mmap.mmap(-1, size)  # page-aligned, as unbuffered reads require
    buffer = (ctypes.c_char * size).from_buffer(memory)
    got, done = wintypes.DWORD(), 0
    try:
        start = time.perf_counter()
        while True:
            if not k.ReadFile(handle, buffer, size, ctypes.byref(got), None):
                raise ctypes.WinError(ctypes.get_last_error())
            if not got.value:
                break
            done += got.value
        return done / (time.perf_counter() - start) / 1e6
    finally:
        k.CloseHandle(handle)
        del buffer
        memory.close()


TESTS = TESTS + [("Disk read", disk_read)]
REFERENCE["Disk read"] = 500.0
UNITS["Disk read"] = "MB/s"


def load_settings():
    settings = {"scale": 1.3, "mode": "Dark"}
    try:
        settings.update(json.loads(SETTINGS.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return settings


def load_history():
    """Return saved runs, or None if the file exists but can't be read."""
    if not HISTORY.exists():
        return []
    try:
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cpu_name():
    if platform.system() == "Windows":
        import winreg
        key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            return winreg.QueryValueEx(handle, "ProcessorNameString")[0].strip()
    return platform.processor() or platform.machine()


def system_info():
    disk = shutil.disk_usage(os.getcwd())
    return [
        ("System", f"{platform.system()} {platform.release()}"),
        ("Processor", cpu_name()),
        ("Cores", f"{psutil.cpu_count(logical=False)} physical, "
                  f"{os.cpu_count()} logical"),
        ("RAM", f"{psutil.virtual_memory().total / 1024**3:.1f} GB"),
        ("Disk", f"{disk.free / 1024**3:.0f} GB free of "
                 f"{disk.total / 1024**3:.0f} GB"),
        ("Python", platform.python_version()),
    ]


def animate(widget, setter, start, end, step=1):
    """Ease from start to end over about a third of a second."""
    eased = 1 - (1 - step / 20) ** 3
    setter(start + (end - start) * eased)
    if step < 20:
        widget.after(16, animate, widget, setter, start, end, step + 1)


class Gauge(tk.Canvas):
    """Circular total score."""

    def __init__(self, master, scale):
        super().__init__(master, highlightthickness=0)
        self.value = 0
        self.resize(scale)

    def resize(self, scale):
        self.size = int(190 * scale)
        self.configure(width=self.size, height=self.size)
        self.draw(self.value)

    def draw(self, value):
        self.value = value
        dark = ctk.get_appearance_mode() == "Dark"
        self.delete("all")
        self.configure(bg=PANEL[dark])
        edge, middle = self.size * 0.08, self.size / 2
        box = (edge, edge, self.size - edge, self.size - edge)
        self.create_oval(*box, outline=TRACK[dark], width=edge)
        if value > 0:
            self.create_arc(*box, start=90, style="arc", outline=ACCENT, width=edge,
                            extent=-359.9 * min(value / MAX_SCORE, 1))
        self.create_text(middle, middle - edge / 2, fill=TEXT[dark],
                         text=f"{value:,.0f}" if value else "--",
                         font=("Segoe UI", -int(self.size * 0.18), "bold"))
        self.create_text(middle, middle + self.size * 0.15, fill=MUTED[dark],
                         text=f"of {MAX_SCORE:,}",
                         font=("Segoe UI", -int(self.size * 0.07)))

    def show_score(self, score):
        animate(self, self.draw, self.value, score)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("PC Benchmark")
        self.geometry("900x700")
        self.configure(fg_color=BACK)
        self.messages = queue.Queue()
        self.cancel = threading.Event()
        self.run_buttons, self.latest, self.pending = [], {}, None
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        sidebar = ctk.CTkFrame(self, width=190, corner_radius=0, fg_color=PANEL)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="ns")
        ctk.CTkLabel(sidebar, text="PCBenchmark",
                     font=("Segoe UI", 20, "bold")).pack(padx=18, pady=(24, 0))
        ctk.CTkLabel(sidebar, text="Performance suite", text_color=MUTED,
                     font=("Segoe UI", 12)).pack(pady=(0, 18))
        self.nav = {}
        for name in ("Benchmark", "History", "Compare", "Monitor",
                     "Tips", "System Info", "Settings"):
            button = ctk.CTkButton(sidebar, text=name, anchor="w", height=38,
                                   corner_radius=10, width=160,
                                   fg_color="transparent", text_color=TEXT,
                                   hover_color=("#e0e7ff", "#334155"),
                                   command=lambda n=name: self.show(n))
            button.pack(padx=14, pady=3)
            self.nav[name] = button

        self.settings = load_settings()
        self.pages = {n: (ctk.CTkScrollableFrame if n in ("Benchmark", "Compare")
                          else ctk.CTkFrame)(self, fg_color="transparent")
                      for n in ("Benchmark", "History", "Compare", "Monitor",
                     "Tips", "System Info", "Settings")}
        self.build_benchmark(self.pages["Benchmark"])
        self.chart = tk.Canvas(self.pages["History"], height=int(220 * self.settings["scale"]),
                               highlightthickness=0)
        self.chart.pack(fill="x", pady=(0, 10))
        self.chart.bind("<Configure>", lambda event: self.draw_chart())
        self.tips = ctk.CTkLabel(self.pages["Tips"], text="", justify="left",
                                 anchor="nw", wraplength=460)
        self.tips.pack(fill="both", expand=True)
        self.build_compare(self.pages["Compare"])
        self.build_settings(self.pages["Settings"])
        self.build_monitor(self.pages["Monitor"])
        self.history_box = ctk.CTkTextbox(self.pages["History"],
                                          font=("Consolas", 13))
        self.history_box.pack(fill="both", expand=True)
        self.build_delete(self.pages["History"])
        for label, value in system_info():
            card = ctk.CTkFrame(self.pages["System Info"], fg_color=PANEL,
                                corner_radius=14)
            card.pack(fill="x", pady=4)
            ctk.CTkLabel(card, text=label, width=110, anchor="w").pack(
                side="left", padx=12, pady=10)
            ctk.CTkLabel(card, text=value, anchor="w").pack(side="left")
        self.header = ctk.CTkLabel(self, anchor="w", text_color=TEXT,
                                   font=("Segoe UI", 24, "bold"))
        self.header.grid(row=0, column=1, sticky="ew", padx=28, pady=(16, 0))
        self.show("Benchmark")
        self.attributes("-alpha", 0.0)
        self.after(150, animate, self, lambda a: self.attributes("-alpha", a), 0, 1)
        self.after(100, self.poll)
        if platform.system() == "Windows":
            self.after(200, lambda: self.state("zoomed"))  # open maximized

    def build_benchmark(self, page):
        hero = ctk.CTkFrame(page, fg_color=PANEL, corner_radius=18)
        hero.pack(fill="x", pady=(0, 12))
        self.gauge = Gauge(hero, self.settings["scale"])
        self.gauge.pack(pady=(16, 4))
        self.total = ctk.CTkLabel(hero, text="Ready", text_color=MUTED,
                                  font=("Segoe UI", 15))
        self.total.pack(fill="x", padx=12, pady=(0, 12), ipady=4)
        self.score_bars = {}
        grid = ctk.CTkFrame(page, fg_color="transparent")
        grid.pack(fill="x")
        grid.grid_columnconfigure((0, 1), weight=1, uniform="card")
        self.cards = {}
        for name, _ in TESTS:
            index = len(self.cards)
            card = ctk.CTkFrame(grid, fg_color=PANEL, corner_radius=14)
            card.grid(row=index // 2, column=index % 2, sticky="nsew",
                      padx=5, pady=5)
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=14, pady=(10, 0))
            ctk.CTkLabel(top, text=name, font=("Segoe UI", 15, "bold")).pack(side="left")
            single = ctk.CTkButton(top, text="Run", width=52, height=26,
                                   fg_color=SOFT, text_color=TEXT, hover_color=TRACK,
                                   command=lambda n=name: self.start(n))
            single.pack(side="right")
            self.run_buttons.append(single)
            self.cards[name] = ctk.CTkLabel(card, text=f"- / {MAX_SCORE:,}",
                                            text_color=MUTED, anchor="w",
                                            justify="left", wraplength=230)
            self.cards[name].pack(fill="x", padx=14, pady=4)
            meter = ctk.CTkProgressBar(card, height=6, progress_color=ACCENT,
                                       fg_color=TRACK)
            meter.set(0)
            meter.pack(fill="x", padx=14, pady=(0, 12))
            self.score_bars[name] = meter
        self.bests = ctk.CTkLabel(page, text="", justify="left")
        self.bar = ctk.CTkProgressBar(page, progress_color=ACCENT)
        self.bar.set(0)
        self.bar.pack(fill="x", pady=14)
        self.run_button = ctk.CTkButton(page, text="Run benchmark", command=self.start,
                                        height=44, width=220, corner_radius=22,
                                        fg_color=ACCENT, hover_color=HOVER)
        self.run_button.pack()
        self.cancel_button = ctk.CTkButton(page, text="Cancel", state="disabled",
                                           fg_color="gray45", corner_radius=16,
                                           command=self.stop)
        self.cancel_button.pack(pady=8)
        self.bests.pack(fill="x")
        self.show_bests()

    def best_scores(self):
        best = {}
        for run in load_history() or []:
            for name, score in run.get("tests", {}).items():
                best[name] = max(score, best.get(name, 0))
        return best

    def show_bests(self):
        best = self.best_scores()
        lines = [f"{name}: {score:,}" for name, score in best.items()]
        self.bests.configure(text="Personal best\n" + "\n".join(lines)
                             if lines else "No personal best yet")

    def draw_chart(self):
        chart = self.chart
        chart.delete("all")
        dark = ctk.get_appearance_mode() == "Dark"
        ink = "white" if dark else "black"
        chart.configure(bg=PANEL[1] if dark else PANEL[0])
        totals = [run["total"] for run in load_history() or []][-20:]
        width, height, pad = chart.winfo_width(), chart.winfo_height(), 30
        if not totals:
            chart.create_text(width / 2, height / 2, text="No runs yet", fill=ink,
                              font=("Segoe UI", 14))
            return
        top = max(totals) * 1.15 or 1
        step = (width - 2 * pad) / max(len(totals) - 1, 1)
        points = [(pad + i * step, height - pad - t / top * (height - 2 * pad))
                  for i, t in enumerate(totals)]
        chart.create_line(pad, height - pad, width - pad, height - pad, fill="gray")
        if len(points) > 1:
            chart.create_line(points, fill=ACCENT, width=3)
        for x, y in points:
            chart.create_oval(x - 4, y - 4, x + 4, y + 4, fill=ACCENT, outline="")
        chart.create_text(pad, 12, anchor="w", fill=ink, font=("Segoe UI", 14),
                          text=f"Last {len(totals)} totals (highest {max(totals):,})")

    def build_monitor(self, page):
        self.meters = {}
        for name in ("CPU", "RAM"):
            label = ctk.CTkLabel(page, text=name, font=("Segoe UI", 18))
            label.pack(fill="x", pady=(20, 6))
            bar = ctk.CTkProgressBar(page, height=18, progress_color=ACCENT)
            bar.set(0)
            bar.pack(fill="x")
            self.meters[name] = (label, bar)
        self.update_monitor()

    def update_monitor(self):
        values = {"CPU": psutil.cpu_percent(), "RAM": psutil.virtual_memory().percent}
        for name, value in values.items():
            label, bar = self.meters[name]
            label.configure(text=f"{name}: {value:.0f}%")
            bar.set(value / 100)
        self.after(1000, self.update_monitor)

    def build_compare(self, page):
        self.menus = []
        for title in ("Older run", "Newer run"):
            ctk.CTkLabel(page, text=title).pack(anchor="w")
            menu = ctk.CTkOptionMenu(page, fg_color=ACCENT, button_color=HOVER, values=["-"],
                                     command=lambda _: self.compare())
            menu.pack(fill="x", pady=(0, 10))
            self.menus.append(menu)
        self.comparison = ctk.CTkLabel(page, text="", justify="left", anchor="w")
        self.comparison.pack(fill="x", pady=10)

    def refresh_compare(self):
        runs = load_history() or []
        self.runs = {f"{i}. {r['date']}  ({r['total']:,})": r
                     for i, r in enumerate(runs, 1)}
        names = list(self.runs) or ["-"]
        for menu, name in zip(self.menus, (names[-2:][0], names[-1])):
            menu.configure(values=names)
            menu.set(name)
        self.compare()

    def compare(self):
        if len(self.runs) < 2:
            self.comparison.configure(text="You need two saved runs to compare.")
            return
        old, new = (self.runs[menu.get()] for menu in self.menus)
        rows = [("Total", old["total"], new["total"])]
        for name, _ in TESTS:
            rows.append((name, old.get("tests", {}).get(name),
                         new.get("tests", {}).get(name)))
        lines = []
        for name, a, b in rows:
            if not a or b is None:
                lines.append(f"{name}: not in both runs")
            else:
                lines.append(f"{name}: {a:,} -> {b:,}  ({(b - a) / a * 100:+.1f}%)")
        self.comparison.configure(text="\n\n".join(lines))

    def build_settings(self, page):
        ctk.CTkLabel(page, text="Text and button size").pack(anchor="w")
        size = ctk.CTkOptionMenu(page, fg_color=ACCENT, button_color=HOVER, values=["1.0", "1.15", "1.3", "1.5"],
                                 command=self.set_size)
        size.set(str(self.settings["scale"]))
        size.pack(anchor="w", pady=(0, 20))
        ctk.CTkLabel(page, text="Theme").pack(anchor="w")
        mode = ctk.CTkOptionMenu(page, fg_color=ACCENT, button_color=HOVER, values=["Dark", "Light"],
                                 command=self.set_mode)
        mode.set(self.settings["mode"])
        mode.pack(anchor="w")

    def set_size(self, value):
        self.settings["scale"] = float(value)
        ctk.set_widget_scaling(float(value))
        self.chart.configure(height=int(220 * float(value)))
        self.gauge.resize(float(value))
        self.save_settings()

    def set_mode(self, value):
        self.settings["mode"] = value
        ctk.set_appearance_mode(value)
        self.gauge.draw(self.gauge.value)
        self.save_settings()

    def save_settings(self):
        try:
            SETTINGS.write_text(json.dumps(self.settings), encoding="utf-8")
        except OSError:
            pass  # the change still applies until the app closes

    def build_delete(self, page):
        row = ctk.CTkFrame(page, fg_color="transparent")
        row.pack(fill="x", pady=(0, 8), before=self.history_box)
        self.delete_menu = ctk.CTkOptionMenu(row, values=["-"], width=230,
                                             fg_color=ACCENT, button_color=HOVER,
                                             command=lambda _: self.reset_confirm())
        self.delete_menu.pack(side="left")
        self.delete_button = ctk.CTkButton(row, width=100, fg_color="#dc2626",
                                           command=lambda: self.delete("one"))
        self.delete_button.pack(side="left", padx=8)
        self.clear_button = ctk.CTkButton(row, width=100, fg_color="#dc2626",
                                          command=lambda: self.delete("all"))
        self.clear_button.pack(side="left")

    def reset_confirm(self):
        self.pending = None
        self.delete_button.configure(text="Delete run")
        self.clear_button.configure(text="Clear all")

    def refresh_delete(self):
        runs = load_history() or []
        self.choices = {f"{i + 1}. {r['date']}  ({r['total']:,})": i
                        for i, r in enumerate(runs)}
        names = list(self.choices)[::-1] or ["-"]
        self.delete_menu.configure(values=names)
        self.delete_menu.set(names[0])
        self.reset_confirm()

    def delete(self, what):
        runs = load_history()
        if not runs:
            return
        if self.pending != what:  # first click only asks for confirmation
            self.reset_confirm()
            self.pending = what
            button = self.delete_button if what == "one" else self.clear_button
            button.configure(text="Confirm?")
            return
        if what == "one":
            del runs[self.choices[self.delete_menu.get()]]
        else:
            runs = []
        try:
            HISTORY.write_text(json.dumps(runs, indent=2), encoding="utf-8")
        except OSError:
            self.reset_confirm()
            return
        self.latest = {}
        self.show_bests()
        self.show("History")

    def show_tips(self):
        results = self.latest
        if not results:
            runs = load_history() or []
            results = runs[-1].get("tests", {}) if runs else {}
        tips = []
        disk = shutil.disk_usage(APP_DIR)
        if disk.free / disk.total < 0.10:
            tips.append("Your drive is over 90% full. Free up some space.")
        if psutil.virtual_memory().percent > 85:
            tips.append("RAM is nearly full. Close programs you aren't using.")
        best = self.best_scores()
        for name, score in results.items():
            if score < 700:
                tips.append(f"{name} is well below the app's baseline ({score:,}).")
            elif name in best and score < best[name] * 0.85:
                tips.append(f"{name} is over 15% below your best. Close other "
                            "programs, plug in your charger and run it again.")
        if not results:
            tips.append("Run a test to get tips about your scores.")
        self.tips.configure(text="\n\n".join(tips) or "Nothing to flag. Looks good!")

    def show(self, name):
        for page in self.pages.values():
            page.grid_forget()
        for key, button in self.nav.items():
            active = key == name
            button.configure(fg_color=ACCENT if active else "transparent",
                             text_color="white" if active else TEXT)
        self.pages[name].grid(row=1, column=1, sticky="nsew", padx=20, pady=(8, 20))
        if hasattr(self, "header"):
            self.header.configure(text=name)
        else:
            self.after_idle(lambda: self.header.configure(text=name))
        if name == "History":
            self.refresh_history()
            self.draw_chart()
            self.refresh_delete()
        elif name == "Tips":
            self.show_tips()
        elif name == "Compare":
            self.refresh_compare()

    def refresh_history(self):
        runs = load_history()
        if runs is None:
            text = "history.json can't be read. It has been left untouched."
        elif not runs:
            text = "No runs yet."
        else:
            lines, previous = [], None
            for run in runs:
                change = ""
                if previous:
                    percent = (run["total"] - previous) / previous * 100
                    change = f"{percent:+.1f}%"
                lines.append(f"{run['date']}   {run['total']:>7}   {change}")
                previous = run["total"]
            text = "\n".join(reversed(lines))
        self.history_box.configure(state="normal")
        self.history_box.delete("1.0", "end")
        self.history_box.insert("end", text)
        self.history_box.configure(state="disabled")

    def start(self, only=None):
        tests = [t for t in TESTS if only in (None, t[0])]
        self.cancel.clear()
        self.bar.set(0)
        self.total.configure(text="Running...")
        for name, _ in tests:
            self.cards[name].configure(text=f"- / {MAX_SCORE:,}")
            self.score_bars[name].set(0)
        if only is None:
            self.gauge.show_score(0)
        for button in self.run_buttons:
            button.configure(state="disabled")
        self.run_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        threading.Thread(target=self.worker, args=(tests,), daemon=True).start()

    def stop(self):
        self.cancel.set()
        self.cancel_button.configure(state="disabled")
        self.total.configure(text="Cancelling...")

    def worker(self, tests):
        # Runs off the main thread: send messages, never touch widgets here.
        scores, results = [], {}
        for number, (name, test) in enumerate(tests, 1):
            if self.cancel.is_set():
                break
            self.messages.put(("card", name, "testing..."))
            try:
                value = test()
                score = min(MAX_SCORE, round(value / REFERENCE[name] * 1000))
                scores.append(score)
                results[name] = score
                self.messages.put(("score", name, score))
                previous = self.best_scores().get(name)
                result = f"{value:,.1f} {UNITS[name]}   |   {score:,} / {MAX_SCORE:,}"
                if previous is not None:
                    result += ("   NEW BEST" if score > previous
                               else f"   best {previous:,}")
            except Exception as error:
                result = f"failed: {error}"
            self.messages.put(("card", name, result))
            self.messages.put(("bar", number / len(tests)))
        self.messages.put(("done", scores, results))

    def finish(self, scores, results):
        self.run_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        for button in self.run_buttons:
            button.configure(state="normal")
        self.latest.update(results)
        if self.cancel.is_set():
            self.total.configure(text="Cancelled")
            return
        if len(results) == 1 and len(scores) == 1:
            self.total.configure(text=f"{next(iter(results))}: {scores[0]:,}")
            return
        if len(scores) != len(TESTS):
            self.total.configure(text="Incomplete")
            return
        total = round(sum(scores) / len(scores))
        self.total.configure(text="Total score")
        self.gauge.show_score(total)
        runs = load_history()
        if runs is not None:
            runs.append({"date": time.strftime("%Y-%m-%d %H:%M"), "total": total,
                         "tests": results})
            try:
                HISTORY.write_text(json.dumps(runs, indent=2), encoding="utf-8")
            except OSError:
                self.total.configure(text=f"Score: {total:,} (not saved)")
            self.show_bests()

    def poll(self):
        while not self.messages.empty():
            kind, *data = self.messages.get()
            if kind == "card":
                self.cards[data[0]].configure(text=data[1])
            elif kind == "score":
                bar = self.score_bars[data[0]]
                animate(self, bar.set, 0, data[1] / MAX_SCORE)
            elif kind == "bar":
                animate(self, self.bar.set, self.bar.get(), data[0])
            else:
                self.finish(*data)
        self.after(100, self.poll)


if __name__ == "__main__":
    mp.freeze_support()
    saved = load_settings()
    ctk.set_appearance_mode(saved["mode"])
    ctk.set_widget_scaling(saved["scale"])
    ctk.set_window_scaling(saved["scale"])
    App().mainloop()
