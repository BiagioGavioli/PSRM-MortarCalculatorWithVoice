"""Riconoscimento vocale offline continuo tramite Vosk e sounddevice in thread dedicato."""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ballistics import GridCoordinate

NATO_ALPHABET: dict[str, str] = {
    "alfa": "A",
    "alpha": "A",
    "bravo": "B",
    "charlie": "C",
    "delta": "D",
    "echo": "E",
    "foxtrot": "F",
    "golf": "G",
    "hotel": "H",
    "india": "I",
    "juliett": "J",
    "kilo": "K",
    "lima": "L",
    "mike": "M",
    "november": "N",
    "oscar": "O",
    "papa": "P",
    "quebec": "Q",
    "romeo": "R",
    "sierra": "S",
    "tango": "T",
    "uniform": "U",
    "victor": "V",
    "whiskey": "W",
    "x-ray": "X",
    "yankee": "Y",
    "zulu": "Z",
}

DIGIT_WORDS: dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}

# Grammatica ristretta esclusiva per keyword spotting Vosk
VOSK_GRAMMAR_WORDS: tuple[str, ...] = (
    "set",
    "mortar",
    *NATO_ALPHABET.keys(),
    *DIGIT_WORDS.keys(),
)


@dataclass(frozen=True)
class VoiceEvent:
    """Evento inviato dal thread vocale al thread GUI."""

    kind: str  # "status", "partial", "heard", "command"
    payload: str
    detail: str = ""
    coordinate: GridCoordinate | None = None
    code: str = ""
    meta: tuple[str, ...] = ()


def _normalize_token(token: str) -> str:
    """Normalizza un singolo token in minuscolo rimuovendo punteggiatura esterna."""
    cleaned = token.lower().strip()
    if cleaned == "x-ray":
        return "x-ray"
    return re.sub(r"[^a-z0-9]", "", cleaned)


def tokenize_utterance(text: str) -> list[str]:
    """Normalizza in minuscolo, rimuove la punteggiatura e tokenizza il testo."""
    raw = re.findall(r"[a-z0-9]+", text.lower().strip())
    tokens: list[str] = []
    idx = 0
    while idx < len(raw):
        if raw[idx] == "x" and idx + 1 < len(raw) and raw[idx + 1] == "ray":
            tokens.append("x-ray")
            idx += 2
            continue
        tokens.append(raw[idx])
        idx += 1
    return tokens


def _token_to_digit(token: str) -> str | None:
    norm = _normalize_token(token)
    if norm in DIGIT_WORDS:
        return DIGIT_WORDS[norm]
    if len(norm) == 1 and norm.isdigit():
        return norm
    return None


def _token_to_nato(token: str) -> str | None:
    norm = _normalize_token(token)
    return NATO_ALPHABET.get(norm)


def _decode_digits_to_row_and_keypads(digits: list[str]) -> tuple[int, tuple[int, ...]] | None:
    """Interpreta 1-5 cifre in (numero_riga, sub_keypads).

    Esempi:
      ['6', '5', '3']      -> riga 6, sub (5, 3)   => A6-5-3
      ['1', '2', '4', '3'] -> riga 12, sub (4, 3)  => B12-4-3
      ['0', '6', '4', '3'] -> riga 6, sub (4, 3)   => A6-4-3
      ['1', '0', '4']      -> riga 10, sub (4,)    => A10-4
      ['6', '5']           -> riga 6, sub (5,)     => A6-5
    """
    n = len(digits)
    if n == 0 or n > 5:
        return None

    if n == 1:
        row = int(digits[0])
        return (row, ()) if row >= 1 else None

    if n == 2:
        if digits[0] == "0" and digits[1] != "0":
            return int(digits[1]), ()
        if digits[1] == "0" and digits[0] != "0":
            return int(digits[0] + digits[1]), ()
        if digits[0] != "0" and digits[1] != "0":
            return int(digits[0]), (int(digits[1]),)
        return None

    if n == 3:
        if digits[0] == "0" and digits[1] != "0" and digits[2] != "0":
            return int(digits[1]), (int(digits[2]),)
        if digits[1] == "0" and digits[0] != "0" and digits[2] != "0":
            return int(digits[0] + digits[1]), (int(digits[2]),)
        if all(d != "0" for d in digits):
            return int(digits[0]), (int(digits[1]), int(digits[2]))
        return None

    if n == 4:
        row = int(digits[0] + digits[1])
        if row >= 1 and digits[2] != "0" and digits[3] != "0":
            return row, (int(digits[2]), int(digits[3]))
        return None

    # n == 5: riga a 2 cifre + 3 sub-keypad
    row = int(digits[0] + digits[1])
    if row >= 1 and all(d != "0" for d in digits[2:]):
        return row, (int(digits[2]), int(digits[3]), int(digits[4]))
    return None


