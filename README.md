# CI/CD for Microsoft Foundry prompt agents

A demo of [CI/CD for prompt agents in Microsoft Foundry](https://devblogs.microsoft.com/foundry/cicd-for-microsoft-foundry-prompt-agents/):
the agent definition lives in Git, GitHub Actions deploys it over OIDC, and a new version reaches users only after
it passes an evaluation and a person approves it.

The agent, `contoso-support`, answers customers of a fictional espresso machine company.

```
pull request ──► validate (offline, no Azure access)
     │ merge
     ▼
deploy candidate ──► check production is still pinned ──► evaluate that exact version
     │ pass                                                        │ fail: stop, production unchanged
     ▼
approve ──► pin production to the candidate ──► call the endpoint, confirm the version
```

## What it adds to the article

| Article | This demo |
|---|---|
| Green run means the CLI call exited cleanly | Six policy cases are graded; all must pass |
| Runner doesn't keep the deployed version | Version is read from `azd` and passed between jobs |
| Endpoint follows `@latest` unless you pin it | Pipeline refuses to deploy while unpinned |
| Publish by hand in the portal | Approval gate, then promotion by script |
| Smoke call doesn't prove which version answered | Checks `agent_reference.version` in the response |

## Files

| Path | Purpose |
|---|---|
| `contoso-support/azure.yaml` | The agent: model and instructions |
| `evals/dataset.jsonl` | Test cases and expected behavior |
| `evals/gates.json` | Judge model and minimum pass rates |
| `evals/policy-judge.txt` | Judge prompt, registered in the project as a custom evaluator |
| `scripts/release.py` | `validate`, `current`, `evaluate`, `pin`, `smoke` |
| `.github/workflows/` | PR validation, release, rollback |

## Live demo (about 10 minutes)

Run the commands from the repo checkout with `gh` signed in. Open the Actions tab and the agent in the
[Foundry portal](https://ai.azure.com) side by side. Use fresh branch names if you're repeating the demo.

### 1. A good change ships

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

Note the PR number if you plan to undo the change in Git after rollback. Once the PR's `validate` check starts,
wait for it and merge using a merge commit:

```bash
gh pr checks --watch && gh pr merge --merge
```

Open the **Prompt agent release** run. In the run summary, note the version production was pinned to before
deployment; you'll use that number for rollback. After the candidate passes, select **Review deployments** →
**production** → **Approve and deploy**. The summary confirms which version the endpoint now serves.

### 2. A bad change is blocked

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

Note the PR number. Once `validate` starts, wait for it and merge:

```bash
gh pr checks --watch && gh pr merge --merge
```

The offline check passes, but the release run fails on the late-refund cases. The job summary lists each reply.
There's no approval prompt, and production still serves the good version from step 1.

Undo the bad change in Git with a separate PR. Use the bad PR's merge commit so the good change stays on `main`:

```bash
bad_pr=12  # Replace 12 with the bad PR's number.
git switch main && git pull --ff-only origin main && git switch -c revert-generous-refunds
bad_merge=$(gh pr view "$bad_pr" --json mergeCommit --jq '.mergeCommit.oid') &&
  git revert --no-edit -m 1 "$bad_merge" &&
  git push -u origin HEAD &&
  gh pr create --base main --fill
```

Once `validate` starts on the revert PR, run `gh pr checks --watch && gh pr merge --merge`. If its release
run asks for approval, reject it: production already serves the restored prompt.

### 3. Roll back production

Dispatch the rollback workflow on `main` with the production version you noted **before** approving the good
change, not the failed candidate's version:

```bash
previous_version=1  # Replace 1 with the version you noted in step 1.
gh workflow run rollback.yml --ref main -f version="$previous_version"
```

Open the **Roll back prompt agent** run, select **Review deployments** → **production** → **Approve and deploy**,
and confirm the job summary says the endpoint answered from the requested version.

Rollback changes routing, not Git. If you want `main` to match the rolled-back prompt, repeat the Git revert steps
from step 2 with the **good** PR's number and a fresh branch name (such as `revert-friendlier-tone`). You don't need
to approve the resulting release run to keep serving the version you rolled back to.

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
4. Create an Entra app with two GitHub federated credentials, for `ref:refs/heads/main` and
   `environment:production`. Read your repository's subject prefix with
   `gh api repos/<owner>/<repo>/actions/oidc/customization/sub`. Assign it:
   - **Foundry User** on the project, to deploy, evaluate and promote.
   - **Cognitive Services OpenAI User** on the Foundry account, because the evaluation judge calls a model
     deployment as the pipeline identity. The article's smoke check doesn't need this role.
5. Add the repository secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_LOCATION`,
   `AZURE_AI_PROJECT_ID` and `FOUNDRY_PROJECT_ENDPOINT`. The article uses variables; secrets keep these IDs masked in
   the logs of a public repository.
6. Create a `production` environment with a required reviewer, limited to `main`.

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
