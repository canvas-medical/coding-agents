# Canvas Plugin Development Assistant

A Claude Code plugin that helps solutions consultants build Canvas Medical plugins through guided dialogue and automated workflows.

## Installation

```shell
# Add the Canvas Medical marketplace
/plugin marketplace add canvas-medical/coding-agents

# Install this plugin
/plugin install cpa@canvas-medical
```

After installation, enable the plugin:

```shell
/plugin
```

Navigate to the **Installed** tab and enable `cpa@canvas-medical`.

Once enabled, commands are available with a namespace prefix (e.g., `/cpa:new-plugin`).

## Quick Start

Run `/cpa:new-plugin` to start a guided brainstorming session that asks clarifying questions and produces a plugin specification for your approval.

## Environment Variables

CPA uses three environment variables to manage workspace context. These must be set before starting Claude.

### Starting a CPA Session

```bash
# Navigate to your workspace directory first
cd /path/to/your/workspace

# Start Claude with CPA environment
export CPA_RUNNING=1 && export CPA_WORKSPACE_DIR=$(pwd) && claude
```

To work on an existing plugin:

```bash
export CPA_RUNNING=1 && export CPA_WORKSPACE_DIR=$(pwd) && export CPA_PLUGIN_DIR=$(pwd)/my-plugin && claude
```

### Variable Reference

