---
name: check-setup
description: Verify the development environment has all required tools and configuration before starting plugin development.
---

# Check Setup

Verify the development environment has all required tools and configuration before starting plugin development.

## Instructions

### CRITICAL: Check `.claude/settings.local.json` FIRST

**This is a mandatory first check. If it fails, do not proceed with any other checks.**

```bash
ls -la .claude/settings.local.json
```

**If the file exists:**
- Report ".claude/settings.local.json exists ✓"
- Continue to the environment variable checks below

**If the file does NOT exist:**
- Report the error and STOP immediately:
  ```
  ERROR: .claude/settings.local.json not found in current directory.

  To set up the Canvas Plugin Assistant configuration:

  1. /exit
  2. Run: 
  mkdir -p .claude
  export CC_PLUGIN_ROOT=${CLAUDE_PLUGIN_ROOT}
  cp ${CC_PLUGIN_ROOT}/.claude/settings.json .claude/settings.local.json
  claude
  3. Then run /cpa:check-setup again

  Cannot proceed with setup checks until this file exists.
  ```
- **DO NOT run any of the checks below**
- **DO NOT continue**
- **STOP HERE**

---

## Environment Variable Checks

**Only run these checks if `.claude/settings.local.json` exists.**

### 2. Check CPA_RUNNING Environment Variable

```bash
echo "${CPA_RUNNING:-<unset>}"
```

- **If unset or "1"**: Report "CPA is on" and continue. Unset means on.
- **If anything else**: Report "CPA_RUNNING=[value] switches CPA commands off. Unset it, or set it to 1, to use CPA."

### 3. Check the Workspace and Plugin Folders

```bash
uv run python "${CLAUDE_PLUGIN_ROOT}/scripts/validate_cpa_environment.py" --plugin-dir-optional
```

The script uses `CPA_WORKSPACE_DIR` and `CPA_PLUGIN_DIR` when they are set, and otherwise infers them from the working directory: the plugin is the nearest folder at or above it that holds `<package>/CANVAS_MANIFEST.json`, and the workspace is the folder above the plugin (or the working directory when there is no plugin).

- **If it exits 0**: Report its `CPA_WORKSPACE_DIR=` and `CPA_PLUGIN_DIR=` lines, and say which were inferred. An empty `CPA_PLUGIN_DIR` means ready for a new plugin. Nothing needs to be exported and Claude does not need a restart.
- **If it exits 1**: Report the error it printed.

To work on a different plugin, run CPA commands from inside that plugin's folder, or export `CPA_PLUGIN_DIR` before starting Claude.

### 4. Check for `git`

```bash
which git
```

- **If found**: Report "git is installed" and continue
- **If not found**: Report the issue:
  ```
  git is required. Install it from https://git-scm.com/downloads
  ```
  Then ask user to install it and re-run `/cpa:check-setup` after.

### 5. Check for `uv`

```bash
which uv
```

