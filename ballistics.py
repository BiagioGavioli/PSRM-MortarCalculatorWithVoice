"""Calcolo griglia tattica, geometria balistica e interpolazione lineare per Squad 44."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class MapConfig:
    """Configurazione reale e parametri griglia per una mappa."""

    filename: str
    display_name: str
    width_meters: float
    height_meters: float
    grid_size_meters: float = 300.0
    grid_offset_x_px: float = 0.0
    grid_offset_y_px: float = 0.0
    grid_offset_x_meters: float = 0.0
    grid_offset_y_meters: float = 0.0
    start_col: str = "A"
    start_row: int = 1
    configured: bool = True

    def meters_per_pixel(self, img_width_px: int, img_height_px: int) -> tuple[float, float]:
        """Restituisce i metri per pixel sugli assi X e Y."""
        if img_width_px <= 0 or img_height_px <= 0:
            raise ValueError("Dimensioni immagine non valide.")
        return (
            self.width_meters / float(img_width_px),
            self.height_meters / float(img_height_px),
        )

    def grid_origin_px(self, img_width_px: int, img_height_px: int) -> tuple[float, float]:
        """Restituisce l'origine (angolo in alto a sinistra di start_col/start_row) in pixel."""
        mx, my = self.meters_per_pixel(img_width_px, img_height_px)
        ox = self.grid_offset_x_px + (self.grid_offset_x_meters / mx)
        oy = self.grid_offset_y_px + (self.grid_offset_y_meters / my)
        return ox, oy


@dataclass(frozen=True)
class GridCoordinate:
    """Rappresentazione normalizzata di una coordinata griglia Squad 44 (es. A6-4-3)."""

    col_letters: str
    row_number: int
    sub_keypads: tuple[int, ...] = ()

    @property
    def normalized(self) -> str:
        """Restituisce la stringa canonica (es. 'A6-4-3')."""
        base = f"{self.col_letters}{self.row_number}"
        if not self.sub_keypads:
            return base
        return base + "-" + "-".join(str(k) for k in self.sub_keypads)


@dataclass(frozen=True)
class TargetLocation:
    """Posizione target in pixel sulla mappa e bounding box della cella."""

    x_px: float
    y_px: float
    box_px: tuple[float, float, float, float]
    major_box_px: tuple[float, float, float, float]
    in_bounds: bool


@dataclass(frozen=True)
class BallisticPoint:
    """Singolo punto (distanza -> elevazione in mil) della tabella balistica."""

    distance_m: float
    mil: float


@dataclass(frozen=True)
class FiringSolution:
    """Soluzione di tiro completa tra mortaio e bersaglio."""

    distance_m: float
    azimuth_deg: float
    elevation_mil: float | None
    range_status: str  # "OK", "TOO_CLOSE", "OUT_OF_RANGE"
    min_range_m: float
    max_range_m: float

    @property
    def in_range(self) -> bool:
        return self.range_status == "OK" and self.elevation_mil is not None


class BallisticTable:
    """Tabella balistica con interpolazione lineare."""

    def __init__(self, points: list[BallisticPoint], mortar_name: str = "Standard Mortar") -> None:
        if len(points) < 2:
            raise ValueError("La tabella balistica deve contenere almeno 2 punti.")
        sorted_pts = sorted(points, key=lambda p: p.distance_m)
        deduped: list[BallisticPoint] = []
        for pt in sorted_pts:
            if deduped and math.isclose(deduped[-1].distance_m, pt.distance_m, abs_tol=1e-9):
                deduped[-1] = pt
            else:
                deduped.append(pt)
        if len(deduped) < 2:
            raise ValueError("La tabella balistica necessita almeno 2 distanze distinte.")
        self.points: list[BallisticPoint] = deduped
        self.mortar_name = mortar_name

    @property
    def min_range_m(self) -> float:
        return self.points[0].distance_m

    @property
    def max_range_m(self) -> float:
        return self.points[-1].distance_m

    def interpolate_mil(self, distance_m: float) -> tuple[float | None, str]:
        """Calcola l'elevazione in mil tramite interpolazione lineare."""
        if distance_m < self.min_range_m - 1e-6:
            return None, "TOO_CLOSE"
        if distance_m > self.max_range_m + 1e-6:
            return None, "OUT_OF_RANGE"

        if distance_m <= self.min_range_m:
            return self.points[0].mil, "OK"
        if distance_m >= self.max_range_m:
            return self.points[-1].mil, "OK"

        for idx in range(len(self.points) - 1):
            p0 = self.points[idx]
            p1 = self.points[idx + 1]
            if p0.distance_m <= distance_m <= p1.distance_m:
                span = p1.distance_m - p0.distance_m
                if span <= 0:
                    return p0.mil, "OK"
                t = (distance_m - p0.distance_m) / span
                mil = p0.mil + t * (p1.mil - p0.mil)
                return mil, "OK"

        return self.points[-1].mil, "OK"


