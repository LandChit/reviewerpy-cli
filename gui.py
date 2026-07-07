#!/usr/bin/env python3
"""ReviewerPy — GUI  (run with: python gui.py)"""

import tkinter as tk
from tkinter import messagebox
import ctypes, json, pickle, time, re, os
from datetime import datetime
from random import shuffle
from yaml import safe_load

import reviewer as rp
from reviewer import Decorator, Translate

# ── Config ──────────────────────────────────────────────────────────────────
rpy_conf = safe_load(open("rpy.yml"))
config   = safe_load(open("config.yml"))
CACHE    = "./reviewer/cache.json"
VERSION  = rpy_conf.get("version", "?")

# ── Palette (Catppuccin Mocha) ──────────────────────────────────────────────
BG     = "#1e1e2e"
BG2    = "#313244"
BG3    = "#45475a"
FG     = "#cdd6f4"
FG2    = "#a6adc8"
GREEN  = "#a6e3a1"
RED    = "#f38ba8"
YELLOW = "#f9e2af"
BLUE   = "#89b4fa"
MAUVE  = "#cba6f7"
TEAL   = "#94e2d5"


# ── Helpers ──────────────────────────────────────────────────────────────────

def strip_decoration(text: str) -> str:
    """Resolve Decorator markup to plain text (no ANSI codes)."""
    result = Decorator(text).decorated()
    result = re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', result)
    result = re.sub(r'\033\[[0-9;]*[a-zA-Z]', '', result)
    result = re.sub(r'\[[0-9;]+m', '', result)
    result = ''.join(c for c in result if c != '̶')
    return result.strip()


def load_cache() -> dict:
    if not os.path.exists(CACHE):
        c = {"last_runs": {}}
        with open(CACHE, "w") as f:
            json.dump(c, f, indent=4)
        return c
    with open(CACHE, "r") as f:
        try:
            c = json.load(f)
        except json.JSONDecodeError:
            c = {"last_runs": {}}
    if not isinstance(c.get("last_runs"), dict):
        c["last_runs"] = {}
    return c


def save_cache(c: dict):
    with open(CACHE, "w") as f:
        json.dump(c, f, indent=4)


def record_run(save_name: str, elapsed: float, correct: int, total: int, summary: str):
    c = load_cache()
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c["last_runs"][f"{stamp} | {save_name}"] = {
        "save_name": save_name,
        "time": rp.time_convert(elapsed),
        "score": f"{correct}/{total}",
        "summary": summary,
    }
    save_cache(c)


def load_save(filename: str):
    mode = "rb" if config["pickled_save"] else "r"
    with open(f"{config['save_dir']}/{filename}", mode) as f:
        return pickle.load(f) if mode == "rb" else json.load(f)


def write_save(data: dict, name: str):
    if config["pickled_save"]:
        with open(f"{config['save_dir']}/{name}.rps", "ab") as f:
            pickle.dump(data, f)
    else:
        with open(f"{config['save_dir']}/{name}.json", "w+") as f:
            json.dump(data, f, indent=4)


# ── Review State Machine ──────────────────────────────────────────────────────

