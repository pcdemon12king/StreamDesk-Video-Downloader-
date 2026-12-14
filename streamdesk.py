
#!/usr/bin/env python3
"""StreamDesk 2.0 - compact yt-dlp desktop frontend for Fedora/Linux."""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path

import customtkinter as ctk
import yt_dlp
from yt_dlp.utils import DownloadCancelled

APP_NAME = "StreamDesk"
HOME = Path.home()
DEFAULT_DIR = HOME / "Downloads"
APP_DATA = HOME / ".local" / "share" / "streamdesk"
HISTORY_FILE = APP_DATA / "history.json"


def human_size(value):
    if value is None:
        return "Unknown"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "Unknown"
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def fmt_resolution(item):
    if item.get("resolution"):
        return str(item["resolution"])
    w, h = item.get("width"), item.get("height")
    if w and h:
        return f"{w}x{h}"
    if item.get("vcodec") == "none":
        return "Audio only"
    return "Unknown"


class SafeLogger:
    def __init__(self, events):
        self.events = events

    def debug(self, msg):
        if msg and not str(msg).startswith("[debug]"):
            self.events.put(("log", str(msg)))

    def warning(self, msg):
        self.events.put(("log", "Warning: " + str(msg)))

    def error(self, msg):
        self.events.put(("log", "ERROR: " + str(msg)))


