"""Test unitari e di integrazione per ballistics, voice_listener e UI Tkinter."""

from __future__ import annotations

import json
import math
import queue
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ballistics import (
    BallisticPoint,
    BallisticTable,
    GridCoordinate,
    MapConfig,
    calculate_firing_solution,
    grid_to_pixel,
    load_ballistics,
    load_maps_config,
    parse_grid_coordinate,
    pixel_to_grid,
)
from main import MortarCalculatorApp
from voice_listener import (
    VOSK_GRAMMAR_WORDS,
    VoiceCommandStateMachine,
    VoiceEvent,
    VoiceListener,
    extract_incomplete_wake_tail,
    find_vosk_model_dir,
    parse_voice_command,
    parse_voice_tokens,
    tokenize_utterance,
)


class TestBallisticsAndGrid(unittest.TestCase):
    def test_load_ballistics_and_linear_interpolation(self) -> None:
        table = load_ballistics(ROOT / "ballistics.json")
        # Punto esatto
        mil_100, status_100 = table.interpolate_mil(100.0)
        self.assertEqual(status_100, "OK")
        self.assertAlmostEqual(mil_100, 1558.0, places=4)

        # Punto intermedio esatto tra 100m (1558) e 150m (1538) -> 125m = 1548
        mil_125, status_125 = table.interpolate_mil(125.0)
        self.assertEqual(status_125, "OK")
        self.assertAlmostEqual(mil_125, 1548.0, places=4)

        # Limite inferiore e superiore
        mil_min, st_min = table.interpolate_mil(50.0)
        self.assertEqual(st_min, "OK")
        self.assertAlmostEqual(mil_min, 1579.0, places=4)

        mil_max, st_max = table.interpolate_mil(1250.0)
        self.assertEqual(st_max, "OK")
        self.assertAlmostEqual(mil_max, 800.0, places=4)

        # Fuori portata
        mil_close, st_close = table.interpolate_mil(49.0)
        self.assertIsNone(mil_close)
        self.assertEqual(st_close, "TOO_CLOSE")

        mil_far, st_far = table.interpolate_mil(1251.0)
        self.assertIsNone(mil_far)
        self.assertEqual(st_far, "OUT_OF_RANGE")

    def test_parse_grid_coordinate_variants(self) -> None:
        self.assertEqual(parse_grid_coordinate("A6-4-3"), GridCoordinate("A", 6, (4, 3)))
        self.assertEqual(parse_grid_coordinate(" b12 7 9 "), GridCoordinate("B", 12, (7, 9)))
        self.assertEqual(parse_grid_coordinate("C4-5"), GridCoordinate("C", 4, (5,)))
        self.assertEqual(parse_grid_coordinate("D10"), GridCoordinate("D", 10, ()))
        self.assertEqual(parse_grid_coordinate("A6-43"), GridCoordinate("A", 6, (4, 3)))
        self.assertEqual(parse_grid_coordinate("A643"), GridCoordinate("A", 6, (4, 3)))

        with self.assertRaises(ValueError):
            parse_grid_coordinate("A6-0-3")
        with self.assertRaises(ValueError):
            parse_grid_coordinate("A0-4-3")
        with self.assertRaises(ValueError):
            parse_grid_coordinate("invalid")

    def test_keypad_layout_and_round_trip(self) -> None:
        # 4200m x 4200m su 2100x2100 px -> 0.5 px/m, cella 300m = 150px, sub-keypad = 50px
        cfg = MapConfig(
            filename="test.png",
            display_name="Test",
            width_meters=4200.0,
            height_meters=4200.0,
            grid_size_meters=300.0,
        )
        # Cella A1 (0..150 px in X e Y)
        # Keypad 7 (in alto a sinistra) -> centro (25, 25)
        loc_7 = grid_to_pixel(parse_grid_coordinate("A1-7"), 2100, 2100, cfg)
        self.assertAlmostEqual(loc_7.x_px, 25.0, places=4)
        self.assertAlmostEqual(loc_7.y_px, 25.0, places=4)

        # Keypad 9 (in alto a destra) -> centro (125, 25)
        loc_9 = grid_to_pixel(parse_grid_coordinate("A1-9"), 2100, 2100, cfg)
        self.assertAlmostEqual(loc_9.x_px, 125.0, places=4)
        self.assertAlmostEqual(loc_9.y_px, 25.0, places=4)

        # Keypad 1 (in basso a sinistra) -> centro (25, 125)
        loc_1 = grid_to_pixel(parse_grid_coordinate("A1-1"), 2100, 2100, cfg)
        self.assertAlmostEqual(loc_1.x_px, 25.0, places=4)
        self.assertAlmostEqual(loc_1.y_px, 125.0, places=4)

        # Keypad 3 (in basso a destra) -> centro (125, 125)
        loc_3 = grid_to_pixel(parse_grid_coordinate("A1-3"), 2100, 2100, cfg)
        self.assertAlmostEqual(loc_3.x_px, 125.0, places=4)
        self.assertAlmostEqual(loc_3.y_px, 125.0, places=4)

        # Esempio dal requisito: A6-4-3
        # A = col 0 (0..300m), 6 = row 5 (1500..1800m)
        # 4 = mid-left (0..100m, 1600..1700m)
        # 3 = bot-right (66.667..100m, 1666.667..1700m) -> centro (83.333m, 1683.333m) -> px (41.667, 841.667)
        loc_a643 = grid_to_pixel(parse_grid_coordinate("A6-4-3"), 2100, 2100, cfg)
        self.assertAlmostEqual(loc_a643.x_px, 83.333333 / 2.0, places=3)
        self.assertAlmostEqual(loc_a643.y_px, 1683.333333 / 2.0, places=3)

        # Round-trip pixel -> grid
        for code in ("A6-4-3", "B12-7-9", "N14-3-1", "G5-5-5"):
            loc = grid_to_pixel(parse_grid_coordinate(code), 2100, 2100, cfg)
            rt = pixel_to_grid(loc.x_px, loc.y_px, 2100, 2100, cfg)
            self.assertEqual(rt, code)

    def test_grid_offset_px_and_meters(self) -> None:
        cfg = MapConfig(
            filename="offset.png",
            display_name="Offset",
            width_meters=3000.0,
            height_meters=3000.0,
            grid_size_meters=300.0,
            grid_offset_x_px=20.0,
            grid_offset_y_px=40.0,
        )
        # 3000m / 1500px = 2 m/px -> cella 300m = 150px -> A1-5 centro = (20+75, 40+75) = (95, 115)
        loc = grid_to_pixel(parse_grid_coordinate("A1-5"), 1500, 1500, cfg)
        self.assertAlmostEqual(loc.x_px, 95.0, places=4)
        self.assertAlmostEqual(loc.y_px, 115.0, places=4)

    def test_azimuth_and_distance(self) -> None:
        cfg = MapConfig("m.png", "M", width_meters=1000.0, height_meters=1000.0)
        table = BallisticTable([BallisticPoint(50.0, 1579.0), BallisticPoint(1000.0, 1119.0)])

        # 1000x1000 px => 1 px = 1 m
        sol_n = calculate_firing_solution((500, 500), (500, 200), 1000, 1000, cfg, table)
        self.assertAlmostEqual(sol_n.distance_m, 300.0, places=4)
        self.assertAlmostEqual(sol_n.azimuth_deg, 0.0, places=4)

        sol_e = calculate_firing_solution((500, 500), (800, 500), 1000, 1000, cfg, table)
        self.assertAlmostEqual(sol_e.azimuth_deg, 90.0, places=4)

        sol_s = calculate_firing_solution((500, 500), (500, 800), 1000, 1000, cfg, table)
        self.assertAlmostEqual(sol_s.azimuth_deg, 180.0, places=4)

        sol_w = calculate_firing_solution((500, 500), (200, 500), 1000, 1000, cfg, table)
        self.assertAlmostEqual(sol_w.azimuth_deg, 270.0, places=4)

        # Triangolo 300, 400 -> 500 m
        sol_diag = calculate_firing_solution((100, 500), (400, 100), 1000, 1000, cfg, table)
        self.assertAlmostEqual(sol_diag.distance_m, 500.0, places=4)

    def test_load_maps_config(self) -> None:
        maps, default_cfg = load_maps_config(ROOT / "maps_config.json")
        self.assertIn("sample_training_range.png", maps)
        self.assertEqual(maps["sample_training_range.png"].width_meters, 4200.0)
        self.assertEqual(default_cfg.grid_size_meters, 300.0)


