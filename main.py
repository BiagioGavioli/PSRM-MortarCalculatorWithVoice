"""Tkinter + Pillow desktop application: Squad 44 Mortar Ballistic Calculator with voice control."""

from __future__ import annotations

import argparse
import math
import queue
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from ballistics import (
    BallisticTable,
    FiringSolution,
    GridCoordinate,
    MapConfig,
    TargetLocation,
    calculate_firing_solution,
    grid_to_pixel,
    load_ballistics,
    load_maps_config,
    parse_grid_coordinate,
    pixel_to_grid,
)
from voice_listener import VoiceEvent, VoiceListener, find_vosk_model_dir, parse_voice_command

SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}

LANG_DISPLAY_TO_CODE: dict[str, str] = {
    "English": "en",
    "Italiano": "it",
}
LANG_CODE_TO_DISPLAY: dict[str, str] = {v: k for k, v in LANG_DISPLAY_TO_CODE.items()}

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "window_title": "Squad 44 — Mortar Ballistic Calculator (Voice Control)",
        "lbl_map": "Map:",
        "lbl_manual_coord": "Manual coord (e.g. A6-4-3):",
        "btn_set_target": "Set Target",
        "btn_fit_map": "Fit Map",
        "btn_clear_target": "Clear Target",
        "btn_reload_config": "Reload Config",
        "lbl_lang": "Lang:",
        "btn_pause_mic": "Pause Mic",
        "btn_start_mic": "Start Mic",
        "btn_vosk_model": "Vosk Model...",
        "mic_init": "Initializing microphone...",
        "last_cmd_none": "Last command: none",
        "last_cmd_voice": 'Last command [{ts}]: "{raw}" -> {coord}',
        "last_cmd_manual": "Manual input [{ts}]: {coord}",
        "last_cmd_error": "Voice command error: {err}",
        "choose_model_title": "Select Vosk model folder (e.g. vosk-model-small-en-us-0.15)",
        "no_maps_canvas": (
            "No maps found in '/maps' folder.\n"
            "Add PNG or JPG files in '/maps' and configure 'maps_config.json'."
        ),
        "err_maps_cfg_title": "maps_config.json Error",
        "err_ballistics_title": "ballistics.json Error",
        "err_map_missing_title": "Map Not Found",
        "err_map_missing_body": "Missing file: {path}",
        "err_map_load_title": "Map Load Error",
        "err_map_load_body": "Unable to open {filename}:\n{exc}",
        "warn_no_map_title": "No Map",
        "warn_no_map_body": "Select a valid map in /maps first.",
        "info_oob_title": "Coordinate Warning",
        "info_oob_body": (
            "Coordinate {coord} falls outside the map image bounds.\n"
            "Check width_meters, height_meters, and grid_offset in maps_config.json."
        ),
        "warn_invalid_coord_title": "Invalid Coordinate",
        "hud_title": "BALLISTIC SOLUTION",
        "hud_no_map": "No map",
        "hud_mortar_prompt": "Double left-click on map",
        "hud_target_wait": "Waiting for coordinate...",
        "hud_out_of_bounds": " (off map)",
        "hud_mortar_lbl": "Mortar:  {val}",
        "hud_target_lbl": "Target:  {val}",
        "hud_too_close": "TOO CLOSE",
        "hud_out_of_range": "OUT OF RANGE",
        "hud_min_range": "Minimum range: {val} m",
        "hud_max_range": "Maximum range: {val} m",
        "hud_need_both": "Place mortar and target to calculate",
        "hud_exact_mil": "Exact: {val} mil  |  {name}",
        "hud_distance": "DISTANCE",
        "hud_azimuth": "AZIMUTH",
        "hud_elevation": "ELEVATION",
        "badge_mortar": "MORTAR",
        "badge_target": "TARGET",
        "manual_target": "Manual",
        "cursor_lbl": "Cursor",
        "bottom_hint": (
            "Zoom: {zoom}%  |  {cursor}  |  "
            "Double-click LMB: Mortar  •  Drag Mortar/Target: Move  •  "
            "RMB/MMB Drag: Pan  •  Wheel: Zoom  •  Shift+Click: Target"
        ),
        "voice_listening": "Listening... ({model}, {rate} Hz)",
        "voice_listening_partial": "Listening... ({text})",
        "voice_wake": "Waiting for coordinates...{suffix}",
        "voice_loading": "Loading Vosk model ({model})...",
        "voice_stopped": "Microphone paused.",
        "voice_missing_libs": "Voice libraries missing ({lib}). Use manual input or run: pip install -r requirements.txt",
        "voice_missing_model": "Vosk model not found ('./model' or 'vosk-model*'). Extract a model or select folder.",
        "voice_vosk_error": "Vosk init error: {err}",
        "voice_audio_error": "Microphone/audio error: {err}",
    },
    "it": {
        "window_title": "Squad 44 — Calcolatore Balistico Mortaio (Controllo Vocale)",
        "lbl_map": "Mappa:",
        "lbl_manual_coord": "Coord manuale (es. A6-4-3):",
        "btn_set_target": "Imposta Target",
        "btn_fit_map": "Centra Mappa",
        "btn_clear_target": "Pulisci Target",
        "btn_reload_config": "Ricarica Config",
        "lbl_lang": "Lingua:",
        "btn_pause_mic": "Pausa Mic",
        "btn_start_mic": "Avvia Mic",
        "btn_vosk_model": "Modello Vosk...",
        "mic_init": "Inizializzazione microfono...",
        "last_cmd_none": "Ultimo comando: nessuno",
        "last_cmd_voice": 'Ultimo comando [{ts}]: "{raw}" -> {coord}',
        "last_cmd_manual": "Input manuale [{ts}]: {coord}",
        "last_cmd_error": "Errore comando vocale: {err}",
        "choose_model_title": "Seleziona la cartella del modello Vosk (es. vosk-model-small-en-us-0.15)",
        "no_maps_canvas": (
            "Nessuna mappa trovata nella cartella '/maps'.\n"
            "Inserisci file PNG o JPG in '/maps' e configura 'maps_config.json'."
        ),
        "err_maps_cfg_title": "Errore maps_config.json",
        "err_ballistics_title": "Errore ballistics.json",
        "err_map_missing_title": "Mappa non trovata",
        "err_map_missing_body": "File mancante: {path}",
        "err_map_load_title": "Errore caricamento mappa",
        "err_map_load_body": "Impossibile aprire {filename}:\n{exc}",
        "warn_no_map_title": "Nessuna mappa",
        "warn_no_map_body": "Seleziona prima una mappa valida in /maps.",
        "info_oob_title": "Attenzione Coordinate",
        "info_oob_body": (
            "La coordinata {coord} cade fuori dai bordi dell'immagine della mappa.\n"
            "Verifica width_meters, height_meters e grid_offset in maps_config.json."
        ),
        "warn_invalid_coord_title": "Coordinata non valida",
        "hud_title": "SOLUZIONE BALISTICA",
        "hud_no_map": "Nessuna mappa",
        "hud_mortar_prompt": "Doppio click sx sulla mappa",
        "hud_target_wait": "In attesa coordinata...",
        "hud_out_of_bounds": " (fuori mappa)",
        "hud_mortar_lbl": "Mortaio: {val}",
        "hud_target_lbl": "Target:  {val}",
        "hud_too_close": "TROPPO VICINO",
        "hud_out_of_range": "FUORI PORTATA",
        "hud_min_range": "Portata minima: {val} m",
        "hud_max_range": "Portata massima: {val} m",
        "hud_need_both": "Piazza mortaio e bersaglio per calcolare",
        "hud_exact_mil": "Esatto: {val} mil  |  {name}",
        "hud_distance": "DISTANZA",
        "hud_azimuth": "AZIMUTH",
        "hud_elevation": "ELEVAZIONE",
        "badge_mortar": "MORTAIO",
        "badge_target": "TARGET",
        "manual_target": "Manuale",
        "cursor_lbl": "Cursore",
        "bottom_hint": (
            "Zoom: {zoom}%  |  {cursor}  |  "
            "Doppio click sx: Mortaio  •  Drag Mortaio/Target: Sposta  •  "
            "Click dx/centrale: Pan  •  Rotella: Zoom  •  Shift+Click: Target"
        ),
        "voice_listening": "In ascolto... ({model}, {rate} Hz)",
        "voice_listening_partial": "In ascolto... ({text})",
        "voice_wake": "In attesa coordinate...{suffix}",
        "voice_loading": "Caricamento modello Vosk ({model})...",
        "voice_stopped": "Microfono in pausa.",
        "voice_missing_libs": "Librerie vocali mancanti ({lib}). Usa il campo manuale o esegui: pip install -r requirements.txt",
        "voice_missing_model": "Modello Vosk non trovato ('./model' o 'vosk-model*'). Estrai un modello o seleziona la cartella.",
        "voice_vosk_error": "Errore inizializzazione Vosk: {err}",
        "voice_audio_error": "Errore microfono/audio: {err}",
    },
}