def _extract_offset(entry: dict[str, Any]) -> tuple[float, float, float, float]:
    """Estrae gli offset griglia supportando chiavi in pixel, metri o tupla/dict."""
    off_x_px = float(
        entry.get(
            "grid_offset_x_px",
            entry.get("offset_x_px", entry.get("grid_offset_x", entry.get("offset_x", 0.0))),
        )
    )
    off_y_px = float(
        entry.get(
            "grid_offset_y_px",
            entry.get("offset_y_px", entry.get("grid_offset_y", entry.get("offset_y", 0.0))),
        )
    )
    off_x_m = float(entry.get("grid_offset_x_meters", entry.get("offset_x_meters", 0.0)))
    off_y_m = float(entry.get("grid_offset_y_meters", entry.get("offset_y_meters", 0.0)))

    raw_pair = entry.get("grid_offset")
    if isinstance(raw_pair, (list, tuple)) and len(raw_pair) == 2:
        off_x_px = float(raw_pair[0])
        off_y_px = float(raw_pair[1])
    elif isinstance(raw_pair, dict):
        if "x_px" in raw_pair or "y_px" in raw_pair:
            off_x_px = float(raw_pair.get("x_px", off_x_px))
            off_y_px = float(raw_pair.get("y_px", off_y_px))
        elif "x" in raw_pair or "y" in raw_pair:
            off_x_px = float(raw_pair.get("x", off_x_px))
            off_y_px = float(raw_pair.get("y", off_y_px))
        if "x_meters" in raw_pair or "y_meters" in raw_pair:
            off_x_m = float(raw_pair.get("x_meters", off_x_m))
            off_y_m = float(raw_pair.get("y_meters", off_y_m))

    return off_x_px, off_y_px, off_x_m, off_y_m


def _build_map_config(filename: str, entry: dict[str, Any], configured: bool) -> MapConfig:
    ox_px, oy_px, ox_m, oy_m = _extract_offset(entry)
    width_m = float(entry.get("width_meters", 4200.0))
    height_m = float(entry.get("height_meters", 4200.0))
    grid_size_m = float(entry.get("grid_size_meters", 300.0))
    if width_m <= 0 or height_m <= 0 or grid_size_m <= 0:
        raise ValueError(f"Dimensioni mappa non valide per '{filename}'.")

    start_col = str(entry.get("start_col", "A")).strip().upper() or "A"
    start_row = int(entry.get("start_row", 1))
    display_name = str(entry.get("display_name", filename)).strip() or filename

    return MapConfig(
        filename=filename,
        display_name=display_name,
        width_meters=width_m,
        height_meters=height_m,
        grid_size_meters=grid_size_m,
        grid_offset_x_px=ox_px,
        grid_offset_y_px=oy_px,
        grid_offset_x_meters=ox_m,
        grid_offset_y_meters=oy_m,
        start_col=start_col,
        start_row=start_row,
        configured=configured,
    )


