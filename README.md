# Squad 44 (Post Scriptum) — Voice-Controlled Mortar Ballistic Calculator

[English](#english) | [Italiano](#italiano)

---

<a name="english"></a>
## 🇬🇧 English

Offline desktop application written in Python (`tkinter` + `Pillow` + `vosk` + `sounddevice`) for **Squad 44 (Post Scriptum)** that calculates mortar firing solutions — **Distance (m)**, **Azimuth (°)**, and **Elevation (Mil)** — using offline voice commands or manual map/text input.

### Features

- **Interactive Tactical Map Viewer (`tkinter` + `Pillow`):**
  - Dropdown map selector scanning the local `maps/` directory (`.png`, `.jpg`, `.jpeg`, `.bmp`, `.webp`).
  - Smooth viewport-cropped **zoom** (mouse wheel, centered on cursor) and **pan** (right-click or middle-click drag).
  - **Drag & Drop for both Mortar and Target:** double-left-click to place the mortar, or click-and-drag either the **Mortar** or **Target** marker to reposition and recalculate live.
  - High-contrast **HUD overlay** showing Distance (`m`), Azimuth (`0°–360°` from North), Elevation (`mil`), range rings, target grid cell highlight, and live cursor coordinates.
- **Offline Continuous Voice Recognition (`vosk` + `sounddevice`):**
  - Runs in a dedicated background daemon thread without blocking the GUI.
  - Strict keyword-spotting grammar containing only `"set"`, `"mortar"`, NATO phonetic alphabet (`"alfa"`/`"alpha"` through `"zulu"`), and digits `"zero"`–`"nine"`.
  - **5-second buffered wake-word state machine:** handles natural speech pauses between `"set mortar"` and the coordinates (e.g., `"set mortar"` ... pause ... `"alpha six five three"` → `A6-5-3`) and supports two-digit rows (`"set mortar bravo one two four three"` → `B12-4-3`).
  - **Auto-detects Vosk model folder** on startup in priority order: `./model`, any `vosk-model*` subfolder (such as `vosk-model-small-en-us-0.15`), or any subfolder containing `am/` and `conf/`.
- **Configurable Grid & Ballistics:**
  - Standard Squad 44 `1–9` keypad grid conversion (`7` top-left, `3` bottom-right) with per-map real-world dimensions and grid offsets in `maps_config.json`.
  - Linear interpolation over an editable range table (`distance_m` → `mil`) in `ballistics.json`.
- **Microphone-Free Fallback:**
  - Manual coordinate input box (e.g., `A6-4-3`, `B12-7-9`) and `Shift + Left Click` directly on the map.

### Project Structure

```text
.
├── main.py                  # Tkinter + Pillow interactive UI & HUD overlay
├── voice_listener.py        # Offline Vosk listener, grammar & 5s state machine
├── ballistics.py            # Grid coordinate math, azimuth/distance & linear interpolation
├── maps_config.json         # Map dimensions (meters) and grid offsets
├── ballistics.json          # Editable distance -> mil ballistic table
├── requirements.txt         # Python dependencies
├── maps/                    # Put map images here (includes sample_training_range.png)
└── tests/
    └── test_calculator.py   # Unit & UI integration tests
```

### Installation

1. **Install Python dependencies** (Python 3.10+ recommended):
   ```bash
   pip install -r requirements.txt
   ```
2. **Download an offline English Vosk model** (e.g. `vosk-model-small-en-us-0.15` from [alphacephei.com/vosk/models](https://alphacephei.com/vosk/models)) and extract it directly into the project root (either as `./model` or keeping its original folder name like `./vosk-model-small-en-us-0.15`). You can also pick any model folder at runtime via **Modello Vosk...** in the UI.
3. *(Optional)* **Add Squad 44 maps:** place PNG/JPG maps into `maps/` and configure `width_meters`, `height_meters`, and `grid_offset_x_px`/`grid_offset_y_px` (or meter offsets) in `maps_config.json`.

### Usage

```bash
python main.py
```

The UI opens in **English** by default and can be switched to **Italiano** at any time from the top-right `Lang` dropdown (or launched directly with `python main.py --lang it`).

#### Controls & Voice Commands

| Action | Control |
| :--- | :--- |
| Place Mortar | **Double Left-Click** on the map |
| Move Mortar or Target | **Left-Click & Drag** either marker |
| Quick Manual Target | **Shift + Left-Click** on the map, or enter `A6-4-3` in top input box |
| Pan Map | **Right-Click & Drag** or **Middle-Click & Drag** |
| Zoom Map | **Mouse Wheel** (cursor-centered) |
| Voice Fire Mission | Say `"set mortar <NATO> <digits>"` — e.g. `"set mortar alpha six five three"` → `A6-5-3`, or `"set mortar bravo one two four three"` → `B12-4-3` |

### Running Tests

```bash
python -m unittest discover -s tests -v
```

---

<a name="italiano"></a>
## 🇮🇹 Italiano

Applicazione desktop offline in Python (`tkinter` + `Pillow` + `vosk` + `sounddevice`) per **Squad 44 (Post Scriptum)** pensata per calcolare rapidamente **Distanza (m)**, **Azimuth (°)** ed **Elevazione (Mil)** tramite comandi vocali offline o input manuale su mappa.

### Funzionalità Principali

- **Mappa Tattica Interattiva (`tkinter` + `Pillow`):**
  - Menu a tendina per selezionare le mappe (`.png`, `.jpg`, `.jpeg`, `.bmp`, `.webp`) presenti nella cartella `maps/`.
  - **Zoom** fluido con rotella del mouse (centrato sul cursore) e **Pan** trascinando con tasto destro o tasto centrale.
  - **Drag & Drop per Mortaio e Bersaglio:** doppio click sinistro per piazzare il mortaio, oppure click sinistro e trascinamento sia sull'icona del **Mortaio** che sul marker del **Bersaglio** con ricalcolo istantaneo.
  - **Sovraimpressione HUD** ad alto contrasto con **Distanza (m)**, **Azimuth (0°–360° da Nord)**, **Elevazione (Mil)**, anelli di portata minima/massima, evidenziazione sub-cella bersaglio e coordinate live sotto il cursore.
- **Riconoscimento Vocale Continuo Offline (`vosk` + `sounddevice`):**
  - Eseguito in un thread separato in background senza bloccare l'interfaccia grafica.
  - Grammatica ristretta (keyword spotting) composta esclusivamente da `"set"`, `"mortar"`, alfabeto fonetico NATO (`"alfa"`/`"alpha"` fino a `"zulu"`) e cifre `"zero"`–`"nine"`.
  - **Macchina a stati con finestra di 5 secondi:** gestisce pause naturali tra `"set mortar"` e le coordinate (es. `"set mortar"` ... pausa ... `"alpha six five three"` → `A6-5-3`) e supporta righe a due cifre (`"set mortar bravo one two four three"` → `B12-4-3`).
  - **Rilevamento automatico del modello Vosk** all'avvio in quest'ordine: `./model`, qualsiasi sottocartella che inizia con `vosk-model` (es. `vosk-model-small-en-us-0.15`), oppure qualsiasi sottocartella contenente `am/` e `conf/`.
- **Griglia e Balistica Configurabili:**
  - Conversione coordinate standard Squad 44 su tastierino `1–9` (`7` in alto a sinistra, `3` in basso a destra) con dimensioni reali e offset configurabili in `maps_config.json`.
  - Interpolazione lineare su tabella balistica (`distance_m` → `mil`) facilmente modificabile in `ballistics.json`.
- **Fallback senza Microfono:**
  - Campo di testo manuale in alto (es. `A6-4-3`, `B12-7-9`) e puntamento rapido tramite `Shift + Click sinistro` sulla mappa.

### Struttura del Progetto

```text
.
├── main.py                  # UI Tkinter + Pillow, interazione mappa e HUD balistico
├── voice_listener.py        # Listener offline Vosk, grammatica ristretta e buffer 5s
├── ballistics.py            # Conversione griglia <-> pixel, azimuth/distanza e interpolazione
├── maps_config.json         # Associazione mappe, dimensioni in metri e offset griglia
├── ballistics.json          # Tabella balistica modificabile (distanza -> mil)
├── requirements.txt         # Dipendenze Python
├── maps/                    # Cartella mappe PNG/JPG (include sample_training_range.png)
└── tests/
    └── test_calculator.py   # Test unitari e di integrazione UI
```

### Installazione

1. **Installa le dipendenze Python** (consigliato Python 3.10+):
   ```bash
   pip install -r requirements.txt
   ```
2. **Scarica un modello Vosk inglese offline** (es. `vosk-model-small-en-us-0.15` da [alphacephei.com/vosk/models](https://alphacephei.com/vosk/models)) ed estrailo nella root del progetto (come `./model` oppure mantenendo il nome originale `vosk-model-small-en-us-0.15`). In alternativa puoi selezionarlo dalla UI tramite **Modello Vosk...**.
3. *(Opzionale)* **Aggiungi le tue mappe di Squad 44:** copia i file PNG/JPG in `maps/` e configura `width_meters`, `height_meters` e `grid_offset_x_px`/`grid_offset_y_px` (o offset in metri) in `maps_config.json`.

### Avvio

```bash
python main.py
```

L'interfaccia si avvia in **inglese** di default e può essere cambiata in **Italiano** in qualsiasi momento dal menu a tendina `Lang` in alto a destra (oppure avviata direttamente con `python main.py --lang it`).

#### Comandi Rapidi e Controllo Vocale

| Azione | Controllo |
| :--- | :--- |
| Piazza Mortaio | **Doppio click sinistro** sulla mappa |
| Sposta Mortaio o Bersaglio | **Click sinistro e trascina** uno dei due marker |
| Target Manuale Rapido | **Shift + Click sinistro** sulla mappa, oppure digita `A6-4-3` in alto |
| Sposta Mappa (Pan) | **Tasto destro + trascina** oppure **Tasto centrale + trascina** |
| Zoom Mappa | **Rotella del mouse** (centrato sul cursore) |
| Comando Vocale | Pronuncia `"set mortar <NATO> <cifre>"` — es. `"set mortar alpha six five three"` → `A6-5-3`, oppure `"set mortar bravo one two four three"` → `B12-4-3` |

### Esecuzione dei Test

```bash
python -m unittest discover -s tests -v
```
