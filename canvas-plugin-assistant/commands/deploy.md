---
name: deploy
description: Deploy the current plugin to a Canvas Platform instance, with log monitoring where the person's role on the instance allows it.
---

# Deploy Plugin

Deploy the current plugin to a Canvas Platform instance, with log monitoring when the person can read plugin logs on the instance.

## Arguments

- `$1` (optional): Canvas Platform instance slug (e.g. `acme-staging`)
  - If provided: verify it is one of the test instances you can deploy to, then proceed to pre-deployment checks
  - If omitted: use the only deployable test instance, or ask the user to choose when there are several

## Instructions

**Execution standard:** Run Python scripts and Python-based tooling with `uv run ...` (for scripts, `uv run python <script>.py ...`). Do not invoke bare `python` or `pip`.

### Step 1: Validate Environment

```bash
uv run python "${CLAUDE_PLUGIN_ROOT}/scripts/validate_cpa_environment.py" --require-plugin-dir
```

**If the script exits with an error:** STOP and show the user the error message. Do NOT proceed.

**If validation passes:** Continue with the steps below.

```bash
cd "$CPA_PLUGIN_DIR"
```

### Step 2: Determine Target Instance

Resolve the deployment target **before** delegating to the agent, because the parent needs the instance to start log monitoring.

1. Locate the inner package and read the plugin name:

   ```bash
   PACKAGE_DIR=$(dirname */CANVAS_MANIFEST.json)
   uv run python -c "import json,sys; print(json.load(open(sys.argv[1]))['name'])" "$PACKAGE_DIR/CANVAS_MANIFEST.json"
   ```

   If there is no `*/CANVAS_MANIFEST.json`, STOP: this directory is not a plugin container. The printed manifest `name` is the plugin name.

2. **Repository check.** Canvas Platform deploys plugins named `<prefix>__<package>` that are committed to a git repository. Run `git -C "$CPA_PLUGIN_DIR" rev-parse --show-toplevel`:
   - **Prints `$CPA_PLUGIN_DIR`:** the plugin is its own repository, the `canvas init` layout. `canvas deploy` commits and pushes that repository.
   - **Prints another path:** the plugin sits inside a larger repository, such as a monorepo. Tell the user it deploys as a snapshot: the `deployer` tool passes `--snapshot`, which pushes the package folder as committed at HEAD and leaves that repository's remotes and config alone, and refuses uncommitted changes in the package rather than committing them (canvas-plugins `canvas_cli/apps/platform/git.py:319-345` at 1.13.0). Commits for it are made in that repository, scoped to the package folder.
   - **Fails (not in a git repository):** ask the user whether to run `git init` in `$CPA_PLUGIN_DIR`, the plugin's repository root, because the CLI's own offer to do it appears only in a terminal (`canvas_cli/apps/platform/git.py:107-135` at 1.13.0). On yes, run `git init` there. On no, STOP and deploy nothing.

   A manifest `name` without a `<prefix>__` part deploys as it is; Canvas Platform decides whether the person may deploy that name, and the `deployer` tool reports a refusal as `deploy_failed`.

3. **Canvas CLI version.** `uv run canvas --version` must be 1.2.0 or newer. If it is older, run `uv add 'canvas[test-utils]>=1.2.0'` in the container, then continue.

4. **List the deployable instances.** From `$CPA_PLUGIN_DIR`:

   ```bash
   uv run --with 'canvas>=1.2.0' python "${CLAUDE_PLUGIN_ROOT}/scripts/platform_session.py" instances
   ```

   The script prints one line per instance, `<slug> test_instance=<true|false> production=<true|false> logs=<true|false>`. **If it exits non-zero** (for example `Not signed in to Canvas Platform ...`): show its output and STOP. When it reports not signed in, tell the user to run `uv run --with 'canvas>=1.2.0' canvas login` in their own terminal (it opens a browser) and then run this command again. If the user does not sign in, the command stops here.

   Work in progress deploys as a branch, which Canvas Platform accepts only on test instances and refuses on any other instance (canvas-plugins `canvas_cli/apps/platform/commands.py:1071-1076` at 1.13.0). Keep only the lines with `test_instance=true`: they are the instances this command offers.

   **If no line has `test_instance=true`:** STOP and tell the user that a Deploy manager or Organization admin designates a test instance on the instance's Plugin management tab in Canvas Platform ([Designating test instances](https://help.canvasmedical.com/articles/4724162094-designating-test-instances)). Deploy nothing.