class TestVoiceGrammarAndParser(unittest.TestCase):
    def test_grammar_strictly_matches_specification(self) -> None:
        expected = {
            "set",
            "mortar",
            "alfa",
            "alpha",
            "bravo",
            "charlie",
            "delta",
            "echo",
            "foxtrot",
            "golf",
            "hotel",
            "india",
            "juliett",
            "kilo",
            "lima",
            "mike",
            "november",
            "oscar",
            "papa",
            "quebec",
            "romeo",
            "sierra",
            "tango",
            "uniform",
            "victor",
            "whiskey",
            "x-ray",
            "yankee",
            "zulu",
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
        }
        self.assertEqual(set(VOSK_GRAMMAR_WORDS), expected)

    def test_wake_phrase_parsing(self) -> None:
        res1 = parse_voice_command("set mortar alfa six four three")
        self.assertIsNotNone(res1)
        self.assertEqual(res1[0].normalized, "A6-4-3")

        res2 = parse_voice_command("set mortar alpha 6 4 3")
        self.assertIsNotNone(res2)
        self.assertEqual(res2[0].normalized, "A6-4-3")

        # Righe a due cifre
        res3 = parse_voice_command("set mortar bravo one two four three")
        self.assertIsNotNone(res3)
        self.assertEqual(res3[0].normalized, "B12-4-3")

        res4 = parse_voice_command("set mortar x-ray zero six seven nine")
        self.assertIsNotNone(res4)
        self.assertEqual(res4[0].normalized, "X6-7-9")

        res5 = parse_voice_command("set mortar juliett one zero four")
        self.assertIsNotNone(res5)
        self.assertEqual(res5[0].normalized, "J10-4")

        # Ignora rumore precedente e prende il comando valido
        res6 = parse_voice_command("four five set mortar charlie five eight two")
        self.assertIsNotNone(res6)
        self.assertEqual(res6[0].normalized, "C5-8-2")

        # Non si attiva senza wake-phrase "set mortar"
        self.assertIsNone(parse_voice_command("alfa six four three"))
        self.assertIsNone(parse_voice_command("mortar set alfa six four three"))
        self.assertIsNone(parse_voice_command("set mortar alfa"))

    def test_split_wake_phrase_buffering(self) -> None:
        t1 = tokenize_utterance("set mortar")
        tail = extract_incomplete_wake_tail(t1)
        self.assertEqual(tail, ["set", "mortar"])

        t2 = tokenize_utterance("delta five four nine")
        parsed = parse_voice_tokens(tail + t2)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0].normalized, "D5-4-9")

    def test_alpha_six_five_three_single_and_split_chunks(self) -> None:
        # Bug 3: input esatto "set mortar Alpha Six Five Three" in blocco unico
        single = parse_voice_command("set mortar Alpha Six Five Three")
        self.assertIsNotNone(single)
        self.assertEqual(single[0].normalized, "A6-5-3")

        # Normalizzazione maiuscole/minuscole e punteggiatura + sinonimo alfa/alpha
        punct = parse_voice_command("  Set Mortar, Alpha! Six-Five, Three. ")
        self.assertIsNotNone(punct)
        self.assertEqual(punct[0].normalized, "A6-5-3")

        alfa_var = parse_voice_command("SET MORTAR ALFA SIX FIVE THREE")
        self.assertIsNotNone(alfa_var)
        self.assertEqual(alfa_var[0].normalized, "A6-5-3")

        # Bug 2 + 3: input spezzato in due chunk separati da una pausa naturale (finestra 5s)
        sm = VoiceCommandStateMachine(window_seconds=5.0, silence_commit_seconds=1.0)
        res_wake = sm.feed_tokens(tokenize_utterance("set mortar"), now=10.0)
        self.assertIsNone(res_wake)
        self.assertTrue(sm.listening_for_coords)

        res_coords = sm.feed_tokens(tokenize_utterance("Alpha Six Five Three"), now=12.4)
        self.assertIsNotNone(res_coords)
        self.assertEqual(res_coords[0].normalized, "A6-5-3")
        self.assertFalse(sm.listening_for_coords)

    def test_state_machine_multi_chunk_and_timeouts(self) -> None:
        sm = VoiceCommandStateMachine(window_seconds=5.0, silence_commit_seconds=1.0)
        # Flusso lento su 4 cicli AcceptWaveform distinti per B12-4-3
        self.assertIsNone(sm.feed_tokens(tokenize_utterance("set mortar"), now=1.0))
        self.assertTrue(sm.listening_for_coords)
        self.assertIsNone(sm.feed_tokens(tokenize_utterance("Bravo"), now=2.0))
        self.assertIsNone(sm.feed_tokens(tokenize_utterance("One Two"), now=3.0))
        res = sm.feed_tokens(tokenize_utterance("Four Three"), now=4.2)
        self.assertIsNotNone(res)
        self.assertEqual(res[0].normalized, "B12-4-3")

        # 2 cifre -> commit allo scadere del breve silenzio (A6-5)
        self.assertIsNone(sm.feed_tokens(tokenize_utterance("set mortar"), now=10.0))
        self.assertIsNone(sm.feed_tokens(tokenize_utterance("Alpha Six Five"), now=11.0))
        changed, timed_cmd = sm.poll_timeout(now=11.5)
        self.assertFalse(changed)
        self.assertIsNone(timed_cmd)
        changed, timed_cmd = sm.poll_timeout(now=12.1)
        self.assertTrue(changed)
        self.assertIsNotNone(timed_cmd)
        self.assertEqual(timed_cmd[0].normalized, "A6-5")

        # Scadenza finestra 5 secondi senza coordinate valide
        self.assertIsNone(sm.feed_tokens(tokenize_utterance("set mortar"), now=20.0))
        self.assertIsNone(sm.feed_tokens(tokenize_utterance("Alpha"), now=21.0))
        changed, timed_cmd = sm.poll_timeout(now=25.1)
        self.assertTrue(changed)
        self.assertIsNone(timed_cmd)
        self.assertFalse(sm.listening_for_coords)

    def test_auto_detect_vosk_model_dir_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            # 1. Rileva cartella 'vosk-model*'
            vosk_named = tmp / "vosk-model-small-en-us-0.15"
            (vosk_named / "am").mkdir(parents=True)
            (vosk_named / "conf").mkdir(parents=True)
            self.assertEqual(find_vosk_model_dir(tmp).resolve(), vosk_named.resolve())

            # 2. ./model ha priorità rispetto a vosk-model*
            model_dir = tmp / "model"
            (model_dir / "am").mkdir(parents=True)
            (model_dir / "conf").mkdir(parents=True)
            self.assertEqual(find_vosk_model_dir(tmp).resolve(), model_dir.resolve())

        with tempfile.TemporaryDirectory() as tmpdir2:
            tmp2 = Path(tmpdir2)
            # 3. Rileva cartella generica contenente am/ e conf/
            custom = tmp2 / "english_speech_pack"
            (custom / "am").mkdir(parents=True)
            (custom / "conf").mkdir(parents=True)
            self.assertEqual(find_vosk_model_dir(tmp2).resolve(), custom.resolve())

        # Verifica sul progetto reale: vosk-model-small-en-us-0.15 presente in ROOT
        found_root = find_vosk_model_dir(ROOT)
        self.assertIsNotNone(found_root)
        self.assertEqual(found_root.name, "vosk-model-small-en-us-0.15")

    def test_voice_listener_thread_with_mocked_vosk_and_sounddevice(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            model_dir = Path(tmpdir) / "model"
            (model_dir / "conf").mkdir(parents=True)
            (model_dir / "am").mkdir(parents=True)
            (model_dir / "am" / "final.mdl").write_bytes(b"mock")

            class FakeRecognizer:
                def __init__(self, _model, _rate, grammar_json: str) -> None:
                    words = json.loads(grammar_json)
                    assert "set" in words and "mortar" in words
                    self.calls = 0

                def SetWords(self, _flag: bool) -> None:
                    pass

                def AcceptWaveform(self, _chunk: bytes) -> bool:
                    self.calls += 1
                    return self.calls == 2

                def Result(self) -> str:
                    return json.dumps({"text": "set mortar tango one two seven three"})

                def PartialResult(self) -> str:
                    return json.dumps({"partial": "set mortar tango"})

            class FakeStream:
                def __init__(self, samplerate, blocksize, dtype, channels, callback) -> None:
                    self.callback = callback

                def __enter__(self):
                    self.callback(b"\x00\x01" * 100, 100, None, None)
                    self.callback(b"\x00\x01" * 100, 100, None, None)
                    return self

                def __exit__(self, *_args):
                    return False

            fake_vosk = SimpleNamespace(
                Model=lambda path: object(),
                KaldiRecognizer=FakeRecognizer,
                SetLogLevel=lambda lvl: None,
            )
            fake_sd = SimpleNamespace(
                RawInputStream=FakeStream,
                query_devices=lambda kind="input": {"default_samplerate": 16000},
            )

            ev_q: queue.Queue[VoiceEvent] = queue.Queue()
            listener = VoiceListener(ev_q, tmpdir, model_path=model_dir)
            with mock.patch.dict(sys.modules, {"vosk": fake_vosk, "sounddevice": fake_sd}):
                listener.start()
                events: list[VoiceEvent] = []
                for _ in range(40):
                    try:
                        ev = ev_q.get(timeout=0.1)
                        events.append(ev)
                        if ev.kind == "command":
                            break
                    except queue.Empty:
                        continue
                listener.stop()

            cmd_events = [e for e in events if e.kind == "command"]
            self.assertEqual(len(cmd_events), 1)
            self.assertEqual(cmd_events[0].payload, "T12-7-3")


class TestTkinterAppSmoke(unittest.TestCase):
    def test_gui_mortar_and_target_flow(self) -> None:
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display non disponibile: {exc}")
            return

        root.withdraw()
        app: MortarCalculatorApp | None = None
        try:
            # Evita dipendenza dal microfono fisico durante il test UI
            with mock.patch.object(VoiceListener, "start", return_value=None):
                app = MortarCalculatorApp(root, base_dir=ROOT)
                root.geometry("1000x700")
                root.update()

                self.assertIsNotNone(app._map_image)
                app.load_map("sample_training_range.png")
                root.update()
                self.assertEqual(app.current_map_cfg.filename, "sample_training_range.png")

                # Posiziona mortaio su D8-5-5 via doppio click simulato in pixel schermo
                mortar_loc = grid_to_pixel(
                    parse_grid_coordinate("D8-5-5"), 2100, 2100, app.current_map_cfg
                )
                sx, sy = app.img_to_screen(mortar_loc.x_px, mortar_loc.y_px)
                app._set_mortar_screen(sx, sy)
                self.assertIsNotNone(app.mortar_px)

                # Inserisce target manuale A6-4-3
                app.manual_coord_var.set("A6-4-3")
                app._on_manual_submit()
                root.update()

                self.assertEqual(app.target_label, "A6-4-3")
                self.assertIsNotNone(app.current_solution)
                self.assertTrue(app.current_solution.in_range)
                self.assertGreater(app.current_solution.distance_m, 100.0)
                self.assertTrue(0.0 <= app.current_solution.azimuth_deg < 360.0)
                self.assertIsNotNone(app.current_solution.elevation_mil)

                # Simula comando vocale in coda
                app.voice_queue.put(
                    VoiceEvent(
                        kind="command",
                        payload="F5-8-2",
                        detail="set mortar foxtrot 5 8 2",
                        coordinate=parse_grid_coordinate("F5-8-2"),
                    )
                )
                app._poll_voice_events()
                root.update()
                self.assertEqual(app.target_label, "F5-8-2")

                # Verifica lingua default EN e cambio live a IT
                self.assertEqual(app.lang, "en")
                self.assertEqual(app.set_target_btn.cget("text"), "Set Target")

                # Simula comando vocale spezzato (wake + coordinate) tramite VoiceListener._handle_finalized_text
                sm = VoiceCommandStateMachine(window_seconds=5.0, silence_commit_seconds=1.0)
                app.voice_listener._handle_finalized_text(
                    "set mortar",
                    sm,
                    "Listening...",
                    now=100.0,
                    listening_meta=("vosk-model-small-en-us-0.15", "16000"),
                )
                app._poll_voice_events()
                root.update()
                self.assertEqual(app._voice_state, "wake")
                self.assertIn("Waiting for coordinates", app.mic_status_var.get())

                # Cambia lingua in italiano a runtime durante lo stato wake
                app.lang_var.set("Italiano")
                app._on_lang_selected(None)
                root.update()
                self.assertEqual(app.lang, "it")
                self.assertEqual(app.set_target_btn.cget("text"), "Imposta Target")
                self.assertIn("In attesa coordinate", app.mic_status_var.get())

                app.voice_listener._handle_finalized_text(
                    "Alpha Six Five Three",
                    sm,
                    "Listening...",
                    now=102.0,
                    listening_meta=("vosk-model-small-en-us-0.15", "16000"),
                )
                app._poll_voice_events()
                root.update()
                self.assertEqual(app.target_label, "A6-5-3")
                self.assertEqual(app.manual_coord_var.get(), "A6-5-3")
                self.assertEqual(app._voice_state, "listening")
                self.assertIn("In ascolto...", app.mic_status_var.get())
                self.assertIn("Ultimo comando", app.last_cmd_var.get())

                # Ritorna a inglese
                app.set_language("en")
                root.update()
                self.assertIn("Listening...", app.mic_status_var.get())
                self.assertIn("Last command", app.last_cmd_var.get())

                # Zoom e pan
                app._apply_zoom(1.2, 400.0, 300.0)
                app._on_pan_start(SimpleNamespace(x=400, y=300))
                app._on_pan_move(SimpleNamespace(x=440, y=320))
                app._on_pan_end(SimpleNamespace(x=440, y=320))

                # Drag-and-drop del mortaio
                mx, my = app.img_to_screen(app.mortar_px[0], app.mortar_px[1])
                app._on_left_press(SimpleNamespace(x=mx, y=my))
                self.assertTrue(app._dragging_mortar)
                old_mortar = app.mortar_px
                app._on_left_drag(SimpleNamespace(x=mx + 35, y=my - 25))
                self.assertNotEqual(app.mortar_px, old_mortar)
                app._on_left_release(SimpleNamespace(x=mx + 35, y=my - 25))
                self.assertFalse(app._dragging_mortar)

                # Drag-and-drop del bersaglio
                tx, ty = app.img_to_screen(app.target_px[0], app.target_px[1])
                app._on_left_press(SimpleNamespace(x=tx, y=ty))
                self.assertTrue(app._dragging_target)
                self.assertFalse(app._dragging_mortar)
                old_target = app.target_px
                old_dist = app.current_solution.distance_m
                app._on_left_drag(SimpleNamespace(x=tx + 60, y=ty + 40))
                self.assertNotEqual(app.target_px, old_target)
                self.assertNotEqual(app.current_solution.distance_m, old_dist)
                self.assertEqual(app.manual_coord_var.get(), app.target_label)
                app._on_left_release(SimpleNamespace(x=tx + 60, y=ty + 40))
                self.assertFalse(app._dragging_target)
                root.update()
        finally:
            if app is not None:
                app._on_close()
            else:
                root.destroy()

    def test_gui_runs_cleanly_with_auto_detected_vosk_model(self) -> None:
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display non disponibile: {exc}")
            return

        root.withdraw()
        app: MortarCalculatorApp | None = None
        try:
            app = MortarCalculatorApp(root, base_dir=ROOT)
            self.assertIsNotNone(app.voice_listener.preferred_model_path)
            self.assertEqual(
                app.voice_listener.preferred_model_path.name,
                "vosk-model-small-en-us-0.15",
            )
            root.update()
            # Attende brevemente che il thread vocale completi il caricamento del modello reale
            for _ in range(80):
                app._poll_voice_events()
                root.update()
                if app._voice_state in {"disabled", "error", "listening"}:
                    break
                time.sleep(0.05)
            self.assertIn(app._voice_state, {"disabled", "error", "listening"})
        finally:
            if app is not None:
                app._on_close()
            else:
                root.destroy()


if __name__ == "__main__":
    unittest.main()
