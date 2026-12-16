"""Windows desktop interface for refreshing the model catalogs."""
import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from costmap_builder import (
    FILES, LITELLM_URL, OPENROUTER_URL, build, fetch_json, fetch_openrouter, merge_local,
    validate_official, write_json,
)

BG = "#111b27"
SIDEBAR = "#141e29"
PANEL = "#202d3b"
PANEL_HEADER = "#263648"
FIELD = "#2c3c4d"
TEXT = "#ecf2f7"
MUTED = "#a9b8c6"
ACCENT = "#38baf0"
GREEN = "#5cd18c"
FONT = "Microsoft YaHei UI"


def default_directory():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OpenRouter & LiteLLM 模型数据合并与更新工具")
        self.iconbitmap(str(Path(__file__).resolve().with_name("app_icon.ico")))
        self.geometry("1180x740")
        self.minsize(1000, 670)
        self.configure(bg=BG)
        self.events = queue.Queue()
        self.busy = False
        self.directory = tk.StringVar(value=str(default_directory()))
        self.statuses = {"litellm": tk.StringVar(), "openrouter": tk.StringVar()}
        self.statistics = tk.StringVar(value="尚未进行本次更新")
        self.last_update = tk.StringVar(value="最近合并时间：—")
        self._build_ui()
        self.refresh_status()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_timer = self.after(100, self.poll)

    def label(self, parent, text="", *, bg=PANEL, fg=TEXT, size=10, bold=False, **kwargs):
        return tk.Label(parent, text=text, bg=bg, fg=fg,
                        font=(FONT, size, "bold" if bold else "normal"), **kwargs)

    def button(self, parent, text, command, *, primary=False):
        color = ACCENT if primary else FIELD
        return tk.Button(
            parent, text=text, command=command, bg=color,
            fg="#102331" if primary else TEXT,
            activebackground="#62cdf6" if primary else "#40546a",
            activeforeground="#102331" if primary else TEXT,
            disabledforeground="#83919d", relief="flat", borderwidth=0,
            padx=14, pady=8, cursor="hand2",
            font=(FONT, 10, "bold" if primary else "normal"),
        )

    def panel(self, parent):
        return tk.Frame(parent, bg=PANEL, highlightbackground="#394c5d", highlightthickness=1)

    def _build_ui(self):
        sidebar = tk.Frame(self, bg=SIDEBAR, width=190)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        self.label(sidebar, "◈  MODEL MAP", bg=SIDEBAR, fg=ACCENT, size=13, bold=True).pack(
            anchor="w", padx=20, pady=(28, 38))
        selected = tk.Frame(sidebar, bg="#2b3a49")
        selected.pack(fill="x", padx=10)
        self.label(selected, "▦   主控制台", bg="#2b3a49", size=11, bold=True).pack(
            anchor="w", padx=12, pady=12)
        self.button(sidebar, "▣   打开保存目录", self.open_directory).pack(
            fill="x", padx=10, pady=(12, 0))
        self.button(sidebar, "ⓘ   关于与说明", self.show_about).pack(
            side="bottom", fill="x", padx=10, pady=20)

        main = tk.Frame(self, bg=BG)
        main.pack(side="left", fill="both", expand=True, padx=22, pady=20)
        self.label(main, "模型列表自动获取、转换与合并工具", bg=BG, size=19, bold=True).pack(anchor="w")
        self.label(main, "更新模型列表，或使用本地文件直接转换、合并",
                   bg=BG, fg=MUTED, size=10).pack(anchor="w", pady=(3, 15))

        sources = tk.Frame(main, bg=BG)
        sources.pack(fill="x")
        sources.columnconfigure((0, 1), weight=1, uniform="source")
        self._source_card(sources, 0, "LiteLLM", "价格与上下文窗口数据", LITELLM_URL, "litellm")
        self._source_card(sources, 1, "OpenRouter", "完整模型列表数据",
                          OPENROUTER_URL + "?output_modalities=all", "openrouter")

        actions = self.panel(main)
        actions.pack(fill="x", pady=(14, 0))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        folder = tk.Frame(actions, bg=PANEL)
        folder.grid(row=0, column=0, sticky="ew", padx=(15, 8), pady=(14, 10))
        folder.columnconfigure(0, weight=1)
        self.label(folder, "本地保存目录", bold=True).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.path_entry = tk.Entry(folder, textvariable=self.directory, bg=FIELD, fg=TEXT,
                                   insertbackground=TEXT, relief="flat", font=(FONT, 10))
        self.path_entry.grid(row=1, column=0, sticky="ew", ipady=8)
        self.path_entry.bind("<FocusOut>", lambda event: self.refresh_status())
        self.choose_button = self.button(folder, "浏览...", self.choose)
        self.choose_button.grid(row=1, column=1, padx=(8, 0))
        buttons = tk.Frame(actions, bg=PANEL)
        buttons.grid(row=0, column=1, sticky="ew", padx=(8, 15), pady=(32, 10))
        buttons.columnconfigure((0, 1), weight=1, uniform="action")
        self.start_button = self.button(buttons, "⚡  更新获取合并",
                                        lambda: self.start("build"), primary=True)
        self.start_button.grid(row=0, column=0, sticky="ew", padx=(0, 5), ipady=5)
        self.merge_button = self.button(buttons, "直接合并", lambda: self.start("merge"))
        self.merge_button.grid(row=0, column=1, sticky="ew", padx=(5, 0), ipady=5)
        self.label(actions, "更新获取合并：联网下载并合并     |     直接合并：检查并使用本地文件",
                   fg=MUTED, size=9).grid(
                       row=1, column=0, columnspan=2, pady=(2, 14))

        lower = tk.Frame(main, bg=BG)
        lower.pack(fill="both", expand=True, pady=(14, 0))
        lower.columnconfigure((0, 1), weight=1, uniform="lower")
        lower.rowconfigure(0, weight=1)
        logs = self.panel(lower)
        logs.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.label(logs, "⌘  运行日志  (Logs)", bg=PANEL_HEADER, bold=True,
                   anchor="w", padx=12, pady=9).pack(fill="x")
        self.log = tk.Text(logs, bg="#101820", fg="#dce8f1", insertbackground=TEXT,
                           relief="flat", wrap="word", font=("Consolas", 10),
                           padx=10, pady=10, state="disabled", height=5)
        self.log.pack(fill="both", expand=True)
        stats = self.panel(lower)
        stats.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.label(stats, "▥  数据统计  (Statistics)", bg=PANEL_HEADER, bold=True,
                   anchor="w", padx=12, pady=9).pack(fill="x")
        self.label(stats, textvariable=self.statistics, justify="left", anchor="nw", size=10).pack(
            fill="x", padx=15, pady=(12, 4))
        self.label(stats, textvariable=self.last_update, fg=MUTED, anchor="w").pack(fill="x", padx=15)
        self.result_label = self.label(stats, "准备就绪 · 请选择保存目录", fg=GREEN, anchor="w",
                                       wraplength=420, justify="left", size=9)
        self.result_label.pack(fill="x", side="bottom", padx=15, pady=14)
        self.add_log("准备就绪。可联网更新并合并，或使用本地文件直接合并。")

    def _source_card(self, parent, column, title, subtitle, url, key):
        card = self.panel(parent)
        card.grid(row=0, column=column, sticky="nsew", padx=(0, 7) if column == 0 else (7, 0))
        self.label(card, f"{title}  {subtitle}", bold=True, size=11, anchor="w").pack(
            fill="x", padx=14, pady=(12, 8))
        self.label(card, url, bg=FIELD, fg=MUTED, anchor="w", padx=9, pady=8,
                   wraplength=390, justify="left", size=8).pack(fill="x", padx=14)
        bottom = tk.Frame(card, bg=PANEL)
        bottom.pack(fill="x", padx=14, pady=12)
        self.label(bottom, textvariable=self.statuses[key], fg=GREEN, size=9).pack(side="left")
        button = self.button(bottom, "↓  单独下载" if key == "litellm" else "↻  单独获取",
                             lambda: self.start(key))
        button.pack(side="right")
        if key == "litellm":
            self.litellm_button = button
        else:
            self.openrouter_button = button

    def refresh_status(self):
        directory = Path(self.directory.get()).expanduser()
        for key, name in (("litellm", FILES[1]), ("openrouter", FILES[0])):
            exists = bool(self.directory.get().strip()) and (directory / name).is_file()
            self.statuses[key].set("本地状态：已存在" if exists else "本地状态：未下载")

    def choose(self):
        directory = filedialog.askdirectory(initialdir=self.directory.get(), parent=self)
        if directory:
            self.directory.set(directory)
            self.refresh_status()

    def open_directory(self):
        directory = Path(self.directory.get()).expanduser()
        if not self.directory.get().strip() or not directory.is_dir():
            messagebox.showerror("文件夹无效", "请选择已存在的文件夹。", parent=self)
            return
        try:
            os.startfile(directory)
        except OSError as exc:
            messagebox.showerror("无法打开文件夹", str(exc), parent=self)

    def show_about(self):
        messagebox.showinfo("关于", "OpenRouter & LiteLLM 模型数据合并与更新工具\n\n"
                            "下载公开目录并转换为 LiteLLM 格式。\n"
                            "同名条目使用 OpenRouter 数据；本地状态不代表一定是最新版本。\n\n"
                            "作者：BG5CGQ\nE-mail: zny05@hotmail.com\n"
                            "制作日期：2026/12/16\nVersion: 2.1.0",
                            parent=self)

    def set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for widget in (self.start_button, self.merge_button, self.choose_button, self.litellm_button,
                       self.openrouter_button, self.path_entry):
            widget.config(state=state)

    def start(self, action):
        if self.busy:
            return
        directory = Path(self.directory.get()).expanduser()
        if not self.directory.get().strip() or not directory.is_dir():
            messagebox.showerror("文件夹无效", "请选择已存在的文件夹。", parent=self)
            return
        directory = directory.resolve()
        if action == "build":
            names = FILES
        elif action == "merge":
            names = FILES[2:]
        else:
            names = (FILES[1] if action == "litellm" else FILES[0],)
        existing = [name for name in names if (directory / name).exists()]
        overwrite = False
        if existing:
            overwrite = messagebox.askyesno("确认覆盖", "以下文件将被覆盖：\n" + "\n".join(existing),
                                            parent=self)
            if not overwrite:
                return
        self.set_busy(True)
        self.result_label.config(text="正在处理，请勿关闭程序……", fg=MUTED)
        self.add_log("开始更新：" + str(directory))
        threading.Thread(target=self.worker, args=(action, directory, overwrite), daemon=True).start()

    def worker(self, action, directory, overwrite):
        try:
            if action == "build":
                result = build(directory, overwrite, lambda text: self.events.put(("log", text)))
            elif action == "merge":
                result = merge_local(directory, overwrite, lambda text: self.events.put(("log", text)))
            elif action == "litellm":
                self.events.put(("log", "正在下载 LiteLLM 官方模型数据……"))
                data = validate_official(fetch_json(LITELLM_URL))
                write_json(directory / FILES[1], data, overwrite)
                result = len(data)
            elif action == "openrouter":
                self.events.put(("log", "正在下载 OpenRouter 全部输出模态的模型列表……"))
                data = fetch_openrouter()
                write_json(directory / FILES[0], data, overwrite)
                result = len(data["data"])
            else:
                raise ValueError(f"未知操作：{action}")
        except Exception as exc:
            self.events.put(("error", str(exc)))
        else:
            self.events.put(("done", (action, result)))

    def add_log(self, text):
        self.log.config(state="normal")
        self.log.insert("end", f"[{datetime.now():%H:%M:%S}] {text}\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "log":
                    self.add_log(value)
                    continue
                self.set_busy(False)
                self.refresh_status()
                if kind == "error":
                    self.add_log("失败：" + value)
                    self.result_label.config(text="更新失败，请查看日志。", fg="#ff8d8d")
                    messagebox.showerror("更新失败", value, parent=self)
                else:
                    action, result = value
                    if action in ("build", "merge"):
                        openrouter, official, conflicts, merged = result
                        self.statistics.set(f"LiteLLM 模型数：{official:,}\n"
                                            f"OpenRouter 模型数：{openrouter:,}\n"
                                            f"同名冲突：{conflicts:,}\n合并后总数：{merged:,}")
                        self.last_update.set(f"最近合并时间：{datetime.now():%Y-%m-%d %H:%M:%S}")
                        text = "已生成综合文件：" + FILES[3]
                    else:
                        text = f"{'LiteLLM' if action == 'litellm' else 'OpenRouter'} 下载完成：{result:,} 个条目"
                    self.result_label.config(text=text, fg=GREEN)
                    self.add_log(text)
        except queue.Empty:
            pass
        self.poll_timer = self.after(100, self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("正在处理", "文件下载或写入尚未完成，请稍后关闭。", parent=self)
            return
        self.after_cancel(self.poll_timer)
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