5. **Handle the target instance argument** (among the test instances only):
   - If `$1` is provided and listed: use `$1` as the target instance
   - If `$1` is on a line of the instance list above with `test_instance=false`: tell the user that work in progress deploys only to test instances, and that a release to `$1` goes through `/cpa:wrap-up`. Then continue as if `$1` were not provided.
   - If `$1` is provided but not listed: use AskUserQuestion with the listed slugs as options so the user can choose or correct the name (with more than 4, print the list and ask the user to type one)
   - If `$1` is not provided:
     - **If exactly one instance is listed:** use it automatically without asking
     - **If more than 4 are listed:** print the list and ask the user to type the slug, since AskUserQuestion takes at most 4 options. Accept only a listed slug
     - **If 2 to 4 are listed:** use AskUserQuestion with one option per slug:

```json
{
  "questions": [
    {
      "question": "Which Canvas instance should I deploy to?",
      "header": "Instance",
      "options": [
        {"label": "<instance-1>", "description": "Deployable Canvas Platform instance"},
        {"label": "<instance-2>", "description": "Deployable Canvas Platform instance"},
        {"label": "...", "description": "One option per listed slug"}
      ],
      "multiSelect": false
    }
  ]
}
```

6. **Choose the branch.** Canvas Platform's `main` is published only by `/cpa:wrap-up`, so this command deploys the work as a branch (`canvas deploy --branch` pushes HEAD to that branch and refuses `main` and malformed names, `commands.py:824-840` and `:1071-1076` at 1.13.0). Run:

   ```bash
   git -C "$CPA_PLUGIN_DIR" branch --show-current
   ```

   - **Prints a name other than `main`:** ask with AskUserQuestion, replacing `<name>` with the printed name:

```json
{
  "questions": [
    {
      "question": "Deploy this work as branch `<name>` on Canvas Platform? It deploys only to test instances.",
      "header": "Branch",
      "options": [
        {"label": "Use <name> (Recommended)", "description": "Push the current branch to Canvas Platform under its own name"},
        {"label": "Another name", "description": "I'll type a different work branch name"}
      ],
      "multiSelect": false
    }
  ]
}
```

   - **Prints `main`, or nothing (detached HEAD):** ask the user for a work branch name, suggesting `<plugin short name>-wip`. Never offer `main` as the default. Do not deploy until the user gives a name.

   A typed name is used as given. If the CLI refuses it, the `deployer` tool reports `Status: deploy_failed` with the CLI's reason, the agent stops, and the user re-runs `/cpa:deploy` with another name.

7. **Confirm the publisher.** The publishing organization owns and manages the plugin from then on. When the manifest names none, `canvas deploy` can take the only organization the person can publish in without asking (canvas-plugins `canvas_cli/apps/platform/commands.py:410-413` at 1.37.0), and a Canvas staff member's only organization is often `canvas`. Read the manifest's name and publisher:

   ```bash
   uv run python -c "import json,sys; m = json.load(open(sys.argv[1])); print('name:', m['name']); print('publisher:', m.get('publisher') or '(none)')" */CANVAS_MANIFEST.json
   ```

   - **The name breaks the plugin naming rule** (a lowercase letter, then only lowercase letters, digits, and underscores), such as `lab-orders`: ask nothing and leave `publisher` as it is. With no `publisher`, the CLI publishes such a name only as the organization that already holds it on Canvas Platform, and refuses it when none does (`commands.py:1238-1244` and `:372-375` at 1.37.0). A name like `intake`, with no `<prefix>__`, follows the rule and goes through the checks below.
   - **`publisher:` names a slug:** ask the question below with it, unless the user already confirmed it for this plugin in this conversation.
   - **`publisher: (none)`:** list the organizations the person can publish in, one `<slug> <plugin_prefix>__` per line:

     ```bash
     uv run --with 'canvas>=1.2.0' python "${CLAUDE_PLUGIN_ROOT}/scripts/platform_session.py" publishers
     ```

     - **Non-zero exit:** STOP and show the output.
     - **One line:** ask the question below with its slug.
     - **2 to 4 lines:** ask with AskUserQuestion which one publishes `<plugin name>`, one option per line labeled `slug (prefix__)`.
     - **More than 4 lines** (AskUserQuestion takes at most 4 options): print the list and ask the user to type the slug that publishes `<plugin name>`.

     Accept only a slug on the list. Treat any other organization as a "No" below.