class MortarCalculatorApp:
    """Main desktop window for the Squad 44 mortar ballistic calculator."""

    def __init__(self, root: tk.Tk, base_dir: Path | None = None, lang: str = "en") -> None:
        self.root = root
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        self.maps_dir = self.base_dir / "maps"
        self.maps_config_path = self.base_dir / "maps_config.json"
        self.ballistics_path = self.base_dir / "ballistics.json"
        self.lang: str = lang if lang in TRANSLATIONS else "en"

        self.root.title(self._t("window_title"))
        self.root.geometry("1280x840")
        self.root.minsize(920, 640)
        self.root.configure(bg="#0f172a")

        # Config and data state
        self.map_configs: dict[str, MapConfig] = {}
        self.default_map_config: MapConfig | None = None
        self.current_map_cfg: MapConfig | None = None
        self.ballistic_table: BallisticTable | None = None
        self.available_maps: list[str] = []

        # Image and canvas camera state
        self._map_image: Image.Image | None = None
        self._photo_image: ImageTk.PhotoImage | None = None
        self.zoom: float = 1.0
        self.min_zoom: float = 0.08
        self.max_zoom: float = 14.0
        self.view_x: float = 0.0
        self.view_y: float = 0.0
        self._initial_fit_pending: bool = True

        # Marker interaction state
        self.mortar_px: tuple[float, float] | None = None
        self.target_px: tuple[float, float] | None = None
        self.target_label: str = ""
        self._target_is_manual_fallback: bool = False
        self.target_loc: TargetLocation | None = None
        self.current_solution: FiringSolution | None = None
        self._cursor_img_px: tuple[float, float] | None = None

        self._dragging_mortar: bool = False
        self._dragging_target: bool = False
        self._panning: bool = False
        self._pan_last_xy: tuple[int, int] = (0, 0)

        # Voice state (auto-detects ./model or vosk-model* on startup)
        self.voice_queue: queue.Queue[VoiceEvent] = queue.Queue()
        detected_model = find_vosk_model_dir(self.base_dir)
        self.voice_listener = VoiceListener(
            self.voice_queue,
            self.base_dir,
            model_path=detected_model,
        )
        self._voice_state: str = "stopped"
        self._voice_status_code: str = "init"
        self._voice_status_meta: tuple[str, ...] = ()
        self._voice_status_msg: str = self._t("mic_init")
        self._last_heard_msg: str = ""
        self._partial_msg: str = ""
        self._last_cmd_record: tuple[str, str, str, str] = ("none", "", "", "")

        # Tkinter variables
        self.map_var = tk.StringVar()
        self.manual_coord_var = tk.StringVar()
        self.lang_var = tk.StringVar(value=LANG_CODE_TO_DISPLAY[self.lang])
        self.mic_status_var = tk.StringVar(value=self._t("mic_init"))
        self.last_cmd_var = tk.StringVar(value=self._t("last_cmd_none"))

        self._setup_styles()
        self._build_ui()
        self._bind_events()

        self._load_configs(show_errors=False)
        self._refresh_map_list(select_first=True)
        self._start_voice_listener()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_after_id: str | None = self.root.after(80, self._poll_voice_events)

    def _t(self, key: str, **kwargs: object) -> str:
        text = TRANSLATIONS.get(self.lang, TRANSLATIONS["en"]).get(
            key, TRANSLATIONS["en"].get(key, key)
        )
        return text.format(**kwargs) if kwargs else text

    def set_language(self, lang: str) -> None:
        """Cambia la lingua dell'interfaccia ('en' o 'it') aggiornando subito testi e HUD."""
        if lang not in TRANSLATIONS or lang == self.lang:
            return
        self.lang = lang
        self.lang_var.set(LANG_CODE_TO_DISPLAY[lang])
        self._apply_language()

    def _apply_language(self) -> None:
        self.root.title(self._t("window_title"))
        self.map_lbl.configure(text=self._t("lbl_map"))
        self.manual_lbl.configure(text=self._t("lbl_manual_coord"))
        self.set_target_btn.configure(text=self._t("btn_set_target"))
        self.fit_map_btn.configure(text=self._t("btn_fit_map"))
        self.clear_target_btn.configure(text=self._t("btn_clear_target"))
        self.reload_btn.configure(text=self._t("btn_reload_config"))
        self.lang_lbl.configure(text=self._t("lbl_lang"))
        self.vosk_model_btn.configure(text=self._t("btn_vosk_model"))

        if self._voice_state in {"disabled", "error", "stopped"}:
            self.toggle_mic_btn.configure(text=self._t("btn_start_mic"))
        else:
            self.toggle_mic_btn.configure(text=self._t("btn_pause_mic"))

        if self._target_is_manual_fallback and self.target_px is not None:
            self.target_label = self._t("manual_target")

        self._voice_status_msg = self._format_voice_status(
            self._voice_status_code, self._voice_status_meta, self._voice_status_msg
        )
        if self._partial_msg and self._voice_state == "listening":
            self.mic_status_var.set(self._t("voice_listening_partial", text=self._partial_msg))
        else:
            self.mic_status_var.set(self._voice_status_msg)

        self._refresh_last_command_label()
        self._redraw_canvas()

    def _refresh_last_command_label(self) -> None:
        kind, ts, raw, coord = self._last_cmd_record
        if kind == "voice":
            self.last_cmd_var.set(self._t("last_cmd_voice", ts=ts, raw=raw, coord=coord))
        elif kind == "manual":
            self.last_cmd_var.set(self._t("last_cmd_manual", ts=ts, coord=coord))
        elif kind == "error":
            self.last_cmd_var.set(self._t("last_cmd_error", err=raw))
        else:
            self.last_cmd_var.set(self._t("last_cmd_none"))

    def _format_voice_status(
        self, code: str, meta: tuple[str, ...], fallback: str
    ) -> str:
        if code == "init":
            return self._t("mic_init")
        if code == "listening" and len(meta) >= 2:
            return self._t("voice_listening", model=meta[0], rate=meta[1])
        if code == "wake":
            suffix = meta[0] if meta else ""
            return self._t("voice_wake", suffix=suffix)
        if code == "loading" and meta:
            return self._t("voice_loading", model=meta[0])
        if code == "stopped":
            return self._t("voice_stopped")
        if code == "missing_libs" and meta:
            return self._t("voice_missing_libs", lib=meta[0])
        if code == "missing_model":
            return self._t("voice_missing_model")
        if code == "vosk_error" and meta:
            return self._t("voice_vosk_error", err=meta[0])
        if code == "audio_error" and meta:
            return self._t("voice_audio_error", err=meta[0])
        return fallback

    def _setup_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background="#111827")
        style.configure("Toolbar.TFrame", background="#1e293b")
        style.configure("VoiceBar.TFrame", background="#0f172a")
        style.configure(
            "TLabel",
            background="#1e293b",
            foreground="#e2e8f0",
            font=("Segoe UI", 10),
        )
        style.configure(
            "Voice.TLabel",
            background="#0f172a",
            foreground="#cbd5e1",
            font=("Segoe UI", 9),
        )
        style.configure(
            "TButton",
            background="#334155",
            foreground="#f8fafc",
            borderwidth=0,
            padding=(10, 5),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "TButton",
            background=[("active", "#475569"), ("pressed", "#0284c7")],
        )
        style.configure(
            "Accent.TButton",
            background="#0284c7",
            foreground="#ffffff",
            borderwidth=0,
            padding=(12, 5),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#0ea5e9"), ("pressed", "#0369a1")],
        )
        style.configure(
            "TEntry",
            fieldbackground="#0f172a",
            foreground="#f8fafc",
            insertcolor="#f8fafc",
            borderwidth=1,
            padding=4,
        )
        style.configure(
            "TCombobox",
            fieldbackground="#0f172a",
            background="#334155",
            foreground="#f8fafc",
            arrowcolor="#f8fafc",
            padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", "#0f172a")],
            foreground=[("readonly", "#f8fafc")],
            selectbackground=[("readonly", "#0284c7")],
            selectforeground=[("readonly", "#ffffff")],
        )

    def _build_ui(self) -> None:
        # Top toolbar: map selector + manual input + actions + language switcher
        toolbar = ttk.Frame(self.root, style="Toolbar.TFrame", padding=(10, 8))
        toolbar.pack(side=tk.TOP, fill=tk.X)

        self.map_lbl = ttk.Label(
            toolbar, text=self._t("lbl_map"), font=("Segoe UI", 10, "bold")
        )
        self.map_lbl.pack(side=tk.LEFT, padx=(0, 6))

        self.map_combo = ttk.Combobox(
            toolbar,
            textvariable=self.map_var,
            state="readonly",
            width=32,
        )
        self.map_combo.pack(side=tk.LEFT, padx=(0, 14))

        self.manual_lbl = ttk.Label(toolbar, text=self._t("lbl_manual_coord"))
        self.manual_lbl.pack(side=tk.LEFT, padx=(0, 6))

        self.manual_entry = ttk.Entry(toolbar, textvariable=self.manual_coord_var, width=16)
        self.manual_entry.pack(side=tk.LEFT, padx=(0, 6))

        self.set_target_btn = ttk.Button(
            toolbar,
            text=self._t("btn_set_target"),
            style="Accent.TButton",
            command=self._on_manual_submit,
        )
        self.set_target_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.fit_map_btn = ttk.Button(
            toolbar, text=self._t("btn_fit_map"), command=self.fit_map_to_canvas
        )
        self.fit_map_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.clear_target_btn = ttk.Button(
            toolbar, text=self._t("btn_clear_target"), command=self.clear_target
        )
        self.clear_target_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.reload_btn = ttk.Button(
            toolbar, text=self._t("btn_reload_config"), command=self._on_reload_all
        )
        self.reload_btn.pack(side=tk.LEFT, padx=(0, 6))

        # Language selector on right side of toolbar
        self.lang_combo = ttk.Combobox(
            toolbar,
            textvariable=self.lang_var,
            values=list(LANG_DISPLAY_TO_CODE.keys()),
            state="readonly",
            width=9,
        )
        self.lang_combo.pack(side=tk.RIGHT, padx=(4, 0))

        self.lang_lbl = ttk.Label(toolbar, text=self._t("lbl_lang"))
        self.lang_lbl.pack(side=tk.RIGHT, padx=(10, 4))

        # Voice status & last command bar
        voice_bar = ttk.Frame(self.root, style="VoiceBar.TFrame", padding=(10, 6))
        voice_bar.pack(side=tk.TOP, fill=tk.X)

        self.mic_dot_canvas = tk.Canvas(
            voice_bar,
            width=16,
            height=16,
            bg="#0f172a",
            highlightthickness=0,
        )
        self.mic_dot_canvas.pack(side=tk.LEFT, padx=(0, 6))
        self._mic_dot_id = self.mic_dot_canvas.create_oval(
            2, 2, 14, 14, fill="#64748b", outline=""
        )

        self.mic_status_label = ttk.Label(
            voice_bar,
            textvariable=self.mic_status_var,
            style="Voice.TLabel",
            font=("Segoe UI", 9, "bold"),
        )
        self.mic_status_label.pack(side=tk.LEFT, padx=(0, 12))

        self.toggle_mic_btn = ttk.Button(
            voice_bar, text=self._t("btn_pause_mic"), command=self._toggle_microphone
        )
        self.toggle_mic_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.vosk_model_btn = ttk.Button(
            voice_bar, text=self._t("btn_vosk_model"), command=self._choose_vosk_model
        )
        self.vosk_model_btn.pack(side=tk.LEFT, padx=(0, 14))

        self.last_cmd_label = ttk.Label(
            voice_bar,
            textvariable=self.last_cmd_var,
            style="Voice.TLabel",
            foreground="#38bdf8",
            font=("Segoe UI", 9, "bold"),
        )
        self.last_cmd_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Interactive map canvas
        self.canvas = tk.Canvas(
            self.root,
            bg="#090d16",
            highlightthickness=0,
            cursor="crosshair",
        )
        self.canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

    def _bind_events(self) -> None:
        self.map_combo.bind("<<ComboboxSelected>>", self._on_map_selected)
        self.lang_combo.bind("<<ComboboxSelected>>", self._on_lang_selected)
        self.manual_entry.bind("<Return>", lambda _e: self._on_manual_submit())

        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)
        self.canvas.bind("<Button-4>", self._on_mouse_wheel_linux)
        self.canvas.bind("<Button-5>", self._on_mouse_wheel_linux)

        # Pan with right or middle mouse button
        self.canvas.bind("<ButtonPress-2>", self._on_pan_start)
        self.canvas.bind("<B2-Motion>", self._on_pan_move)
        self.canvas.bind("<ButtonRelease-2>", self._on_pan_end)
        self.canvas.bind("<ButtonPress-3>", self._on_pan_start)
        self.canvas.bind("<B3-Motion>", self._on_pan_move)
        self.canvas.bind("<ButtonRelease-3>", self._on_pan_end)

        # Mortar setup (double-click or drag) and Target drag
        self.canvas.bind("<Double-Button-1>", self._on_left_double_click)
        self.canvas.bind("<ButtonPress-1>", self._on_left_press)
        self.canvas.bind("<B1-Motion>", self._on_left_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_left_release)
        self.canvas.bind("<Shift-Button-1>", self._on_shift_left_click)
        self.canvas.bind("<Motion>", self._on_mouse_move)

    def _on_lang_selected(self, _event: tk.Event) -> None:
        code = LANG_DISPLAY_TO_CODE.get(self.lang_var.get(), "en")
        self.set_language(code)

    # ------------------------------------------------------------------
    # Config, maps, and ballistic table management
    # ------------------------------------------------------------------

    def _load_configs(self, show_errors: bool = True) -> None:
        try:
            self.map_configs, self.default_map_config = load_maps_config(
                self.maps_config_path
            )
        except Exception as exc:
            if show_errors:
                messagebox.showerror(self._t("err_maps_cfg_title"), str(exc))
            self.map_configs = {}
            self.default_map_config = MapConfig(
                filename="default",
                display_name="Default",
                width_meters=4200.0,
                height_meters=4200.0,
                configured=False,
            )

        try:
            self.ballistic_table = load_ballistics(self.ballistics_path)
        except Exception as exc:
            if show_errors:
                messagebox.showerror(self._t("err_ballistics_title"), str(exc))
            self.ballistic_table = None

    def _refresh_map_list(self, select_first: bool = False) -> None:
        self.maps_dir.mkdir(parents=True, exist_ok=True)
        files = sorted(
            [
                p.name
                for p in self.maps_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTS
            ]
        )
        self.available_maps = files
        display_items = [self._format_map_label(name) for name in files]
        self.map_combo["values"] = display_items

        if not files:
            self.map_var.set("")
            self._map_image = None
            self.current_map_cfg = None
            self._redraw_canvas()
            return

        current_fname = self.current_map_cfg.filename if self.current_map_cfg else None
        if not select_first and current_fname in files:
            idx = files.index(current_fname)
            self.map_combo.current(idx)
            self.load_map(files[idx], reset_markers=False)
        else:
            self.map_combo.current(0)
            self.load_map(files[0], reset_markers=True)

    def _format_map_label(self, filename: str) -> str:
        cfg = self.map_configs.get(filename)
        if cfg and cfg.display_name and cfg.display_name != filename:
            return f"{cfg.display_name} [{filename}]"
        return filename

    def _get_selected_filename(self) -> str | None:
        idx = self.map_combo.current()
        if 0 <= idx < len(self.available_maps):
            return self.available_maps[idx]
        return None

    def _on_map_selected(self, _event: tk.Event) -> None:
        fname = self._get_selected_filename()
        if fname:
            self.load_map(fname, reset_markers=True)

    def _on_reload_all(self) -> None:
        self._load_configs(show_errors=True)
        self._refresh_map_list(select_first=False)
        self._recalculate_solution()
        self._redraw_canvas()

    def load_map(self, filename: str, reset_markers: bool = True) -> None:
        map_path = self.maps_dir / filename
        if not map_path.exists():
            messagebox.showerror(
                self._t("err_map_missing_title"),
                self._t("err_map_missing_body", path=map_path),
            )
            return

        try:
            with Image.open(map_path) as img:
                self._map_image = img.convert("RGB")
        except Exception as exc:
            messagebox.showerror(
                self._t("err_map_load_title"),
                self._t("err_map_load_body", filename=filename, exc=exc),
            )
            return

        if filename in self.map_configs:
            self.current_map_cfg = self.map_configs[filename]
        elif self.default_map_config is not None:
            d = self.default_map_config
            self.current_map_cfg = MapConfig(
                filename=filename,
                display_name=filename,
                width_meters=d.width_meters,
                height_meters=d.height_meters,
                grid_size_meters=d.grid_size_meters,
                grid_offset_x_px=d.grid_offset_x_px,
                grid_offset_y_px=d.grid_offset_y_px,
                grid_offset_x_meters=d.grid_offset_x_meters,
                grid_offset_y_meters=d.grid_offset_y_meters,
                start_col=d.start_col,
                start_row=d.start_row,
                configured=False,
            )

        if reset_markers:
            self.mortar_px = None
            self.clear_target(redraw=False)

        self._initial_fit_pending = True
        self.fit_map_to_canvas()

    def fit_map_to_canvas(self) -> None:
        if self._map_image is None:
            self._redraw_canvas()
            return
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw <= 10 or ch <= 10:
            self._initial_fit_pending = True
            return

        iw, ih = self._map_image.size
        margin = 24.0
        scale_x = max(0.05, (cw - margin) / iw)
        scale_y = max(0.05, (ch - margin) / ih)
        self.zoom = max(self.min_zoom, min(self.max_zoom, min(scale_x, scale_y)))
        self.view_x = (cw - iw * self.zoom) * 0.5
        self.view_y = (ch - ih * self.zoom) * 0.5
        self._initial_fit_pending = False
        self._redraw_canvas()

    # ------------------------------------------------------------------
    # Screen <-> Image coordinate transforms
    # ------------------------------------------------------------------

    def img_to_screen(self, ix: float, iy: float) -> tuple[float, float]:
        return ix * self.zoom + self.view_x, iy * self.zoom + self.view_y

    def screen_to_img(self, sx: float, sy: float) -> tuple[float, float]:
        return (sx - self.view_x) / self.zoom, (sy - self.view_y) / self.zoom

    def _clamp_to_image(self, ix: float, iy: float) -> tuple[float, float]:
        if self._map_image is None:
            return ix, iy
        iw, ih = self._map_image.size
        return max(0.0, min(float(iw), ix)), max(0.0, min(float(ih), iy))

    # ------------------------------------------------------------------
    # Canvas mouse events (Zoom, Pan, Mortar & Target setup)
    # ------------------------------------------------------------------

    def _on_canvas_resize(self, _event: tk.Event) -> None:
        if self._initial_fit_pending and self._map_image is not None:
            self.fit_map_to_canvas()
        else:
            self._redraw_canvas()

    def _apply_zoom(self, factor: float, cursor_x: float, cursor_y: float) -> None:
        if self._map_image is None:
            return
        new_zoom = max(self.min_zoom, min(self.max_zoom, self.zoom * factor))
        if math.isclose(new_zoom, self.zoom, rel_tol=1e-6):
            return

        ix, iy = self.screen_to_img(cursor_x, cursor_y)
        self.zoom = new_zoom
        self.view_x = cursor_x - ix * self.zoom
        self.view_y = cursor_y - iy * self.zoom
        self._redraw_canvas()

    def _on_mouse_wheel(self, event: tk.Event) -> None:
        factor = 1.15 if event.delta > 0 else (1.0 / 1.15)
        self._apply_zoom(factor, float(event.x), float(event.y))

    def _on_mouse_wheel_linux(self, event: tk.Event) -> None:
        factor = 1.15 if event.num == 4 else (1.0 / 1.15)
        self._apply_zoom(factor, float(event.x), float(event.y))

    def _on_pan_start(self, event: tk.Event) -> None:
        self._panning = True
        self._pan_last_xy = (event.x, event.y)
        self.canvas.configure(cursor="fleur")

    def _on_pan_move(self, event: tk.Event) -> None:
        if not self._panning:
            return
        dx = event.x - self._pan_last_xy[0]
        dy = event.y - self._pan_last_xy[1]
        self._pan_last_xy = (event.x, event.y)
        self.view_x += dx
        self.view_y += dy
        self._redraw_canvas()

    def _on_pan_end(self, _event: tk.Event) -> None:
        self._panning = False
        self.canvas.configure(cursor="crosshair")

    def _hit_test_marker(self, sx: float, sy: float, radius_px: float = 22.0) -> str | None:
        """Returns the closest marker ('target' or 'mortar') within radius_px."""
        candidates: list[tuple[float, str]] = []
        for name, pt in (("target", self.target_px), ("mortar", self.mortar_px)):
            if pt is not None:
                px, py = self.img_to_screen(pt[0], pt[1])
                dist = math.hypot(sx - px, sy - py)
                if dist <= radius_px:
                    candidates.append((dist, name))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]

    def _set_mortar_screen(self, sx: float, sy: float) -> None:
        if self._map_image is None:
            return
        ix, iy = self._clamp_to_image(*self.screen_to_img(sx, sy))
        self.mortar_px = (ix, iy)
        self._recalculate_solution()
        self._redraw_canvas()

    def _set_target_screen(self, sx: float, sy: float) -> None:
        if self._map_image is None or self.current_map_cfg is None:
            return
        ix, iy = self._clamp_to_image(*self.screen_to_img(sx, sy))
        iw, ih = self._map_image.size
        grid_name = pixel_to_grid(ix, iy, iw, ih, self.current_map_cfg)
        self.target_px = (ix, iy)
        self._target_is_manual_fallback = grid_name is None
        self.target_label = grid_name if grid_name is not None else self._t("manual_target")
        self.target_loc = None
        if grid_name:
            self.manual_coord_var.set(grid_name)
        self._recalculate_solution()
        self._redraw_canvas()

    def _on_left_double_click(self, event: tk.Event) -> None:
        if self._map_image is None:
            return
        self._dragging_mortar = False
        self._dragging_target = False
        self._set_mortar_screen(float(event.x), float(event.y))

    def _on_left_press(self, event: tk.Event) -> None:
        if self._map_image is None:
            return
        hit = self._hit_test_marker(float(event.x), float(event.y))
        if hit == "mortar":
            self._dragging_mortar = True
            self.canvas.configure(cursor="hand2")
        elif hit == "target":
            self._dragging_target = True
            self.canvas.configure(cursor="hand2")

    def _on_left_drag(self, event: tk.Event) -> None:
        if self._dragging_mortar:
            self._set_mortar_screen(float(event.x), float(event.y))
        elif self._dragging_target:
            self._set_target_screen(float(event.x), float(event.y))

    def _on_left_release(self, _event: tk.Event) -> None:
        if self._dragging_mortar or self._dragging_target:
            self._dragging_mortar = False
            self._dragging_target = False
            self.canvas.configure(cursor="crosshair")

    def _on_shift_left_click(self, event: tk.Event) -> None:
        """Allows quick target placement by Shift+clicking directly on the map."""
        self._set_target_screen(float(event.x), float(event.y))

    def _on_mouse_move(self, event: tk.Event) -> None:
        if self._map_image is None:
            return
        ix, iy = self.screen_to_img(float(event.x), float(event.y))
        iw, ih = self._map_image.size
        if 0.0 <= ix <= iw and 0.0 <= iy <= ih:
            self._cursor_img_px = (ix, iy)
        else:
            self._cursor_img_px = None

        if not self._panning and not self._dragging_mortar and not self._dragging_target:
            if self._hit_test_marker(float(event.x), float(event.y)) is not None:
                self.canvas.configure(cursor="hand2")
            else:
                self.canvas.configure(cursor="crosshair")

        self._draw_bottom_status_bar()

    # ------------------------------------------------------------------
    # Target & Ballistic Calculation
    # ------------------------------------------------------------------

    def set_target_from_coordinate(self, coord: GridCoordinate, source: str = "manual") -> None:
        if self._map_image is None or self.current_map_cfg is None:
            messagebox.showwarning(
                self._t("warn_no_map_title"), self._t("warn_no_map_body")
            )
            return

        iw, ih = self._map_image.size
        loc = grid_to_pixel(coord, iw, ih, self.current_map_cfg)

        self.target_px = (loc.x_px, loc.y_px)
        self._target_is_manual_fallback = False
        self.target_label = coord.normalized
        self.target_loc = loc
        self._recalculate_solution()
        self._redraw_canvas()

        if not loc.in_bounds and source == "manual":
            messagebox.showinfo(
                self._t("info_oob_title"),
                self._t("info_oob_body", coord=coord.normalized),
            )

    def _on_manual_submit(self) -> None:
        raw = self.manual_coord_var.get().strip()
        if not raw:
            return
        voice_match = parse_voice_command(raw)
        if voice_match is not None:
            coord, matched_raw = voice_match
            timestamp = datetime.now().strftime("%H:%M:%S")
            self._last_cmd_record = ("voice", timestamp, matched_raw, coord.normalized)
            self._refresh_last_command_label()
            self.set_target_from_coordinate(coord, source="manual")
            return

        try:
            coord = parse_grid_coordinate(raw)
        except ValueError as exc:
            messagebox.showwarning(self._t("warn_invalid_coord_title"), str(exc))
            return

        timestamp = datetime.now().strftime("%H:%M:%S")
        self._last_cmd_record = ("manual", timestamp, "", coord.normalized)
        self._refresh_last_command_label()
        self.set_target_from_coordinate(coord, source="manual")

    def clear_target(self, redraw: bool = True) -> None:
        self.target_px = None
        self._target_is_manual_fallback = False
        self.target_label = ""
        self.target_loc = None
        self.current_solution = None
        if redraw:
            self._redraw_canvas()

    def _recalculate_solution(self) -> None:
        if (
            self.mortar_px is None
            or self.target_px is None
            or self._map_image is None
            or self.current_map_cfg is None
            or self.ballistic_table is None
        ):
            self.current_solution = None
            return

        iw, ih = self._map_image.size
        self.current_solution = calculate_firing_solution(
            self.mortar_px,
            self.target_px,
            iw,
            ih,
            self.current_map_cfg,
            self.ballistic_table,
        )

    # ------------------------------------------------------------------
    # Voice Control (Background Thread -> Queue -> Main Thread)
    # ------------------------------------------------------------------

    def _start_voice_listener(self) -> None:
        self.voice_listener.start()
        self.toggle_mic_btn.configure(text=self._t("btn_pause_mic"))

    def _toggle_microphone(self) -> None:
        if self.voice_listener.is_running:
            self.voice_listener.stop()
            self.toggle_mic_btn.configure(text=self._t("btn_start_mic"))
        else:
            self._start_voice_listener()

    def _choose_vosk_model(self) -> None:
        folder = filedialog.askdirectory(title=self._t("choose_model_title"))
        if not folder:
            return
        was_running = self.voice_listener.is_running
        if was_running:
            self.voice_listener.stop()
        self.voice_listener.set_model_path(folder)
        self._start_voice_listener()

    def _update_mic_indicator(
        self,
        state: str,
        message: str,
        code: str = "",
        meta: tuple[str, ...] = (),
    ) -> None:
        self._voice_state = state
        self._voice_status_code = code
        self._voice_status_meta = meta
        self._voice_status_msg = self._format_voice_status(code, meta, message)
        colors = {
            "listening": "#22c55e",
            "wake": "#38bdf8",
            "loading": "#f59e0b",
            "disabled": "#64748b",
            "stopped": "#64748b",
            "error": "#ef4444",
        }
        dot_color = colors.get(state, "#64748b")
        self.mic_dot_canvas.itemconfigure(self._mic_dot_id, fill=dot_color)
        self.mic_status_var.set(self._voice_status_msg)
        if state in {"disabled", "error", "stopped"}:
            self.toggle_mic_btn.configure(text=self._t("btn_start_mic"))
        else:
            self.toggle_mic_btn.configure(text=self._t("btn_pause_mic"))

    def _poll_voice_events(self) -> None:
        try:
            while True:
                ev = self.voice_queue.get_nowait()
                try:
                    if ev.kind == "status":
                        self._update_mic_indicator(
                            ev.payload, ev.detail, code=ev.code, meta=ev.meta
                        )
                    elif ev.kind == "partial":
                        self._partial_msg = ev.payload
                        if self._voice_state == "listening":
                            self.mic_status_var.set(
                                self._t("voice_listening_partial", text=ev.payload)
                            )
                        elif self._voice_state == "wake":
                            self.mic_status_var.set(
                                self._t("voice_wake", suffix=f" ({ev.payload})")
                            )
                    elif ev.kind == "heard":
                        self._partial_msg = ""
                        self._last_heard_msg = ev.payload
                        if self._voice_state == "listening":
                            self.mic_status_var.set(self._voice_status_msg)
                    elif ev.kind == "command":
                        coord = ev.coordinate or parse_grid_coordinate(ev.payload)
                        timestamp = datetime.now().strftime("%H:%M:%S")
                        self._last_cmd_record = (
                            "voice",
                            timestamp,
                            ev.detail,
                            coord.normalized,
                        )
                        self._refresh_last_command_label()
                        self.manual_coord_var.set(coord.normalized)
                        self.set_target_from_coordinate(coord, source="voice")
                except Exception as exc:
                    self._last_cmd_record = ("error", "", str(exc), "")
                    self._refresh_last_command_label()
        except queue.Empty:
            pass
        finally:
            if self.root.winfo_exists():
                self._poll_after_id = self.root.after(80, self._poll_voice_events)

    # ------------------------------------------------------------------
    # Canvas Rendering & HUD Overlay
    # ------------------------------------------------------------------

    def _redraw_canvas(self) -> None:
        self.canvas.delete("all")
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw <= 1 or ch <= 1:
            return

        if self._map_image is None:
            self.canvas.create_text(
                cw * 0.5,
                ch * 0.5,
                text=self._t("no_maps_canvas"),
                fill="#94a3b8",
                font=("Segoe UI", 13, "bold"),
                justify=tk.CENTER,
            )
            self._draw_hud_overlay(cw, ch)
            return

        self._draw_map_viewport(cw, ch)
        self._draw_range_rings()
        self._draw_target_box()
        self._draw_firing_line()
        self._draw_mortar_marker()
        self._draw_target_marker()
        self._draw_hud_overlay(cw, ch)
        self._draw_bottom_status_bar()

    def _draw_map_viewport(self, cw: int, ch: int) -> None:
        assert self._map_image is not None
        iw, ih = self._map_image.size

        ix0 = max(0, int(math.floor((0.0 - self.view_x) / self.zoom)))
        iy0 = max(0, int(math.floor((0.0 - self.view_y) / self.zoom)))
        ix1 = min(iw, int(math.ceil((float(cw) - self.view_x) / self.zoom)))
        iy1 = min(ih, int(math.ceil((float(ch) - self.view_y) / self.zoom)))

        if ix1 <= ix0 or iy1 <= iy0:
            return

        dst_x0 = int(round(ix0 * self.zoom + self.view_x))
        dst_y0 = int(round(iy0 * self.zoom + self.view_y))
        dst_x1 = int(round(ix1 * self.zoom + self.view_x))
        dst_y1 = int(round(iy1 * self.zoom + self.view_y))
        dst_w = max(1, dst_x1 - dst_x0)
        dst_h = max(1, dst_y1 - dst_y0)

        crop = self._map_image.crop((ix0, iy0, ix1, iy1))
        resample = Image.Resampling.NEAREST if self.zoom >= 3.0 else Image.Resampling.BILINEAR
        resized = crop.resize((dst_w, dst_h), resample)
        self._photo_image = ImageTk.PhotoImage(resized)
        self.canvas.create_image(dst_x0, dst_y0, image=self._photo_image, anchor=tk.NW)

        mx0, my0 = self.img_to_screen(0.0, 0.0)
        mx1, my1 = self.img_to_screen(float(iw), float(ih))
        self.canvas.create_rectangle(mx0, my0, mx1, my1, outline="#334155", width=1)

    def _draw_range_rings(self) -> None:
        if (
            self.mortar_px is None
            or self._map_image is None
            or self.current_map_cfg is None
            or self.ballistic_table is None
        ):
            return

        iw, ih = self._map_image.size
        mx_per_px, my_per_px = self.current_map_cfg.meters_per_pixel(iw, ih)
        cx, cy = self.img_to_screen(self.mortar_px[0], self.mortar_px[1])

        for rng_m, color, dash in (
            (self.ballistic_table.max_range_m, "#0ea5e9", (8, 6)),
            (self.ballistic_table.min_range_m, "#f97316", (4, 4)),
        ):
            rx = (rng_m / mx_per_px) * self.zoom
            ry = (rng_m / my_per_px) * self.zoom
            if rx >= 8 and ry >= 8:
                self.canvas.create_oval(
                    cx - rx,
                    cy - ry,
                    cx + rx,
                    cy + ry,
                    outline=color,
                    width=1.5,
                    dash=dash,
                )

    def _draw_target_box(self) -> None:
        if self.target_loc is None:
            return
        bx0, by0, bx1, by1 = self.target_loc.box_px
        sx0, sy0 = self.img_to_screen(bx0, by0)
        sx1, sy1 = self.img_to_screen(bx1, by1)
        self.canvas.create_rectangle(
            sx0,
            sy0,
            sx1,
            sy1,
            outline="#f97316",
            width=2,
            dash=(5, 3),
        )

    def _draw_firing_line(self) -> None:
        if self.mortar_px is None or self.target_px is None:
            return
        mx, my = self.img_to_screen(self.mortar_px[0], self.mortar_px[1])
        tx, ty = self.img_to_screen(self.target_px[0], self.target_px[1])

        line_color = "#facc15"
        if self.current_solution and not self.current_solution.in_range:
            line_color = "#ef4444"

        self.canvas.create_line(mx, my, tx, ty, fill="#020617", width=5, capstyle=tk.ROUND)
        self.canvas.create_line(
            mx,
            my,
            tx,
            ty,
            fill=line_color,
            width=2.5,
            arrow=tk.LAST,
            arrowshape=(12, 15, 5),
        )

        if math.hypot(tx - mx, ty - my) > 70 and self.current_solution is not None:
            mid_x = (mx + tx) * 0.5
            mid_y = (my + ty) * 0.5
            txt = f"{self.current_solution.distance_m:.0f} m  |  {self.current_solution.azimuth_deg:.1f}°"
            self._draw_badge(mid_x, mid_y - 14, txt, bg="#0f172a", fg="#facc15", border=line_color)

    def _draw_mortar_marker(self) -> None:
        if self.mortar_px is None or self._map_image is None or self.current_map_cfg is None:
            return
        sx, sy = self.img_to_screen(self.mortar_px[0], self.mortar_px[1])
        r = 12
        self.canvas.create_oval(
            sx - r - 2,
            sy - r - 2,
            sx + r + 2,
            sy + r + 2,
            fill="#020617",
            outline="#38bdf8",
            width=2.5,
        )
        self.canvas.create_line(sx - r - 5, sy, sx + r + 5, sy, fill="#38bdf8", width=2)
        self.canvas.create_line(sx, sy - r - 5, sx, sy + r + 5, fill="#38bdf8", width=2)
        self.canvas.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill="#38bdf8", outline="")

        iw, ih = self._map_image.size
        mortar_grid = pixel_to_grid(
            self.mortar_px[0], self.mortar_px[1], iw, ih, self.current_map_cfg
        )
        mortar_word = self._t("badge_mortar")
        label = f"{mortar_word} ({mortar_grid})" if mortar_grid else mortar_word
        self._draw_badge(sx, sy + 24, label, bg="#0f172a", fg="#38bdf8", border="#0284c7")

    def _draw_target_marker(self) -> None:
        if self.target_px is None:
            return
        sx, sy = self.img_to_screen(self.target_px[0], self.target_px[1])
        r = 13
        self.canvas.create_oval(
            sx - r,
            sy - r,
            sx + r,
            sy + r,
            outline="#ef4444",
            width=2.5,
        )
        self.canvas.create_oval(
            sx - 4,
            sy - 4,
            sx + 4,
            sy + 4,
            fill="#ef4444",
            outline="#ffffff",
            width=1,
        )
        self.canvas.create_line(sx - r - 6, sy, sx - 6, sy, fill="#ef4444", width=2.5)
        self.canvas.create_line(sx + 6, sy, sx + r + 6, sy, fill="#ef4444", width=2.5)
        self.canvas.create_line(sx, sy - r - 6, sx, sy - 6, fill="#ef4444", width=2.5)
        self.canvas.create_line(sx, sy + 6, sx, sy + r + 6, fill="#ef4444", width=2.5)

        target_word = self._t("badge_target")
        badge_text = f"{target_word} {self.target_label}" if self.target_label else target_word
        self._draw_badge(sx, sy - 26, badge_text, bg="#450a0a", fg="#fecaca", border="#ef4444")

    def _draw_badge(
        self,
        cx: float,
        cy: float,
        text: str,
        bg: str,
        fg: str,
        border: str,
    ) -> None:
        tid = self.canvas.create_text(
            cx, cy, text=text, fill=fg, font=("Segoe UI", 9, "bold")
        )
        bbox = self.canvas.bbox(tid)
        if bbox:
            pad_x, pad_y = 6, 3
            rid = self.canvas.create_rectangle(
                bbox[0] - pad_x,
                bbox[1] - pad_y,
                bbox[2] + pad_x,
                bbox[3] + pad_y,
                fill=bg,
                outline=border,
                width=1.5,
            )
            self.canvas.tag_lower(rid, tid)

    def _draw_hud_overlay(self, cw: int, ch: int) -> None:
        """Draws the high-contrast ballistic readout HUD overlay."""
        card_w = 315
        card_h = 250
        x1 = cw - 16
        x0 = max(16, x1 - card_w)
        y0 = 16
        y1 = y0 + card_h

        self.canvas.create_rectangle(
            x0 + 3, y0 + 3, x1 + 3, y1 + 3, fill="#020617", outline=""
        )
        self.canvas.create_rectangle(
            x0, y0, x1, y1, fill="#0f172a", outline="#334155", width=2
        )
        self.canvas.create_rectangle(
            x0, y0, x1, y0 + 34, fill="#1e293b", outline="#334155", width=1
        )
        self.canvas.create_text(
            x0 + 12,
            y0 + 17,
            text=self._t("hud_title"),
            anchor=tk.W,
            fill="#38bdf8",
            font=("Segoe UI", 10, "bold"),
        )

        map_info = self._t("hud_no_map")
        if self.current_map_cfg is not None:
            warn = "" if self.current_map_cfg.configured else " [default]"
            map_info = f"{self.current_map_cfg.width_meters:.0f}x{self.current_map_cfg.height_meters:.0f}m{warn}"
        self.canvas.create_text(
            x1 - 12,
            y0 + 17,
            text=map_info,
            anchor=tk.E,
            fill="#94a3b8",
            font=("Segoe UI", 8, "bold"),
        )

        mortar_str = self._t("hud_mortar_prompt")
        if self.mortar_px is not None and self._map_image is not None and self.current_map_cfg is not None:
            iw, ih = self._map_image.size
            mg = pixel_to_grid(self.mortar_px[0], self.mortar_px[1], iw, ih, self.current_map_cfg)
            mortar_str = mg if mg else f"({self.mortar_px[0]:.0f}, {self.mortar_px[1]:.0f})"

        target_str = self.target_label if self.target_label else self._t("hud_target_wait")
        if self.target_loc is not None and not self.target_loc.in_bounds:
            target_str += self._t("hud_out_of_bounds")

        self.canvas.create_text(
            x0 + 14,
            y0 + 52,
            text=self._t("hud_mortar_lbl", val=mortar_str),
            anchor=tk.W,
            fill="#cbd5e1",
            font=("Segoe UI", 9),
        )
        self.canvas.create_text(
            x0 + 14,
            y0 + 72,
            text=self._t("hud_target_lbl", val=target_str),
            anchor=tk.W,
            fill="#fca5a5" if self.target_px else "#94a3b8",
            font=("Segoe UI", 9, "bold"),
        )

        self.canvas.create_line(x0 + 12, y0 + 90, x1 - 12, y0 + 90, fill="#334155")

        sol = self.current_solution
        dist_txt = f"{sol.distance_m:.0f} m" if sol else "---"
        azi_txt = f"{sol.azimuth_deg:.1f}°" if sol else "---"

        if sol is None:
            elev_txt = "---"
            elev_color = "#f8fafc"
            sub_note = self._t("hud_need_both")
        elif sol.range_status == "TOO_CLOSE":
            elev_txt = self._t("hud_too_close")
            elev_color = "#f87171"
            sub_note = self._t("hud_min_range", val=f"{sol.min_range_m:.0f}")
        elif sol.range_status == "OUT_OF_RANGE":
            elev_txt = self._t("hud_out_of_range")
            elev_color = "#f87171"
            sub_note = self._t("hud_max_range", val=f"{sol.max_range_m:.0f}")
        else:
            assert sol.elevation_mil is not None
            elev_txt = f"{sol.elevation_mil:.0f} mil"
            elev_color = "#4ade80"
            mortar_name = self.ballistic_table.mortar_name if self.ballistic_table else ""
            sub_note = self._t("hud_exact_mil", val=f"{sol.elevation_mil:.1f}", name=mortar_name)

        self.canvas.create_text(
            x0 + 14,
            y0 + 114,
            text=self._t("hud_distance"),
            anchor=tk.W,
            fill="#94a3b8",
            font=("Segoe UI", 9, "bold"),
        )
        self.canvas.create_text(
            x1 - 14, y0 + 114, text=dist_txt, anchor=tk.E, fill="#f8fafc", font=("Consolas", 18, "bold")
        )

        self.canvas.create_text(
            x0 + 14,
            y0 + 150,
            text=self._t("hud_azimuth"),
            anchor=tk.W,
            fill="#94a3b8",
            font=("Segoe UI", 9, "bold"),
        )
        self.canvas.create_text(
            x1 - 14, y0 + 150, text=azi_txt, anchor=tk.E, fill="#38bdf8", font=("Consolas", 18, "bold")
        )

        self.canvas.create_text(
            x0 + 14,
            y0 + 190,
            text=self._t("hud_elevation"),
            anchor=tk.W,
            fill="#94a3b8",
            font=("Segoe UI", 9, "bold"),
        )
        self.canvas.create_text(
            x1 - 14,
            y0 + 190,
            text=elev_txt,
            anchor=tk.E,
            fill=elev_color,
            font=("Consolas", 20 if sol and sol.in_range else 14, "bold"),
        )

        self.canvas.create_text(
            x0 + 14,
            y0 + 230,
            text=sub_note[:46],
            anchor=tk.W,
            fill="#94a3b8",
            font=("Segoe UI", 8),
        )

    def _draw_bottom_status_bar(self) -> None:
        self.canvas.delete("bottom_hud")
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw <= 10 or ch <= 10:
            return

        cursor_prefix = self._t("cursor_lbl")
        cursor_txt = f"{cursor_prefix}: ---"
        if (
            self._cursor_img_px is not None
            and self._map_image is not None
            and self.current_map_cfg is not None
        ):
            iw, ih = self._map_image.size
            cx, cy = self._cursor_img_px
            grid = pixel_to_grid(cx, cy, iw, ih, self.current_map_cfg)
            mx, my = self.current_map_cfg.meters_per_pixel(iw, ih)
            cursor_txt = f"{cursor_prefix}: {grid or '---'} ({cx * mx:.0f}m, {cy * my:.0f}m)"

        hint = self._t("bottom_hint", zoom=f"{self.zoom * 100:.0f}", cursor=cursor_txt)
        bar_h = 26
        self.canvas.create_rectangle(
            0, ch - bar_h, cw, ch, fill="#0f172a", outline="#1e293b", tags="bottom_hud"
        )
        self.canvas.create_text(
            12,
            ch - bar_h * 0.5,
            text=hint,
            anchor=tk.W,
            fill="#cbd5e1",
            font=("Segoe UI", 9),
            tags="bottom_hud",
        )

    def _on_close(self) -> None:
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        self.voice_listener.stop(timeout=1.5)
        self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Squad 44 Voice Mortar Ballistic Calculator")
    parser.add_argument(
        "--lang",
        choices=("en", "it"),
        default="en",
        help="UI language ('en' default, or 'it')",
    )
    args = parser.parse_args(argv)

    root = tk.Tk()
    MortarCalculatorApp(root, lang=args.lang)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
