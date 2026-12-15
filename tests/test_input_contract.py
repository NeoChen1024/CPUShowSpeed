import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from cpushowspeed.database.observation_records import observation, write_jsonl
from cpushowspeed.spec.execution_policy import agreement
from cpushowspeed.spec.result_pairing import Result, _pair, automatic_pairs


def result(copies, peak=None, track="rate"):
    modes = {
        m: dict(status="reported", quantity="copies" if track == "rate" else "threads", minimum=n, maximum=n)
        for m, n in (("base", copies), ("peak", peak or copies))
    }
    return Result(
        "cpu2017",
        "id",
        "system",
        "system",
        "CPU",
        "cpu",
        1,
        8,
        2,
        1000,
        1024,
        "OS",
        "CC",
        10,
        9,
        "https://example/result",
        "hash",
        track=track,
        execution=dict(modes=modes),
    )


class InputContractTests(unittest.TestCase):
    def test_conflict_is_mode_specific_and_preserves_scores_and_ratio(self):
        a, b = result(8, 1), result(1)
        p = _pair(a, b, "hardware_near")
        self.assertEqual(p["base_execution_status"], "confirmed_count_conflict")
        self.assertEqual(p["base_ratio"], "")
        self.assertEqual(p["base_unfiltered_ratio"], 1)
        self.assertEqual(p["old_base"], 9)
        self.assertEqual(p["peak_ratio"], 1)

    def test_memory_capacity_only_tier_requires_matching_cache_slots_speed_and_rank(self):
        memory = {
            "1st Level Cache": "32 KB I + 32 KB D",
            "2nd Level Cache": "256 KB",
            "3rd Level Cache": "8 MB",
            "Other Cache": "None",
            "Memory": "1024 MB (8 x 128 MB 2Rx8 PC4-2400)",
        }
        old = replace(result(8), generation="cpu2006", processor_basis="sku", raw_fields=memory)
        new = replace(
            old,
            generation="cpu2017",
            memory_mib=2048,
            raw_fields={**memory, "Memory": "2048 MB (8 x 256 MB 2Rx8 PC4-2400)"},
        )
        pairs = automatic_pairs({"cpu2006": [old], "cpu2017": [new]}, "cpu2006", "cpu2017")
        self.assertEqual(pairs[0]["match_tier"], "hardware_near_memory_capacity")
        rank_diff = replace(
            new,
            raw_fields={**memory, "Memory": "2048 MB (8 x 256 MB 2Rx4 PC4-2400)"},
        )
        pairs = automatic_pairs({"cpu2006": [old], "cpu2017": [rank_diff]}, "cpu2006", "cpu2017")
        self.assertEqual(pairs[0]["match_tier"], "name_cpu_chips_only")

    def test_unknown_nonuniform_and_different_quantities_are_not_assumed_equal(self):
        a = result(8)
        self.assertEqual(agreement(a, replace(a, execution={}), "base"), "unverified")
        b = result(8)
        b.execution["modes"]["base"]["minimum"] = 1
        self.assertEqual(agreement(a, b, "base"), "nonuniform_requires_review")
        self.assertEqual(agreement(a, result(8, track="speed"), "base"), "different_or_unspecified_track")

    def test_shared_contract_roundtrip_and_validation(self):
        r = observation(
            "id",
            "Dhrystone:v1.1_DMIPS",
            1,
            unit="DMIPS",
            track="classical",
            mode="reported",
            system="VAX",
            source=dict(url="https://example"),
        )
        self.assertIsNone(r["execution"]["observed_worker_count"])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "records.jsonl"
            write_jsonl(p, [r])
            with self.assertRaises(ValueError):
                write_jsonl(p, [r, r])
        with self.assertRaises(ValueError):
            observation(
                "id", "metric", float("inf"), unit="u", track="speed", mode="base", system="s", source=dict(url="https://example")
            )