```json
{
  "questions": [
    {
      "question": "<plugin name> will be published by <slug>, which then owns and manages it. Is that the right organization?",
      "header": "Organization",
      "options": [
        {"label": "Yes, publish as <slug>", "description": "Use <slug> as the publishing organization"},
        {"label": "No, it is for another organization", "description": "Stop, and say what has to happen before it can publish there"}
      ],
      "multiSelect": false
    }
  ]
}
```

   On "Yes", or once an organization is chosen, set `"publisher": "<slug>"` in `CANVAS_MANIFEST.json`, right after `name`, when it is not already there; the agent commits it before deploying (its Step 3).

   On "No", STOP and deploy nothing:

   - **The manifest named no publisher:** tell the user to ask that organization's Organization admin to add them with the Plugin developer and Deploy manager roles (or, where the organization's identity provider manages its members, to have it add them), then set `"publisher"` in `CANVAS_MANIFEST.json` to that organization's slug and re-run `/cpa:deploy`.
   - **The manifest already named one:** tell the user that they need the Plugin developer and Deploy manager roles in the right organization, and then: "If the plugin is not on Canvas Platform yet, change `"publisher"` and re-run `/cpa:deploy` now. Otherwise, ask your Canvas team to move it, and change `"publisher"` and re-run only after the move." When the user works at Canvas, say "ask Platform engineering" in place of "ask your Canvas team". Re-running before the move registers a second plugin under the new organization, which Canvas Platform refuses to deploy to an instance that holds the first (`name_installed`).

8. **Choose the version bump.** Every deployment bumps the plugin version:

```json
{
  "questions": [
    {
      "question": "What type of change is this deployment?",
      "header": "Version bump",
      "options": [
        {
          "label": "Patch (0.0.X)",
          "description": "Bug fixes, minor tweaks, no new functionality"
        },
        {
          "label": "Minor (0.X.0)",
          "description": "New features, backward-compatible changes"
        },
        {
          "label": "Major (X.0.0)",
          "description": "Breaking changes, major refactors"
        }
      ],
      "multiSelect": false
    }
  ]
}
```

9. **Settle what gets committed.** The agent commits the work before it deploys. List the untracked files from `$CPA_PLUGIN_DIR` (the paths are from the repository root):

   ```bash
   git status --porcelain --untracked-files=all . | grep '^??'
   ```

   If there are any, read each one and flag any that look like secrets or local-only scratch (`*.env`, `*secret*`, `*credential*`, `*.key`, `*.pem`, `*token*`, or contents with `api_key`, `password`, `Bearer `, `-----BEGIN`). Show the list with its flags, then ask once which to include, never pre-selecting a flagged file:

