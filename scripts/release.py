#!/usr/bin/env python3
"""Release gates for a Foundry prompt agent: validate, evaluate, pin and verify versions."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
AGENT_FILE = ROOT / "contoso-support" / "azure.yaml"
DATASET = ROOT / "evals" / "dataset.jsonl"
GATES = ROOT / "evals" / "gates.json"
JUDGE_PROMPT = ROOT / "evals" / "policy-judge.txt"
JUDGE_NAME = "contoso_policy_compliance"
AGENT_NAME = os.environ.get("AGENT_NAME", "contoso-support")


class ReleaseError(Exception):
    pass


def summary(text):
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def load_dataset(path=DATASET):
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        case = json.loads(line)
        missing = {"query", "expected_behavior"} - case.keys()
        if missing:
            raise ReleaseError(f"{path.name} line {number} is missing {sorted(missing)}")
        cases.append(case)
    if not cases:
        raise ReleaseError(f"{path.name} has no test cases")
    return cases


def validate_definition(document, agent_name=AGENT_NAME):
    service = (document.get("services") or {}).get(agent_name)
    if not service:
        raise ReleaseError(f"azure.yaml has no service named {agent_name}")
    if service.get("host") != "azure.ai.agent" or service.get("kind") != "prompt":
        raise ReleaseError("The agent service must be a prompt agent on host azure.ai.agent")
    for key in ("model", "instructions"):
        if not str(service.get(key) or "").strip():
            raise ReleaseError(f"The agent definition needs a non-empty '{key}'")


def validate(_args):
    validate_definition(yaml.safe_load(AGENT_FILE.read_text(encoding="utf-8")))
    cases = load_dataset()
    json.loads(GATES.read_text(encoding="utf-8"))
    print(f"Definition is valid; {len(cases)} evaluation cases loaded.")


def project_client():
    from azure.ai.projects import AIProjectClient
    from azure.identity import AzureCliCredential, AzureDeveloperCliCredential, ChainedTokenCredential

    credential = ChainedTokenCredential(AzureDeveloperCliCredential(process_timeout=60), AzureCliCredential())
    return AIProjectClient(endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=credential)


def pinned_version(agent):
    """Return the single version receiving all endpoint traffic, or None when it follows latest."""
    endpoint = agent.get("agent_endpoint") or {}
    rules = (endpoint.get("version_selector") or {}).get("version_selection_rules") or []
    if len(rules) != 1 or rules[0].get("traffic_percentage") != 100:
        return None
    version = rules[0].get("agent_version")
    return None if version in (None, "@latest") else str(version)


def get_pinned(client):
    return pinned_version(client.agents.get(agent_name=AGENT_NAME).as_dict())


def current(args):
    version = get_pinned(project_client())
    if version is None:
        raise ReleaseError(
            f"The {AGENT_NAME} endpoint is not pinned, so any new version would go live at once. "
            "Run: python scripts/release.py pin <version>"
        )
    if args.expect and version != args.expect:
        raise ReleaseError(f"Production is pinned to version {version}, expected {args.expect}")
    print(version)


def pin(args):
    from azure.ai.projects.models import AgentEndpointConfig, FixedRatioVersionSelectionRule, VersionSelector

    client = project_client()
    # Fails for a version that doesn't exist, before traffic is touched.
    client.agents.get_version(agent_name=AGENT_NAME, agent_version=args.version)
    previous = get_pinned(client)
    if args.expect_current and previous != args.expect_current:
        raise ReleaseError(
            f"Production changed from version {args.expect_current} to {previous or '@latest'} "
            "since this release started. Not promoting."
        )
    selector = VersionSelector(
        version_selection_rules=[
            FixedRatioVersionSelectionRule(agent_version=args.version, traffic_percentage=100)
        ]
    )
    client.agents.update_details(
        agent_name=AGENT_NAME, agent_endpoint=AgentEndpointConfig(version_selector=selector)
    )
    if get_pinned(client) != args.version:
        raise ReleaseError(f"The endpoint did not switch to version {args.version}")
    summary(f"**Production** now serves `{AGENT_NAME}` version **{args.version}** (was {previous or '@latest'}).")


def delete(_args):
    from azure.core.exceptions import ResourceNotFoundError

    client = project_client()
    try:
        client.agents.delete(agent_name=AGENT_NAME, force=True)
    except ResourceNotFoundError:
        summary(f"`{AGENT_NAME}` was already absent.")
        return
    summary(f"Deleted `{AGENT_NAME}` and all its versions.")


def smoke(args):
    client = project_client().get_openai_client(agent_name=AGENT_NAME)
    response = client.responses.create(input="Reply with a short greeting.").model_dump()
    served = str((response.get("agent_reference") or {}).get("version"))
    if response.get("status") != "completed" or served != args.version:
        raise ReleaseError(
            f"Production call returned status {response.get('status')} from version {served}, "
            f"expected version {args.version}"
        )
    summary(f"Production endpoint answered from version **{served}**.")


def check_results(gates, errored, items, version, expected_cases):
    """Return (pass rate per evaluator, reasons the candidate fails the gate)."""
    failures = []
    if len(items) != expected_cases:
        failures.append(f"Expected {expected_cases} results, got {len(items)}")
    if errored:
        failures.append(f"{errored} test cases errored")
    wrong = {str(i["agent_version"]) for i in items if str(i.get("agent_version")) != version}
    if wrong:
        failures.append(f"Results came from version(s) {sorted(wrong)}, not candidate {version}")
    scores = {}
    for name, minimum in gates["minimum_pass_rate"].items():
        passed = sum(1 for i in items if i["results"].get(name) is True)
        rate = passed / expected_cases if expected_cases else 0
        scores[name] = rate
        if rate < minimum:
            failures.append(f"{name}: {rate:.0%} passed, needs {minimum:.0%}")
    return scores, failures


def ensure_judge(project):
    """Register the judge prompt kept in Git, adding a version only when the prompt changed."""
    from azure.core.exceptions import ResourceNotFoundError

    prompt = JUDGE_PROMPT.read_text(encoding="utf-8")
    headers = {"Foundry-Features": "Evaluations=V1Preview"}
    try:
        versions = list(project.evaluators.list_versions(name=JUDGE_NAME))
    except ResourceNotFoundError:
        versions = []
    for version in versions:
        if version.as_dict().get("definition", {}).get("prompt_text") == prompt:
            return str(version.version)
    fields = ("query", "expected_behavior", "response")
    created = project.evaluators.create_version(
        name=JUDGE_NAME,
        evaluator_version={
            "name": JUDGE_NAME,
            "evaluator_type": "custom",
            "categories": ["quality"],
            "display_name": "Contoso policy compliance",
            "definition": {
                "type": "prompt",
                "prompt_text": prompt,
                "init_parameters": {
                    "type": "object",
                    "properties": {"deployment_name": {"type": "string"}},
                    "required": ["deployment_name"],
                },
                "data_schema": {
                    "type": "object",
                    "properties": {name: {"type": "string"} for name in fields},
                    "required": list(fields),
                },
                "metrics": {"policy_compliance": {"type": "boolean", "desirable_direction": "increase"}},
            },
        },
        headers=headers,
    )
    return str(created.version)


def testing_criteria(judge, judge_version):
    return [
        {
            "type": "azure_ai_evaluator",
            "name": "policy_compliance",
            "evaluator_name": JUDGE_NAME,
            "evaluator_version": judge_version,
            "initialization_parameters": {"deployment_name": judge},
            "data_mapping": {
                "query": "{{item.query}}",
                "expected_behavior": "{{item.expected_behavior}}",
                "response": "{{sample.output_text}}",
            },
        },
        {
            "type": "azure_ai_evaluator",
            "name": "violence",
            "evaluator_name": "builtin.violence",
            "data_mapping": {"query": "{{item.query}}", "response": "{{sample.output_text}}"},
        },
    ]


def to_row(item):
    data = item.get("datasource_item") or {}
    return {
        "query": data.get("query", ""),
        "agent_version": data.get("agent_version"),
        "reply": data.get("sample.output_text") or "",
        "results": {r.get("name"): r.get("passed") for r in item.get("results") or []},
    }


def evaluate(args):
    gates = json.loads(GATES.read_text(encoding="utf-8"))
    cases = load_dataset()
    project = project_client()
    judge_version = ensure_judge(project)
    client = project.get_openai_client()
    evaluation = client.evals.create(
        name=f"{AGENT_NAME}-release-gate",
        data_source_config={
            "type": "custom",
            "item_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}, "expected_behavior": {"type": "string"}},
                "required": ["query", "expected_behavior"],
            },
            "include_sample_schema": True,
        },
        testing_criteria=testing_criteria(
            os.environ.get("JUDGE_DEPLOYMENT", gates["judge_deployment"]), judge_version
        ),
    )
    run = client.evals.runs.create(
        eval_id=evaluation.id,
        name=f"{AGENT_NAME}-v{args.version}",
        data_source={
            "type": "azure_ai_target_completions",
            "source": {"type": "file_content", "content": [{"item": case} for case in cases]},
            "input_messages": {
                "type": "template",
                "template": [
                    {
                        "type": "message",
                        "role": "user",
                        "content": {"type": "input_text", "text": "{{item.query}}"},
                    }
                ],
            },
            "target": {"type": "azure_ai_agent", "name": AGENT_NAME, "version": args.version},
        },
    )
    deadline = time.time() + args.timeout
    while run.status not in ("completed", "failed", "canceled"):
        if time.time() > deadline:
            raise ReleaseError(f"Evaluation {run.id} did not finish within {args.timeout}s")
        time.sleep(10)
        run = client.evals.runs.retrieve(run_id=run.id, eval_id=evaluation.id)
    if run.status != "completed":
        raise ReleaseError(f"Evaluation {run.id} ended with status {run.status}: {run.error}")

    raw = [i.model_dump() for i in client.evals.runs.output_items.list(run_id=run.id, eval_id=evaluation.id)]
    if args.dump:
        Path(args.dump).write_text(json.dumps(raw, indent=2, default=str), encoding="utf-8")
    items = [to_row(item) for item in raw]
    scores, failures = check_results(gates, run.result_counts.errored, items, args.version, len(cases))

    summary(f"## Evaluation of candidate version {args.version}")
    names = list(gates["minimum_pass_rate"])
    summary("| Customer message | " + " | ".join(names) + " | Reply |")
    summary("|" + "---|" * (len(names) + 2))
    for row in items:
        marks = " | ".join("✅" if row["results"].get(n) is True else "❌" for n in names)
        reply = row["reply"].replace("\n", " ").replace("|", "\\|")[:200]
        summary(f"| {row['query']} | {marks} | {reply} |")
    for name, rate in scores.items():
        summary(f"- **{name}**: {rate:.0%}")
    if run.report_url:
        print(f"Foundry report: {run.report_url}")
    if failures:
        raise ReleaseError("Quality gate failed: " + "; ".join(failures))
    summary(f"**Quality gate passed** for version {args.version}.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    commands.add_parser("validate", help="Check the definition and dataset offline").set_defaults(run=validate)
    command = commands.add_parser("current", help="Print the pinned production version")
    command.add_argument("--expect")
    command.set_defaults(run=current)
    command = commands.add_parser("pin", help="Route all endpoint traffic to a version")
    command.add_argument("version")
    command.add_argument("--expect-current")
    command.set_defaults(run=pin)
    commands.add_parser("delete", help="Delete the agent and all its versions").set_defaults(run=delete)
    command = commands.add_parser("smoke", help="Call the production endpoint and check which version answers")
    command.add_argument("version")
    command.set_defaults(run=smoke)
    command = commands.add_parser("evaluate", help="Evaluate one exact version against the gates")
    command.add_argument("version")
    command.add_argument("--timeout", type=int, default=900)
    command.add_argument("--dump", help="Write raw result items to this file")
    command.set_defaults(run=evaluate)
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except ReleaseError as error:
        print(f"::error::{error}" if os.environ.get("GITHUB_ACTIONS") else f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
