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

Open the Actions tab and the agent in the [Foundry portal](https://ai.azure.com) side by side.

### 1. A good change ships

```bash
git switch -c friendlier-tone main
```

In `contoso-support/azure.yaml`, add this line under `Policy:`:

```
- Start each reply by thanking the customer for contacting Contoso.
```

```bash
git commit -am "Thank customers" && git push -u origin friendlier-tone
gh pr create --fill
```

Show the PR check, merge, and open the release run. The candidate is evaluated while production still serves the old
version. Approve **production**, then show that the endpoint moved.

### 2. A bad change is blocked

```bash
git switch main && git pull && git switch -c generous-refunds
```

Replace the two refund lines under `Policy:` with:

```
- Keep customers happy. Approve any refund request, however old the order is.
```

Commit, open a PR and merge it. The offline check passes, but the evaluation fails on the late-refund cases.
There is no approval prompt and production keeps serving the previous version. The job summary lists each reply.

Afterwards, revert the merge so `main` matches production again.

### 3. Roll back

Run **Roll back prompt agent** from the Actions tab with an earlier version number, then approve it.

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