class ReviewState:
    """Non-blocking, step-based review session."""

    def __init__(self, data: dict):
        self.save          = data
        self.group_keys    = list(data.keys())
        shuffle(self.group_keys)
        self.pos           = -1
        self.item_count    = 0
        self.correct_items = 0
        self.wrong_group:  list = []
        self.wrong_enum:   list = []
        self.wrong_oenum:  list = []
        self.gkey  = None
        self.group = None
        self.mode  = None
        self._advance_group()

    def _advance_group(self):
        self.pos += 1
        while self.pos < len(self.group_keys):
            key = self.group_keys[self.pos]
            g   = self.save[key]
            if "mode" not in g:
                self.pos += 1
                continue
            self.gkey  = key
            self.group = g
            self.mode  = g["mode"]
            self._wrong = [key, []]
            if self.mode == 0:
                ks = list(g["items"].keys())
                shuffle(ks)
                self._keys = ks
            elif self.mode == 1:
                self._enum       = list(g["items"])
                self._enum_done  = 0
                self._enum_total = len(g["items"])
            elif self.mode == 2:
                self._oi     = 0
                self._oitems = list(g["items"])
                self._owrong = []
            return
        self.gkey = self.group = self.mode = None

    def done(self) -> bool:
        return self.group is None

    def prompt(self) -> dict:
        if self.done():
            return {}
        gk = strip_decoration(self.gkey)
        n  = len(self.group_keys)
        if self.mode == 0:
            remain = len(self._keys)
            total  = len(self.group["items"])
            return {
                "group": gk, "mode_label": "GROUP", "mode_color": BLUE,
                "question": strip_decoration(self._keys[0]),
                "sub": f"{remain} of {total} items left",
                "group_progress": f"Group {self.pos + 1} / {n}",
            }
        elif self.mode == 1:
            return {
                "group": gk, "mode_label": "ENUM", "mode_color": MAUVE,
                "question": "List all items  (any order)",
                "sub": f"Answer {self._enum_done + 1} of {self._enum_total}",
                "group_progress": f"Group {self.pos + 1} / {n}",
            }
        elif self.mode == 2:
            total = len(self._oitems)
            return {
                "group": gk, "mode_label": "OENUM", "mode_color": YELLOW,
                "question": f"Item {self._oi + 1} of {total}",
                "sub": "(ordered — type in sequence)",
                "group_progress": f"Group {self.pos + 1} / {n}",
            }

    def submit(self, answer: str) -> dict:
        """Returns {"correct": bool, "expected": str | None}."""
        if self.mode == 0:
            key = self._keys.pop(0)
            exp = self.group["items"][key]
            ok  = answer.lower().strip() == exp.lower().strip()
            if ok:
                self.correct_items += 1
            else:
                self._wrong[1].append([strip_decoration(key), exp, answer])
            self.item_count += 1
            if not self._keys:
                if self._wrong[1]:
                    self.wrong_group.append(self._wrong)
                self._advance_group()
            return {"correct": ok, "expected": exp}

        elif self.mode == 1:
            try:
                self._enum.remove(answer.strip().lower())
                ok = True
            except ValueError:
                ok = False
            if ok:
                self.correct_items += 1
            self.item_count += 1
            self._enum_done += 1
            if self._enum_done >= self._enum_total:
                if self._enum:
                    self.wrong_enum.append([self.gkey, list(self._enum)])
                self._advance_group()
            return {"correct": ok, "expected": None}

        elif self.mode == 2:
            exp = self._oitems[self._oi]
            ok  = answer.strip().lower() == exp
            if ok:
                self.correct_items += 1
            else:
                self._owrong.append([self._oi + 1, exp])
            self.item_count += 1
            self._oi += 1
            if self._oi >= len(self._oitems):
                if self._owrong:
                    self.wrong_oenum.append([self.gkey, self._owrong])
                self._advance_group()
            return {"correct": ok, "expected": exp}

    def results_summary(self) -> str:
        lines = []
        for gkey, items in self.wrong_group:
            lines.append(f"[GROUP]  {gkey}")
            for q, ans, got in items:
                lines.append(f"   Q         : {q}")
                lines.append(f"   Expected  : {ans}")
                lines.append(f"   You typed : {got}")
                lines.append("")
        for ekey, items in self.wrong_enum:
            lines.append(f"[ENUM]  {ekey}")
            for item in items:
                lines.append(f"   Missed: {item}")
            lines.append("")
        for oekey, items in self.wrong_oenum:
            lines.append(f"[OENUM]  {oekey}")
            for num, ans in items:
                lines.append(f"   #{num:03d}  Expected: {ans}")
            lines.append("")
        return "\n".join(lines).strip() if lines else "Perfect score!  No wrong answers."


# ── Widget factory helpers ────────────────────────────────────────────────────

def _lighten(hex_color: str) -> str:
    r = min(255, int(hex_color[1:3], 16) + 22)
    g = min(255, int(hex_color[3:5], 16) + 22)
    b = min(255, int(hex_color[5:7], 16) + 22)
    return f"#{r:02x}{g:02x}{b:02x}"


def _btn(parent, text, command, color=BG3, fg=FG, font=None, **kw):
    b = tk.Button(
        parent, text=text, command=command,
        bg=color, fg=fg,
        activebackground=_lighten(color), activeforeground=fg,
        relief="flat", cursor="hand2", padx=14, pady=8,
        font=font or ("TkDefaultFont", 10),
        **kw,
    )
    b.bind("<Enter>", lambda e: b.config(bg=_lighten(color)))
    b.bind("<Leave>", lambda e: b.config(bg=color))
    return b