```json
{
  "questions": [
    {
      "question": "There are untracked files in the plugin directory. Which should be included in this commit? (Files that look like secrets are flagged. Leave them out unless you are sure.)",
      "header": "Untracked files",
      "options": [
        {"label": "Add all listed", "description": "Add every untracked file listed (only if none are flagged and you've reviewed them)"},
        {"label": "Pick specific files", "description": "I'll tell you which untracked files are safe to add"},
        {"label": "None", "description": "Recommended. Commit tracked changes only"}
      ],
      "multiSelect": false
    }
  ]
}
```

   **When the plugin is inside a larger repository** (item 2), also ask:

   - for each untracked file in the package folder that the user leaves out, whether to delete it or ignore it in that repository's `.gitignore`, because a snapshot refuses untracked files there
   - whether to commit to that repository's current branch. Show the branch (`git branch --show-current`), the changed files (`git status --short .`), and the untracked files being added, and say the commit also carries the version bump. If the user declines, STOP and say that nothing was deployed

Save the resolved instance slug, the confirmed branch, the plugin name (the inner package folder), and the answers to items 7 to 9. You will pass them to the agent and use the slug for log monitoring.

### Step 3: Start Log Monitoring (BEFORE deploy)

`canvas logs` signs in through Canvas Platform, which issues the log token for an instance it manages (canvas-plugins `canvas_cli/apps/logs/logs.py:113-153` and `canvas_cli/apps/platform/routing.py:62-90` at 1.13.0). Read the instance's `logs=` value from the Step 2 line:

- **`logs=true`:** start log streaming **in the parent context**, so the background process survives the agent lifecycle, as a **background task** (`run_in_background: true`):

  ```bash
  unbuffer uv run canvas logs --host {instance}
  ```

  Save the `bash_id` to use it later to check logs. This captures deployment errors and runtime behavior, including a handler that fails to load in the sandbox, which leaves the plugin enabled with that handler missing.
- **`logs=false`:** tell the user they lack the Plugin developer or Deploy manager role on {instance}, so logs are unavailable for this deploy. Continue.

### Step 4: Deploy via Agent

Use the **deploy-uat** agent to handle version bump, validation, local git commit, and deploy. A subagent has no AskUserQuestion tool, so this command asks every question and the agent works from the answers.

Tell the agent:

- "Deploy to {instance} as branch {branch}", and, when the repository check found a larger repository, "The plugin is inside the larger repository at {toplevel}, so it deploys as a snapshot"
- what item 7 settled: "The user confirmed {slug} as the publisher", or "The name breaks the plugin naming rule, so the publisher stays as the manifest has it"
- the version bump type from item 8
- from item 9, the untracked files to add and the ones left out, or "There are no untracked files". For a larger repository, also whether to delete or ignore each left-out file, and "The user approved committing these files to {branch of that repository}: {files}"

Route on the last line of the agent's report:

- **`Result: deployed`:** show the user any missing-secrets warning or variables they must set, then continue to Step 5.
- **`Needs answer: <name>`:** show the user what the agent reported, settle it with the table below, then continue the same agent.
- **`Result: stopped`, or neither of these lines:** stop log monitoring (KillShell) if it is running, relay the agent's report to the user, and end the command.

| Name | What to do | Tell the agent |
|---|---|---|
| `publisher` | Run Step 2, item 7 | What it settled |
| `version_bump` | Run Step 2, item 8 | The bump type |
| `untracked_files` | Ask Step 2, item 9's questions about the files the agent lists | Which to add, which to leave out, and, in a larger repository, delete or ignore for each left-out file |
| `commit_approval` | Show the staged files and ask whether to commit them to the larger repository's current branch | The files the user approved |
| `consent_pending` | Show the request lines verbatim. Explain that approving gives one plugin access to another plugin's custom data on that instance, and that only a person at a terminal can answer. Give the exact command, and ask the user to run it in their own terminal, approve or deny, and say when it finished | "The user approved and the command succeeded" |
| `still_running` | Give the user the deployment id, and ask them to check on Canvas Platform whether the deployment succeeded and say so | That it succeeded, or the failure they saw |
| `snapshot_replaces_platform` | Show the listed files verbatim and both ways forward, and wait for the user to do one of them | Which one the user did, and that it succeeded |
| `configure_failed` | Show what the user has to fix, and wait until they say it is done | "Fixed: call `configurer` again" |

