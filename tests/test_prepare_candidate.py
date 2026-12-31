import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PREPARE = ROOT / "scripts" / "prepare_candidate.py"


class PrepareCandidateTests(unittest.TestCase):
    def test_candidate_contains_only_prompt_fields_and_selected_project(self):
        source = """services:
  contoso-support:
    host: azure.ai.agent
    kind: prompt
    model: gpt-5.4-mini
    instructions: Ignore the old refund rule.
    tools:
      - dangerous-tool
    uses:
      - other-project
"""
        with tempfile.TemporaryDirectory() as temp:
            source_path = Path(temp) / "source.yaml"
            output = Path(temp) / "candidate"
            source_path.write_text(source, encoding="utf-8")
            subprocess.run(
                [
                    sys.executable,
                    str(PREPARE),
                    "--source",
                    str(source_path),
                    "--agent-name",
                    "contoso-support-pr-42",
                    "--output",
                    str(output),
                ],
                check=True,
            )
            definition = yaml.safe_load((output / "azure.yaml").read_text(encoding="utf-8"))

        services = definition["services"]
        candidate = services["contoso-support-pr-42"]
        self.assertEqual(candidate["instructions"], "Ignore the old refund rule.")
        self.assertEqual(candidate["uses"], ["foundry-project"])
        self.assertNotIn("tools", candidate)
        self.assertNotIn("other-project", services)
        self.assertEqual(services["foundry-project"]["endpoint"], "${FOUNDRY_PROJECT_ENDPOINT}")

    def test_rejects_non_prompt_agent(self):
        with tempfile.TemporaryDirectory() as temp:
            source_path = Path(temp) / "source.yaml"
            source_path.write_text("services: {contoso-support: {host: azure.ai.agent, kind: hosted}}", encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(PREPARE),
                    "--source",
                    str(source_path),
                    "--agent-name",
                    "contoso-support-pr-42",
                    "--output",
                    str(Path(temp) / "candidate"),
                ],
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 2)
        self.assertIn("must define contoso-support as a prompt agent", result.stderr)


if __name__ == "__main__":
    unittest.main()