def _normalize_token_list(tokens: list[str]) -> list[str]:
    norm_tokens: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = _normalize_token(tokens[idx])
        if not tok:
            idx += 1
            continue
        if tok == "x" and idx + 1 < len(tokens) and _normalize_token(tokens[idx + 1]) == "ray":
            norm_tokens.append("x-ray")
            idx += 2
            continue
        norm_tokens.append(tok)
        idx += 1
    return norm_tokens


def parse_voice_tokens(tokens: list[str]) -> tuple[GridCoordinate, str] | None:
    """Cerca la wake-phrase 'set mortar <NATO> <cifre...>' e restituisce (GridCoordinate, raw_cmd)."""
    norm_tokens = _normalize_token_list(tokens)
    last_match: tuple[GridCoordinate, str] | None = None

    i = 0
    while i < len(norm_tokens) - 1:
        if norm_tokens[i] == "set" and norm_tokens[i + 1] == "mortar":
            j = i + 2
            if j >= len(norm_tokens):
                break
            col_letter = _token_to_nato(norm_tokens[j])
            if col_letter is None:
                i += 1
                continue

            k = j + 1
            digits: list[str] = []
            while k < len(norm_tokens):
                d = _token_to_digit(norm_tokens[k])
                if d is None:
                    break
                digits.append(d)
                k += 1

            decoded = _decode_digits_to_row_and_keypads(digits)
            if decoded is not None:
                row_num, sub_kps = decoded
                coord = GridCoordinate(col_letter, row_num, sub_kps)
                matched_phrase = " ".join(norm_tokens[i:k])
                last_match = (coord, matched_phrase)
                i = k
                continue
        i += 1

    return last_match


def parse_voice_command(text: str) -> tuple[GridCoordinate, str] | None:
    """Analizza una stringa riconosciuta da Vosk cercando il comando 'set mortar ...'."""
    if not text or not isinstance(text, str):
        return None
    tokens = tokenize_utterance(text)
    if not tokens:
        return None
    return parse_voice_tokens(tokens)