def load_maps_config(config_path: str | Path) -> tuple[dict[str, MapConfig], MapConfig]:
    """Carica maps_config.json e restituisce (dizionario mappe, configurazione default)."""
    path = Path(config_path)
    if not path.exists():
        default_cfg = _build_map_config("default", {}, configured=False)
        return {}, default_cfg

    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    if not isinstance(data, dict):
        raise ValueError("maps_config.json deve contenere un oggetto JSON.")

    defaults_raw = data.get("defaults", {})
    if not isinstance(defaults_raw, dict):
        defaults_raw = {}
    default_cfg = _build_map_config("default", defaults_raw, configured=False)

    maps_raw = data.get("maps")
    if isinstance(maps_raw, dict):
        entries = maps_raw
    else:
        entries = {
            k: v for k, v in data.items() if k != "defaults" and isinstance(v, dict)
        }

    result: dict[str, MapConfig] = {}
    for fname, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        merged = {**defaults_raw, **entry}
        result[fname] = _build_map_config(fname, merged, configured=True)

    return result, default_cfg


def _parse_table_entries(raw_table: Any) -> list[BallisticPoint]:
    points: list[BallisticPoint] = []
    if isinstance(raw_table, list):
        for item in raw_table:
            if isinstance(item, dict):
                dist = float(item["distance_m"] if "distance_m" in item else item["distance"])
                mil = float(item["mil"] if "mil" in item else item["elevation_mil"])
                points.append(BallisticPoint(dist, mil))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                points.append(BallisticPoint(float(item[0]), float(item[1])))
            else:
                raise ValueError("Voce tabella balistica non valida.")
    elif isinstance(raw_table, dict):
        for k, v in raw_table.items():
            points.append(BallisticPoint(float(k), float(v)))
    else:
        raise ValueError("Formato tabella balistica non riconosciuto.")
    return points


def load_ballistics(config_path: str | Path) -> BallisticTable:
    """Carica ballistics.json supportando formato singolo o con profili."""
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    if isinstance(data, list):
        return BallisticTable(_parse_table_entries(data))

    if not isinstance(data, dict):
        raise ValueError("ballistics.json deve contenere un oggetto o una lista JSON.")

    if "profiles" in data and isinstance(data["profiles"], dict):
        profiles = data["profiles"]
        active = data.get("active_profile") or next(iter(profiles))
        if active not in profiles:
            raise ValueError(f"Profilo balistico '{active}' non trovato in ballistics.json.")
        prof = profiles[active]
        name = str(prof.get("name", active))
        return BallisticTable(_parse_table_entries(prof["table"]), mortar_name=name)

    if "table" in data:
        name = str(data.get("mortar_name", "Squad 44 Mortar"))
        return BallisticTable(_parse_table_entries(data["table"]), mortar_name=name)

    # Supporta anche dizionario diretto {"50": 1579, "100": 1558, ...}
    return BallisticTable(_parse_table_entries(data))


def col_letters_to_index(letters: str) -> int:
    """Converte lettere colonna stile griglia/foglio (A->0, B->1, ..., Z->25, AA->26)."""
    clean = letters.strip().upper()
    if not clean or not clean.isalpha():
        raise ValueError(f"Colonna non valida: '{letters}'")
    idx = 0
    for ch in clean:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def index_to_col_letters(index: int) -> str:
    """Converte indice colonna 0-based in lettere (0->A, 25->Z, 26->AA)."""
    if index < 0:
        raise ValueError("Indice colonna negativo.")
    n = index + 1
    chars: list[str] = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(ord("A") + rem))
    return "".join(reversed(chars))


