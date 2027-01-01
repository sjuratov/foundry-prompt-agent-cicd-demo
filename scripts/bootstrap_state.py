#!/usr/bin/env python3
"""Report whether demo bootstrap should deploy or verify an existing baseline."""

import sys

import yaml
from azure.core.exceptions import ResourceNotFoundError

from release import AGENT_FILE, AGENT_NAME, ReleaseError, get_pinned, project_client


def baseline_version(client, service):
    try:
        version = get_pinned(client)
    except ResourceNotFoundError:
        return "absent"
    if version is None:
        raise ReleaseError(
            f"{AGENT_NAME} already exists but is not pinned. Inspect its versions and "
            "explicitly pin the intended baseline before rerunning bootstrap."
        )
    definition = client.agents.get_version(agent_name=AGENT_NAME, agent_version=version).as_dict()["definition"]
    if definition.get("kind") != "prompt" or any(
        definition.get(key) != service[key] for key in ("model", "instructions")
    ):
        raise ReleaseError(f"Pinned version {version} does not match azure.yaml. Reconcile Git and Foundry first.")
    return version


def main():
    service = yaml.safe_load(AGENT_FILE.read_text(encoding="utf-8"))["services"][AGENT_NAME]
    try:
        print(baseline_version(project_client(), service))
    except ReleaseError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