class ScrollableFormatDropdown(ctk.CTkFrame):
    """Compact dropdown with a scrollable list of available formats."""

    def __init__(self, master, values=None, command=None, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.values = list(values or [])
        self.command = command
        self.current_value = self.values[0] if self.values else ""
        self.popup = None
        self.scroll_frame = None

        self.button = ctk.CTkButton(
            self,
            text=self.current_value,
            height=34,
            corner_radius=8,
            anchor="w",
            command=self.open_menu
        )
        self.button.pack(fill="x", expand=True)

    def get(self):
        return self.current_value

    def set(self, value):
        self.current_value = value
        self.button.configure(text=value)

    def configure_values(self, values):
        self.values = list(values)
        if self.current_value not in self.values:
            self.set(self.values[0] if self.values else "")

    def _close_menu(self, event=None):
        if self.popup and self.popup.winfo_exists():
            self.popup.destroy()
        self.popup = None
        self.scroll_frame = None

    def _on_mousewheel(self, event):
        if not self.scroll_frame:
            return
        try:
            canvas = self.scroll_frame._parent_canvas
            if getattr(event, "num", None) == 4:
                canvas.yview_scroll(-3, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(3, "units")
            elif getattr(event, "delta", 0):
                amount = int(-event.delta / 120) if abs(event.delta) >= 120 else (-1 if event.delta > 0 else 1)
                canvas.yview_scroll(amount * 3, "units")
        except (tk.TclError, AttributeError):
            pass

    def open_menu(self):
        if self.popup and self.popup.winfo_exists():
            self._close_menu()
            return
        if not self.values:
            return

        self.update_idletasks()
        popup_width = max(self.winfo_width(), 450)
        popup_height = min(320, max(110, len(self.values) * 36 + 12))
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 4
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = max(5, min(x, screen_width - popup_width - 10))

        if y + popup_height > screen_height:
            y = max(10, self.winfo_rooty() - popup_height - 4)

        self.popup = ctk.CTkToplevel(self)
        self.popup.withdraw()
        self.popup.overrideredirect(True)
        self.popup.geometry(f"{popup_width}x{popup_height}+{x}+{y}")
        self.popup.configure(fg_color="#151d30")

        self.scroll_frame = ctk.CTkScrollableFrame(
            self.popup,
            width=popup_width - 18,
            height=popup_height - 14,
            fg_color="#151d30",
            scrollbar_button_color="#526987",
            scrollbar_button_hover_color="#75aaff",
            corner_radius=8
        )
        self.scroll_frame.pack(fill="both", expand=True, padx=6, pady=6)

        for value in self.values:
            selected = value == self.current_value
            item = ctk.CTkButton(
                self.scroll_frame,
                text=value,
                height=32,
                corner_radius=6,
                anchor="w",
                fg_color="#24518a" if selected else "transparent",
                hover_color="#263b59",
                text_color="#ffffff",
                command=lambda v=value: self.select(v)
            )
            item.pack(fill="x", padx=3, pady=2)

        self.scroll_frame.bind_all("<Button-4>", self._on_mousewheel, add="+")
        self.scroll_frame.bind_all("<Button-5>", self._on_mousewheel, add="+")
        self.scroll_frame.bind_all("<MouseWheel>", self._on_mousewheel, add="+")

        self.popup.deiconify()
        self.popup.lift()

    def select(self, value):
        self.set(value)
        self._close_menu()
        if self.command:
            self.command(value)

    def destroy(self):
        self._close_menu()
        super().destroy()


class StreamDesk(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.title("StreamDesk 2.0")
        self.geometry("820x690")
        self.minsize(700, 590)
        self.configure(fg_color="#0b1020")

        self.events = queue.Queue()
        self.formats = []
        self.format_map = {}
        self.info = None
        self.busy = False
        self.cancel_event = threading.Event()
        self.last_url = ""
        self.last_progress = 0.0
        self.display_progress = 0.0
        self.history = self._load_history()

        self.clipboard_enabled = tk.BooleanVar(value=True)
        self.playlist_var = tk.BooleanVar(value=False)
        self.meta_var = tk.BooleanVar(value=True)
        self.thumbnail_var = tk.BooleanVar(value=True)
        self.description_var = tk.BooleanVar(value=True)
        self.theme_var = tk.StringVar(value="dark")

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        self._build_ui()

        self.after(100, self._poll_events)
        self.after(180, self._animate_progress)
        self.after(1200, self._check_clipboard)

    def _card(self, parent, **kwargs):
        return ctk.CTkFrame(parent, corner_radius=14, fg_color="#151d30", **kwargs)

    def _build_ui(self):
        header = self._card(self)
        header.grid(row=0, column=0, padx=14, pady=(14, 7), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header, text="StreamDesk",
            font=ctk.CTkFont(size=23, weight="bold"),
            text_color="#f1f5ff"
        ).grid(row=0, column=0, padx=16, pady=(11, 0), sticky="w")

        ctk.CTkLabel(
            header, text="Video downloader  •  powered by yt-dlp",
            font=ctk.CTkFont(size=11), text_color="#91a0bd"
        ).grid(row=1, column=0, padx=17, pady=(0, 11), sticky="w")

        self.status = ctk.CTkLabel(
            header, text="READY", corner_radius=9,
            fg_color="#173d36", text_color="#9af0cf",
            font=ctk.CTkFont(size=10, weight="bold"),
            padx=12, pady=6
        )
        self.status.grid(row=0, column=1, rowspan=2, padx=14)

        source = self._card(self)
        source.grid(row=1, column=0, padx=14, pady=7, sticky="ew")
        source.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            source, text="VIDEO URL", text_color="#9aa9c4",
            font=ctk.CTkFont(size=10, weight="bold")
        ).grid(row=0, column=0, padx=13, pady=(11, 4), sticky="w")

        urlrow = ctk.CTkFrame(source, fg_color="transparent")
        urlrow.grid(row=1, column=0, padx=11, pady=(0, 8), sticky="ew")
        urlrow.grid_columnconfigure(0, weight=1)

        self.url_entry = ctk.CTkEntry(
            urlrow, height=36,
            placeholder_text="Paste a video or playlist URL…",
            corner_radius=9
        )
        self.url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 7))
        self.url_entry.bind("<Return>", lambda _e: self.check_formats())
        self.url_entry.bind("<FocusOut>", self._url_focus_out)

        self.check_btn = ctk.CTkButton(
            urlrow, text="Load qualities", width=118,
            height=36, corner_radius=9, command=self.check_formats
        )
        self.check_btn.grid(row=0, column=1)

        opts = ctk.CTkFrame(source, fg_color="transparent")
        opts.grid(row=2, column=0, padx=10, pady=(0, 9), sticky="ew")

        ctk.CTkCheckBox(
            opts, text="Playlist", variable=self.playlist_var,
            font=ctk.CTkFont(size=11)
        ).pack(side="left", padx=4)

        ctk.CTkCheckBox(
            opts, text="Clipboard detection", variable=self.clipboard_enabled,
            font=ctk.CTkFont(size=11)
        ).pack(side="left", padx=13)

        ctk.CTkLabel(
            opts, text="Save to", text_color="#91a0bd",
            font=ctk.CTkFont(size=11)
        ).pack(side="left", padx=(10, 5))

        self.folder_var = tk.StringVar(value=str(DEFAULT_DIR))
        self.folder_entry = ctk.CTkEntry(opts, textvariable=self.folder_var, height=29)
        self.folder_entry.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            opts, text="…", width=34, height=29, command=self.browse
        ).pack(side="left", padx=(5, 2))

        quality = self._card(self)
        quality.grid(row=2, column=0, padx=14, pady=7, sticky="nsew")
        quality.grid_columnconfigure(0, weight=1)
        quality.grid_rowconfigure(2, weight=1)

        top = ctk.CTkFrame(quality, fg_color="transparent")
        top.grid(row=0, column=0, padx=13, pady=(10, 4), sticky="ew")

        ctk.CTkLabel(
            top, text="AVAILABLE QUALITIES & FORMATS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#9aa9c4"
        ).pack(side="left")

        self.format_count = ctk.CTkLabel(
            top, text="Waiting for URL", text_color="#91a0bd",
            font=ctk.CTkFont(size=10)
        )
        self.format_count.pack(side="right")

        selectrow = ctk.CTkFrame(quality, fg_color="transparent")
        selectrow.grid(row=1, column=0, padx=12, pady=4, sticky="ew")
        selectrow.grid_columnconfigure(0, weight=1)

        self.format_choice = ScrollableFormatDropdown(
            selectrow,
            values=["Best available (auto)"],
            command=self._selected_format
        )
        self.format_choice.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.size_label = ctk.CTkLabel(
            selectrow, text="Size: varies",
            text_color="#b9c7df", font=ctk.CTkFont(size=10)
        )
        self.size_label.grid(row=0, column=1)

        self.format_text = ctk.CTkTextbox(
            quality, height=155, corner_radius=9,
            font=ctk.CTkFont(family="monospace", size=10),
            wrap="none"
        )
        self.format_text.grid(row=2, column=0, padx=12, pady=(5, 11), sticky="nsew")
        self._set_text(
            self.format_text,
            "Paste a URL and press Enter or Load qualities.\n"
            "All formats supplied by the website will appear here."
        )

        bottom = self._card(self)
        bottom.grid(row=3, column=0, padx=14, pady=(7, 14), sticky="nsew")
        bottom.grid_columnconfigure(0, weight=1)
        bottom.grid_rowconfigure(4, weight=1)

        actions = ctk.CTkFrame(bottom, fg_color="transparent")
        actions.grid(row=0, column=0, padx=12, pady=(10, 4), sticky="ew")

        self.download_btn = ctk.CTkButton(
            actions, text="Download", width=112, height=35,
            corner_radius=9, command=self.start_download, state="disabled"
        )
        self.download_btn.pack(side="left")

        self.cancel_btn = ctk.CTkButton(
            actions, text="Cancel", width=72, height=35,
            corner_radius=9, fg_color="#512b38",
            hover_color="#71374a", command=self.cancel_download,
            state="disabled"
        )
        self.cancel_btn.pack(side="left", padx=7)

        self.progress_label = ctk.CTkLabel(
            actions, text="Ready for a URL", text_color="#9aa9c4",
            font=ctk.CTkFont(size=10)
        )
        self.progress_label.pack(side="left", padx=8)

        self.progress = ctk.CTkProgressBar(
            bottom, height=9, corner_radius=8, progress_color="#55a7ff"
        )
        self.progress.grid(row=1, column=0, padx=14, pady=(3, 8), sticky="ew")
        self.progress.set(0)

        extra = ctk.CTkFrame(bottom, fg_color="transparent")
        extra.grid(row=2, column=0, padx=12, pady=(0, 4), sticky="ew")

        ctk.CTkCheckBox(
            extra, text="Save metadata", variable=self.meta_var,
            font=ctk.CTkFont(size=10)
        ).pack(side="left", padx=3)

        ctk.CTkCheckBox(
            extra, text="Thumbnail", variable=self.thumbnail_var,
            font=ctk.CTkFont(size=10)
        ).pack(side="left", padx=10)

        ctk.CTkCheckBox(
            extra, text="Description", variable=self.description_var,
            font=ctk.CTkFont(size=10)
        ).pack(side="left", padx=3)

        tools = ctk.CTkFrame(extra, fg_color="transparent")
        tools.pack(side="right")

        ctk.CTkButton(
            tools, text="History", width=65, height=26,
            command=self.show_history
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            tools, text="Diagnostics", width=82, height=26,
            command=self.show_diagnostics
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            tools, text="Clear log", width=65, height=26,
            command=lambda: self._set_text(self.log_box, "")
        ).pack(side="left", padx=3)

        ctk.CTkLabel(
            bottom, text="ACTIVITY / TROUBLESHOOTING LOG",
            text_color="#91a0bd", font=ctk.CTkFont(size=9, weight="bold")
        ).grid(row=3, column=0, padx=14, pady=(4, 2), sticky="nw")

        self.log_box = ctk.CTkTextbox(
            bottom, height=78, corner_radius=8,
            font=ctk.CTkFont(family="monospace", size=9), wrap="word"
        )
        self.log_box.grid(row=4, column=0, padx=12, pady=(0, 10), sticky="nsew")
        self._log("Ready. Enter a URL; qualities can load automatically when you press Enter.")

    def _set_text(self, widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def _log(self, value):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", str(value).rstrip() + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _set_busy(self, busy, status=None):
        self.busy = busy
        self.check_btn.configure(state="disabled" if busy else "normal")
        self.download_btn.configure(
            state="normal" if (not busy and self.formats) else "disabled"
        )
        self.cancel_btn.configure(
            state="normal" if busy and status == "DOWNLOADING" else "disabled"
        )
        self.status.configure(
            text=status or ("WORKING" if busy else "READY"),
            fg_color="#59451e" if busy else (
                "#512b38" if status == "ERROR" else "#173d36"
            )
        )

    def _url_focus_out(self, _event=None):
        self.after(250, self._auto_check_if_new)

    def _auto_check_if_new(self):
        url = self.url_entry.get().strip()
        if url and url != self.last_url and not self.busy:
            self.check_formats()

    def _check_clipboard(self):
        if self.clipboard_enabled.get() and not self.busy:
            try:
                value = self.clipboard_get().strip()
                if value.startswith(("https://", "http://")) and value != self.url_entry.get().strip():
                    self.url_entry.delete(0, "end")
                    self.url_entry.insert(0, value)
                    self._log("URL detected from clipboard.")
                    self.check_formats()
            except tk.TclError:
                pass
        self.after(1200, self._check_clipboard)

    def browse(self):
        folder = filedialog.askdirectory(
            initialdir=self.folder_var.get() or str(DEFAULT_DIR)
        )
        if folder:
            self.folder_var.set(folder)

    def _extract_options(self):
        return {
            "quiet": True,
            "no_warnings": False,
            "noplaylist": not self.playlist_var.get(),
            "socket_timeout": 30,
            "retries": 3
        }

    def check_formats(self):
        url = self.url_entry.get().strip()
        if not url:
            messagebox.showwarning("StreamDesk", "Paste a video URL first.")
            return
        if self.busy:
            return

        self.last_url = url
        self.formats = []
        self.format_map = {}
        self.download_btn.configure(state="disabled")
        self.format_count.configure(text="Loading…")
        self._set_busy(True, "CHECKING")
        self._log("Checking URL and fetching every format exposed by the site…")

        threading.Thread(
            target=self._check_worker,
            args=(url, self.playlist_var.get()),
            daemon=True
        ).start()

    def _check_worker(self, url, playlist):
        try:
            opts = {
                "quiet": True, "no_warnings": False,
                "noplaylist": not playlist, "skip_download": True,
                "socket_timeout": 30, "retries": 3
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)

            is_playlist = bool(info and info.get("_type") in ("playlist", "multi_video"))

            if is_playlist:
                entries = [e for e in (info.get("entries") or []) if e]
                if not entries:
                    raise RuntimeError("No playable videos were found in this playlist.")
                first = entries[0]
                first_url = first.get("webpage_url") or first.get("url")
                if not first_url:
                    raise RuntimeError("Could not inspect the first playlist item.")

                with yt_dlp.YoutubeDL({
                    "quiet": True, "no_warnings": True,
                    "noplaylist": True, "socket_timeout": 30, "retries": 2
                }) as ydl:
                    sample = ydl.extract_info(first_url, download=False)

                info_formats = sample.get("formats", []) if sample else []
                title = info.get("title") or "Playlist"
                count = info.get("playlist_count") or len(entries)
            else:
                info_formats = (info or {}).get("formats") or []
                title = (info or {}).get("title") or "Video"
                count = 1

            self.events.put(("formats", info_formats, title, count, is_playlist, info or {}))
        except Exception as exc:
            self.events.put(("failure", "Format check failed", str(exc)))

    def _selected_format(self, choice):
        f = self.format_map.get(choice)
        size = (f or {}).get("filesize") or (f or {}).get("filesize_approx")
        self.size_label.configure(
            text=f"Size: {human_size(size) if size else 'varies'}"
        )

    def _render_formats(self, formats, title, count, is_playlist, info):
        self.formats = formats
        self.info = info
        self.format_map = {}

        # FIXED: valid playlist/single-video scope string.
        lines = [
            f"Title: {title}",
            f"Scope: {('Playlist (' + str(count) + ' items; list is first item)' if is_playlist else 'Single video')}",
            "",
            f"{'ID':<9} {'QUALITY':<12} {'EXT':<5} {'SIZE':<12} {'STREAM / CODEC'}",
            "-" * 76
        ]

        choices = ["Best available (auto)"]
        for f in formats:
            fid = str(f.get("format_id", "?"))
            res = fmt_resolution(f)
            ext = f.get("ext") or "?"
            size = f.get("filesize") or f.get("filesize_approx")
            v = f.get("vcodec") or "?"
            a = f.get("acodec") or "?"
            kind = "audio" if v == "none" else "video+audio" if a != "none" else "video only"

            lines.append(
                f"{fid[:8]:<9} {res[:11]:<12} {ext[:5]:<5} "
                f"{human_size(size)[:11]:<12} {kind}  {v}/{a}"
            )

            label = f"{fid}  •  {res}  •  {ext}  •  {human_size(size)}"
            if label in self.format_map:
                label += f" ({len(choices)})"
            self.format_map[label] = f
            choices.append(label)

        self.format_choice.configure_values(choices)
        self.format_choice.set(choices[0])
        self.size_label.configure(text="Size: best available")
        self._set_text(self.format_text, "\n".join(lines))
        self.format_count.configure(text=f"{len(formats)} formats")
        self._log(f"Loaded {len(formats)} formats for {title}.")
        self._set_busy(False)

    def start_download(self):
        url = self.url_entry.get().strip()
        folder = Path(os.path.expanduser(self.folder_var.get().strip()))

        if not url:
            messagebox.showwarning("StreamDesk", "Paste a video URL.")
            return
        if not folder.is_dir():
            messagebox.showwarning("StreamDesk", "Choose an existing download folder.")
            return
        if self.busy:
            return

        selected = self.format_map.get(self.format_choice.get())
        if selected:
            fid = str(selected.get("format_id"))
            if selected.get("vcodec") == "none":
                fmt = fid
            elif selected.get("acodec") == "none":
                fmt = f"{fid}+bestaudio/{fid}"
            else:
                fmt = fid
        else:
            fmt = "bv*+ba/b"

        playlist = self.playlist_var.get()
        template = (
            str(folder / "%(playlist_title)s" / "%(playlist_index)03d - %(title)s.%(ext)s")
            if playlist else str(folder / "%(title)s.%(ext)s")
        )

        self.cancel_event.clear()
        self.progress.set(0)
        self.last_progress = 0
        self.display_progress = 0
        self.progress_label.configure(text="Starting…")
        self._set_busy(True, "DOWNLOADING")
        self._log("Starting download. yt-dlp will retry temporary network and fragment failures.")

        settings = {
            "metadata": self.meta_var.get(),
            "thumbnail": self.thumbnail_var.get(),
            "description": self.description_var.get()
        }
        threading.Thread(
            target=self._download_worker,
            args=(url, fmt, template, playlist, settings),
            daemon=True
        ).start()

    def cancel_download(self):
        self.cancel_event.set()
        self._log("Cancel requested. Waiting for yt-dlp to stop safely…")
        self.cancel_btn.configure(state="disabled")

    def _download_worker(self, url, fmt, template, playlist, settings):
        def hook(data):
            if self.cancel_event.is_set():
                raise DownloadCancelled("Cancelled by user")

            if data.get("status") == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                done = data.get("downloaded_bytes") or 0
                pct = min(1.0, done / total) if total else 0
                self.events.put((
                    "progress", pct, data.get("speed"),
                    data.get("eta"), done, total
                ))
            elif data.get("status") == "finished":
                self.events.put(("log", "Media transfer finished; post-processing may continue…"))

        opts = {
            "format": fmt,
            "outtmpl": template,
            "noplaylist": not playlist,
            "continuedl": True,
            "retries": 15,
            "fragment_retries": 15,
            "retry_sleep": {"fragment": 4},
            "concurrent_fragment_downloads": 4,
            "socket_timeout": 90,
            "progress_hooks": [hook],
            "quiet": True,
            "no_warnings": False,
            "logger": SafeLogger(self.events),
            "merge_output_format": "mp4",
            "writeinfojson": settings["metadata"],
            "writethumbnail": settings["thumbnail"],
            "writedescription": settings["description"]
        }

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                code = ydl.download([url])
            if self.cancel_event.is_set():
                self.events.put(("cancelled",))
            else:
                self.events.put(("complete", code, template))
        except DownloadCancelled:
            self.events.put(("cancelled",))
        except Exception as exc:
            self.events.put(("failure", "Download failed", str(exc)))

    def _animate_progress(self):
        delta = self.last_progress - self.display_progress
        if abs(delta) > 0.001:
            self.display_progress += delta * 0.28
            self.progress.set(max(0, min(1, self.display_progress)))
        self.after(35, self._animate_progress)

    def _load_history(self):
        try:
            return json.loads(HISTORY_FILE.read_text())
        except Exception:
            return []

    def _save_history(self, entry):
        APP_DATA.mkdir(parents=True, exist_ok=True)
        self.history.insert(0, entry)
        self.history = self.history[:100]
        try:
            HISTORY_FILE.write_text(json.dumps(self.history, indent=2))
        except OSError as exc:
            self._log(f"Could not save history: {exc}")

    def show_history(self):
        win = ctk.CTkToplevel(self)
        win.title("Download history")
        win.geometry("560x390")
        box = ctk.CTkTextbox(win, font=ctk.CTkFont(size=11))
        box.pack(fill="both", expand=True, padx=12, pady=12)

        if not self.history:
            box.insert("end", "No completed downloads recorded yet.")
        else:
            for item in self.history:
                box.insert(
                    "end",
                    f"{item.get('date', '')}  |  {item.get('title', 'Video')}\n"
                    f"{item.get('url', '')}\n"
                    f"{item.get('folder', '')}\n\n"
                )
        box.configure(state="disabled")

    def show_diagnostics(self):
        import shutil
        import platform
        import socket

        lines = [
            "STREAMDESK DIAGNOSTIC REPORT",
            f"Python: {platform.python_version()}",
            f"Platform: {platform.platform()}",
            f"yt-dlp: {yt_dlp.version.__version__}",
            f"FFmpeg: {shutil.which('ffmpeg') or 'Not found'}",
            f"Download folder exists: {Path(self.folder_var.get()).is_dir()}",
            f"Current URL entered: {'Yes' if self.url_entry.get().strip() else 'No'}",
            "",
            "Network test: DNS lookup for www.google.com"
        ]

        try:
            socket.getaddrinfo("www.google.com", 443)
            lines.append("DNS lookup: OK")
        except Exception as exc:
            lines.append(f"DNS lookup failed: {type(exc).__name__}: {exc}")

        lines += [
            "",
            "Recent activity log:",
            self.log_box.get("1.0", "end").strip(),
            "",
            "Privacy: cookies, passwords and browser profile data are not included."
        ]
        report = "\n".join(lines)

        win = ctk.CTkToplevel(self)
        win.title("Diagnostics")
        win.geometry("620x440")
        box = ctk.CTkTextbox(
            win, font=ctk.CTkFont(family="monospace", size=10)
        )
        box.pack(fill="both", expand=True, padx=12, pady=12)
        box.insert("end", report)
        box.configure(state="disabled")

        def copy_report():
            self.clipboard_clear()
            self.clipboard_append(report)
            self._log("Diagnostic report copied to clipboard.")

        ctk.CTkButton(win, text="Copy report", command=copy_report).pack(pady=(0, 12))

    def _handle_failure(self, title, detail):
        self._log(f"{title}: {detail}")
        low = detail.lower()

        if any(s in low for s in (
            "name or service not known",
            "temporary failure in name resolution",
            "getaddrinfo", "dns"
        )):
            hint = "Likely DNS/network lookup issue. Check your connection, then retry."
        elif "403" in low or "forbidden" in low:
            hint = "The site refused the request. It may require access, a supported client, or a later retry."
        elif "429" in low or "too many requests" in low:
            hint = "The site may be rate-limiting requests. Wait before trying again."
        elif "ffmpeg" in low:
            hint = "FFmpeg may be missing or unable to process this format. Check that FFmpeg is installed."
        elif "format" in low:
            hint = "The selected format may no longer be available. Reload qualities and choose another."
        elif "space" in low or "no space" in low:
            hint = "The destination drive may be out of space. Check available storage."
        else:
            hint = "Open Diagnostics and copy the report if you want help investigating this error."

        self._log("Suggested action: " + hint)
        self.format_count.configure(text="Problem — see activity log")
        self._set_busy(False, "ERROR")
        messagebox.showerror(title, f"{detail}\n\nSuggested action:\n{hint}")

    def _poll_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]

                if kind == "formats":
                    self._render_formats(*event[1:])

                elif kind == "progress":
                    _, pct, speed, eta, done, total = event
                    self.last_progress = pct
                    sp = f"{speed / 1024:.1f} KiB/s" if speed else "speed unknown"
                    et = f"{eta}s left" if eta is not None else "ETA unknown"
                    self.progress_label.configure(
                        text=f"{pct * 100:.1f}% • {sp} • {et} • {human_size(done)} / {human_size(total)}"
                    )

                elif kind == "log":
                    self._log(event[1])

                elif kind == "complete":
                    _, code, template = event
                    self.last_progress = 1
                    self.progress_label.configure(text="Finished — check your download folder")
                    self._log(f"Download task finished (yt-dlp exit code {code}).")
                    self._save_history({
                        "date": time.strftime("%Y-%m-%d %H:%M"),
                        "title": (self.info or {}).get("title", "Video"),
                        "url": self.url_entry.get().strip(),
                        "folder": str(Path(template).parent)
                    })
                    self._set_busy(False, "DONE")

                elif kind == "cancelled":
                    self._log("Download cancelled. Partial files may be resumable on the next attempt.")
                    self.progress_label.configure(text="Cancelled")
                    self._set_busy(False, "READY")

                elif kind == "failure":
                    self._handle_failure(event[1], event[2])

        except queue.Empty:
            pass

        self.after(100, self._poll_events)


if __name__ == "__main__":
    app = StreamDesk()
    app.mainloop()