| Variable              | Required          | Purpose                                                                                                                                             |
|-----------------------|-------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------|
| `CPA_RUNNING`         | Always            | Set to `1` to enable CPA. Commands refuse to run without it.                                                                                        |
| `CPA_WORKSPACE_DIR`   | Always            | Root workspace directory. Used for storing workflow artifacts in `.cpa-workflow-artifacts/` before being moved within the created plugin directory. |
| `CPA_PLUGIN_DIR`      | For most commands | Specific plugin directory to work on. Must be a subdirectory of `CPA_WORKSPACE_DIR`.                                                                |
| `CPA_SECRET_FILEPATH` | No                | Override the default plugin secrets file path. See [Plugin Secrets](#plugin-secrets).                                                                |
| `CPA_PLUGIN_GATE`     | No                | `off` (default), `advise` or `block`. See [Plugin Gate](#plugin-gate).                                                                               |

### Plugin Gate

A PreToolUse hook runs `canvas validate` (manifest, static sandbox lint, sandbox handler load) before `git commit` and `canvas deploy` (bare, through `uv run`, or `.venv/bin/canvas`). It does nothing unless `CPA_PLUGIN_GATE` is set. Outside a plugin it does nothing, except that `block` stops a command it cannot read (a heredoc or `$'...'` holding a quote, or `$((` inside double quotes).

- Which plugin: for a commit, every plugin holding a file the commit can record; for a deploy, the plugin it names. A `cd`, `git -C` or `uv run --directory` earlier in the command is followed, so the workspace layout above (`my-plugin/my_plugin/`) is found from the workspace.

- `advise` hands any failure back to Claude as context and lets the call run.
- `block` stops the call and gives Claude the failure to fix. A validate that cannot run (no CLI, a CLI too old to have `validate`, over 120 seconds) also stops it.
- Warnings from a passing `canvas validate` (lint `⚠` lines and `Warning:` blocks such as handlers the manifest never loads) go to Claude as context in either mode and never stop the call.
- Any other `CPA_PLUGIN_GATE` value stops every covered call with a message naming the setting, so a typo is seen at once.
- On `git commit`, and on `git merge`, `rebase`, `cherry-pick`, `am` or `revert` with `--continue` (including `git -C <dir>` and other global options, and behind `env`, `sudo`, `nohup`, `timeout`, `nice` or `stdbuf`), it also reads the lines the commit can record: staged and unstaged changes, since `-a` and `git commit <path>` record unstaged ones, and new files that are not ignored, since `git add new.py && git commit` records them. A git alias for commit, and a commit run through `sh -c`, `eval` or `xargs`, is not seen. The hook reads the files before the command runs, so a change an earlier part of the same command writes (`printf ... >> h.py && git commit -am x`) is not checked. An Anthropic, Slack, Stripe live, GitHub or OpenAI project key, or a new `.env` file, stops the commit in `block` mode. The same key in a `.md` or `.rst` document, a private key or a new `.pem`, `.key`, `.p12` or `.pfx` file (a mutual-TLS client key can only be loaded from a file today), or a random-looking value on a secret-like name outside tests and docs only advises. No message shows more than a vendor prefix.
- It reads the repository with git's filter drivers and fsmonitor switched off, so no repository-configured command runs. A git read that fails stops the commit in `block` mode.
- It runs the project's own `.venv/bin/canvas` (in the plugin folder or the one above it), else `canvas` from `PATH`. A `.venv` that git tracks came with the repository rather than from `uv sync`, so its canvas is never run, and neither is one git cannot vouch for. It never runs `uv`, since the hook runs before the call is approved and `uv` builds environments.
- A plugin is checked only when it sits inside the session's working directory, since checking runs its code before the call is approved. In `block` mode a call on a plugin elsewhere is stopped; in `advise` mode it runs.
- The `deployer` MCP tool is not gated: `canvas deploy` runs the same checks as `canvas validate` before it pushes.
- The hook is stdlib-only and runs under `python3`.

### Command Requirements

Commands validate environment variables at startup using `validate_cpa_environment.py`:

All Python tooling in skills, agents, commands, and scripts must be executed via `uv run ...` (for scripts, use `uv run python <script>.py ...`). Do
not use bare `python` or `pip` in command workflows.

| Command                        | CPA_PLUGIN_DIR Required?                       |
|--------------------------------|------------------------------------------------|
| `:check-setup`                 | No (validates all variables)                   |
| `:new-plugin`                  | Optional (required for Phase 3 implementation) |
| `:coverage`                    | Yes                                            |
| `:security-review`             | Yes                                            |
| `:database-performance-review` | Yes                                            |
| `:deploy`                      | Yes                                            |
| `:wrap-up`                     | Yes                                            |

### Session End

CPA registers no session hooks: it writes nothing on `/exit`. Committing happens in the `:wrap-up` command, where untracked files are reviewed (and
scanned for secrets) and pushing is confirmed with you first.

## What This Assistant Does

### Agents

**plugin-brainstorm** - Transform vague requirements into concrete plugin specifications:

- Asks structured questions using the chip interface
- Maps requirements to Canvas SDK concepts (events, effects, data models)
- Recommends appropriate architecture complexity
- Produces a `plugin-spec.md` for review before implementation

**instance-analyzer** - Understand Canvas instance configuration:

- Reads roles, teams, questionnaires, and note types from Canvas Platform's last sweep of the instance, and each section states when that sweep ran
- Lists installed plugins to identify conflicts or opportunities
- Generates `instance-config-{instance}.md` report
- Tailors findings to your plugin spec if available

**deploy-uat** - Deploy plugins and guide user acceptance testing:

- Pre-deployment validation (manifest, tests)
- Deploy work in progress as a branch to test instances through Canvas Platform
- UAT checklist and results documentation

**reference-finder** - Find reference plugins for a planned build:

- Searches MSF first, then canvas-plugins, canvas-hyperscribe and metriport-third-party through Omniplug (needs the Omniplug MCP server; without it the contract records that no source was reachable)
- Reads the closest matches and records each pattern as adopt, adapt or reject
- Produces `existing-plugins-reference.md`, then maps the patterns to the spec

**reference-reviewer** - Check a build against the reference patterns:

- Reviews the diff since the last reviewed commit against the recorded patterns
- Runs inside `/cpa:deploy`, before the install
- Writes findings to `reference-review.json`

### Skills

- **canvas-sdk**: Complete Canvas SDK documentation (~50k lines)
- **canvas-platform**: Native-feature reference
- **data-access-strategy**: Decide SDK vs FHIR and existing models vs Custom Data — SDK/existing by default, escalate only when needed, with rationale recorded in the spec
- **plugin-patterns**: Architecture patterns and best practices
- **plugin-api-server-security**: Security review for SimpleAPI/WebSocket handlers (when plugin is the server)
- **fhir-api-client-security**: Security review for FHIR API usage (token scopes, patient-scoped tokens)
- **database-performance**: N+1 query detection and Django ORM optimization
- **testing**: Unit test authoring, mocking patterns, and coverage checking
- **icon-generation**: Generate SVG icons and convert to 48x48 PNG for Canvas plugin Applications
- **companion-app-patterns**: UI, data-access, and packaging conventions for provider companion plugins (mobile-oriented modals on the `provider_companion_*` scopes)
- **agent-patterns**: When to build an agent with the Agent Development Kit instead of a handler that calls a model, standard tools first, tool grants and approval, testing with a fake gateway, and agent security review

### Slash Commands

Commands are namespaced with `cpa:` prefix when installed via the marketplace.

| Command                        | Description                                                 |
|--------------------------------|-------------------------------------------------------------|
| `:check-setup`                 | Verify environment tools and Canvas Platform sign-in        |
| `:new-plugin`                  | Start brainstorming a new plugin specification              |
| `:create-icon`                 | Generate SVG icon and convert to 48x48 PNG for Applications |
| `:analyze-instance`            | Analyze Canvas instance configuration from Canvas Platform  |
| `:deploy`                      | Deploy work in progress to a test instance as a branch      |
| `:deploy-lite`                 | Quick-deploy: no version bump, no tests                     |
| `:coverage`                    | Run tests with coverage, offer to improve if below 90%      |
| `:security-review`             | Comprehensive security audit with report                    |
| `:database-performance-review` | Database query optimization review with report              |
| `:wrap-up`                     | Final checklist, then release to Canvas Platform            |
| `:run-evals`                   | Run eval suite to test review command accuracy              |

## Canvas Platform Sign-in

`/cpa:new-plugin`, `/cpa:analyze-instance`, `/cpa:deploy`, `/cpa:deploy-lite` and the `/cpa:wrap-up` release act as the person signed in to Canvas Platform. Sign in once in your own terminal (it opens a browser):

```bash
uv run --with 'canvas>=1.2.0' canvas login
```

- `CANVAS_PLATFORM_TOKEN`: set in CI to deploy without a stored sign-in
- `CANVAS_PLATFORM_URL`: points the CLI at a different Canvas Platform
- `/cpa:check-setup` reports the signed-in person, their organizations with each plugin prefix, and the instances available for deploys

A plugin deploys to Canvas Platform when it is committed to a git repository and its name follows the plugin naming rule (a lowercase letter, then only lowercase letters, digits, and underscores) or is an older name an organization already holds there. `canvas init` names a new plugin `<prefix>__<name>`, with the publishing organization's prefix. `/cpa:new-plugin` creates plugins with `canvas init`: outside any repository the plugin folder becomes its own repository with Canvas Platform as `origin`, and inside an existing repository, such as a monorepo, it stays a folder of that repository.

A plugin inside a larger repository deploys as a snapshot: `/cpa:deploy`, `/cpa:deploy-lite`, and `/cpa:wrap-up` run `canvas deploy --snapshot` (canvas 1.2.0 or newer), which pushes the package folder as committed at HEAD to the branch it deploys (the work branch for `/cpa:deploy` and `/cpa:deploy-lite`, `main` for the `/cpa:wrap-up` release) and leaves the repository's remotes alone. It refuses uncommitted changes in the package, submodules, symbolic links, Git LFS or git-crypt files, a checkout that lacks changes that branch was last deployed from (`main`'s, for a branch Canvas Platform does not have yet), and, outside a terminal, files changed on Canvas Platform that it would replace. The `deployer` tool reports each refusal on its `Status:` line (`snapshot_uncommitted`, `snapshot_unsupported`, `snapshot_rollback`, `snapshot_replaces_platform`), and the last one is handed to the person's terminal. For CI from a monorepo with a service account and `CANVAS_PLATFORM_TOKEN`, see [Working with a monorepo](https://docs.canvasmedical.com/guides/working-with-a-monorepo/).

A plugin whose name breaks that rule, and that no organization holds on Canvas Platform, needs one of:

- Rename the package folder, the manifest `name`, and every import to `<prefix>__<name>`, and commit it to a git repository
- Run `/cpa:new-plugin`, which confirms the publishing organization, and move the code into the plugin it creates

### Test instances, releases, and logs

- **Work in progress**: `/cpa:deploy` and `/cpa:deploy-lite` run `canvas deploy --branch <name>`, which pushes HEAD to a branch of the plugin on Canvas Platform and deploys it. Canvas Platform accepts a branch only on test instances, so these commands offer only instances reported with `test_instance=true`. A Deploy manager or Organization admin designates a test instance on its Plugin management tab. The default branch name is the current git branch; on `main` or a detached HEAD, the command asks for a work branch name. Once per conversation, the command asks which organization publishes the plugin, or confirms the one the manifest names, and records it as `publisher`. It skips the question for an older name outside the plugin naming rule, such as `lab-orders`, which stays with the organization that already holds it unless the manifest names another.
- **Release**: `main` on Canvas Platform is a release, published only by `/cpa:wrap-up`. It asks the same publisher question first. After confirmation, it calls the `deployer` tool with no branch, which pushes to `main` and deploys it to the instance you choose, and asks again before a `production=true` instance. Passing `version` to the `deployer` installs an already released version on another instance without pushing, and sets its variables only when the working-tree manifest is that version. Where the `deployer` is unavailable (Studio), wrap-up skips the release and Studio's Publish button releases instead.
- **Logs**: `canvas logs --host <instance>` signs in through Canvas Platform, which issues a log token to a person with the Plugin developer or Deploy manager role on the instance (`logs=true`). Without that role, deploys run without logs and ask you to test in Canvas.
- **Instance flags**: `platform_session.py instances` prints `<slug> test_instance=<true|false> production=<true|false> logs=<true|false>` per instance. `production=true` also covers an instance staged Production, because Canvas Platform's own unsafe-instance rule counts both. A Canvas Platform that omits `test_instance` or `production` makes the script exit with an error.

### Plugin Secrets

Plugins that declare `variables` in `CANVAS_MANIFEST.json` need values for each instance. CPA reads these values from a per-instance JSON file and
passes them to `canvas config set` after each successful deploy, except a released version that differs from the working-tree manifest, whose variables the user sets with `canvas config set`. Secret values are never exposed to Claude Code.

**Default location:**

```
~/.canvas/plugin-secrets/{instance slug}.json
```

**File format** (keyed by the manifest `name`, which carries the organization prefix):

```json
{
  "acme__my_plugin": {
    "API_KEY": "sk-...",
    "WEBHOOK_SECRET": "abc..."
  },
  "acme__other_plugin": {
    "TOKEN": "xyz..."
  }
}
```

A file keyed by an unprefixed name needs its key renamed to `<prefix>__<name>`.

On each deployment that sets variables, CPA automatically syncs the file with the variables declared in `CANVAS_MANIFEST.json` (the modern `variables` array; the deprecated `secrets` array is still read as a fallback): missing entries are added with empty values and stale entries are removed. Fill in the values before deploying.

**Custom file path:**

Set `CPA_SECRET_FILEPATH` to override the default location:

```bash
export CPA_SECRET_FILEPATH=/path/to/my-secrets.json
```

When set, this single file is used for all instances (the instance name is ignored for file resolution). This is useful for CI/CD pipelines or shared
secret stores.

If a secret value is empty or missing at deploy time, CPA skips it and shows a warning. The deploy still proceeds, and the warning is informational.

### Custom Data Consent

When a plugin's `custom_data` reads or writes a namespace that another plugin created on the instance, the deployment waits for the instance organization's consent. The CLI asks for consent at a terminal only, so CPA shows each request (plugin, access, namespace, instances) and gives you the `canvas deploy` command to run in your own terminal. Approval is per plugin, namespace, and instance, and one denial cancels the deployment.

### Evals Setup

To run `:run-evals`, set the `EVALS_ANTHROPIC_API_KEY` environment variable:

```bash
export EVALS_ANTHROPIC_API_KEY=sk-ant-...
```

This key is used by the comparison script to evaluate whether review commands correctly detected expected issues.

## Workflow

```
:check-setup      →  Verify environment tools and Canvas Platform sign-in
:new-plugin       →  Create plugin from requirements
:deploy           →  Deploy to Canvas instance for UAT
:coverage                    →  Check test coverage (aim for 90%)
:security-review             →  Comprehensive security audit
:database-performance-review →  Database query optimization
:wrap-up                     →  Final checklist before delivery
```

1. **Check Setup** (`:check-setup`)
    - Verify git, uv, unbuffer, and the Canvas CLI are installed and you are signed in to Canvas Platform

2. **Describe the Problem** (`:new-plugin`)
    - Tell Claude what the customer needs
    - Answer clarifying questions about users, triggers, and outcomes
    - Review and approve the plugin specification
    - Plugin is scaffolded, implemented, and tested

3. **Deploy and Test** (`:deploy`)
    - Deploy the work as a branch to a test instance
    - Perform user acceptance testing

4. **Quality Checks** (`:coverage`, `:security-review`, `:database-performance-review`)
    - Verify test coverage meets 90% threshold
    - Run a comprehensive security audit
    - Run a database performance audit

5. **Wrap Up** (`:wrap-up`)
    - Final checklist: security, DB performance, coverage, README
    - Interactive commit: stages tracked changes only, reviews/secret-scans any untracked files before including them, and confirms before pushing
    - Release: after confirmation, publishes the committed plugin to `main` on Canvas Platform and deploys it to an instance

## Icon Generation

Canvas Medical plugin Applications require a 48x48 PNG icon. The `:create-icon` command generates SVG icons and automatically converts them to the
required format.

**When icons are needed:**

- Any plugin with an `Application` component (interactive UI panels)
- Icons are automatically generated during `:new-plugin` workflow for Application plugins
- Icons are verified during `:wrap-up` checklist

**Manual icon generation:**

```bash
# In a plugin directory
/cpa:create-icon "medical chart with checkmark"

# Or just ask Claude to create an icon
"I need an icon for a patient scheduling application"
```

**Icon requirements:**

- 48x48 PNG format (automatically generated)
- Saved to `{plugin_name}/assets/` directory
- Referenced in CANVAS_MANIFEST.json as `"icon": "assets/icon-name.png"`
- Professional, healthcare-appropriate design

The command generates both SVG (vector) and PNG (48x48) versions, storing them in the plugin's `assets/` directory and updating the manifest
automatically.

## Plugin Complexity Guide

| Complexity | Files | When to Use                                |
|------------|-------|--------------------------------------------|
| Simple     | 1-2   | Single event → single effect (most common) |
| Medium     | 8-15  | Multiple handlers, API endpoints           |
| Complex    | 15+   | Interactive UI, LLM integration            |

~75% of real-world plugins are simple implementations.

## Files Included

```
.claude/
├── settings.json              # Permission configuration
├── commands/
│   ├── check-setup.md         # :check-setup
│   ├── new-plugin.md          # :new-plugin
│   ├── create-icon.md         # :create-icon
│   ├── analyze-instance.md    # :analyze-instance
│   ├── deploy.md              # :deploy
│   ├── deploy-lite.md         # :deploy-lite
│   ├── coverage.md            # :coverage
│   ├── security-review.md     # :security-review
│   ├── database-performance-review.md # :database-performance-review
│   ├── wrap-up.md             # :wrap-up
│   └── run-evals.md           # :run-evals
├── evals/
│   ├── case_001/              # Eval cases (non-descriptive names for blind testing)
│   ├── case_002/
│   ├── case_003/
│   └── case_index.md          # Case descriptions (CPA denied access)
├── skills/
│   ├── canvas-sdk/            # SDK documentation
│   ├── canvas-platform/       # Native-feature reference
│   ├── plugin-patterns/       # Architecture patterns
│   ├── icon-generation/       # SVG icon generation and PNG conversion
│   ├── plugin-api-server-security/  # SimpleAPI/WebSocket auth
│   ├── fhir-api-client-security/    # FHIR API token security
│   ├── database-performance/  # N+1 query detection
│   ├── testing/               # Test authoring & coverage
│   ├── companion-app-patterns/ # Provider companion (mobile) plugin conventions
│   └── agent-patterns/        # Agent Development Kit agents
├── agents/
│   ├── plugin-brainstorm.md   # Requirements gathering
│   ├── instance-analyzer.md   # Instance configuration analysis
│   ├── deploy-uat.md          # Deployment and testing
│   ├── reference-finder.md    # Reference plugin search and pattern contract
│   └── reference-reviewer.md  # Build review against reference patterns
├── hooks/
│   └── hooks.json             # PreToolUse plugin gate (off unless CPA_PLUGIN_GATE is set)
└── scripts/
    ├── convert_svg_to_png.py      # SVG to 48x48 PNG conversion
    ├── compare_review_results.py  # Eval comparison using Anthropic API
    ├── get_plugin_dir.py          # Workspace directory resolution
    ├── plugin_gate.py             # `canvas validate` before commit or deploy
    └── verify_plugin_structure.py # Check the plugin structure

```

## Workflow Artifacts

Commands and agents write their working files to `.cpa-workflow-artifacts/` in the workspace directory. Every file is scratch space for the session
that produced it, kept out of git via the plugin repo's `.gitignore`. Each report has a fixed name, so a re-run replaces the previous one instead of
piling up.

**Artifacts saved:**
| File | Purpose | Read by |
|------|---------|---------|
| `plugin-spec.md` | Plugin requirements and architecture decisions | `:new-plugin`, deploy-uat, instance-analyze, reference-finder |
| `existing-plugins-reference.md` | Reference plugins and the patterns the build adopts, adapts or rejects (written by reference-finder) | plugin-brainstorm, reference-reviewer |
| `reference-review.json` | Pre-deploy review findings and their dispositions (written by reference-reviewer, dispositions set by the builder) | `:deploy` |
| `wrap-up-report.md` | Wrap-up checklist results | `:new-plugin` (marks the plugin as shipped) |
| `security-review.md` | Security audit findings and recommendations | You |
| `db-performance-review.md` | Database query optimization findings | You |
| `coverage-report.md` | Test coverage report | You |
| `instance-config-{instance}.md` | Instance configuration analysis | deploy-uat, you |
| `eval-results-{timestamp}.md` | Eval suite results | You |
| `{case_name}-security-review.md` | Per-case security review (evals) | `compare_review_results.py` |
| `{case_name}-database-review.md` | Per-case database review (evals) | `compare_review_results.py` |

Delete the directory whenever you want: nothing outside the session that wrote a file depends on it.

## Evals

CPA includes an eval framework to verify that `:security-review` and `:database-performance-review` commands correctly detect known issues.

**Blind evaluation:** Eval case names are intentionally non-descriptive (`case_001`, `case_002`, etc.) to avoid biasing reviews. CPA is denied read
access to `expected.json` and `case_index.md`.

**Running evals:**

```bash
# Set API key first
export EVALS_ANTHROPIC_API_KEY=sk-ant-...

# Run :run-evals command in Claude Code
```

**Adding new evals:**
See `evals/README.md` for instructions. Use `case_index.md` (human-readable only) to track what each case tests.

## Tests

CPA includes a comprehensive test suite for the scripts in `scripts/`. Tests are located in `tests/canvas-plugin-assistant/scripts/` at the repository
root.

### Running Tests

```bash
# Compact view
uv run pytest tests/canvas-plugin-assistant/scripts/ -q

# Compact view + coverage of one module
uv run pytest tests/canvas-plugin-assistant/scripts/ --cov=mcp_canvas_deployer --cov-report=term-missing -q

# Standard view + coverage of one module
uv run pytest tests/canvas-plugin-assistant/scripts/ --cov=mcp_canvas_deployer --cov-report=term-missing
```

### Tested Modules

| Module                        | Description                         |
|-------------------------------|-------------------------------------|
| `compare_review_results.py`   | Eval comparison using Anthropic API         |
| `constants.py`                | CPA environment variable constants          |
| `convert_svg_to_png.py`       | SVG to 48x48 PNG conversion                 |
| `get_plugin_dir.py`           | Plugin directory resolution                 |
| `mcp_canvas_deployer.py`      | MCP server for plugin deploy and variables  |
| `platform_session.py`         | Canvas Platform sign-in, instance flags, setup records and plugins |
| `secret_requester.py`         | Plugin secret retrieval from local files    |
| `validate_cpa_environment.py` | Environment variable validation             |
| `verify_plugin_structure.py`  | Plugin structure verification               |

### Test Guidelines

Tests follow strict pytest guidelines with 100% coverage target:

- Use `pytest.mark.parametrize` for multiple scenarios
- Use `capsys` fixture for capturing print output
- Verify all mocks with `mock_calls` property
- Follow naming convention: `test_<method>__<case>`
