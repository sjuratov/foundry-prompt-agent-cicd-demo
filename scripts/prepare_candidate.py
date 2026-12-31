#!/usr/bin/env python3
"""Build a restricted azd project for evaluating an untrusted PR prompt."""

import argparse
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
BASE_DEFINITION = ROOT / "contoso-support" / "azure.yaml"


class LiteralDumper(yaml.SafeDumper):
    pass


def represent_string(dumper, value):
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


LiteralDumper.add_representer(str, represent_string)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--agent-name", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if not re.fullmatch(r"contoso-support-pr-[0-9]+", args.agent_name):
        parser.error("The candidate name must be contoso-support-pr-<number>.")
    source = yaml.safe_load(args.source.read_text(encoding="utf-8"))
    service = (source.get("services") or {}).get("contoso-support")
    if not service or service.get("host") != "azure.ai.agent" or service.get("kind") != "prompt":
        parser.error("The PR must define contoso-support as a prompt agent.")
    if not str(service.get("model") or "").strip() or not str(service.get("instructions") or "").strip():
        parser.error("The PR agent definition needs a model and instructions.")
    if len(service["instructions"]) > 8000:
        parser.error("The PR instructions exceed the 8,000-character demo limit.")
    baseline = yaml.safe_load(BASE_DEFINITION.read_text(encoding="utf-8"))
    baseline_model = baseline["services"]["contoso-support"]["model"]
    if service["model"] != baseline_model:
        parser.error(f"PR evaluation must use the existing model deployment {baseline_model}.")

    candidate = {
        "infra": {"provider": "microsoft.foundry"},
        "name": args.agent_name,
        "services": {
            args.agent_name: {
                "host": "azure.ai.agent",
                "kind": "prompt",
                "name": args.agent_name,
                "model": service["model"],
                "instructions": service["instructions"],
                "project": ".",
                "uses": ["foundry-project"],
            },
            "foundry-project": {
                "host": "azure.ai.project",
                "endpoint": "${FOUNDRY_PROJECT_ENDPOINT}",
            },
        },
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "azure.yaml").write_text(
        yaml.dump(candidate, Dumper=LiteralDumper, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    (args.output / ".gitignore").write_text(".azure\n", encoding="utf-8")


if __name__ == "__main__":
    main()
