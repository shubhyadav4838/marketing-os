"""Unit tests for slices.instagram.storyboard_qa deterministic Stage 3 linter."""

from __future__ import annotations

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from slices.instagram.storyboard_qa import (
    compute_contrast_ratio,
    main,
    suggest_accessible_accent,
    validate_storyboard,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
GENESIS_BRAND_DNA = REPO_ROOT / "brands" / "genesis-stories" / "brand_dna.json"


def _make_chained_storyboard() -> dict[str, Any]:
    return {
        "run_id": "test_chained",
        "stage": "creative-director",
        "format": "reel",
        "angle_id": "opp-1",
        "narrative_mode": "chained_open_loop",
        "master_loop": {
            "loop_id": "loop-master",
            "question": "How did an economics major redesign Starlink?",
            "opened_in_shot": "shot-01",
            "closed_in_shot": "shot-04",
            "payoff_summary": "He scrapped legacy designs for flat-pack satellites stacked like dinner plates.",
        },
        "loop_progress_track": {
            "enabled": True,
            "end_state": "sealed",
            "nodes": [
                {"shot_id": "shot-01", "label": "HOOK", "icon": "ring_open"},
                {"shot_id": "shot-02", "label": "CORNELL", "icon": "pin"},
                {"shot_id": "shot-03", "label": "CRISIS", "icon": "alert"},
                {"shot_id": "shot-04", "label": "PAYOFF", "icon": "ring_close"},
            ],
        },
        "target_duration_sec": 18.0,
        "total_spoken_words": 34,
        "words_per_sec": 1.89,
        "shots": [
            {
                "shot_id": "shot-01",
                "beat": "hook",
                "loop_role": "open_master",
                "loop_id": "loop-master",
                "closes_loop_id": None,
                "opens_question": "Why does an econ major run SpaceX?",
                "trigger_word": "never studied rockets",
                "visual_withhold": "Show spinning phone and oak desk only; withhold SpaceX hangar.",
                "start_sec": 0.0,
                "end_sec": 3.5,
                "duration_sec": 3.5,
                "spoken_script": "He spun his phone. Never studied rockets.",
                "asset_id": "vis-01",
                "asset_type": "threejs_scene",
            },
            {
                "shot_id": "shot-02",
                "beat": "tension",
                "loop_role": "bridge_reopen",
                "loop_id": "loop-02",
                "closes_loop_id": None,
                "opens_question": "How did lunch change his career?",
                "trigger_word": "free lunch",
                "visual_withhold": "Withhold SpaceX job offer screen until next beat.",
                "start_sec": 3.5,
                "end_sec": 7.0,
                "duration_sec": 3.5,
                "spoken_script": "Musk visited Cornell and offered free lunch.",
                "asset_id": "vis-02",
                "asset_type": "animated_ui",
            },
            {
                "shot_id": "shot-03",
                "beat": "tension",
                "loop_role": "bridge_reopen",
                "loop_id": "loop-03",
                "closes_loop_id": "loop-02",
                "opens_question": "What broke Starlink in Seattle?",
                "trigger_word": "too heavy",
                "visual_withhold": "Withhold flat-pack aluminum stack until shot-04.",
                "start_sec": 7.0,
                "end_sec": 11.0,
                "duration_sec": 4.0,
                "spoken_script": "Years later, Starlink stalled: too heavy, too expensive.",
                "asset_id": "vis-03",
                "asset_type": "threejs_scene",
            },
            {
                "shot_id": "shot-04",
                "beat": "payoff",
                "loop_role": "close_master",
                "loop_id": None,
                "closes_loop_id": "loop-master",
                "opens_question": None,
                "trigger_word": "dinner plates",
                "visual_withhold": None,
                "start_sec": 11.0,
                "end_sec": 15.0,
                "duration_sec": 4.0,
                "spoken_script": "He stacked flat satellites like dinner plates.",
                "asset_id": "vis-04",
                "asset_type": "threejs_scene",
            },
            {
                "shot_id": "shot-05",
                "beat": "cta",
                "loop_role": "direct_offer",
                "loop_id": None,
                "closes_loop_id": None,
                "opens_question": None,
                "trigger_word": None,
                "visual_withhold": None,
                "start_sec": 15.0,
                "end_sec": 18.0,
                "duration_sec": 3.0,
                "spoken_script": "Genesis Stories. Follow @genesisstories for more.",
                "asset_id": "vis-05",
                "asset_type": "kinetic_typo",
            },
        ],
    }


def _make_direct_offer_storyboard() -> dict[str, Any]:
    return {
        "run_id": "test_direct_offer",
        "stage": "creative-director",
        "format": "reel",
        "narrative_mode": "direct_offer",
        "target_duration_sec": 9.0,
        "words_per_sec": 2.1,
        "shots": [
            {
                "shot_id": "shot-01",
                "beat": "hook",
                "loop_role": "direct_offer",
                "start_sec": 0.0,
                "end_sec": 3.0,
                "duration_sec": 3.0,
                "spoken_script": "Stop chasing stale sprint tickets.",
                "asset_id": "pb-01",
                "asset_type": "animated_ui",
            },
            {
                "shot_id": "shot-02",
                "beat": "payoff",
                "loop_role": "direct_offer",
                "start_sec": 3.0,
                "end_sec": 6.0,
                "duration_sec": 3.0,
                "spoken_script": "PulseBoard syncs live PRs and Slack blockers.",
                "asset_id": "pb-02",
                "asset_type": "animated_ui",
            },
            {
                "shot_id": "shot-03",
                "beat": "cta",
                "loop_role": "direct_offer",
                "start_sec": 6.0,
                "end_sec": 9.0,
                "duration_sec": 3.0,
                "spoken_script": "Try PulseBoard free. Link in bio.",
                "asset_id": "pb-03",
                "asset_type": "kinetic_typo",
            },
        ],
    }


class TestStoryboardQA(unittest.TestCase):
    def _write_json(self, tmp: Path, name: str, payload: dict[str, Any], *, encoding: str = "utf-8") -> Path:
        path = tmp / name
        path.write_text(json.dumps(payload, indent=2), encoding=encoding)
        return path

    def _error_codes(self, report: dict[str, Any]) -> set[str]:
        return {err["code"] for err in report["errors"]}

    def test_valid_chained_open_loop_with_genesis_brand_dna(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "sb.json", _make_chained_storyboard())
            report = validate_storyboard(sb, brand_dna_path=GENESIS_BRAND_DNA, require_open_loops=True)
            self.assertTrue(report["passed"], report["errors"])
            self.assertEqual(report["mode_evaluated"], "chained_open_loop")
            self.assertTrue(report["wcag_aa_passed"])
            self.assertGreaterEqual(report["accent_contrast_ratio"], 4.74)
            self.assertLessEqual(report["accent_contrast_ratio"], 4.75)

    def test_valid_direct_offer_storyboard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "direct.json", _make_direct_offer_storyboard())
            report = validate_storyboard(sb)
            self.assertTrue(report["passed"], report["errors"])
            self.assertEqual(report["mode_evaluated"], "direct_offer")

    def test_legacy_storyboard_compat_and_strict_rejection(self) -> None:
        legacy = _make_direct_offer_storyboard()
        legacy.pop("narrative_mode")
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "legacy.json", legacy)
            ok_report = validate_storyboard(sb, require_open_loops=False)
            self.assertTrue(ok_report["passed"], ok_report["errors"])
            self.assertEqual(ok_report["mode_evaluated"], "legacy")
            self.assertTrue(any("legacy_mode" in w for w in ok_report["warnings"]))

            strict_report = validate_storyboard(sb, require_open_loops=True)
            self.assertFalse(strict_report["passed"])
            self.assertIn("MISSING_NARRATIVE_MODE", self._error_codes(strict_report))

    def test_utf8_bom_json_parses_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "bom.json", _make_chained_storyboard(), encoding="utf-8-sig")
            report = validate_storyboard(sb, require_open_loops=True)
            self.assertTrue(report["passed"], report["errors"])

    def test_unclosed_master_loop_rejected(self) -> None:
        data = _make_chained_storyboard()
        data["shots"][3]["loop_role"] = "bridge_reopen"
        data["shots"][3]["loop_id"] = "loop-04"
        data["shots"][3]["closes_loop_id"] = "loop-03"
        data["shots"][3]["opens_question"] = "What happened on launch day?"
        data["shots"][3]["visual_withhold"] = "Withhold rocket launch photo."
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "unclosed.json", data)
            report = validate_storyboard(sb, require_open_loops=True)
            self.assertFalse(report["passed"])
            self.assertIn("UNCLOSED_MASTER_LOOP", self._error_codes(report))

    def test_orphan_micro_loop_rejected(self) -> None:
        data = _make_chained_storyboard()
        data["shots"][2]["closes_loop_id"] = None
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "orphan.json", data)
            report = validate_storyboard(sb, require_open_loops=True)
            self.assertFalse(report["passed"])
            self.assertIn("ORPHAN_MICRO_LOOP", self._error_codes(report))

    def test_invalid_opens_question_empty_and_too_long(self) -> None:
        for bad_q in ("", " ".join(["word"] * 11)):
            data = _make_chained_storyboard()
            data["shots"][1]["opens_question"] = bad_q
            with tempfile.TemporaryDirectory() as td:
                sb = self._write_json(Path(td), "badq.json", data)
                report = validate_storyboard(sb, require_open_loops=True)
                self.assertFalse(report["passed"])
                self.assertIn("INVALID_OPENS_QUESTION", self._error_codes(report))

    def test_trigger_word_missing_and_too_long(self) -> None:
        data = _make_chained_storyboard()
        data["shots"][0]["trigger_word"] = "quantum thruster"
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "badtw.json", data)
            report = validate_storyboard(sb, require_open_loops=True)
            self.assertFalse(report["passed"])
            self.assertIn("TRIGGER_WORD_NOT_IN_SCRIPT", self._error_codes(report))

        data2 = _make_chained_storyboard()
        data2["shots"][0]["trigger_word"] = "he spun his phone never"
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "longtw.json", data2)
            report = validate_storyboard(sb, require_open_loops=True)
            self.assertFalse(report["passed"])
            self.assertIn("INVALID_TRIGGER_WORD", self._error_codes(report))

    def test_missing_visual_withhold_rejected(self) -> None:
        data = _make_chained_storyboard()
        data["shots"][0]["visual_withhold"] = "   "
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "nowh.json", data)
            report = validate_storyboard(sb, require_open_loops=True)
            self.assertFalse(report["passed"])
            self.assertIn("MISSING_VISUAL_WITHHOLD", self._error_codes(report))

    def test_weak_hook_opener_rejected(self) -> None:
        data = _make_chained_storyboard()
        data["shots"][0]["spoken_script"] = "Hey guys, today we're going to study rockets."
        data["shots"][0]["trigger_word"] = "study rockets"
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "weakhook.json", data)
            report = validate_storyboard(sb, require_open_loops=True)
            self.assertFalse(report["passed"])
            self.assertIn("WEAK_HOOK_OPENER", self._error_codes(report))

    def test_low_contrast_accent_rejected_with_suggestion(self) -> None:
        low_dna = {"visual_seeds": {"palette": {"accent": "#1D4ED8", "background": "#0A0A0C"}}}
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sb = self._write_json(tmp, "sb.json", _make_chained_storyboard())
            dna = self._write_json(tmp, "dna.json", low_dna)
            report = validate_storyboard(sb, brand_dna_path=dna, require_open_loops=True)
            self.assertFalse(report["passed"])
            self.assertIn("LOW_ACCENT_CONTRAST", self._error_codes(report))
            self.assertFalse(report["wcag_aa_passed"])
            self.assertLess(report["accent_contrast_ratio"], 4.5)
            suggested = report["suggested_caption_accent"]
            self.assertIsNotNone(suggested)
            self.assertGreaterEqual(compute_contrast_ratio(suggested, "#0A0A0C"), 4.5)
            self.assertEqual(suggested, suggest_accessible_accent("#1D4ED8", "#0A0A0C"))

    def test_structural_checks_catch_regressions(self) -> None:
        cases = [
            ("NON_CONTIGUOUS_TIMESTAMPS", lambda d: d["shots"][1].update({"start_sec": 3.8})),
            ("PACING_TOO_FAST", lambda d: d["shots"][0].update({"spoken_script": " ".join(["word"] * 60)})),
            ("DUPLICATE_ASSET_ID", lambda d: d["shots"][1].update({"asset_id": "vis-01"})),
            ("INVALID_ASSET_TYPE", lambda d: d["shots"][1].update({"asset_type": "stock_video"})),
        ]
        for expected_code, mutate in cases:
            data = copy.deepcopy(_make_chained_storyboard())
            mutate(data)
            with tempfile.TemporaryDirectory() as td:
                sb = self._write_json(Path(td), "bad.json", data)
                report = validate_storyboard(sb)
                self.assertFalse(report["passed"], expected_code)
                self.assertIn(expected_code, self._error_codes(report))

        ai_data = _make_chained_storyboard()
        for idx in range(3):
            ai_data["shots"][idx]["asset_type"] = "bespoke_ai_hero"
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "ai.json", ai_data)
            report = validate_storyboard(sb)
            self.assertFalse(report["passed"])
            self.assertIn("AI_HERO_QUOTA_EXCEEDED", self._error_codes(report))

    def test_cli_prints_ascii_json_and_7_column_approval_table(self) -> None:
        data = _make_chained_storyboard()
        data["shots"][0]["visual_withhold"] = "Desk only \u2014 no hangar | no face"
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "cli.json", data)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([str(sb), "--brand-dna", str(GENESIS_BRAND_DNA), "--require-open-loops", "--print-approval-table"])
            out = buf.getvalue()
            self.assertEqual(rc, 0, out)
            self.assertTrue(out.isascii())
            self.assertIn("## Loop Chain Map (Stage 3 Approval Gate)", out)
            self.assertIn("| Shot | Time | Beat & Role | Spoken Line | Opens Question | Trigger Word | Visual Withhold |", out)
            self.assertIn("no hangar \\| no face", out)

    def test_audio_cues_validation_and_teaser_lockup_hold_addon_a(self) -> None:
        # Valid score_only_kinetic teaser with audio_cues and 4.0s final lockup passes.
        teaser = _make_direct_offer_storyboard()
        teaser["audio_mode"] = "score_only_kinetic"
        teaser["target_duration_sec"] = 10.0
        teaser["shots"][2]["end_sec"] = 10.0
        teaser["shots"][2]["duration_sec"] = 4.0
        teaser["audio_cues"] = [
            {
                "cue_id": "bed-01",
                "role": "bed",
                "start_sec": 0.0,
                "duration_sec": 10.0,
                "stem_duration_sec": 10.0,
                "loop": True,
                "prompt_influence": 0.45,
            }
        ]
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "teaser_ok.json", teaser)
            report = validate_storyboard(sb)
            self.assertTrue(report["passed"], report["errors"])

        # Short final lockup (< 3.5s) fails in score_only_kinetic mode.
        short_teaser = copy.deepcopy(teaser)
        short_teaser["target_duration_sec"] = 8.0
        short_teaser["shots"][2]["end_sec"] = 8.0
        short_teaser["shots"][2]["duration_sec"] = 2.0
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "teaser_short.json", short_teaser)
            report = validate_storyboard(sb)
            self.assertFalse(report["passed"])
            self.assertIn("FINAL_LOCKUP_HOLD_TOO_SHORT", self._error_codes(report))

        # Invalid audio_cues rejected.
        bad_cues = copy.deepcopy(teaser)
        bad_cues["audio_cues"] = [
            {"cue_id": "bad-1", "role": "laser", "start_sec": -1.0, "duration_sec": 0.0, "prompt_influence": 2.0}
        ]
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "bad_cues.json", bad_cues)
            report = validate_storyboard(sb)
            self.assertFalse(report["passed"])
            self.assertIn("INVALID_AUDIO_CUE", self._error_codes(report))

        # direct_offer with 3.0s CTA still passes by default (warning only), fails under require_teaser_hold.
        direct = _make_direct_offer_storyboard()
        with tempfile.TemporaryDirectory() as td:
            sb = self._write_json(Path(td), "direct_hold.json", direct)
            ok = validate_storyboard(sb)
            self.assertTrue(ok["passed"], ok["errors"])
            self.assertTrue(any("3.5s" in w for w in ok["warnings"]))
            strict = validate_storyboard(sb, require_teaser_hold=True)
            self.assertFalse(strict["passed"])
            self.assertIn("FINAL_LOCKUP_HOLD_TOO_SHORT", self._error_codes(strict))


if __name__ == "__main__":
    unittest.main()