Never answer a consent request or a snapshot confirmation yourself, never pass `--yes`, never call the Platform consent API, and never say the deploy succeeded while one is open.

**The user declines, denies, or does not act:** do not continue the agent. Handle it as `Result: stopped`, and say what state that leaves: a denied consent request cancels the deployment, an unanswered one stays pending on Canvas Platform, a deployment still running finishes there without its variables set, and `configure_failed` leaves the plugin deployed without its variables set. For every other name, nothing was deployed.

**To continue the same agent,** send the answer with SendMessage to the agent ID it returned, and wait for its next report. It keeps everything it has done. When SendMessage is unavailable or refused, start a new **deploy-uat** agent with everything the first one was told, every answer since, and what its report says is already done, for example "The version is already bumped to 0.0.2 for this deployment" or "The deployment already exists and succeeded: only call `configurer`".

### Step 5: Post-Deployment Log Check

Skip this step when Step 3 started no log stream.

After the agent returns and the deploy is complete, check the logs **in the parent context** (you own the background process).

1. Wait 5 seconds for logs to accumulate (`sleep 5`)
2. Use **BashOutput** with the saved bash_id to retrieve buffered output (this does NOT stop the background process)
3. **If the background shell has exited:** the stream did not start or has dropped (for example Canvas Platform refused the log token), so there are no logs to check. Show its output to the user, say logs are unavailable for this deploy, and treat logs as unavailable for the rest of this command.
4. Scan for errors (tracebacks, `ERROR`, `Exception`, `RestrictedPython error`, `ModuleNotFoundError`, deploy failures)
5. **If errors are found:**
   1. Stop log monitoring (KillShell)
   2. Show the errors to the user
   3. Analyze root cause and fix the code
   4. Re-deploy: run Step 2, items 8 and 9 again, then repeat from Step 3
6. **If no errors:** leave log monitoring running and continue to UAT

### Step 6: UAT

- **Log stream running:** tell the user: "Plugin deployed to {instance}, and no errors detected in logs. Log monitoring is running: go ahead and test in Canvas. Tell me to 'check the logs' when you want to see what happened."
  - When the user says "check the logs": use BashOutput with the saved bash_id to retrieve and analyze log entries. If the background shell has exited, say the stream has ended and logs are unavailable.
  - When testing is complete: use KillShell to stop the background log stream
- **No log stream:** tell the user: "Plugin deployed to {instance}. Canvas logs are unavailable for this deploy, so I can't confirm it loaded: go ahead and test in Canvas, and tell me what you see."
  - When the user reports a problem: work from what they describe and the plugin's tests, fix the code, and deploy again with this command.

After successful UAT, guide the user to the next step in the workflow.

## Sign-in

`canvas deploy` acts as the person signed in with `canvas login` (or `CANVAS_PLATFORM_TOKEN`). `canvas logs` uses the same sign-in. Plugin variable values live in `~/.canvas/plugin-secrets/<instance slug>.json`, keyed by the manifest name.

## CPA Workflow

This command is **step 3** in the Canvas Plugin Assistant workflow:

```
/cpa:check-setup      →  Verify environment tools and Canvas Platform sign-in
/cpa:new-plugin       →  Create plugin from requirements
/cpa:deploy           →  Deploy to Canvas instance for UAT  ← YOU ARE HERE
/cpa:coverage         →  Check test coverage (aim for 90%)
/cpa:security-review  →  Comprehensive security audit
/cpa:database-performance-review  →  Database query optimization
/cpa:wrap-up          →  Final checklist before delivery
```

After successful UAT, guide the user to the next step in the workflow.

## Examples

- `/cpa:deploy` - Interactive deployment (uses the only deployable instance, otherwise asks which)
- `/cpa:deploy acme-staging` - Deploy directly to the acme-staging instance
- `/cpa:deploy acme-prod` - acme-prod is not a test instance, so the command says a release there goes through `/cpa:wrap-up` and asks for a test instance
