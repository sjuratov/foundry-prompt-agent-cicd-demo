#!/usr/bin/env python3
"""Update the Git prompt definition to match an existing Foundry version."""

import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
AGENT_FILE = ROOT / "contoso-support" / "azure.yaml"
AGENT_NAME = os.environ.get("AGENT_NAME", "contoso-support")


class LiteralDumper(yaml.SafeDumper):
    pass


def represent_string(dumper, value):
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


LiteralDumper.add_representer(str, represent_string)


def main():
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print("Usage: python scripts/sync_version.py <agent-version>", file=sys.stderr)
        return 2

    from azure.ai.projects import AIProjectClient
    from azure.identity import AzureCliCredential, AzureDeveloperCliCredential, ChainedTokenCredential

    credential = ChainedTokenCredential(AzureDeveloperCliCredential(process_timeout=60), AzureCliCredential())
    project = AIProjectClient(endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=credential)
    version = project.agents.get_version(agent_name=AGENT_NAME, agent_version=sys.argv[1]).as_dict()
    definition = version.get("definition") or {}
    if definition.get("kind") != "prompt" or not definition.get("model") or not definition.get("instructions"):
        raise ValueError(f"{AGENT_NAME} version {sys.argv[1]} is not a prompt agent definition with model and instructions")

    source = AGENT_FILE.read_text(encoding="utf-8")
    header = ""
    if source.startswith("# yaml-language-server:"):
        header, _, source = source.partition("\n")
        header += "\n"
    document = yaml.safe_load(source)
    service = (document.get("services") or {}).get(AGENT_NAME)
    if not service or service.get("kind") != "prompt":
        raise ValueError(f"azure.yaml does not define the prompt agent service {AGENT_NAME}")

    changed = service.get("model") != definition["model"] or service.get("instructions") != definition["instructions"]
    if changed:
        service["model"] = definition["model"]
        service["instructions"] = definition["instructions"]
        AGENT_FILE.write_text(
            header + yaml.dump(document, Dumper=LiteralDumper, sort_keys=False, allow_unicode=True, width=1000),
            encoding="utf-8",
        )
    print("changed" if changed else "unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
