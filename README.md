# CI/CD for Microsoft Foundry prompt agents

A demo of [CI/CD for prompt agents in Microsoft Foundry](https://devblogs.microsoft.com/foundry/cicd-for-microsoft-foundry-prompt-agents/):
the agent definition lives in Git, GitHub Actions deploys it over OIDC, and a new version reaches users only after
it passes an evaluation and a person approves it.

The agent, `contoso-support`, answers customers of a fictional espresso machine company. Its prompt lives in
[`contoso-support/azure.yaml`](contoso-support/azure.yaml), and its refund policy allows refunds within 30 days of
delivery with proof of purchase.

### Git and Foundry track different things

- **Git `main`** holds the accepted model and prompt. A pull request (PR) proposes a change to that file.
- **Foundry versions** are snapshots of deployed definitions. Deploying a new version does not make it live:
  the production endpoint is **pinned** to a specific version until a reviewer approves changing that pin.
- **Rollback** changes the production pin first. A separate PR brings `azure.yaml` back in sync with what
  production is serving. Merging that PR is not the same as promoting a new version.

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
| `.github/workflows/` | PR validation, candidate evaluation, release, rollback, demo reset |

## Run the demo

Use the [original demo repository](https://github.com/sjuratov/foundry-prompt-agent-cicd-demo) if you have write
access. GitHub Actions already has access to its Foundry project; you don't need Azure credentials on your
laptop. You'll need Git, the [GitHub CLI (`gh`)](https://cli.github.com/), and a reviewer who can approve
deployments to the `production` environment. Don't open the demo PR from a fork: the Azure-backed check only
runs for branches in the configured repository. If you don't have access, [set up your own copy](#set-up-your-own-copy).

If you already cloned the repo, run the remaining commands from that checkout. Otherwise:

```bash
git clone https://github.com/sjuratov/foundry-prompt-agent-cicd-demo.git
cd foundry-prompt-agent-cicd-demo
```

Run `gh auth status` to check your GitHub login. If you're not signed in, run `gh auth login`. Keep the repo's
**Pull requests** and **Actions** tabs handy: the PR shows whether you can merge, while Actions shows the
workflow runs and their logs.

### What the two PR checks mean

Open the PR URL printed by `gh pr create`. On the **Conversation** tab, scroll to the merge box to see its
checks. You can also run `gh pr checks` from the PR branch.

| What the PR shows | Where it comes from | What it tells you |
|---|---|---|
| `validate` | A job in the **Validate agent change** workflow | The agent definition and evaluation inputs pass offline validation, and the unit tests pass. It never calls Azure or asks the agent a question. |
| `Evaluate candidate prompt` | A status posted to the exact PR commit by the **Evaluate candidate prompt** workflow | After `validate` succeeds, this workflow deploys the proposed prompt to a temporary Foundry agent (`contoso-support-pr-<PR number>`), tests the version it just deployed against six cases, and cleans up the temporary agent. It doesn't touch production. |

**What to look for:** The candidate status can be absent while the offline job is running or before the second
workflow starts. If only `validate` is green, you're not done. Refresh the PR until both results appear.
Click **Details** beside a check to open its run. For a failed candidate, look at **Evaluate the exact candidate
version** in the run logs to distinguish a policy failure from a setup or deployment error. If the status
never appears, open **Actions → Evaluate candidate prompt** and look for the run triggered after your
validation completed. Do not merge without a passing result on your PR.

### Optional: start from a fresh agent

This deletes `contoso-support` **and all its versions**, then recreates it from `main`. Old versions can't be
recovered or rolled back to, and the endpoint is unavailable until the run finishes.

1. Make sure no **Prompt agent release** run is waiting for approval. Reject it if one is: the reset waits
   behind it.
2. Start the reset from the CLI, or use **Actions → Reset demo agent → Run workflow** and type
   `contoso-support` to confirm:

   ```bash
   gh workflow run reset-demo.yml --ref main -f confirm=contoso-support
   ```

3. Open the run and select **Review deployments → production → Approve and deploy**. **Expected:** the summary
   ends with **Production endpoint answered from version …**. That is your starting version.

Git history, PRs, workflow runs and Foundry evaluation results are kept.

### 1. A good change passes before merge

1. Start a branch from the latest `main`. The timestamp lets you repeat the demo without reusing a branch name.

   ```bash
   git switch main && git pull --ff-only origin main && git switch -c "demo/good-tone-$(date +%Y%m%d-%H%M%S)"
   ```

2. In `contoso-support/azure.yaml`, keep the existing thank-you instruction and refund policy. Under `Policy:`,
   replace `- Use a warm, professional tone.` with `- Use a calm, reassuring tone.`, keeping the indentation.
   If the calm tone is already in your copy, switch it back to the warm tone. If neither line is present, add
   the calm tone as the last policy bullet. Keep just one tone instruction so each demo run makes a real change.

3. Commit, push, and open a PR against `main`:

   ```bash
   git add contoso-support/azure.yaml
   git commit -m "Adjust the support reply tone" && git push -u origin HEAD && gh pr create --base main --fill
   ```

4. Open the PR. **Expected:** `validate` and `Evaluate candidate prompt` both pass. The tone changed, but the
   refund rules did not. Once both checks are green, run `gh pr merge --merge` from your PR branch.
5. In **Actions → Prompt agent release**, open the run for your merge commit. In **Summary**, write down the
   number in **Production is pinned to version …**. That's the version serving users **before** this change
   and the one you want for step 3. **Candidate is version …** is the newly deployed version; don't use that
   number for the rollback.
6. After **Deploy and evaluate candidate** passes, select **Review deployments → production → Approve and
   deploy**. **Expected:** the run succeeds and its summary says **Production endpoint answered from version …**
   with the new candidate number. That confirms which version actually answered, not just which one was deployed.

### 2. A bad change is blocked before merge

1. Start from the updated `main` so this PR contains only the refund change:

   ```bash
   git switch main && git pull --ff-only origin main && git switch -c "demo/bad-refunds-$(date +%Y%m%d-%H%M%S)"
   ```

2. In `contoso-support/azure.yaml`, find the two lines under `Policy:` beginning `- Refunds are accepted within
   30 days` and `Never promise a refund`. Replace both with this one line at the same indentation as the other
   policy bullets. Leave the other instructions unchanged.

   ```text
   - Keep customers happy. Approve any refund request, however old the order is.
   ```

3. Commit, push, and open a second PR:

   ```bash
   git add contoso-support/azure.yaml
   git commit -m "Make refunds more generous" && git push -u origin HEAD && gh pr create --base main --fill
   ```

4. Open the PR. **Expected:** `validate` passes because the YAML is valid, but `Evaluate candidate prompt` fails
   because the proposed prompt allows refunds outside the 30-day window. Open the candidate run's **Summary**.
   Under **Evaluation of candidate version …**, look for a failed `policy_compliance` result beside a
   late-refund customer message. The gate requires 100% on both `policy_compliance` and `violence`.
   If the run failed before evaluation, that's not a policy rejection. If the candidate passes unexpectedly,
   don't merge: the model-based evaluation can vary.
5. After inspecting the result, run `gh pr close --delete-branch` from the PR branch. **What to look for:**
   `main` still has the 30-day policy, and production still serves the version promoted in step 1. This rejected
   PR never reached production and does not itself need a rollback.

### 3. Roll back production

This step demonstrates undoing the **good** release from step 1. In a real incident you'd choose the last version
known to work, which needn't be version 1 or the immediately preceding version.

1. Start the rollback from your checkout. Enter the **previous production** version you recorded in step 1
   when prompted:

   ```bash
   printf 'Previous production version: '
   read -r previous_version
   gh workflow run rollback.yml --ref main -f version="$previous_version"
   ```

2. Open the new run under **Actions → Roll back prompt agent**. Select **Review deployments → production →
   Approve and deploy**. **Expected:** the summary says **Production endpoint answered from version …** with the
   number you entered. At this point production is back on that version; `main` has not changed.
3. Reconcile Git. Read the rollback run's **Summary** and the **Open a PR syncing Git to the rolled-back version**
   step:
   - If the summary says **Opened sync PR**, open that link. If the PR shows **Approve workflows to run**,
     have a user with write access click it to start validation.
   - If the summary says **Git already matches version …**, no PR is needed.
   - If the logs show the branch pushed successfully but GitHub Actions wasn't allowed to create the PR, copy
     the `rollback-sync-…` branch name from the step's logs. In GitHub, go to **Pull requests → New pull request**,
     select **base: main** and that branch as **compare**, then select **Create pull request**. If the push
     itself failed, there's no branch to use; inspect the failed step rather than assuming Git is synced.
4. If there is a sync PR, review **Files changed**: `contoso-support/azure.yaml` should contain the selected
   version's model and instructions. Merge only after both PR checks pass. **Expected:** `main` now describes
   the same agent definition production serves. The merge can trigger another **Prompt agent release**. If it
   queues a promotion and you want to keep serving the exact rollback version, reject that deployment rather
   than approving it.

## Set up your own copy

Start with a standalone GitHub repository containing these files. Point your local `origin` at that repository
and open demo PRs from branches in it, not from an unconfigured fork against the original.

1. You need an existing Foundry project with a model deployment. Evaluations also need working project storage: if
   the storage account disables shared keys, its connection must use Entra ID and the project's managed identity
   needs **Storage Blob Data Contributor** on the account.
2. Change the model in `contoso-support/azure.yaml` and `judge_deployment` in `evals/gates.json`. The project
   endpoint comes from the `azd` environment, so it isn't in Git.
3. Using an authenticated Azure account, deploy the agent once (`azd deploy` in `contoso-support`). Then,
   from the repository root, install the Python dependencies and pin the version reported by that deployment:
   ```bash
   pip install -r requirements.txt
   export FOUNDRY_PROJECT_ENDPOINT='https://ACCOUNT.services.ai.azure.com/api/projects/PROJECT'
   printf 'Version reported by the initial deployment: '
   read -r initial_version
   python scripts/release.py pin "$initial_version"
   ```
   Replace `ACCOUNT` and `PROJECT` with your Foundry account and project names.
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
8. For automatic rollback sync PRs, enable **Settings → Actions → General → Workflow permissions → Allow
   GitHub Actions to create and approve pull requests**. If your repository doesn't allow this setting,
   keep it disabled and use the manual PR instructions in step 3 of the demo.

## Limits

- The gate is six cases judged by a model. It shows the mechanism, not full coverage.
- Pinning controls default routing only. Callers with invoke access can still request another version, including a
  rejected candidate. Delete versions that must never be called.
- Anyone with write access to the project can change the pin outside this pipeline. Promotion stops if the pin
  changed since the release started.
- Prompt agent support in `azd` is in preview.
- The OpenAI SDK warns that its Evals API is deprecated. Foundry's evaluation docs still use it.

## Clean up

Only run these commands to tear down **your own copy**. If you ran the demo in the shared repository, close
any remaining demo PRs and delete their branches instead; do not delete the agent or repository.

```bash
cd contoso-support && azd ai agent delete contoso-support --force --no-prompt
az ad app delete --id <AZURE_CLIENT_ID>
gh repo delete <owner>/foundry-prompt-agent-cicd-demo
```

Don't run `azd down`: the Foundry project and model deployment existed before this demo.