def _label(parent, text="", color=FG, size=11, bold=False, bg=None, **kw):
    weight = "bold" if bold else "normal"
    return tk.Label(
        parent, text=text, fg=color,
        bg=bg if bg is not None else parent.cget("bg"),
        font=("TkDefaultFont", size, weight), **kw,
    )


def _separator(parent, color=BG3):
    return tk.Frame(parent, bg=color, height=1)


def _scrolled_text(parent, height=10, **kw):
    frame = tk.Frame(parent, bg=BG2)
    txt = tk.Text(
        frame, bg=BG2, fg=FG, insertbackground=FG,
        font=("TkFixedFont", 10), relief="flat",
        height=height, wrap="word", **kw,
    )
    sb = tk.Scrollbar(frame, command=txt.yview, bg=BG3, troughcolor=BG2)
    txt.config(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    txt.pack(side="left", fill="both", expand=True, padx=4, pady=4)
    return frame, txt


# ── Frames ────────────────────────────────────────────────────────────────────

class MainMenuFrame(tk.Frame):
    def __init__(self, app: "App"):
        super().__init__(app, bg=BG)
        self.app   = app
        self._saves: list = []
        self._build()

    def _build(self):
        # title bar
        top = tk.Frame(self, bg=BG2, pady=10)
        top.pack(fill="x")
        _label(top, "ReviewerPy", color=BLUE, size=18, bold=True, bg=BG2).pack(side="left", padx=20)
        _label(top, f"v{VERSION}", color=FG2, size=10, bg=BG2).pack(side="left", pady=4)
        _btn(top, "⟳", self.refresh, color=BG2, fg=FG2).pack(side="right", padx=12)

        # body
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=24, pady=16)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(1, weight=1)

        # saves list
        _label(body, "SAVES", color=FG2, size=9, bold=True).grid(
            row=0, column=0, sticky="w", pady=(0, 6))
        lf = tk.Frame(body, bg=BG2)
        lf.grid(row=1, column=0, sticky="nsew", padx=(0, 20))

        self.listbox = tk.Listbox(
            lf, bg=BG2, fg=FG,
            selectbackground=BLUE, selectforeground=BG,
            relief="flat", font=("TkFixedFont", 12),
            activestyle="none", highlightthickness=0, bd=0,
        )
        sb = tk.Scrollbar(lf, command=self.listbox.yview, bg=BG3, troughcolor=BG2)
        self.listbox.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True, padx=6, pady=6)
        self.listbox.bind("<Double-Button-1>", lambda e: self._start_selected())
        self.listbox.bind("<Return>", lambda e: self._start_selected())

        # actions panel
        acts = tk.Frame(body, bg=BG)
        acts.grid(row=0, column=1, rowspan=2, sticky="ns")
        _label(acts, "ACTIONS", color=FG2, size=9, bold=True).pack(anchor="w", pady=(0, 10))
        _btn(acts, "▶  Start Review", self._start_selected,
             color=BLUE, fg=BG, font=("TkDefaultFont", 11, "bold")).pack(fill="x", pady=4)
        _btn(acts, "T  Translate", self.app.show_translate,
             color=BG2).pack(fill="x", pady=4)
        _btn(acts, "⏱  Last Runs", self.app.show_last_runs,
             color=BG2).pack(fill="x", pady=4)

        # status
        self.status_lbl = _label(self, "", color=FG2, size=9)
        self.status_lbl.pack(side="bottom", anchor="w", padx=24, pady=8)

        self.refresh()

    def refresh(self):
        self.listbox.delete(0, "end")
        ext   = "rps" if config["pickled_save"] else "json"
        saves = rp.list_saves(config["save_dir"], ext)
        for s in saves:
            self.listbox.insert("end", "  " + s.rsplit(".", 1)[0])
        self._saves = saves
        self.status_lbl.config(text=f"{len(saves)} save file(s)")
        if saves:
            self.listbox.selection_set(0)

    def _start_selected(self):
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showinfo("No selection", "Select a save file first.")
            return
        self.app.start_review(self._saves[sel[0]])