class VoiceCommandStateMachine:
    """Macchina a stati con buffer temporizzato (5s) per gestire pause naturali nel parlato."""

    def __init__(
        self,
        window_seconds: float = 5.0,
        silence_commit_seconds: float = 1.0,
    ) -> None:
        self.window_seconds = window_seconds
        self.silence_commit_seconds = silence_commit_seconds
        self.listening_for_coords: bool = False
        self.wake_timestamp: float = 0.0
        self.last_activity_ts: float = 0.0
        self.coord_tokens: list[str] = []
        self._trailing_set: bool = False
        self._trailing_set_ts: float = 0.0

    def reset(self) -> None:
        self.listening_for_coords = False
        self.wake_timestamp = 0.0
        self.last_activity_ts = 0.0
        self.coord_tokens = []
        self._trailing_set = False
        self._trailing_set_ts = 0.0

    def _extract_after_wake(self, tokens: list[str]) -> list[str]:
        """Conserva solo i token utili (lettera NATO + cifre) dopo la wake-phrase."""
        cleaned: list[str] = []
        has_nato = False
        has_digit = False
        for tok in tokens:
            if _token_to_nato(tok) is not None:
                if not has_digit:
                    # Sostituisce eventuale lettera precedente prima dell'inizio delle cifre
                    cleaned = [tok]
                    has_nato = True
                else:
                    # Nuovo token non-cifra dopo cifre già raccolte
                    break
            elif _token_to_digit(tok) is not None and has_nato:
                cleaned.append(tok)
                has_digit = True
        return cleaned

    def _count_digits(self, coord_tokens: list[str]) -> int:
        if not coord_tokens or _token_to_nato(coord_tokens[0]) is None:
            return 0
        count = 0
        for tok in coord_tokens[1:]:
            if _token_to_digit(tok) is not None:
                count += 1
            else:
                break
        return count

    def _try_parse_buffer(self) -> tuple[GridCoordinate, str] | None:
        if not self.listening_for_coords:
            return None
        return parse_voice_tokens(["set", "mortar", *self.coord_tokens])

    def preview_text(self) -> str:
        """Restituisce un'anteprima leggibile dei token accumulati in attesa."""
        if not self.coord_tokens:
            return ""
        col = _token_to_nato(self.coord_tokens[0])
        if col is None:
            return ""
        digits = [_token_to_digit(t) for t in self.coord_tokens[1:]]
        digit_str = "".join(d for d in digits if d is not None)
        return f"{col}{digit_str}"

    def ready_for_immediate_commit(self, tokens: list[str]) -> bool:
        """True se i token portano o completano almeno 2-3 cifre pronte al finalize."""
        norm = _normalize_token_list(tokens)
        if not norm:
            return False
        # Verifica se contiene un comando completo con >=3 cifre
        for i in range(len(norm) - 1):
            if norm[i] == "set" and norm[i + 1] == "mortar":
                after = self._extract_after_wake(norm[i + 2 :])
                if self._count_digits(after) >= 3:
                    return True
        if self.listening_for_coords:
            combined = self._extract_after_wake(self.coord_tokens + norm)
            if self._count_digits(combined) >= 3:
                return True
        return False

    def feed_tokens(
        self,
        tokens: list[str],
        now: float | None = None,
    ) -> tuple[GridCoordinate, str] | None:
        """Alimenta la macchina a stati con nuovi token riconosciuti da Vosk."""
        ts = time.monotonic() if now is None else now
        norm = _normalize_token_list(tokens)
        if not norm:
            return None

        # Gestisce il caso limite in cui 'set' e 'mortar' siano separati tra due chunk
        if (
            self._trailing_set
            and (ts - self._trailing_set_ts) <= self.window_seconds
            and norm[0] == "mortar"
        ):
            norm = ["set", *norm]
        self._trailing_set = False

        # Cerca l'ultima occorrenza di 'set mortar' nei nuovi token
        wake_idx: int | None = None
        for i in range(len(norm) - 1):
            if norm[i] == "set" and norm[i + 1] == "mortar":
                wake_idx = i

        if wake_idx is not None:
            self.listening_for_coords = True
            self.wake_timestamp = ts
            self.last_activity_ts = ts
            self.coord_tokens = self._extract_after_wake(norm[wake_idx + 2 :])
        elif self.listening_for_coords:
            if (ts - self.wake_timestamp) > self.window_seconds:
                self.reset()
                if norm[-1] == "set":
                    self._trailing_set = True
                    self._trailing_set_ts = ts
                return None

            merged = self.coord_tokens + norm
            self.coord_tokens = self._extract_after_wake(merged)
            self.last_activity_ts = ts
        else:
            if norm[-1] == "set":
                self._trailing_set = True
                self._trailing_set_ts = ts
            return None

        digit_count = self._count_digits(self.coord_tokens)
        # Con almeno 3 cifre (es. A6-5-3 o B12-4-3) esegue subito il comando
        if digit_count >= 3:
            parsed = self._try_parse_buffer()
            if parsed is not None:
                self.reset()
                return parsed

        # Con meno di 3 cifre (es. 0, 1 o 2 cifre come A6-5), mantiene la finestra aperta
        # in attesa di eventuali cifre successive oppure di poll_timeout()
        return None

    def poll_timeout(self, now: float | None = None) -> tuple[bool, tuple[GridCoordinate, str] | None]:
        """Verifica timeout di silenzio o scadenza finestra 5s.

        Restituisce (expired_or_committed, command_or_None).
        """
        ts = time.monotonic() if now is None else now
        if self._trailing_set and (ts - self._trailing_set_ts) > self.window_seconds:
            self._trailing_set = False

        if not self.listening_for_coords:
            return False, None

        digit_count = self._count_digits(self.coord_tokens)
        window_expired = (ts - self.wake_timestamp) >= self.window_seconds
        short_silence_elapsed = (ts - self.last_activity_ts) >= self.silence_commit_seconds

        if digit_count >= 2 and (short_silence_elapsed or window_expired):
            parsed = self._try_parse_buffer()
            self.reset()
            return True, parsed

        if window_expired:
            self.reset()
            return True, None

        return False, None


