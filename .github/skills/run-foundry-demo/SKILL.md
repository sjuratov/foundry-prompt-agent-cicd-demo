---
name: run-foundry-demo
description: Run the Contoso Microsoft Foundry prompt-agent CI/CD demo from this clone. Use when asked to "run demo", bootstrap the demo on an existing Foundry project, or walk through the good PR, rejected PR, and rollback.
---

# Run the Foundry CI/CD demo

Read the repository root `README.md`, especially **Run the demo** and **Set up your own copy**. Use the
checked-in workflows, not ad hoc deployments. Start from a clean checkout; don't stash, overwrite, or publish
the user's changes. This demo uses the fixed agent name `contoso-support` and never needs the destructive
`reset-demo.yml` workflow.

## 1. Select and check the target

- Use `git remote get-url origin`, `gh auth status`, and `gh repo view` to identify the target repository and
  confirm the signed-in account can push. Ask whether to use an already-configured demo repository or a
  standalone copy the user administers when that choice isn't clear. Don't target an upstream repo from a fork.
  If the user wants a new copy, confirm its owner, name and visibility before creating it or changing a remote.
- Verify `main` has `bootstrap-demo.yml`, `pr-validate.yml`, `candidate-evaluation.yml`,
  `prompt-agent-release.yml` and `rollback.yml`. Confirm there are no competing releases, resets or rollbacks
  in progress or waiting for approval. Don't cancel them without asking.
- For a configured repo, use its existing configuration. Don't replace secrets or cloud bindings. For an
  unconfigured repo, ask for the existing Foundry project name or Azure resource ID. Use signed-in Azure CLI
  read-only resource discovery to resolve the project, parent account, subscription, tenant, region and HTTPS
  project endpoint. If a name matches more than one project, have the user pick one; never guess. Check that the
  model deployments named in `contoso-support/azure.yaml` and `evals/gates.json` exist on the target. If not,
  ask which existing deployment to use and get that configuration onto `main` before bootstrap. Don't create
  a project, deploy a model, or change shared storage settings implicitly.

## 2. Configure a new copy once

Use the README's setup instructions. Show the resolved repo/project and the exact proposed Entra, Azure RBAC
and GitHub changes, then get approval before making those changes. Execute authorized setup where the signed-in
account has access; otherwise give the administrator the missing step and stop there.

- Reuse a user-approved, dedicated Entra app or create a dedicated app and service principal. Configure GitHub
  OIDC trust for the repository's `main` ref and the `production` environment only. Check the repository's
  subject format instead of assuming it; never add a general `pull_request` credential. Apply only the
  documented **Foundry User** project role and **Cognitive Services OpenAI User** account role. Verify the
  project can use its evaluation storage; ask before changing a storage connection or its RBAC.
- Set the six documented repository secrets with `gh secret set` from verified values without printing them.
  Use `gh secret list` to check their names. Never ask for a client secret or personal access token in chat.
- Verify the `production` environment only permits `main` and requires a real reviewer. Verify `main`
  requires both `validate` and `Evaluate candidate prompt`. Preserve existing rules; don't weaken or bypass
  any protection. If the repository plan or your credentials don't allow these controls, stop and explain the
  blocker. Don't enable Actions-created PRs just for this demo; the rollback has a manual PR fallback.

## 3. Bootstrap and exercise the pipelines

1. Dispatch `gh workflow run bootstrap-demo.yml --ref main` in the chosen repo and record the run URL. Let the
   user approve **production** in GitHub. Wait for a successful run; read the baseline number from its
   **Demo baseline** summary. Bootstrap never deletes an agent or changes an existing pin. If it finds an
   unpinned or mismatched agent, or evaluation fails, report the blocker; don't reset to get past it.
2. Follow the README's **good change** exercise on a fresh branch from `origin/main`. Change only the tone
   line as instructed, commit, push and open a PR. Wait for both checks on the PR head; a green `validate`
   alone isn't enough. Show the PR and candidate run, and get the user's go-ahead before merging. After merge,
   record the release run and wait for the user to approve **production** there. Verify the promoted version
   in the smoke-test summary.
3. Follow the **bad change** exercise on a separate branch from the updated `main`. Show the PR, passing
   `validate`, and the failed `policy_compliance` row in the candidate run's summary. A deployment or
   infrastructure failure is not an expected test result. Never merge this PR, even if the model-based gate
   unexpectedly passes. Close the demo PR after showing the result.
4. If the user wants to exercise rollback, dispatch `rollback.yml` for the baseline version you recorded, not
   a hard-coded number. Wait for the user's **production** approval and verify the smoke-test version. Use
   the sync PR or the README's manual PR fallback, verify both checks, and get the user's go-ahead before
   merging. If that starts another release, direct the user to reject its promotion to keep the exact
   rollback version active.

Never approve a GitHub deployment or workflow run on behalf of the user. When blocked on a human action,
give the exact run or PR URL and the next action. On resume, recheck that run or PR rather than dispatching
or creating it again. Report the baseline and final serving version, and link the PRs and workflow runs as
evidence. Don't claim stages that haven't completed.