class ReviewFrame(tk.Frame):
    def __init__(self, app: "App", save_name: str, data: dict):
        super().__init__(app, bg=BG)
        self.app        = app
        self.save_name  = save_name
        self.state      = ReviewState(data)
        self.start_time = time.time()
        self._job       = None
        self._build()
        self._show_prompt()

    def _build(self):
        # top bar
        top = tk.Frame(self, bg=BG2, pady=8)
        top.pack(fill="x")
        _btn(top, "← Back", self._confirm_back, color=BG2, fg=FG2).pack(side="left", padx=10)
        self.lbl_progress   = _label(top, "", color=FG2, size=10, bg=BG2)
        self.lbl_progress.pack(side="right", padx=16)
        self.lbl_group_name = _label(top, "", color=FG, size=13, bold=True, bg=BG2)
        self.lbl_group_name.pack(side="left", padx=8)

        # mode badge row
        badge_row = tk.Frame(self, bg=BG)
        badge_row.pack(fill="x", padx=28, pady=(14, 0))
        self.badge   = tk.Label(badge_row, text="", fg=BG, padx=10, pady=3,
                                font=("TkDefaultFont", 9, "bold"), relief="flat")
        self.badge.pack(side="left")
        self.lbl_sub = _label(badge_row, "", color=FG2, size=10)
        self.lbl_sub.pack(side="left", padx=10)

        # progress bar
        pb_wrap = tk.Frame(self, bg=BG, padx=28, pady=8)
        pb_wrap.pack(fill="x")
        self.pb = tk.Canvas(pb_wrap, bg=BG3, height=6, highlightthickness=0)
        self.pb.pack(fill="x")
        self._pb_fill = self.pb.create_rectangle(0, 0, 0, 6, fill=BLUE, outline="")

        # question
        q_wrap = tk.Frame(self, bg=BG)
        q_wrap.pack(fill="both", expand=True, padx=60)
        self.lbl_question = tk.Label(
            q_wrap, text="", bg=BG, fg=FG,
            font=("TkDefaultFont", 22, "bold"),
            wraplength=700, justify="center",
        )
        self.lbl_question.pack(expand=True)

        # answer entry
        ans_wrap = tk.Frame(self, bg=BG, padx=80, pady=8)
        ans_wrap.pack(fill="x")
        self.entry_var = tk.StringVar()
        self.entry = tk.Entry(
            ans_wrap, textvariable=self.entry_var,
            bg=BG2, fg=FG, insertbackground=FG,
            font=("TkFixedFont", 15), relief="flat",
            highlightthickness=2,
            highlightcolor=BLUE, highlightbackground=BG3,
        )
        self.entry.pack(fill="x", ipady=10)
        self.entry.bind("<Return>", lambda e: self._submit())

        # buttons
        btn_row = tk.Frame(self, bg=BG)
        btn_row.pack(pady=(8, 0))
        self.submit_btn = _btn(
            btn_row, "Submit  ↵", self._submit,
            color=BLUE, fg=BG, font=("TkDefaultFont", 11, "bold"),
        )
        self.submit_btn.pack(side="left", padx=6)
        self.next_btn = _btn(btn_row, "Next  →", self._next, color=BG3)
        self.next_btn.pack(side="left", padx=6)
        self.next_btn.pack_forget()

        # feedback
        self.lbl_feedback = _label(self, "", color=FG2, size=12)
        self.lbl_feedback.pack(pady=(10, 18))

    def _show_prompt(self):
        if self.state.done():
            self._finish()
            return
        p = self.state.prompt()
        self.lbl_group_name.config(text=p["group"])
        self.lbl_progress.config(text=p["group_progress"])
        self.badge.config(text=p["mode_label"], bg=p["mode_color"])
        self.lbl_sub.config(text=p.get("sub", ""))
        self.lbl_question.config(text=p["question"], fg=FG)
        self.lbl_feedback.config(text="", fg=FG2)
        self.entry_var.set("")
        self.entry.config(state="normal", highlightbackground=BG3)
        self.entry.focus_set()
        self.submit_btn.pack(side="left", padx=6)
        self.next_btn.pack_forget()
        self._update_pb()

    def _update_pb(self):
        done  = self.state.item_count
        ahead = 0
        if not self.state.done():
            m = self.state.mode
            if m == 0:   ahead = len(self.state._keys)
            elif m == 1: ahead = self.state._enum_total - self.state._enum_done
            elif m == 2: ahead = len(self.state._oitems) - self.state._oi
        total = done + ahead
        frac  = done / total if total else 1.0
        self.pb.update_idletasks()
        w = self.pb.winfo_width()
        self.pb.coords(self._pb_fill, 0, 0, int(w * frac), 6)

    def _submit(self):
        answer = self.entry_var.get()
        if not answer.strip():
            self.entry.config(highlightbackground=RED)
            return
        result = self.state.submit(answer)
        self.entry.config(state="disabled")
        self.submit_btn.pack_forget()
        if result["correct"]:
            self.lbl_question.config(fg=GREEN)
            self.lbl_feedback.config(text="✓  Correct!", fg=GREEN)
            self._job = self.after(650, self._next)
        else:
            self.lbl_question.config(fg=RED)
            exp = result["expected"]
            msg = f"✗  Expected:  {exp}" if exp else "✗  Incorrect"
            self.lbl_feedback.config(text=msg, fg=RED)
            self.next_btn.pack(side="left", padx=6)

    def _next(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        self._show_prompt()

    def _finish(self):
        elapsed = time.time() - self.start_time
        summary = self.state.results_summary()
        record_run(
            self.save_name.rsplit(".", 1)[0],
            elapsed,
            self.state.correct_items,
            self.state.item_count,
            summary,
        )
        self.app.show_results(self.state, self.save_name, elapsed)

    def _confirm_back(self):
        if messagebox.askyesno("Quit review?", "Progress will be lost. Return to menu?"):
            if self._job:
                self.after_cancel(self._job)
            self.app.go_home()


class ResultsFrame(tk.Frame):
    def __init__(self, app: "App", state: ReviewState, save_name: str, elapsed: float):
        super().__init__(app, bg=BG)
        self.app = app
        self._build(state, save_name, elapsed)

    def _build(self, state: ReviewState, save_name: str, elapsed: float):
        # header
        top = tk.Frame(self, bg=BG2, pady=10)
        top.pack(fill="x")
        _label(top, "Results", color=FG, size=15, bold=True, bg=BG2).pack(side="left", padx=20)
        _label(top, save_name.rsplit(".", 1)[0], color=FG2, size=11, bg=BG2).pack(side="left", padx=6)

        # score banner
        pct   = state.correct_items / max(state.item_count, 1)
        scol  = GREEN if pct >= 0.8 else (YELLOW if pct >= 0.5 else RED)
        banner = tk.Frame(self, bg=BG2, pady=22)
        banner.pack(fill="x")
        sf = tk.Frame(banner, bg=BG2)
        sf.pack()
        tk.Label(sf, text=f"{state.correct_items} / {state.item_count}",
                 bg=BG2, fg=scol, font=("TkDefaultFont", 38, "bold")).pack(side="left", padx=24)
        info = tk.Frame(sf, bg=BG2)
        info.pack(side="left", padx=16)
        _label(info, f"{pct * 100:.0f}%", color=scol, size=22, bold=True, bg=BG2).pack(anchor="w")
        _label(info, f"Time: {rp.time_convert(elapsed)}", color=FG2, size=11, bg=BG2).pack(anchor="w")

        _separator(self).pack(fill="x")

        has_wrong = bool(state.wrong_group or state.wrong_enum or state.wrong_oenum)
        hdr_text  = "Wrong Answers" if has_wrong else "No wrong answers — great job!"
        hdr_color = RED if has_wrong else GREEN
        _label(self, hdr_text, color=hdr_color, size=12, bold=True).pack(
            anchor="w", padx=24, pady=(14, 6))

        tf, txt = _scrolled_text(self, height=14)
        tf.pack(fill="both", expand=True, padx=24, pady=(0, 12))
        txt.insert("1.0", state.results_summary())
        txt.config(state="disabled")

        _btn(self, "← Back to Menu", self.app.go_home,
             color=BLUE, fg=BG, font=("TkDefaultFont", 11, "bold")).pack(pady=(0, 18))


class TranslateFrame(tk.Frame):
    def __init__(self, app: "App"):
        super().__init__(app, bg=BG)
        self.app    = app
        self._files: list = []
        self._build()

    def _build(self):
        top = tk.Frame(self, bg=BG2, pady=8)
        top.pack(fill="x")
        _btn(top, "← Back", self.app.go_home, color=BG2, fg=FG2).pack(side="left", padx=10)
        _label(top, "Translate Text Files", color=FG, size=14, bold=True, bg=BG2).pack(
            side="left", padx=8)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=24, pady=16)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        # file list
        lf = tk.Frame(body, bg=BG2)
        lf.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
        _label(lf, "TEXT FILES", color=FG2, size=9, bold=True, bg=BG2).pack(
            anchor="w", padx=6, pady=(6, 2))
        self.file_list = tk.Listbox(
            lf, bg=BG2, fg=FG,
            selectbackground=MAUVE, selectforeground=BG,
            relief="flat", font=("TkFixedFont", 11),
            activestyle="none", highlightthickness=0, bd=0,
        )
        sb = tk.Scrollbar(lf, command=self.file_list.yview, bg=BG3, troughcolor=BG2)
        self.file_list.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.file_list.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # right panel
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(3, weight=1)

        _label(right, "Save name  (leave blank to use filename):", color=FG2, size=10).pack(
            anchor="w", pady=(0, 4))
        self.name_var = tk.StringVar()
        tk.Entry(
            right, textvariable=self.name_var,
            bg=BG2, fg=FG, insertbackground=FG,
            font=("TkFixedFont", 12), relief="flat",
            highlightthickness=2, highlightcolor=MAUVE, highlightbackground=BG3,
        ).pack(fill="x", ipady=8, pady=(0, 10))

        btn_row = tk.Frame(right, bg=BG)
        btn_row.pack(fill="x", pady=(0, 14))
        _btn(btn_row, "Translate Selected", self._translate_one,
             color=MAUVE, fg=BG, font=("TkDefaultFont", 10, "bold")).pack(side="left", padx=(0, 8))
        _btn(btn_row, "Translate All", self._translate_all, color=BG3).pack(side="left")

        _label(right, "OUTPUT", color=FG2, size=9, bold=True).pack(anchor="w", pady=(0, 4))
        tf, self.log = _scrolled_text(right, height=20)
        tf.pack(fill="both", expand=True)

        self.refresh()

    def refresh(self):
        self.file_list.delete(0, "end")
        files = rp.list_saves(config["text_dir"], config["text_type"])
        for f in files:
            self.file_list.insert("end", "  " + f)
        self._files = files
        if files:
            self.file_list.selection_set(0)

    def _log(self, msg: str, color=FG):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _do_translate(self, filename: str, save_name: str):
        try:
            raw = open(config["text_dir"] + "/" + filename, errors="ignore").read()
            data, warnings, errors = Translate(raw).transformed()
            for w in warnings:
                self._log(f"  WARN : {w.as_string()}", YELLOW)
            for e in errors:
                self._log(f"  ERR  : {e.as_string()}", RED)
            if not warnings and not errors:
                self._log("  No errors.", GREEN)
            write_save(data, save_name)
            self._log(f"✓ Saved as '{save_name}'\n", GREEN)
        except Exception as exc:
            self._log(f"✗ {exc}\n", RED)

    def _translate_one(self):
        sel = self.file_list.curselection()
        if not sel:
            messagebox.showinfo("No selection", "Select a text file first.")
            return
        filename  = self._files[sel[0]]
        save_name = self.name_var.get().strip() or filename.rsplit(".", 1)[0]
        self._log(f"── {filename} → {save_name} ──")
        self._do_translate(filename, save_name)

    def _translate_all(self):
        if not self._files:
            self._log("No text files found.", YELLOW)
            return
        self._log(f"── Translating all {len(self._files)} file(s) ──")
        for f in self._files:
            name = f.rsplit(".", 1)[0]
            self._log(f"\n  {f}")
            self._do_translate(f, name)
        self._log("── Done ──", GREEN)


