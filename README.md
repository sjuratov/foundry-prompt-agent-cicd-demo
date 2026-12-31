# CI/CD for Microsoft Foundry prompt agents

A demo of [CI/CD for prompt agents in Microsoft Foundry](https://devblogs.microsoft.com/foundry/cicd-for-microsoft-foundry-prompt-agents/):
the agent definition lives in Git, GitHub Actions deploys it over OIDC, and a new version reaches users only after
it passes an evaluation and a person approves it.

The agent, `contoso-support`, answers customers of a fictional espresso machine company.

```
pull request ──┬─► validate (offline, no Azure access)
               └─► trusted workflow deploys prompt to isolated PR agent
                    └─► evaluate exact version ──► report status on PR commit
                        pass: merge ──► deploy production candidate ──► approve ──► promote
                        fail: block merge; production agent is untouched

emergency rollback ──► pin earlier version ──► verify ──► open PR syncing azure.yaml to that version
```

## What it adds to the article

| Article | This demo |
|---|---|
| Push to main, then a CLI call | PR candidate deploys to an isolated agent; six policy cases must pass before merge |
| Runner doesn't keep the deployed version | Version is read from `azd` and passed between jobs |
| Endpoint follows `@latest` unless you pin it | Pipeline refuses to deploy while unpinned |
| Publish by hand in the portal | Approval gate, then promotion by script |
| Smoke call doesn't prove which version answered | Checks `agent_reference.version` in the response |
| Rollback is only an endpoint change | Rollback opens a PR syncing the Git prompt to the selected version |

## Files

| Path | Purpose |
|---|---|
| `contoso-support/azure.yaml` | The agent: model and instructions |
| `evals/dataset.jsonl` | Test cases and expected behavior |
| `evals/gates.json` | Judge model and minimum pass rates |
| `evals/policy-judge.txt` | Judge prompt, registered in the project as a custom evaluator |
| `scripts/release.py` | `validate`, `current`, `evaluate`, `pin`, `smoke` |
| `scripts/prepare_candidate.py` | Builds a restricted isolated-agent project from the PR's prompt |
| `scripts/sync_version.py` | Fetches an exact Foundry version's model and instructions into Git |
| `.github/workflows/` | PR validation, release, rollback |

## Live demo (about 10 minutes)

Run the commands from the repo checkout with `gh` signed in. Open the Actions tab and the agent in the
[Foundry portal](https://ai.azure.com) side by side. Use fresh branch names if you're repeating the demo.

### 1. A good change passes before merge

```bash
git switch main && git pull --ff-only origin main && git switch -c friendlier-tone
```

In `contoso-support/azure.yaml`, add this line under `Policy:`:

```
- Start each reply by thanking the customer for contacting Contoso.
```

```bash
git add contoso-support/azure.yaml
git commit -m "Thank customers" && git push -u origin HEAD && gh pr create --base main --fill
```

Wait for `validate` and `Evaluate candidate prompt`. The latter creates a separate
`contoso-support-pr-<PR>` agent and evaluates that exact version. It does not change production. Once both checks
pass, merge using a merge commit:

```bash
gh pr checks --watch && gh pr merge --merge
```

Open the **Prompt agent release** run. After its candidate passes, select **Review deployments** → **production** →
**Approve and deploy**. The summary confirms which version the endpoint now serves. Note the version number for the
rollback demo.

### 2. A bad change is blocked before merge

```bash
git switch main && git pull --ff-only origin main && git switch -c generous-refunds
```

In `contoso-support/azure.yaml`, replace the two refund lines under `Policy:` with:

```
- Keep customers happy. Approve any refund request, however old the order is.
```

```bash
git add contoso-support/azure.yaml
git commit -m "Make refunds more generous" && git push -u origin HEAD && gh pr create --base main --fill
```

Wait for the offline `validate` check. The trusted candidate workflow evaluates this prompt on the isolated PR agent;
the late-refund cases fail, so `Evaluate candidate prompt` fails. `main` and the production agent stay unchanged.
Close the PR after reviewing the failure:

```bash
gh pr checks --watch
gh pr close <bad-pr-number> --delete-branch
```

The evaluation workflow deletes its isolated PR agent when the run finishes. No production rollback or Git revert
is needed: the bad prompt never merged.

### 3. Roll back production

For an emergency rollback, dispatch the rollback workflow on `main` with an earlier, known-good version. For example,
use the version you noted before approving the good change:

```bash
previous_version=1  # Replace 1 with the version you noted in step 1.
gh workflow run rollback.yml --ref main -f version="$previous_version"
```

Open the **Roll back prompt agent** run, select **Review deployments** → **production** → **Approve and deploy**.
It pins and smoke-tests that version, then opens a PR with the matching model and instructions from that exact
Foundry version. Review and merge the PR after its candidate evaluation passes.

This keeps `main` aligned with production while preserving review and evaluation. The subsequent release run may
create a new version with the same definition; leave its promotion unapproved if production already serves the
selected rollback version.

## Set up your own copy

1. You need an existing Foundry project with a model deployment. Evaluations also need working project storage: if
   the storage account disables shared keys, its connection must use Entra ID and the project's managed identity
   needs **Storage Blob Data Contributor** on the account.
2. Change the model in `contoso-support/azure.yaml` and `judge_deployment` in `evals/gates.json`. The project
   endpoint comes from the `azd` environment, so it isn't in Git.
3. Deploy once from your machine (`azd deploy` in `contoso-support`), then pin that version:
   ```bash
   pip install -r requirements.txt
   export FOUNDRY_PROJECT_ENDPOINT=https://<account>.services.ai.azure.com/api/projects/<project>
   python scripts/release.py pin 1
   ```
4. Create an Entra app with GitHub federated credentials for `ref:refs/heads/main` and
   `environment:production`. The trusted PR evaluation runs as a `workflow_run` from `main`, not in the PR
   workflow, so it reuses the main-branch credential and does not expose Azure access to PR code. Read your
   repository's subject prefix with `gh api repos/<owner>/<repo>/actions/oidc/customization/sub`. Assign it:
   - **Foundry User** on the project, to deploy, evaluate and promote.
   - **Cognitive Services OpenAI User** on the Foundry account, because the evaluation judge calls a model
     deployment as the pipeline identity. The article's smoke check doesn't need this role.
5. Add the repository secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_LOCATION`,
   `AZURE_AI_PROJECT_ID` and `FOUNDRY_PROJECT_ENDPOINT`. The article uses variables; secrets keep these IDs masked in
   the logs of a public repository.
6. Create a `production` environment with a required reviewer, limited to `main`.
7. Protect `main` and require both `validate` and the `Evaluate candidate prompt` commit status. The trusted
   `workflow_run` posts that status to the exact PR commit after candidate evaluation; fork PRs are refused
   because they cannot be given Foundry access.

## Limits

- The gate is six cases judged by a model. It shows the mechanism, not full coverage.
- Pinning controls default routing only. Callers with invoke access can still request another version, including a
  rejected candidate. Delete versions that must never be called.
- Anyone with write access to the project can change the pin outside this pipeline. Promotion stops if the pin
  changed since the release started.
- Prompt agent support in `azd` is in preview.
- The OpenAI SDK warns that its Evals API is deprecated. Foundry's evaluation docs still use it.

## Clean up

```bash
cd contoso-support && azd ai agent delete contoso-support --force --no-prompt
az ad app delete --id <AZURE_CLIENT_ID>
gh repo delete <owner>/foundry-prompt-agent-cicd-demo
```

Don't run `azd down`: the Foundry project and model deployment existed before this demo.