def parse_grid_coordinate(coord_str: str) -> GridCoordinate:
    """Analizza una coordinata testuale (es. 'A6-4-3', 'B12-7-9', 'A6-4', 'A6', 'A6-43')."""
    if not coord_str or not isinstance(coord_str, str):
        raise ValueError("Coordinata vuota.")

    raw = coord_str.strip().upper()

    # 1. Formato separato singolo/multiplo: es. A6-4-3, B12 7 9, A6-4
    multi_match = re.fullmatch(
        r"([A-Z]{1,2})\s*[-_.\s/,]*(\d{1,2})((?:[-_.\s/,]+[1-9])+)",
        raw,
    )
    if multi_match:
        col = multi_match.group(1)
        row_num = int(multi_match.group(2))
        if row_num < 1:
            raise ValueError(f"Numero di riga non valido in '{coord_str}'.")
        sub = tuple(int(k) for k in re.findall(r"[1-9]", multi_match.group(3)))
        return GridCoordinate(col, row_num, sub)

    # 2. Formato compatto dopo separatore: es. A6-43, B12-43
    dash_compact = re.fullmatch(
        r"([A-Z]{1,2})\s*[-_.\s/,]*(\d{1,2})[-_.\s/,]+(\d+)",
        raw,
    )
    if dash_compact:
        col = dash_compact.group(1)
        row_num = int(dash_compact.group(2))
        tail = dash_compact.group(3)
        if row_num < 1:
            raise ValueError(f"Numero di riga non valido in '{coord_str}'.")
        if "0" in tail:
            raise ValueError(
                f"Sub-keypad non valido in '{coord_str}': usare solo cifre da 1 a 9 (stile tastierino numerico)."
            )
        return GridCoordinate(col, row_num, tuple(int(ch) for ch in tail))

    # 3. Formato separato contenente '0' nei sub-keypad -> errore esplicito
    bad_kp = re.fullmatch(r"([A-Z]{1,2})\s*[-_.\s/,]*(\d{1,2})(?:[-_.\s/,]+\d+)+", raw)
    if bad_kp:
        raise ValueError(
            f"Sub-keypad non valido in '{coord_str}': usare solo cifre da 1 a 9 (stile tastierino numerico)."
        )

    # 4. Formato senza separatori: es. A6, B12, A643, B1243
    compact = re.fullmatch(r"([A-Z]{1,2})\s*[-_.\s/,]*(\d+)", raw)
    if compact:
        col = compact.group(1)
        digits = compact.group(2)
        if len(digits) <= 2:
            row_num = int(digits)
            if row_num < 1:
                raise ValueError(f"Numero di riga non valido in '{coord_str}'.")
            return GridCoordinate(col, row_num, ())
        if len(digits) == 3:
            row_num = int(digits[0])
            if row_num < 1 or digits[1] == "0" or digits[2] == "0":
                raise ValueError(f"Coordinata non valida: '{coord_str}'.")
            return GridCoordinate(col, row_num, (int(digits[1]), int(digits[2])))
        if len(digits) == 4:
            row_num = int(digits[:2])
            if row_num < 1 or digits[2] == "0" or digits[3] == "0":
                raise ValueError(f"Coordinata non valida: '{coord_str}'.")
            return GridCoordinate(col, row_num, (int(digits[2]), int(digits[3])))

    raise ValueError(
        f"Formato coordinata non valido: '{coord_str}'. Esempi validi: A6-4-3, B12-7-9, A6-4."
    )