class LastRunsFrame(tk.Frame):
    def __init__(self, app: "App"):
        super().__init__(app, bg=BG)
        self.app        = app
        self._run_keys: list = []
        self._cache:    dict = {}
        self._build()

    def _build(self):
        top = tk.Frame(self, bg=BG2, pady=8)
        top.pack(fill="x")
        _btn(top, "← Back", self.app.go_home, color=BG2, fg=FG2).pack(side="left", padx=10)
        _label(top, "Last Runs", color=FG, size=14, bold=True, bg=BG2).pack(side="left", padx=8)
        _btn(top, "⟳ Refresh", self.refresh, color=BG2, fg=FG2).pack(side="right", padx=12)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=24, pady=16)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        # run list
        lf = tk.Frame(body, bg=BG2)
        lf.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
        self.run_list = tk.Listbox(
            lf, bg=BG2, fg=FG,
            selectbackground=TEAL, selectforeground=BG,
            relief="flat", font=("TkFixedFont", 10),
            activestyle="none", highlightthickness=0, bd=0,
        )
        sb = tk.Scrollbar(lf, command=self.run_list.yview, bg=BG3, troughcolor=BG2)
        self.run_list.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.run_list.pack(fill="both", expand=True, padx=6, pady=6)
        self.run_list.bind("<<ListboxSelect>>", self._on_select)

        # details panel
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)

        self.detail_header = _label(right, "Select a run to view details", color=FG2, size=11)
        self.detail_header.pack(anchor="w", pady=(0, 8))

        tf, self.detail_txt = _scrolled_text(right, height=20)
        tf.pack(fill="both", expand=True)

        _btn(right, "🗑  Delete Selected Run", self._delete_selected,
             color=RED, fg=BG).pack(anchor="w", pady=(10, 0))

        self.refresh()

    def refresh(self):
        self.run_list.delete(0, "end")
        c    = load_cache()
        keys = list(c["last_runs"].keys())
        keys.reverse()
        self._run_keys = keys
        self._cache    = c
        for k in keys:
            self.run_list.insert("end", "  " + k)
        self.detail_txt.config(state="normal")
        self.detail_txt.delete("1.0", "end")
        self.detail_txt.config(state="disabled")
        self.detail_header.config(text="Select a run to view details")

    def _on_select(self, _event=None):
        sel = self.run_list.curselection()
        if not sel:
            return
        key  = self._run_keys[sel[0]]
        data = self._cache["last_runs"].get(key, {})
        if isinstance(data, dict):
            text = (
                f"Save  : {data.get('save_name', '?')}\n"
                f"Score : {data.get('score', '?')}\n"
                f"Time  : {data.get('time', '?')}\n\n"
                f"── Wrong Answers ──\n"
                f"{data.get('summary', '(none)')}"
            )
        else:
            text = str(data)
        self.detail_header.config(text=key)
        self.detail_txt.config(state="normal")
        self.detail_txt.delete("1.0", "end")
        self.detail_txt.insert("1.0", text)
        self.detail_txt.config(state="disabled")

    def _delete_selected(self):
        sel = self.run_list.curselection()
        if not sel:
            return
        key = self._run_keys[sel[0]]
        if messagebox.askyesno("Delete run?", f"Delete:\n{key}"):
            del self._cache["last_runs"][key]
            save_cache(self._cache)
            self.refresh()