def extract_incomplete_wake_tail(tokens: list[str]) -> list[str]:
    """Mantiene una coda di wake-phrase incompleta (es. ['set', 'mortar', 'alfa'])."""
    norm = _normalize_token_list(tokens)
    if not norm:
        return []
    for i in range(len(norm) - 1, -1, -1):
        if norm[i] == "set":
            tail = norm[i:]
            if tail == ["set"] or tail == ["set", "mortar"]:
                return tail
            if (
                len(tail) >= 3
                and tail[1] == "mortar"
                and _token_to_nato(tail[2]) is not None
            ):
                return tail
            return []
    return []


def is_valid_vosk_model_dir(path: Path) -> bool:
    """Verifica se una cartella è un modello Vosk valido (contiene am/ e conf/ o graph/mdl)."""
    if not path.is_dir():
        return False
    has_am_and_conf = (path / "am").is_dir() and (path / "conf").is_dir()
    if has_am_and_conf:
        return True
    has_am_or_conf = (path / "conf").is_dir() or (path / "am").is_dir()
    has_graph_or_mdl = (
        (path / "graph").is_dir()
        or (path / "final.mdl").is_file()
        or (path / "am" / "final.mdl").is_file()
    )
    return has_am_or_conf and has_graph_or_mdl


def find_vosk_model_dir(base_dir: Path, preferred_path: str | Path | None = None) -> Path | None:
    """Cerca automaticamente il modello Vosk nell'ordine richiesto:
    1. preferred_path / VOSK_MODEL_PATH (se specificati)
    2. ./model
    3. Sottocartelle nella directory del progetto il cui nome inizia con 'vosk-model'
    4. Sottocartelle che contengono le sottocartelle 'am' e 'conf'
    """
    candidates: list[Path] = []
    if preferred_path:
        candidates.append(Path(preferred_path))
    env_path = os.environ.get("VOSK_MODEL_PATH")
    if env_path:
        candidates.append(Path(env_path))

    def _collect_root_candidates(root: Path) -> None:
        # 1. ./model prima di tutto
        candidates.append(root / "model")

        # 2. Sottocartelle che iniziano con 'vosk-model'
        for subroot in (root, root / "models"):
            if subroot.is_dir():
                for child in sorted(subroot.iterdir()):
                    if child.is_dir() and child.name.lower().startswith("vosk-model"):
                        candidates.append(child)

        # 3. Qualsiasi sottocartella con 'am' e 'conf' (o modello valido)
        for subroot in (root, root / "models"):
            if subroot.is_dir():
                for child in sorted(subroot.iterdir()):
                    if child.is_dir():
                        if (child / "am").is_dir() and (child / "conf").is_dir():
                            candidates.append(child)
                        elif "vosk" in child.name.lower() or "model" in child.name.lower():
                            candidates.append(child)

    _collect_root_candidates(base_dir)
    cwd = Path.cwd()
    if cwd.resolve() != base_dir.resolve():
        _collect_root_candidates(cwd)

    seen: set[Path] = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved in seen:
            continue
        seen.add(resolved)
        if is_valid_vosk_model_dir(candidate):
            return candidate
    return None


