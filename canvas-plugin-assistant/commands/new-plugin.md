---
name: new-plugin
description: Start the plugin brainstorming process to transform requirements into a concrete specification, then implement it. Also supports updating an existing plugin with version bumping.
---

# New Plugin

Start the plugin brainstorming process to transform requirements into a concrete specification, then implement it. Also supports updating an existing plugin with version bumping.

## Instructions

**Execution standard:** Run Python scripts and Python-based tooling with `uv run ...` (for scripts, `uv run python <script>.py ...`). Do not invoke bare `python` or `pip`.

### Step 1: Validate Environment

```bash
uv run python "${CLAUDE_PLUGIN_ROOT}/scripts/validate_cpa_environment.py" --plugin-dir-optional
```

**If the script exits with an error:** STOP and show the user the error message. Do NOT proceed.

**If validation passes:** The output will indicate whether this is a new plugin creation or continuing implementation.

### Step 2: Determine Workflow Phase

Check whether this is a new plugin creation or continuing implementation:

```bash
echo "CPA_PLUGIN_DIR: $CPA_PLUGIN_DIR"
```

**If CPA_PLUGIN_DIR is NOT set or empty:**
- This is a **new plugin creation**
- Continue to **Phase 1: Gather Requirements** below

**If CPA_PLUGIN_DIR IS set:**
- This is **continuing implementation** after scaffolding
- Change to the plugin directory and skip to **Phase 3: Implementation** below

```bash
cd "$CPA_PLUGIN_DIR"
echo "Continuing implementation for: $(basename "$CPA_PLUGIN_DIR")"
```

---

## Workflow Phases

This command handles three scenarios:

1. **New Plugin Creation** (CPA_PLUGIN_DIR not set):
   - Phase 1: Gather Requirements
   - Phase 2: Scaffold Plugin Structure
   - Then STOP and instruct user to set CPA_PLUGIN_DIR

2. **Continue Implementation** (CPA_PLUGIN_DIR is set, user chooses "Continue implementation"):
   - Skip directly to Phase 3: Implementation

3. **Update Existing Plugin** (CPA_PLUGIN_DIR is set, user chooses "Update existing plugin"):
   - Skip directly to Phase 3: Update Mode

---

Use the **plugin-brainstorm** agent to write the spec and implement it, or in **update mode** for modifying existing plugins. A subagent has no AskUserQuestion tool, so this command asks every question and the agent works from the answers.

### Working with the plugin-brainstorm Agent

Route on the last line of the agent's report:

- **`Result: ready_to_deploy`:** tell the user what was built or changed and that the next step is to deploy it for user acceptance testing, then run `/cpa:deploy`. Do not stop and wait first.
- **`Needs answer: <name>`:** show the user what the agent reported, settle it with the table below, then continue the same agent.
- **`Result: stopped`, or neither of these lines:** relay the agent's report to the user and stop.

| Name | What to do | Tell the agent |
|---|---|---|
| `requirements` | Run the Requirements steps in Phase 1 for what is missing | The answers |
| `spec_approval` | Run "Spec approval" in Phase 1 | The changes the user asked for. Once the user approves, go to Phase 2 instead of continuing the agent, or, when `CPA_PLUGIN_DIR` is set, tell it "The user approved the spec, and the plugin is already scaffolded" |
| `publisher` | Run "Gate: Choose the publishing organization" in Phase 1 | "Publish under `<org_slug>`" |
| `real_time` | Ask the real-time question in Phase 1 | The choice |
| `update_details` | Ask Step 4b's questions about what is missing | The change type(s) and the description |
| `version_bump` | Ask Step 4b's version bump question, with the agent's suggestion first | The bump type |

If the user does not answer, or says to stop, do not continue the agent: say what it has done so far, and end the command.

**To continue the same agent,** send the answer with SendMessage to the agent ID it returned, and wait for its next report. It keeps everything it has done. When SendMessage is unavailable or refused, start a new **plugin-brainstorm** agent with everything the first one was told, every answer since, and what its report says is already done.

### Phase 1: Gather Requirements

**Only run this phase if CPA_PLUGIN_DIR is NOT set (new plugin creation).**

#### Gate: Choose the publishing organization

Before gathering requirements, confirm the person can publish a plugin:

```bash
uv run --with 'canvas>=1.2.0' python "${CLAUDE_PLUGIN_ROOT}/scripts/platform_session.py" publishers
```

