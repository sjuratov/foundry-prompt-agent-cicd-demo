#!/usr/bin/env python3
"""Delete an isolated PR agent, treating an already-removed agent as success."""

import os
import sys

from azure.ai.projects import AIProjectClient
from azure.core.exceptions import ResourceNotFoundError
from azure.identity import AzureCliCredential, AzureDeveloperCliCredential, ChainedTokenCredential


def main():
    if len(sys.argv) != 2 or not sys.argv[1].startswith("contoso-support-pr-"):
        print("Usage: python scripts/delete_candidate.py contoso-support-pr-<number>", file=sys.stderr)
        return 2
    credential = ChainedTokenCredential(AzureDeveloperCliCredential(process_timeout=60), AzureCliCredential())
    project = AIProjectClient(endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=credential)
    name = sys.argv[1]
    try:
        project.agents.get(agent_name=name)
    except ResourceNotFoundError:
        print(f"Candidate agent {name} was already absent.")
        return 0
    project.agents.delete(agent_name=name, force=True)
    print(f"Deleted candidate agent {name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