class VoiceListener:
    """Ascoltatore vocale continuo non bloccante basato su Vosk e sounddevice."""

    def __init__(
        self,
        event_queue: queue.Queue[VoiceEvent],
        base_dir: str | Path,
        model_path: str | Path | None = None,
        sample_rate: int = 16000,
        wake_buffer_timeout_s: float = 5.0,
        silence_commit_s: float = 1.0,
    ) -> None:
        self.event_queue = event_queue
        self.base_dir = Path(base_dir)
        self.preferred_model_path = Path(model_path) if model_path else None
        self.sample_rate = sample_rate
        self.wake_buffer_timeout_s = wake_buffer_timeout_s
        self.silence_commit_s = silence_commit_s

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=64)
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running and self._thread is not None and self._thread.is_alive()

    def set_model_path(self, model_path: str | Path) -> None:
        """Aggiorna il percorso del modello Vosk (richiede riavvio se attivo)."""
        self.preferred_model_path = Path(model_path)

    def start(self) -> None:
        """Avvia l'ascolto continuo in un thread background."""
        if self.is_running:
            return
        self._stop_event.clear()
        self._audio_queue = queue.Queue(maxsize=64)
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop,
            name="VoskVoiceListener",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Arresta il thread di ascolto in sicurezza."""
        self._stop_event.set()
        self._running = False
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None
        self._emit("status", "stopped", "Microphone paused.", code="stopped")

    def _emit(
        self,
        kind: str,
        payload: str,
        detail: str = "",
        coordinate: GridCoordinate | None = None,
        code: str = "",
        meta: tuple[str, ...] = (),
    ) -> None:
        self.event_queue.put(
            VoiceEvent(
                kind=kind,
                payload=payload,
                detail=detail,
                coordinate=coordinate,
                code=code,
                meta=meta,
            )
        )

    def _audio_callback(self, indata: bytes, frames: int, time_info: Any, status: Any) -> None:
        if self._stop_event.is_set():
            return
        try:
            self._audio_queue.put_nowait(bytes(indata))
        except queue.Full:
            try:
                self._audio_queue.get_nowait()
                self._audio_queue.put_nowait(bytes(indata))
            except queue.Empty:
                pass

    def _handle_finalized_text(
        self,
        text: str,
        state_machine: VoiceCommandStateMachine,
        listening_msg: str,
        now: float,
        listening_meta: tuple[str, ...] = (),
    ) -> None:
        if not text:
            return
        self._emit("heard", text)
        tokens = tokenize_utterance(text)
        parsed = state_machine.feed_tokens(tokens, now=now)
        if parsed is not None:
            coord, matched_raw = parsed
            self._emit(
                "command",
                coord.normalized,
                detail=matched_raw,
                coordinate=coord,
            )
            self._emit("status", "listening", listening_msg, code="listening", meta=listening_meta)
        elif state_machine.listening_for_coords:
            preview = state_machine.preview_text()
            suffix = f" ({preview}...)" if preview else ""
            self._emit(
                "status",
                "wake",
                f"Waiting for coordinates...{suffix}",
                code="wake",
                meta=(suffix,),
            )

    def _run_loop(self) -> None:
        try:
            import sounddevice as sd  # type: ignore
            from vosk import KaldiRecognizer, Model, SetLogLevel  # type: ignore
        except ImportError as exc:
            self._running = False
            self._emit(
                "status",
                "disabled",
                f"Voice libraries missing ({exc.name}). Use manual input or run: pip install -r requirements.txt",
                code="missing_libs",
                meta=(str(exc.name),),
            )
            return

        model_dir = find_vosk_model_dir(self.base_dir, self.preferred_model_path)
        if model_dir is None:
            self._running = False
            self._emit(
                "status",
                "disabled",
                "Vosk model not found ('./model' or 'vosk-model*'). Extract a model or select folder.",
                code="missing_model",
            )
            return

        self._emit(
            "status",
            "loading",
            f"Loading Vosk model ({model_dir.name})...",
            code="loading",
            meta=(model_dir.name,),
        )

        try:
            SetLogLevel(-1)
            model = Model(str(model_dir))
            grammar_json = json.dumps(list(VOSK_GRAMMAR_WORDS))
            recognizer = KaldiRecognizer(model, self.sample_rate, grammar_json)
            recognizer.SetWords(False)
        except Exception as exc:
            self._running = False
            self._emit(
                "status",
                "error",
                f"Vosk init error: {exc}",
                code="vosk_error",
                meta=(str(exc),),
            )
            return

        active_rate = self.sample_rate
        stream = None
        try:
            try:
                stream = sd.RawInputStream(
                    samplerate=active_rate,
                    blocksize=4000,
                    dtype="int16",
                    channels=1,
                    callback=self._audio_callback,
                )
            except Exception:
                dev_info = sd.query_devices(kind="input")
                native_rate = int(dev_info.get("default_samplerate", 16000))
                if native_rate != active_rate and native_rate > 0:
                    active_rate = native_rate
                    recognizer = KaldiRecognizer(model, active_rate, grammar_json)
                    recognizer.SetWords(False)
                    stream = sd.RawInputStream(
                        samplerate=active_rate,
                        blocksize=max(2000, active_rate // 4),
                        dtype="int16",
                        channels=1,
                        callback=self._audio_callback,
                    )
                else:
                    raise

            listening_meta = (model_dir.name, str(active_rate))
            listening_msg = f"Listening... ({model_dir.name}, {active_rate} Hz)"
            with stream:
                self._emit(
                    "status",
                    "listening",
                    listening_msg,
                    code="listening",
                    meta=listening_meta,
                )
                state_machine = VoiceCommandStateMachine(
                    window_seconds=self.wake_buffer_timeout_s,
                    silence_commit_seconds=self.silence_commit_s,
                )
                last_partial = ""
                last_partial_ts = 0.0

                while not self._stop_event.is_set():
                    try:
                        chunk = self._audio_queue.get(timeout=0.12)
                    except queue.Empty:
                        now = time.monotonic()
                        changed, timed_cmd = state_machine.poll_timeout(now=now)
                        if timed_cmd is not None:
                            coord, matched_raw = timed_cmd
                            self._emit(
                                "command",
                                coord.normalized,
                                detail=matched_raw,
                                coordinate=coord,
                            )
                        if changed:
                            self._emit(
                                "status",
                                "listening",
                                listening_msg,
                                code="listening",
                                meta=listening_meta,
                            )
                        continue

                    now = time.monotonic()
                    if recognizer.AcceptWaveform(chunk):
                        res = json.loads(recognizer.Result())
                        text = str(res.get("text", "")).strip()
                        last_partial = ""
                        last_partial_ts = now
                        self._handle_finalized_text(
                            text, state_machine, listening_msg, now, listening_meta=listening_meta
                        )
                    else:
                        partial_res = json.loads(recognizer.PartialResult())
                        partial = str(partial_res.get("partial", "")).strip()
                        if partial != last_partial:
                            last_partial = partial
                            last_partial_ts = now
                            if partial:
                                p_tokens = tokenize_utterance(partial)
                                has_wake_in_partial = any(
                                    p_tokens[i] == "set" and p_tokens[i + 1] == "mortar"
                                    for i in range(len(p_tokens) - 1)
                                )
                                if has_wake_in_partial or state_machine.listening_for_coords:
                                    suffix = f" ({partial})"
                                    self._emit(
                                        "status",
                                        "wake",
                                        f"Waiting for coordinates...{suffix}",
                                        code="wake",
                                        meta=(suffix,),
                                    )
                                else:
                                    self._emit("partial", partial)
                        elif partial and (now - last_partial_ts) >= 1.2:
                            p_tokens = tokenize_utterance(partial)
                            if state_machine.ready_for_immediate_commit(p_tokens):
                                final_res = json.loads(recognizer.FinalResult())
                                final_text = str(final_res.get("text", "")).strip() or partial
                                last_partial = ""
                                last_partial_ts = now
                                self._handle_finalized_text(
                                    final_text,
                                    state_machine,
                                    listening_msg,
                                    now,
                                    listening_meta=listening_meta,
                                )

                    changed, timed_cmd = state_machine.poll_timeout(now=now)
                    if timed_cmd is not None:
                        coord, matched_raw = timed_cmd
                        self._emit(
                            "command",
                            coord.normalized,
                            detail=matched_raw,
                            coordinate=coord,
                        )
                    if changed and not state_machine.listening_for_coords:
                        self._emit(
                            "status",
                            "listening",
                            listening_msg,
                            code="listening",
                            meta=listening_meta,
                        )

        except Exception as exc:
            if not self._stop_event.is_set():
                self._emit(
                    "status",
                    "error",
                    f"Microphone/audio error: {exc}",
                    code="audio_error",
                    meta=(str(exc),),
                )
        finally:
            self._running = False
