import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import release  # noqa: E402

GATES = {"minimum_pass_rate": {"policy_compliance": 1.0}}


def row(version="2", passed=True):
    return {"agent_version": version, "results": {"policy_compliance": passed}}


def agent(*rules):
    return {"agent_endpoint": {"version_selector": {"version_selection_rules": list(rules)}}}


class GateTests(unittest.TestCase):
    def check(self, items, errored=0, expected=2):
        return release.check_results(GATES, errored, items, "2", expected)[1]

    def test_passes_when_every_case_passes_on_the_candidate(self):
        self.assertEqual(self.check([row(), row()]), [])

    def test_blocks_a_failed_case(self):
        self.assertTrue(self.check([row(), row(passed=False)]))

    def test_blocks_results_from_another_version(self):
        self.assertTrue(self.check([row(), row(version="3")]))

    def test_blocks_missing_and_errored_results(self):
        self.assertTrue(self.check([row()]))
        self.assertTrue(self.check([row(), row()], errored=1))


class PinnedVersionTests(unittest.TestCase):
    def test_reads_a_pinned_version(self):
        self.assertEqual(release.pinned_version(agent({"agent_version": "3", "traffic_percentage": 100})), "3")

    def test_latest_and_split_traffic_are_not_pinned(self):
        self.assertIsNone(release.pinned_version(agent({"agent_version": "@latest", "traffic_percentage": 100})))
        self.assertIsNone(
            release.pinned_version(
                agent(
                    {"agent_version": "1", "traffic_percentage": 50},
                    {"agent_version": "2", "traffic_percentage": 50},
                )
            )
        )


if __name__ == "__main__":
    unittest.main()