- **If found**: Report "uv is installed" and continue
- **If not found**: Report the issue and provide the installation command:
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```
  Then ask user to run the command and re-run `/cpa:check-setup` after.

### 6. Check for `unbuffer`

```bash
which unbuffer
```

- **If found**: Report "unbuffer is installed" and continue
- **If not found**: Report the issue and provide the installation command:
  ```bash
  brew install expect
  ```
  (unbuffer is part of the expect package)
  Then ask user to run the command and re-run `/cpa:check-setup` after.

### 7. Check for Canvas CLI

```bash
uv run --with 'canvas>=1.2.0' canvas --version
```

`canvas` 1.2.0 or later is needed for `canvas deploy` with `--branch` and `--snapshot`, and for `canvas logs` through Canvas Platform (`log_token_source`, canvas-plugins `canvas_cli/apps/logs/logs.py:113-153` at 1.13.0).

- **If works**: Report the Canvas CLI version
- **If fails**: Note that Canvas CLI will be installed when creating a plugin (it's a dependency)

### 8. Check Canvas Platform sign-in

```bash
uv run --with 'canvas>=1.2.0' python "${CLAUDE_PLUGIN_ROOT}/scripts/platform_session.py" whoami
uv run --with 'canvas>=1.2.0' python "${CLAUDE_PLUGIN_ROOT}/scripts/platform_session.py" publishers
```

- **If `whoami` passes**: Report the Platform host and email from its "Signed in to <url> as <email>" line, each publishing organization with its plugin prefix, and the instances you can deploy to
  - **If `publishers` exits non-zero while `whoami` passes (signed in, no publishing organization)**: This is a blocking issue for creating plugins, because `/cpa:new-plugin` stops without a publishing organization. Report it in the failures summary (step 11) and not as "Environment ready!", and tell the user an organization admin must grant the Plugin developer role. `/cpa:deploy` and `/cpa:deploy-lite` push plugin code on every deploy, so they need the same role
- **If it fails**: Show its message and ask the user to run this in their own terminal (it opens a browser to sign in), then re-run `/cpa:check-setup`. Do not run `canvas login` yourself:
  ```bash
  uv run --with 'canvas>=1.2.0' canvas login
  ```

### 9. Check Canvas Platform instances (optional)

```bash
uv run --with 'canvas>=1.2.0' python "${CLAUDE_PLUGIN_ROOT}/scripts/platform_session.py" instances
```

Each line is `<slug> test_instance=<true|false> production=<true|false> logs=<true|false>`. `/cpa:deploy` and `/cpa:deploy-lite` deploy work in progress only to test instances, and stream logs only for an instance with `logs=true` (the Plugin developer or Deploy manager role on it).

- **If it prints lines**: Report "test instances: [slugs with `test_instance=true`]" and "logs available for: [slugs with `logs=true`]".
- **If no line has `test_instance=true`**: Report a note only: a Deploy manager or Organization admin designates a test instance on the instance's Plugin management tab in Canvas Platform. This is not a failure.
- **If it exits non-zero**: Report a note only, with its message. This is not a failure.

### 10. Check Claude Model

Identify which Claude model you are currently running (you know this from your system context).

- **If you are Opus**: Report "Model: Opus (Recommended)"
- **If you are Sonnet or Haiku**: Report your current model and recommend switching to Opus:
  ```
  Model: [your current model name]

  ⚠️  Recommendation: Switch to Opus for optimal plugin development.

  Opus provides the best reasoning and code quality for complex plugin development.
  To switch, use the /model command or update your .claude/settings.json file to set "model": "opus".
  ```

### 11. Report Results

If all checks pass, report:

```
✓ Environment ready!

  .claude/settings.local.json: exists
  CPA_RUNNING: 1
  CPA_WORKSPACE_DIR: [value]
  CPA_PLUGIN_DIR: [value or "empty (ready for new plugin)"]
  git: installed
  uv: installed
  unbuffer: installed
  Canvas CLI: [version or "will be installed with plugin"]
  Canvas Platform: signed in to [Platform host] as [email], publishing as [org slug(s)], deployable instances: [slugs or "none"]
  Test instances: [slugs, or "none designated (optional)"]; logs available for: [slugs, or "none (optional)"]
  model: [current model] [with recommendation if not opus]

You're ready to start building Canvas plugins.

Next step:
- To create a new plugin: Run /cpa:new-plugin from your workspace folder (outside any plugin) while signed in to Canvas Platform
- To work on an existing plugin: Run CPA commands from inside the plugin's folder
```

If any checks fail, including a signed-in person with no publishing organization, summarize what needs to be fixed before proceeding and provide clear instructions. Do not print "Environment ready!" in that case.

## CPA Workflow

This command is the **first step** in the Canvas Plugin Assistant workflow:

```
/cpa:check-setup      →  Verify environment tools  ← YOU ARE HERE
/cpa:new-plugin       →  Create plugin from requirements
/cpa:deploy           →  Deploy to Canvas instance for UAT
/cpa:coverage         →  Check test coverage (aim for 90%)
/cpa:security-review  →  Comprehensive security audit
/cpa:database-performance-review  →  Database query optimization
/cpa:wrap-up          →  Final checklist before delivery
```

After a successful check of the setup, guide the user to the next step in the workflow.