Each output line is `<slug> <plugin_prefix>__`.

- **Non-zero exit:** STOP and show the output. If signed out, ask the user to run `uv run --with 'canvas>=1.2.0' canvas login` in their own terminal (it opens a browser), then re-run `/cpa:new-plugin`; do NOT run `canvas login` yourself. If no organization can publish, tell the user an organization admin must grant them the Plugin developer role.
- **One line:** Ask whether that organization publishes this plugin before using its slug as `org_slug`, since the plugin belongs to its publisher from then on and a Canvas staff member's only organization is often `canvas`:

```json
{
  "questions": [
    {
      "question": "This plugin will be published by acme (acme__), which then owns and manages it. Is that the right organization?",
      "header": "Organization",
      "options": [
        {"label": "Yes, publish as acme", "description": "Use acme as the publishing organization"},
        {"label": "No, it is for another organization", "description": "Stop: get the Plugin developer and Deploy manager roles in that organization first"}
      ],
      "multiSelect": false
    }
  ]
}
```

Fill in the slug and prefix from the script output's one line. On "Yes", use that slug as `org_slug`. On "No", STOP and tell the user to ask that organization's Organization admin to add them with the Plugin developer and Deploy manager roles (or, where the organization's identity provider manages its members, to have it add them), then re-run `/cpa:new-plugin`.
- **Several lines:** Ask which one publishes this plugin and use the chosen slug as `org_slug`:

```json
{
  "questions": [
    {
      "question": "Which organization will publish this plugin?",
      "header": "Organization",
      "options": [
        {"label": "acme (acme__)", "description": "Plugin prefix acme__"},
        {"label": "beta-clinic (beta__)", "description": "Plugin prefix beta__"}
      ],
      "multiSelect": false
    }
  ]
}
```

Build one option per line of script output, labeled `slug (prefix__)`. With more than 4 lines (AskUserQuestion takes at most 4 options), print the list and ask the user to type the slug. Accept only a slug on the list; when the user names another organization, STOP with the "No" message above.

When you start the **plugin-brainstorm** agent, tell it "Publish under `<org_slug>`".

#### Requirements steps

If `$CPA_WORKSPACE_DIR/.cpa-workflow-artifacts/plugin-spec.md` already exists, ask if they want to:
- Start fresh (replace it)
- Continue refining the existing spec: pass the agent the changes they want

1. Invoke the canvas-sdk skill to have SDK documentation available
2. Ask the user to describe the problem they're trying to solve
3. Check native coverage, as below
4. Ask the structured questions, as below, scoped to what isn't natively covered
5. Start the **plugin-brainstorm** agent to map the answers to Canvas SDK concepts and write `$CPA_WORKSPACE_DIR/.cpa-workflow-artifacts/plugin-spec.md`. Tell it to write the spec, and pass the problem in the user's words, what Canvas covers natively, every answer, and "Publish under `<org_slug>`"
6. Get the user's approval of the spec, as below, before any implementation

##### Check native coverage

As soon as the user has described the problem, and **before** the first AskUserQuestion call, invoke the **canvas-platform** skill and look up whether Canvas already ships a feature, setting, or admin workflow covering any part of the ask.

This runs first because it changes what is worth asking. The goal is to see if there is a gap between what Canvas already does and what the user wants. Questions probe the gap; if it doesn't exist the user can use the native feature, if it does the goal of the plugin is to successfully fill that gap.

Use what you find to shape the question set:

- **Fully covered**: say so, with the article link, and ask whether the native behavior meets their need before asking anything about a build. If it does, there is no spec to write.
- **Partly covered**: name the covered part and aim your questions at the uncovered part. If native appointment reminders send one org-wide reminder and the user wants per-provider timing, skip "what should trigger this?" and ask about the per-provider dimension directly.
- **Not covered**: proceed to the standard question set unchanged.

Surface a match as a pointer, never a verdict: "Canvas may already cover this, see `[Article Title](url)`; does that behavior meet your need?" A wrong "Canvas already handles this" steers the user away from something they need, so let them confirm against their real requirement.

##### Ask the structured questions

Use at most 2 AskUserQuestion calls. The answers are final: never repeat a question in text after the tool returned its answer.

Ask these together in ONE call:

```json
{
  "questions": [
    {
      "question": "Who experiences this problem?",
      "header": "User",
      "options": [
        {"label": "Clinicians", "description": "Providers during patient visits"},
        {"label": "Staff", "description": "Admin, scheduling, or care coordination"},
        {"label": "Patients", "description": "Patient-facing functionality"},
        {"label": "Multiple", "description": "More than one user type"}
      ],
      "multiSelect": false
    },
    {
      "question": "What should trigger this plugin?",
      "header": "Trigger",
      "options": [
        {"label": "Clinical event", "description": "Vitals, orders, diagnoses, notes"},
        {"label": "Manual action", "description": "User clicks button or launches app"},
        {"label": "Scheduled", "description": "Runs on a schedule (daily, weekly)"},
        {"label": "External", "description": "Webhook from external system"}
      ],
      "multiSelect": false
    },
    {
      "question": "What should the plugin create or do?",
      "header": "Output",
      "options": [
        {"label": "Alert/Banner", "description": "Show alert in patient chart"},
        {"label": "Task", "description": "Create task for staff"},
        {"label": "Update record", "description": "Modify patient data"},
        {"label": "Custom UI", "description": "Interactive panel or modal"}
      ],
      "multiSelect": true
    }
  ]
}
```

Ask the second set only if the first answers need clarification:

```json
{
  "questions": [
    {
      "question": "Does this need external system integration?",
      "header": "Integration",
      "options": [
        {"label": "None", "description": "Canvas data only"},
        {"label": "Read external", "description": "Fetch data from external API"},
        {"label": "Write external", "description": "Send data to external system"},
        {"label": "Bidirectional", "description": "Both read and write"}
      ],
      "multiSelect": false
    },
    {
      "question": "How complex should the UI be?",
      "header": "UI complexity",
      "options": [
        {"label": "No UI", "description": "Runs automatically, no user interaction"},
        {"label": "Simple alert", "description": "Banner or notification only"},
        {"label": "Panel", "description": "Sidebar panel with information"},
        {"label": "Full app", "description": "Interactive application"}
      ],
      "multiSelect": false
    }
  ]
}
```

**Only when the plugin adds a custom chart summary section,** also ask whether it refreshes while the chart is open. Add it to the second call when there is one:

```json
{
  "questions": [
    {
      "question": "Should this chart summary section update in real time when the underlying data changes?",
      "header": "Real-time",
      "options": [
        {"label": "Yes — push live updates", "description": "Re-render when relevant events fire (e.g. a new order, a webhook arrives). Requires WebSocketAPI + Broadcast."},
        {"label": "No — render once per chart load", "description": "Section content is fetched only when Canvas first requests it; user must reload the chart to see changes."}
      ],
      "multiSelect": false
    }
  ]
}
```

##### Spec approval

When the agent returns the spec, show the user its path and the agent's summary, and ask:

> "I've written the plugin specification to `$CPA_WORKSPACE_DIR/.cpa-workflow-artifacts/plugin-spec.md`.
>
> Please review it and let me know:
> - Does the problem statement match your understanding?
> - Are the trigger and effects correct?
> - Is the complexity level appropriate?
>
> Reply 'approved' or 'looks good' to proceed, or tell me what to change."

**DO NOT proceed until the user explicitly approves.** Pass changes back to the agent, and ask again when it returns the updated spec.

### Phase 2: Scaffold Plugin (after user approves spec)

**Only run this phase if CPA_PLUGIN_DIR is NOT set (new plugin creation).**

**⚠️ CRITICAL: After the user approves the spec, you MUST run `canvas init` to create the plugin structure.**

#### Step 1: Generate Plugin Name

Based on the requirements and specification, invent a descriptive plugin name in kebab-case. Examples:
- `vitals-alert`
- `appointment-reminder`
- `lab-result-notifier`

The name should be:
- Descriptive of what the plugin does
- In kebab-case (lowercase with hyphens)
- 2-4 words maximum

#### Step 2: Use the publishing organization

Use the organization slug chosen at the start of Phase 1 as `org_slug`.

#### Step 3: Run canvas init

```bash
# Store the plugin name and organization
plugin_name="[generated-plugin-name]"
org_slug="[chosen-organization-slug]"

# Is the workspace already inside a git repository, such as a monorepo? Check before init creates one.
cd "$CPA_WORKSPACE_DIR"
git rev-parse --is-inside-work-tree 2>/dev/null && in_existing_repo=yes || in_existing_repo=no
echo "in_existing_repo=$in_existing_repo"

# Run canvas init from workspace directory
echo "$plugin_name" | uv run --with 'canvas>=1.2.0' canvas init --org "$org_slug"
```

**Check the organization prefix:**

```bash
ls "$plugin_name"/*__*/CANVAS_MANIFEST.json
```

**If it finds no file:** STOP. The plugin was scaffolded without an organization prefix and was not registered, so it cannot be deployed. `canvas init` does this in two cases:

- **Signed out:** it scaffolds silently. Ask the user to run `uv run --with 'canvas>=1.2.0' canvas login` in their own terminal.
- **Signed in, but no organization lets them push plugin code:** it prints "scaffolded without a publisher prefix". Tell the user an organization admin must grant them the Plugin developer role.

Either way, move the scaffolded folder aside so the name is free (`mv "$plugin_name" "$plugin_name.unprefixed"`), and re-run `/cpa:new-plugin` once that is fixed.

**Inside an existing repository (`in_existing_repo=yes`), once the prefix check passes:** the plugin stays in place in that repository, with no repository or Platform `origin` of its own. `canvas init` runs `git init` in the new container even inside a work tree and points `origin` at Canvas Platform (canvas-plugins `canvas_cli/apps/platform/commands.py:1331-1339` and `git.py:97-99` at 1.13.0), so remove that nested repository. The script deletes only a commit-less repository rooted at the container:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/remove_nested_repo.sh" "$CPA_WORKSPACE_DIR" "[generated-plugin-name]"
```

If it prints "Removed the nested repository" or "No nested repository", the plugin is in place; continue. If it prints "Nothing removed", show the message to the user and stop rather than removing anything by hand.

The plugin is still registered on Canvas Platform. `/cpa:deploy`, `/cpa:deploy-lite`, and `/cpa:wrap-up` publish it from the existing repository as a snapshot with `canvas deploy --snapshot`, once its files are committed there.

This creates:
```
$CPA_WORKSPACE_DIR/
└── {plugin_name}/                    # Kebab-case container directory, its own git repo unless the workspace is inside one
    ├── pyproject.toml
    ├── tests/
    └── {package}/                    # Inner package: {prefix}__{name_snake}
        ├── CANVAS_MANIFEST.json
        ├── README.md
        └── handlers/
```

`{package}` is the inner package folder, `<prefix>__<name>` with the name in snake_case. The command also registers the plugin on Canvas Platform. In a workspace outside any repository, the container is its own git repository with `origin` pointing at Canvas Platform; inside an existing repository, it is a folder of that repository.

#### Step 4: Verify Project Structure

```bash
cd "$CPA_WORKSPACE_DIR/$plugin_name"
uv run python "${CLAUDE_PLUGIN_ROOT}/scripts/verify_plugin_structure.py"
git rev-parse --show-toplevel
```

- **`in_existing_repo=no`:** the printed path must be `$CPA_WORKSPACE_DIR/$plugin_name`, the container as its own git repository.
- **`in_existing_repo=yes`:** the printed path must be the existing repository's root, not the container. If it prints the container, the nested `.git` is still there: remove it as in Step 3.

Expected structure:
```
$CPA_WORKSPACE_DIR/
├── .cpa-workflow-artifacts/          # Still in workspace (will be moved in Phase 3)
└── {plugin_name}/                    # Container (kebab-case)
    ├── pyproject.toml
    ├── tests/
    └── {package}/                    # Inner package: {prefix}__{name_snake}
        ├── CANVAS_MANIFEST.json
        ├── README.md
        └── handlers/
```

**If any checks fail:** Report errors to the user and investigate before proceeding.

#### Step 5: Configure Plugin Directory

**Ensure `.gitignore` includes `.claude`** (to keep Claude Code local settings out of the repo):

```bash
cd "$CPA_WORKSPACE_DIR/$plugin_name"

if [ ! -f .gitignore ]; then
  echo ".claude" > .gitignore
elif ! grep -q "^\.claude$" .gitignore; then
  echo ".claude" >> .gitignore
fi
```

The same way, add to `.gitignore`:
- `.cpa-workflow-artifacts`
- `.pytest_cache`
- `.__pycache__`
- `.coverage`
- any other files or directories that git should ignored 

`.cpa-workflow-artifacts` stays local: the reports and specs inside it are working notes for the current session, not deliverables, and committing them puts session detail into a customer's plugin repo.


**Replace `pyproject.toml` with the minimal version:**

```toml
# This pyproject.toml is only used for local development and testing.
# The Canvas plugin has its own packaging process that doesn't use this file.

[project]
name = "{plugin_name}"
version = "0.0.0"
requires-python = ">=3.12"
dependencies = [
    "django>=4.2.0",
    "canvas[test-utils]>=1.2.0",
]

[dependency-groups]
dev = [
    "mypy>=1.19.0",
    "pytest>=8.0.0",
    "pytest-cov>=4.1.0",
    "pytest-django>=4.7.0",
    "pytest-mock>=3.12.0",
]

[tool.coverage.run]
omit = ["tests/*"]
```

Add runtime dependencies (arrow, httpx, etc.) to `dependencies` only as needed during implementation.

**Add `mypy.ini` file to the container directory:**

```ini
[mypy]
explicit_package_bases = True

check_untyped_defs = True
disallow_incomplete_defs = True
disallow_untyped_calls = True
disallow_untyped_decorators = False
disallow_untyped_defs = True
error_summary = True

show_error_context = True
strict_equality = True
strict_optional = True

warn_no_return = True
warn_redundant_casts = True
warn_return_any = True
warn_unreachable = True
warn_unused_configs = True
warn_unused_ignores = True

follow_imports = silent
ignore_missing_imports = True
no_implicit_optional = True
pretty = False

python_version = 3.12
exclude = debug
```

#### Step 6: Commit the Scaffolded Plugin

```bash
cd "$CPA_WORKSPACE_DIR/$plugin_name"
git add -A .
git commit -m "initialize $plugin_name plugin scaffold

Co-Authored-By: Claude <noreply@anthropic.com>"
```

**CRITICAL:** Always use `git add -A .` (with the trailing `.`) to scope changes to the current directory only.

The commit stays local. `/cpa:deploy` pushes it to Canvas Platform.

#### Step 7: Instruct User to Set CPA_PLUGIN_DIR

**STOP and tell the user:**

```
✓ Plugin scaffolded successfully!

The plugin directory is: $CPA_WORKSPACE_DIR/{plugin_name}

To continue with implementation, set CPA_PLUGIN_DIR and restart:

1. /exit
2. Run: export CPA_PLUGIN_DIR=$CPA_WORKSPACE_DIR/{plugin_name}
3. Run: claude
4. Run: /cpa:new-plugin (this will continue to Phase 3: Implementation)

DO NOT PROCEED until the user has set CPA_PLUGIN_DIR and restarted Claude.
```

---

### Phase 3: Implementation or Update (when CPA_PLUGIN_DIR is set)

**This phase runs when the user has already scaffolded the plugin and set CPA_PLUGIN_DIR.**

#### Step 1: Move .cpa-workflow-artifacts

If `.cpa-workflow-artifacts` exists in `CPA_WORKSPACE_DIR`, move it into the plugin directory:

```bash
if [ -d "$CPA_WORKSPACE_DIR/.cpa-workflow-artifacts" ]; then
  mv "$CPA_WORKSPACE_DIR/.cpa-workflow-artifacts" "$CPA_PLUGIN_DIR/"
  echo "Moved .cpa-workflow-artifacts into plugin directory"
fi
```

#### Step 2: Verify Plugin Directory

```bash
cd "$CPA_PLUGIN_DIR"
plugin_name=$(basename "$CPA_PLUGIN_DIR")
echo "Plugin directory: $plugin_name"
```

#### Step 3: Determine Mode

Check if the plugin has already been through the wrap-up process (i.e., is a completed plugin):

```bash
cd "$CPA_PLUGIN_DIR"
if [ -f ".cpa-workflow-artifacts/wrap-up-report.md" ]; then
  echo "PLUGIN_COMPLETED=true"
else
  echo "PLUGIN_COMPLETED=false"
fi
```

**If `PLUGIN_COMPLETED=true`:** The plugin has been through wrap-up — this is an **update**. Proceed directly to **Step 4b**.

**If `PLUGIN_COMPLETED=false`:** Ask the user what they want to do:

```json
{
  "questions": [
    {
      "question": "What would you like to do with this plugin?",
      "header": "Mode",
      "options": [
        {"label": "Continue implementation", "description": "Resume building the plugin from where you left off"},
        {"label": "Update existing plugin", "description": "Make changes to a completed plugin (includes version bump)"}
      ],
      "multiSelect": false
    }
  ]
}
```

**If "Continue implementation":** Proceed to **Step 4a** below.

**If "Update existing plugin":** Proceed to **Step 4b** below.

#### Step 4a: Continue Implementation

This is the standard resume flow. The **plugin-brainstorm** agent handles implementation.

Before starting it, read `.cpa-workflow-artifacts/plugin-spec.md`:

- **There is no spec:** run the Requirements steps in Phase 1 first, with the spec in `$CPA_PLUGIN_DIR/.cpa-workflow-artifacts/`.
- **The spec describes a custom chart summary section and has no `Real-time updates` answer:** ask the real-time question in Phase 1.

Tell the agent: "Implement the approved spec. The plugin is already scaffolded in $CPA_PLUGIN_DIR", and the real-time choice if you asked for it. The agent will:
- Edit the generated protocol handler
- Create Application class if needed
- Generate icon for Applications (mandatory)
- Write tests following the testing skill guidelines
- Return for deployment, which this command starts with `/cpa:deploy`

#### Step 4b: Update Existing Plugin

This flow handles modifying a completed plugin. The **plugin-brainstorm** agent runs in **update mode**, after this command has asked what to change.

1. Read `CANVAS_MANIFEST.json` and the handler files (handlers/, applications/, api/), and summarize to the user:

   > "**Current plugin: {name} v{version}**
   > - Handlers: {list of class paths from manifest}
   > - Effects: {list of effects used in handlers}
   > - Secrets: {list or 'None'}
   > - Description: {description from manifest}"

2. Ask what kind of update this is:

```json
{
  "questions": [
    {
      "question": "What kind of changes are you making?",
      "header": "Change type",
      "options": [
        {"label": "Bug fix", "description": "Fix an issue in existing behavior"},
        {"label": "New feature", "description": "Add new functionality to the plugin"},
        {"label": "Modify behavior", "description": "Change how existing features work"},
        {"label": "Refactor", "description": "Restructure code without changing behavior"}
      ],
      "multiSelect": true
    }
  ]
}
```

3. Ask the user to describe the specific changes they want in their own words.

4. Suggest a version bump from the change type(s), and ask the user to confirm it:
   - **Bug fix** or **Refactor** → suggest **Patch** (0.0.X)
   - **New feature** or **Modify behavior** → suggest **Minor** (0.X.0)
   - If the user mentioned breaking changes → suggest **Major** (X.0.0)
   - With several types, suggest the largest

```json
{
  "questions": [
    {
      "question": "Current version is {current_version}. What type of version bump?",
      "header": "Version bump",
      "options": [
        {"label": "{suggested} (Recommended)", "description": "{description for suggested type}"},
        {"label": "Patch (0.0.X)", "description": "Bug fixes, minor tweaks, no new functionality"},
        {"label": "Minor (0.X.0)", "description": "New features, backward-compatible changes"},
        {"label": "Major (X.0.0)", "description": "Breaking changes, major refactors"}
      ],
      "multiSelect": false
    }
  ]
}
```

   Adjust the options so the recommended one comes first and the remaining options fill the other slots (no duplicates).

5. Tell the agent to run in **update mode**, and pass the change type(s), the user's description, and the bump type. The agent will:
   - Read the existing plugin code and CANVAS_MANIFEST.json
   - Implement the changes using the canvas-sdk skill for reference
   - Run security checks and tests
   - Bump the version in CANVAS_MANIFEST.json
   - Return for deployment, which this command starts with `/cpa:deploy`

## Git Commit Style

Use concise declarative voice for all commit messages:
- "add handler for vitals monitoring"
- "implement authentication for webhook endpoint"
- "fix threshold comparison logic"
- "update tests for edge cases"

Do NOT use: "Added...", "Adding...", "I added...", or similar.

## CPA Workflow

This command is **step 2** in the Canvas Plugin Assistant workflow:

```
/cpa:check-setup      →  Verify environment tools and Canvas Platform sign-in
/cpa:new-plugin       →  Create plugin from requirements  ← YOU ARE HERE
/cpa:deploy           →  Deploy to Canvas instance for UAT
/cpa:coverage         →  Check test coverage (aim for 90%)
/cpa:security-review  →  Comprehensive security audit
/cpa:database-performance-review  →  Database query optimization
/cpa:wrap-up          →  Final checklist before delivery
```

After the user sets CPA_PLUGIN_DIR and restarts, guide them through implementation.