def grid_to_pixel(
    coord: GridCoordinate,
    img_width_px: int,
    img_height_px: int,
    map_cfg: MapConfig,
) -> TargetLocation:
    """Converte una coordinata griglia in coordinate pixel sulla mappa.

    Disposizione tastierino numerico 1-9:
      7 | 8 | 9
      4 | 5 | 6
      1 | 2 | 3
    """
    mx, my = map_cfg.meters_per_pixel(img_width_px, img_height_px)
    origin_x_px, origin_y_px = map_cfg.grid_origin_px(img_width_px, img_height_px)

    cell_w_px = map_cfg.grid_size_meters / mx
    cell_h_px = map_cfg.grid_size_meters / my

    col_idx = col_letters_to_index(coord.col_letters) - col_letters_to_index(map_cfg.start_col)
    row_idx = coord.row_number - map_cfg.start_row

    major_x0 = origin_x_px + col_idx * cell_w_px
    major_y0 = origin_y_px + row_idx * cell_h_px
    major_box = (major_x0, major_y0, major_x0 + cell_w_px, major_y0 + cell_h_px)

    x0 = major_x0
    y0 = major_y0
    span_w = cell_w_px
    span_h = cell_h_px

    for kp in coord.sub_keypads:
        if kp < 1 or kp > 9:
            raise ValueError(f"Valore sub-keypad non valido: {kp}")
        span_w /= 3.0
        span_h /= 3.0
        sub_col = (kp - 1) % 3
        sub_row = 2 - ((kp - 1) // 3)
        x0 += sub_col * span_w
        y0 += sub_row * span_h

    cx = x0 + span_w * 0.5
    cy = y0 + span_h * 0.5
    in_bounds = (0.0 <= cx <= float(img_width_px)) and (0.0 <= cy <= float(img_height_px))

    return TargetLocation(
        x_px=cx,
        y_px=cy,
        box_px=(x0, y0, x0 + span_w, y0 + span_h),
        major_box_px=major_box,
        in_bounds=in_bounds,
    )


def pixel_to_grid(
    x_px: float,
    y_px: float,
    img_width_px: int,
    img_height_px: int,
    map_cfg: MapConfig,
    depth: int = 2,
) -> str | None:
    """Converte coordinate pixel sulla mappa nella stringa griglia Squad 44 (es. 'D8-5-2')."""
    mx, my = map_cfg.meters_per_pixel(img_width_px, img_height_px)
    origin_x_px, origin_y_px = map_cfg.grid_origin_px(img_width_px, img_height_px)

    cell_w_px = map_cfg.grid_size_meters / mx
    cell_h_px = map_cfg.grid_size_meters / my

    rel_x = (x_px - origin_x_px) / cell_w_px
    rel_y = (y_px - origin_y_px) / cell_h_px

    col_idx = math.floor(rel_x)
    row_idx = math.floor(rel_y)
    if col_idx < 0 or row_idx < 0:
        return None

    col_abs = col_letters_to_index(map_cfg.start_col) + col_idx
    row_num = map_cfg.start_row + row_idx
    col_str = index_to_col_letters(col_abs)

    frac_x = rel_x - col_idx
    frac_y = rel_y - row_idx

    sub_kps: list[int] = []
    for _ in range(max(0, depth)):
        sub_col = min(2, max(0, int(frac_x * 3.0)))
        sub_row = min(2, max(0, int(frac_y * 3.0)))
        kp = (2 - sub_row) * 3 + sub_col + 1
        sub_kps.append(kp)
        frac_x = frac_x * 3.0 - sub_col
        frac_y = frac_y * 3.0 - sub_row

    return GridCoordinate(col_str, row_num, tuple(sub_kps)).normalized


def calculate_firing_solution(
    mortar_px: tuple[float, float],
    target_px: tuple[float, float],
    img_width_px: int,
    img_height_px: int,
    map_cfg: MapConfig,
    ballistic_table: BallisticTable,
) -> FiringSolution:
    """Calcola distanza (m), azimuth (0°-360° da Nord) ed elevazione (mil)."""
    mx, my = map_cfg.meters_per_pixel(img_width_px, img_height_px)

    dx_m = (target_px[0] - mortar_px[0]) * mx
    dy_m = (target_px[1] - mortar_px[1]) * my

    distance_m = math.hypot(dx_m, dy_m)
    # 0° = Nord (verso l'alto, -Y), 90° = Est (+X), 180° = Sud (+Y), 270° = Ovest (-X)
    azimuth_deg = math.degrees(math.atan2(dx_m, -dy_m)) % 360.0

    elevation_mil, status = ballistic_table.interpolate_mil(distance_m)
    return FiringSolution(
        distance_m=distance_m,
        azimuth_deg=azimuth_deg,
        elevation_mil=elevation_mil,
        range_status=status,
        min_range_m=ballistic_table.min_range_m,
        max_range_m=ballistic_table.max_range_m,
    )
