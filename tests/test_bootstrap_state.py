import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

from azure.core.exceptions import ResourceNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from bootstrap_state import baseline_version  # noqa: E402
from release import ReleaseError  # noqa: E402


class BootstrapStateTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.service = {"model": "demo-model", "instructions": "Baseline prompt."}
        rules = [{"agent_version": "7", "traffic_percentage": 100}]
        self.client.agents.get.return_value.as_dict.return_value = {
            "agent_endpoint": {"version_selector": {"version_selection_rules": rules}}
        }
        self.client.agents.get_version.return_value.as_dict.return_value = {
            "definition": {"kind": "prompt", **self.service}
        }

    def test_missing_agent_is_the_only_create_path(self):
        self.client.agents.get.side_effect = ResourceNotFoundError("Not found")
        self.assertEqual(baseline_version(self.client, self.service), "absent")
        self.client.agents.get_version.assert_not_called()

    def test_reuses_matching_pinned_version(self):
        self.assertEqual(baseline_version(self.client, self.service), "7")

    def test_unpinned_agent_blocks_bootstrap(self):
        self.client.agents.get.return_value.as_dict.return_value = {}
        with self.assertRaisesRegex(ReleaseError, "not pinned"):
            baseline_version(self.client, self.service)

    def test_different_prompt_blocks_bootstrap(self):
        with self.assertRaisesRegex(ReleaseError, "does not match azure.yaml"):
            baseline_version(self.client, {**self.service, "instructions": "Different prompt."})

    def test_failure_to_read_pinned_version_is_not_a_missing_agent(self):
        self.client.agents.get_version.side_effect = ResourceNotFoundError("Version not found")
        with self.assertRaises(ResourceNotFoundError):
            baseline_version(self.client, self.service)