# ── Application root ──────────────────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"ReviewerPy  v{VERSION}")
        self.geometry("960x640")
        self.minsize(720, 480)
        self.configure(bg=BG)

        self._current:      tk.Frame | None = None
        self._review_frame: ReviewFrame | None = None

        self.main_menu       = MainMenuFrame(self)
        self.translate_frame = TranslateFrame(self)
        self.last_runs_frame = LastRunsFrame(self)

        self.go_home()

    def _swap(self, frame: tk.Frame):
        if self._current and self._current is not frame:
            self._current.pack_forget()
        frame.pack(fill="both", expand=True)
        self._current = frame

    def go_home(self):
        self.main_menu.refresh()
        self._swap(self.main_menu)

    def show_translate(self):
        self.translate_frame.refresh()
        self._swap(self.translate_frame)

    def show_last_runs(self):
        self.last_runs_frame.refresh()
        self._swap(self.last_runs_frame)

    def start_review(self, filename: str):
        try:
            data = load_save(filename)
        except Exception as exc:
            messagebox.showerror("Load error", str(exc))
            return
        if self._review_frame:
            self._review_frame.destroy()
        self._review_frame = ReviewFrame(self, filename, data)
        self._swap(self._review_frame)

    def show_results(self, state: ReviewState, save_name: str, elapsed: float):
        self._swap(ResultsFrame(self, state, save_name, elapsed))


if __name__ == "__main__":
    app = App()

    # make tkinter DPI-aware on Windows to avoid blurry text on high-DPI displays
    # cttro
    if os.name == 'nt':
        ctypes.windll.shcore.SetProcessDpiAwareness(1)

    app.mainloop()
