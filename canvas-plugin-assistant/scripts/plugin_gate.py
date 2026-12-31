#!/usr/bin/env python3
"""PreToolUse gate: run `canvas validate` before a plugin is committed or deployed.

Off unless CPA_PLUGIN_GATE is `advise` (findings go back to Claude, nothing is
stopped) or `block` (a failure stops the tool call, and Claude sees why).
Warnings from a passing validate reach Claude in either mode and never stop anything.
Stdlib only, so the hook never depends on a resolver being healthy.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import stat
import subprocess
import sys
from os import environ
from pathlib import Path

MODE_VARIABLE = "CPA_PLUGIN_GATE"
MODES = ("off", "advise", "block")
MANIFEST = "CANVAS_MANIFEST.json"
# Shapes that were a live credential in every shipped file they appeared in across installed
# plugins, so a commit adding one is stopped in `block` mode. In a Markdown or reST doc they advise.
CERTAIN_SECRETS = {
    "an Anthropic API key": re.compile(r"\bsk-ant-(?:api|admin)\d{2}-[A-Za-z0-9_-]{80,}"),
    "a Slack token": re.compile(r"\bxox[bp]-\d+-\d+-[A-Za-z0-9-]{20,}"),
    "a Stripe live key": re.compile(r"\b[rs]k_live_[0-9A-Za-z]{24,}"),
    "a GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{60,})"),
    "an OpenAI key": re.compile(r"\bsk-proj-[A-Za-z0-9_-]{40,}"),
}
SECRET_ASSIGNMENT = re.compile(
    r"(?i)(?:api_?key|secret|token|passw(?:or)?d|private_key)\w*[\"']?\s*[:=]\s*[\"']([^\"'\s]{20,})[\"']"
)
# Private keys only advise: a plugin using mutual TLS can load its client key only from a file
# today, since `requests` takes a path and the sandbox cannot write one.
PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----")
ENV_FILE = re.compile(r"(?:^|/)\.env(?:\.(?!example$|sample$|template$)[\w.-]+)?$")
KEY_FILE = re.compile(r"(?:^|/)[^/]+\.(?:pem|key|p12|pfx)$")
DOCS = re.compile(r"(?i)\.(?:md|rst)$")
HEX_TOKEN = re.compile(r"[0-9a-f]{32,}")
HUNK_START = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# `<<EOF`, `<<-EOF`, `<< 'EOF'` or `<<"EOF"`: the word whose line ends the heredoc body.
HEREDOC = re.compile(r"<<(?P<dash>-?)[ \t]*(?P<word>(?:[^\s;&|()<>'\"]|'[^']*'|\"[^\"]*\")+)")
# git's global options that take a separate value: `git -C dir commit` is still a commit.
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
SHELL_SEPARATORS = {"&&", "||", ";", "|", "&", "(", ")"}
# One shell operator in a run of punctuation shlex returns as a single token, such as `);` or
# `;(`: a redirection first, so `>&` stays one word, then `case` terminators and `|&`.
SHELL_OPERATOR = re.compile(r"&>>?|[<>]+[&|]?|;;&|;;|;&|\|&|&&|\|\||[;&|()]")
# Operators that end a command the way `;` or `|` does.
SEPARATOR_ALIASES = {";;&": ";", ";;": ";", ";&": ";", "|&": "|"}
# Private-use stand-ins for operator characters that are quoted or escaped, so shlex reads them
# as word characters; SHOW_OPERATORS turns them back once the command is split.
HIDE_OPERATORS = str.maketrans({char: chr(0xE000 + offset) for offset, char in enumerate("();<>|&")})
SHOW_OPERATORS = {ord(stand_in): chr(code) for code, stand_in in HIDE_OPERATORS.items()}
# `uv run` options that take a separate value: `uv run --directory work canvas deploy p`.
UV_RUN_VALUE_OPTIONS = {"--directory", "--project", "--with", "--python", "--package", "--env-file", "--extra", "--group"}
# `canvas deploy` options that take a separate value, so their value is not the plugin path.
CANVAS_VALUE_OPTIONS = {"--host", "--secret", "--variable", "--instance", "--ref", "--branch", "--plugin"}
# Words that run the command after them: `env git commit`, `if git commit; then`.
COMMAND_PREFIXES = {
    "env", "command", "builtin", "noglob", "time", "nohup", "exec", "!", "{", "$",
    "then", "do", "else", "if", "while", "until",
}
# Words that run the command after their options, with the options that take a value.
# `timeout` also takes a duration before the command.
WRAPPER_VALUE_OPTIONS = {
    "timeout": {"-k", "-s", "--kill-after", "--signal"},
    "nice": {"-n", "--adjustment"},
    "stdbuf": {"-i", "-o", "-e"},
    "sudo": {
        "-u", "-g", "-C", "-h", "-p", "-r", "-t", "-T", "-U", "--user", "--group", "--close-from",
        "--host", "--prompt", "--role", "--type", "--command-timeout", "--other-user",
    },
}
# sudo options that take no value and leave the command in the same directory. Any other form (a
# cluster such as `-nu me`, a shortened long option, `--chdir`, `--chroot`, a login shell) hides
# which command runs or where.
SUDO_FLAGS = {
    "--", "-A", "-B", "-b", "-E", "-H", "-k", "-n", "-P", "-S", "--askpass", "--background", "--bell",
    "--non-interactive", "--preserve-env", "--preserve-groups", "--reset-timestamp", "--set-home", "--stdin",
}
# git subcommands whose `--continue` commits whatever is staged.
RECORDS_ON_CONTINUE = {"merge", "rebase", "cherry-pick", "am", "revert"}
# How `canvas validate` prints a lint warning: "  ⚠ handlers/h.py:1  [code]  message".
# The two-space separators anchor it, since a file name can hold a space.
WARNING_LINE = re.compile(r"^[ \t]*(⚠ .+?  \[[\w-]+\]  .*)$", re.MULTILINE)
VALIDATE_TIMEOUT_SECONDS = 120
MAX_SCAN_BYTES = 1_000_000
OUTPUT_LIMIT = 3500


def find_plugin_dir(start: Path) -> Path | None:
    """The plugin package at or above ``start``, else the only one directly inside it."""
    for directory in (start, *start.parents):
        if (directory / MANIFEST).is_file():
            return directory
    if not start.is_dir():
        return None
    children = [child for child in start.iterdir() if (child / MANIFEST).is_file()]
    return children[0] if len(children) == 1 else None


class OutsideSession(Exception):
    """A target the gate will not check: checking runs code, and the hook runs before the call
    is approved, so only plugins inside the session's working directory are."""

    reason = "it checks only plugins inside the session's working directory, so it stopped this call. Run it on a plugin from there."


class UnclearTarget(OutsideSession):
    """A command whose directory or plugin depends on shell expansion (`cd ~`, `$DIR`, `pushd`)."""

    reason = "it could not tell which plugin this command acts on, so it stopped it. Use a plain relative path, without `~`, variables, `cd -` or `pushd`."


class UnreadableCommand(UnclearTarget):
    """A command whose quoting shlex cannot close, such as a heredoc body holding an apostrophe."""

    reason = "it could not read this command's quoting (a heredoc or `$'...'` holding a quote, or `$((` inside double quotes), so it stopped it. Write files with the Write tool, and run the git, canvas or uv command as a command of its own."


def inside(path: Path, cwd: Path) -> Path:
    """``path`` resolved, or OutsideSession when it is not within ``cwd``."""
    resolved = path.resolve()
    if resolved != cwd and cwd not in resolved.parents:
        raise OutsideSession
    return resolved


class GitFailed(Exception):
    """A git read exited nonzero, so the gate cannot see what the commit records."""


def git(repo: Path, *args: str) -> str:
    """Run git in ``repo`` and return its stdout, with unquoted paths and no fsmonitor command
    or filter driver, since the hook runs before the call is approved. Raises GitFailed."""
    base = ["git", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", "-C", str(repo)]
    drivers = subprocess.run(
        base + ["config", "--get-regexp", r"^filter\."],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout
    no_filters: list[str] = []
    for driver in sorted({line.split(" ", 1)[0].rsplit(".", 1)[0] for line in drivers.splitlines()}):
        # An empty command makes git skip the driver; `required` would make it fail instead.
        no_filters += ["-c", f"{driver}.clean=", "-c", f"{driver}.process=", "-c", f"{driver}.required=false"]
    result = subprocess.run(
        base + no_filters + list(args),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise GitFailed(f"`git {args[0]}` exited {result.returncode}: {result.stderr.strip()[-300:]}")
    return result.stdout


def repo_root(repo: Path) -> Path | None:
    """The top of the repository holding ``repo``, or None outside one."""
    try:
        return Path(git(repo, "rev-parse", "--show-toplevel").strip())
    except GitFailed:
        return None


def names(root: Path, *args: str) -> list[str]:
    """File names a git listing prints with `-z`, so no name is quoted or split on a newline."""
    return [name for name in git(root, *args, "-z").split("\0") if name]


def untracked_files(root: Path) -> list[str]:
    """New, non-ignored files, relative to ``root``. The hook runs before the command, so
    `git add new.py && git commit` commits a file that is still untracked here."""
    return names(root, "ls-files", "--others", "--exclude-standard")


def commit_plugins(repo: Path) -> list[Path]:
    """Every plugin holding a file the commit can record (staged, unstaged or new)."""
    root = repo_root(repo)
    if root is None:
        return []
    changed = set(untracked_files(root))
    for staged in (["--cached"], []):
        changed.update(names(root, "diff", "--name-only", "--no-renames", *staged))
    plugins: set[Path] = set()
    for name in changed:
        # Path("a/b/h.py").parents is a/b, a, "." — the folders inside the repo, nearest first.
        owner = next((root / folder for folder in Path(name).parents if (root / folder / MANIFEST).is_file()), None)
        if owner is not None:
            plugins.add(owner)
    return sorted(plugins)


def target_dirs(payload: dict, action: tuple[str, str | None]) -> list[Path]:
    """The plugins the gated call acts on (none when it acts on no plugin)."""
    cwd = Path(payload.get("cwd") or ".").resolve()
    kind, detail = action
    if kind == "commit":
        repo = inside(cwd / detail, cwd) if detail else cwd
        return [inside(plugin, cwd) for plugin in commit_plugins(repo)]
    elif detail:
        # A named target is that plugin or the one directly inside it, never an enclosing plugin
        # the walk up from `find_plugin_dir` would reach.
        named = inside(cwd / detail, cwd)
        if (named / MANIFEST).is_file():
            return [named]
        children = [child for child in named.iterdir() if (child / MANIFEST).is_file()] if named.is_dir() else []
        if len(children) != 1:
            # Missing at hook time (made earlier in the same command) or not a plugin: the CLI
            # uploads whatever is there when it runs, so the gate does not wave it through.
            raise UnclearTarget
        return children
    plugin = find_plugin_dir(cwd)
    return [plugin] if plugin else []


def validate_warnings(stdout: str) -> list[str]:
    """The warnings a passing `canvas validate` printed: each `⚠` lint line, and each
    `Warning:` block (such as handlers the manifest never loads) with its `  - ` items."""
    warnings: list[str] = []
    in_block = False
    for line in stdout.splitlines():
        if in_block and line.startswith("  - "):
            warnings[-1] += f"\n{line}"
            continue
        in_block = line.startswith("Warning:")
        if in_block:
            warnings.append(line)
        elif WARNING_LINE.match(line):
            warnings.append(line.strip())
    return warnings


def canvas_executable(plugin_dir: Path) -> str | None:
    """The project's own `.venv` canvas (CPA's scaffold puts it beside or above the plugin),
    else `canvas` from PATH (Studio's image). Never `uv run`, which builds environments.
    """
    for directory in (plugin_dir, plugin_dir.parent):
        venv = directory / ".venv"
        candidate = venv / "bin" / "canvas"
        if (
            candidate.is_file()
            and candidate.resolve().is_relative_to(venv.resolve())
            and not venv_is_tracked(directory)
        ):
            return str(candidate)
    return shutil.which("canvas")


def repository_root(directory: Path) -> Path | None:
    """The nearest folder at or above `directory` holding a `.git`. Git refuses to track a
    `.git` path in any spelling, so a clone cannot plant one, unlike a bare-repository layout
    (`HEAD`, `objects/`, `refs/`) that git's own discovery would accept.
    """
    resolved = directory.resolve()
    for folder in (resolved, *resolved.parents):
        if (folder / ".git").exists():
            return folder
    return None


def venv_is_tracked(directory: Path) -> bool:
    """Whether `directory/.venv` may have arrived with the repository rather than from `uv sync`
    (which git ignores). The gate runs before the tool call is approved, so such a `.venv` is
    never executed. True when git tracks any path the filesystem resolves to `.venv` (a
    case-insensitive filesystem opens `.VENV` as `.venv`), and whenever git cannot answer inside
    a repository. Outside any repository nothing was cloned, so it is False.
    """
    root = repository_root(directory)
    if root is None:
        return False
    try:
        result = subprocess.run(
            [
                "git",
                f"--git-dir={root / '.git'}",
                f"--work-tree={root}",
                "-c",
                "core.fsmonitor=false",
                "-C",
                str(directory.resolve()),
                "ls-files",
                "-z",
            ],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):  # the hook runs on any python3, not only 3.14
        return True
    if result.returncode != 0:
        return True
    venv = directory / ".venv"
    names = {path.split("/", 1)[0] for path in result.stdout.split("\0") if path}
    return any((directory / name).exists() and (directory / name).samefile(venv) for name in names)


def run_validate(plugin_dir: Path) -> tuple[str | None, list[str]]:
    """What the agent must fix (None when `canvas validate` passes), and the warnings it printed."""
    executable = canvas_executable(plugin_dir)
    if executable is None:
        return (
            "`canvas validate` could not start: no `canvas` in the project's `.venv` or on PATH. Run `uv sync`.",
            [],
        )
    try:
        result = subprocess.run(
            [executable, "validate", str(plugin_dir)],
            cwd=plugin_dir,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=VALIDATE_TIMEOUT_SECONDS,
            check=False,
        )
    except OSError as error:
        return f"`canvas validate` could not start ({error}).", []
    except subprocess.TimeoutExpired:
        return f"`canvas validate` did not finish within {VALIDATE_TIMEOUT_SECONDS} seconds.", []
    if result.returncode == 0:
        return None, validate_warnings(result.stdout)
    output = "\n".join(t for t in (result.stdout.strip(), result.stderr.strip()) if t)
    if "No such command 'validate'" in output:
        return (
            "`canvas validate` could not run: this canvas CLI predates it. Upgrade the `canvas` package.",
            [],
        )
    problem = "`canvas validate` reported errors the Canvas plugin runner will reject:\n\n" + (
        output[-OUTPUT_LIMIT:] or "(no output)"
    )
    return problem, []


def mask(value: str) -> str:
    """Enough of a value to find it, never enough to use it."""
    return f"`{value[:4]}…` ({len(value)} characters)"


def looks_random(value: str) -> bool:
    """A value with lower, upper and digit characters, or a long lowercase hex run (a
    Twilio-style token), and not a URL: unlike a CONSTANT_NAME or a link."""
    if value.startswith(("http://", "https://")):
        return False
    return bool(HEX_TOKEN.fullmatch(value)) or (
        any(c.islower() for c in value) and any(c.isupper() for c in value) and any(c.isdigit() for c in value)
    )


def is_example(path: str) -> bool:
    """A doc or a test file, where a secret-like value is usually a sample, as `canvas validate` treats it."""
    return bool(DOCS.search(path)) or bool({"test", "tests"} & set(Path(path).parts))


def scan_diff(diff: str) -> tuple[list[str], list[str]]:
    """Credentials on the added lines of a `-U0` diff: (certain, possible), each `path:line: what`."""
    certain: list[str] = []
    possible: list[str] = []
    path, line_number, old_left, new_left = "", 0, 0, 0
    # git counts hunk lines by "\n" alone; splitlines() would also split on "\x0c", " " and others.
    for line in diff.split("\n"):
        if old_left == 0 and new_left == 0:
            # Between hunks only: inside one, an added line reading "++ b/x" shows as "+++ b/x".
            hunk = HUNK_START.match(line)
            if hunk:
                old_left = int(hunk.group(1) or 1)
                line_number = int(hunk.group(2))
                new_left = int(hunk.group(3) or 1)
            elif line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else line[4:]
            continue
        if line.startswith("-"):
            old_left -= 1
            continue
        if line.startswith(" "):
            old_left, new_left, line_number = old_left - 1, new_left - 1, line_number + 1
            continue
        if not line.startswith("+"):
            continue
        new_left -= 1
        added, where = line[1:], f"{path}:{line_number}"
        line_number += 1
        has_private_key = bool(PRIVATE_KEY.search(added))
        if has_private_key:
            possible.append(f"{where}: a private key (fine only if it is a mutual-TLS client key)")
        for name, pattern in CERTAIN_SECRETS.items():
            match = pattern.search(added)
            if match:
                found = f"{where}: {name} {mask(match.group(0))}"
                (possible if DOCS.search(path) else certain).append(found)
                break
        else:
            if has_private_key or is_example(path):
                continue
            for match in SECRET_ASSIGNMENT.finditer(added):
                if looks_random(match.group(1)):
                    possible.append(f"{where}: a secret-like value ({len(match.group(1))} characters)")
    return certain, possible


def joined(base: str | None, path: str) -> str:
    """``path`` taken relative to ``base`` (an absolute ``path`` stands alone)."""
    return str(Path(base) / path) if base else path


def joined_all(base: str | None, paths: list[str]) -> str | None:
    """``paths`` applied in turn from ``base``, as chained `-C` or `cd` options are."""
    for path in paths:
        base = joined(base, path)
    return base


def upload_target(arguments: list[str]) -> str | None:
    """The plugin path a `canvas deploy` names: its first positional argument."""
    words = iter(arguments)
    for word in words:
        if word in CANVAS_VALUE_OPTIONS:
            next(words, None)
        elif not word.startswith("-"):
            return word
    return None


def is_literal(word: str) -> bool:
    """Whether ``word`` names a fixed path: the shell expands `~`, `$`, globs and `cd -` into
    paths the gate cannot see."""
    return not (word == "-" or word.startswith("~") or any(c in word for c in "$*?[{"))


def joined_lines(command: str) -> str:
    """``command`` with each line continuation joined and its comments made inert.

    Scans quotes, escapes and comments as the shell does: a backslash inside single quotes or a
    comment is text, and a `#` starts a comment only at the start of an unquoted word. Comment text
    stays as words, which errs toward checking when a `#` is misread; its quotes and backslashes
    become spaces, so they cannot pair with a quote or escape a separator elsewhere. The command in
    a `$(...)` or backtick substitution is read as a subshell of its own at the next separator, and
    a `$_` takes its place in the word it sat in; a heredoc body inside one is dropped as text.
    Raises ValueError for a substitution it cannot follow: one holding `case`, whose patterns end
    in an unmatched `)`, or one or its heredoc never closing.
    """
    out: list[str] = []
    quote = ""
    comment = False
    word_start = True
    # One entry per open substitution: where its text starts in `out`, "`" or a `$(`'s count of
    # unclosed `(`, and the quote to resume once it closes.
    substitutions: list[tuple[int, int | str, str]] = []
    # Closed substitutions' commands, read as commands of their own at the next separator. The word
    # each sat in keeps a `$_` in its place, so the command around it keeps its program and options.
    lifted: list[str] = []
    # (delimiter, leading tabs stripped) for each heredoc whose body starts at the next newline.
    heredocs: list[tuple[str, bool]] = []
    index = 0
    while index < len(command):
        char, pair = command[index], command[index : index + 2]
        if comment and char != "\n":
            out.append(" " if char in "'\"\\" else char)
            index += 1
            continue
        if char == "\n" and heredocs and not quote:
            index = index + 1
            for delimiter, strip_tabs in heredocs:
                index = heredoc_end(command, index, delimiter, strip_tabs)
            heredocs = []
            comment = False
            word_start = True
            out.append(char)
            continue
        if comment:
            comment = False
        elif quote == "'":
            quote = "" if char == "'" else quote
        elif pair == "\\\n":
            index += 2
            continue
        elif char == "\\":
            out.append(pair)
            index += 2
            word_start = False
            continue
        elif quote == '"' and command.startswith("$((", index):
            # Arithmetic, where `<<` is a shift, unless it does not parse as one and bash runs it.
            raise ValueError("a `$((` inside double quotes")
        elif substitutions and (
            (char == ")" and substitutions[-1][1] == 0 and not quote)
            or (char == "`" and substitutions[-1][1] == "`")
        ):
            start, _, quote = substitutions.pop()
            lifted.append("".join(out[start:]))
            del out[start:]
            out.append("$_")
            index += 1
            word_start = False
            continue
        elif (pair == "$(" and not command.startswith("$((", index)) or char == "`":
            opener = "$(" if pair == "$(" else "`"
            substitutions.append((len(out), 0 if opener == "$(" else "`", quote))
            quote = ""
            index += len(opener)
            word_start = True
            continue
        elif lifted and not substitutions and not quote and char in ";&|\n":
            out.append(subshells(lifted) + " ; ")
            lifted = []
            continue
        elif quote == '"':
            quote = "" if char == '"' else quote
        elif char in "'\"":
            quote = char
        elif substitutions and word_start and re.match(r"case\b", command[index:]):
            raise ValueError("a `case` inside a quoted substitution")
        elif substitutions and pair == "<<" and command[index + 2 : index + 3] != "<":
            heredoc = HEREDOC.match(command, index)
            if heredoc is None:
                raise ValueError("a heredoc without a delimiter")
            heredocs.append((re.sub(r"[\"'\\]", "", heredoc["word"]), heredoc["dash"] == "-"))
            out.append("<< heredoc")
            index = heredoc.end()
            word_start = False
            continue
        elif char == "#" and word_start:
            comment = True
        elif substitutions and pair == "((":
            raise ValueError("arithmetic, where `<<` is a shift, inside a quoted substitution")
        elif substitutions and substitutions[-1][1] != "`" and char in "()":
            start, depth, resume = substitutions[-1]
            substitutions[-1] = (start, int(depth) + (1 if char == "(" else -1), resume)
        word_start = not quote and not comment and (char.isspace() or char in ";&|()")
        out.append(char)
        index += 1
    if substitutions or heredocs:
        raise ValueError("a quoted substitution or its heredoc never closes")
    return "".join(out + [subshells(lifted)] if lifted else out)


def subshells(commands: list[str]) -> str:
    """``commands`` as subshells after a separator: a substitution runs in one, so a `cd` in it
    leaves the commands after it with a directory bash_actions does not guess at."""
    return "".join(f" ; ( {command} )" for command in commands)


def heredoc_end(command: str, start: int, delimiter: str, strip_tabs: bool) -> int:
    """Where ``command`` resumes after a heredoc body starting at ``start``: past its delimiter line.
    Raises ValueError when no line ends the body."""
    while True:
        end = command.find("\n", start)
        line = command[start:] if end == -1 else command[start:end]
        body = line.lstrip("\t") if strip_tabs else line
        if body == delimiter:
            return len(command) if end == -1 else end + 1
        if body.startswith(delimiter + ")"):
            # bash also ends a heredoc inside `$(...)` at its delimiter followed by the closing `)`.
            return start + len(line) - len(body) + len(delimiter)
        if end == -1:
            raise ValueError(f"heredoc {delimiter!r} has no closing line")
        start = end + 1


def quoted_operators_hidden(text: str) -> str:
    """``text`` with each operator character inside quotes or after a backslash swapped for a
    stand-in shlex reads as a word character. shlex returns a quoted `;` as the same token as a
    real one, so without this a quoted `"&&"` or `")"` would read as a separator. bash_actions
    refuses text that already holds a stand-in, which would otherwise come back as an operator."""
    out: list[str] = []
    quote = ""
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and quote != "'":
            out.append(char + text[index + 1 : index + 2].translate(HIDE_OPERATORS))
            index += 2
            continue
        if quote and char == quote:
            quote = ""
        elif not quote and char in "'\"":
            quote = char
        out.append(char.translate(HIDE_OPERATORS) if quote else char)
        index += 1
    return "".join(out)


def operators(token: str) -> list[str]:
    """``token`` split into the shell operators it holds when it is all punctuation, since shlex
    joins `);` or `;(` into one token that would otherwise read as a word and hide the command
    after it."""
    if not token or token.strip("();<>|&"):
        return [token]
    return [SEPARATOR_ALIASES.get(part, part) for part in SHELL_OPERATOR.findall(token)]


def bash_actions(command: str) -> list[tuple[str, str | None]]:
    """Every gated action in the command: (`commit`, the directory git runs in) for each
    `git commit`, (`upload`, the named plugin path) for each `canvas deploy`.

    Reads each simple command, skipping `NAME=value` prefixes, wrapper words and git's global
    options, and follows `cd`, `git -C` and `uv run --directory`. Raises UnclearTarget when one of
    those depends on shell expansion. A git alias for commit is not resolved.
    """
    # In the shell a newline or backtick starts a new command and a backslash-newline continues
    # one, which shlex alone does not see. shlex's own comment would run to the end of the whole
    # command, so joined_lines handles comments instead.
    if any(chr(stand_in) in command for stand_in in SHOW_OPERATORS):
        # A stand-in already in the command would come back as an operator. Refused outright: the
        # fallback search below for a commit or deploy can be split by quotes (`g''it commit`).
        raise UnreadableCommand
    try:
        lexer = shlex.shlex(
            # Spaced, so a blank line's two separators do not merge into one `;;` word.
            quoted_operators_hidden(joined_lines(command).replace("\n", " ; ").replace("`", " ; ")),
            posix=True,
            punctuation_chars=True,
        )
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = [operator for token in lexer for operator in operators(token)]
    except ValueError:
        # A quote shlex cannot close (a heredoc body or `$'...'` holding an apostrophe) hides which
        # commands run and where. The shell can build a commit or deploy from pieces no text search
        # sees (`git $'\x63ommit'`), so any such command is refused.
        raise UnreadableCommand from None
    actions: list[tuple[str, str | None]] = []
    words: list[str] = []
    # Where an earlier `cd` in the same command left the shell, relative to the session's cwd.
    # An expanded `cd` makes it unknown, which matters only if a gated action follows.
    base: str | None = None
    base_unknown = False
    # A `cd` in a subshell ends with it, but an unquoted `)` can also end a `case` pattern, so the
    # gate does not pair parens to restore `base`. Instead any `cd` before a `)` makes `base`
    # unknown from there on.
    cds = 0
    for token in tokens + [";"]:
        if token not in SHELL_SEPARATORS:
            words.append(token.translate(SHOW_OPERATORS))
            continue
        while words:
            if words[0] in COMMAND_PREFIXES or words[0] == "" or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
                words.pop(0)
            elif words[0] in WRAPPER_VALUE_OPTIONS:
                wrapper = words.pop(0)
                while words and words[0].startswith("-"):
                    option, equals, _ = words.pop(0).partition("=")
                    takes_value = option in WRAPPER_VALUE_OPTIONS[wrapper]
                    if wrapper == "sudo" and not takes_value and option not in SUDO_FLAGS:
                        if any(Path(word).name in ("git", "canvas") or not is_literal(word) for word in words):
                            raise UnclearTarget
                    if takes_value and not equals and words:
                        words.pop(0)
                    if option == "--":
                        break
                if wrapper == "timeout" and words:
                    words.pop(0)
            else:
                break
        if words[:1] in (["cd"], ["pushd"], ["popd"]):
            cds += 1
        if words[:1] in (["pushd"], ["popd"]) or (words[:1] == ["cd"] and len(words) != 2):
            base_unknown = True
        elif words[:1] == ["cd"]:
            base_unknown = base_unknown or not is_literal(words[1])
            base = joined(base, words[1])
        run_dirs: list[str] = []
        if words[:2] == ["uv", "run"]:
            words = words[2:]
            while words and words[0].startswith("-"):
                option, equals, inline = words.pop(0).partition("=")
                if option in UV_RUN_VALUE_OPTIONS and not equals and words:
                    inline = words.pop(0)
                if option == "--directory" and inline:
                    run_dirs.append(inline)
            # An option the list above lacks leaves its value where the program belongs.
            later = [index for index, word in enumerate(words) if Path(word).name == "canvas"]
            if (
                words
                and Path(words[0]).name != "canvas"
                and any(words[index + 1 : index + 2] == ["deploy"] for index in later)
            ):
                raise UnclearTarget
        program = Path(words[0]).name if words else ""
        if not is_literal(program) and any(
            word in ("deploy", "commit", "--continue") or not is_literal(word) for word in words[1:]
        ):
            # A program the shell expands, such as "$(command -v canvas)", may be canvas or git,
            # and a later word it expands may be its subcommand.
            raise UnclearTarget
        if program == "canvas" and words[1:2] and not is_literal(words[1]):
            # A subcommand the shell expands, such as "$(echo deploy)", may be deploy.
            raise UnclearTarget
        if program == "canvas" and words[1:2] == ["deploy"]:
            target = upload_target(words[2:])
            paths = run_dirs + ([target] if target else [])
            if base_unknown or not all(is_literal(path) for path in paths):
                raise UnclearTarget
            actions.append(("upload", joined_all(base, paths)))
        if program == "git":
            rest = iter(words[1:])
            git_dirs: list[str] = []
            for word in rest:
                if word in GIT_VALUE_OPTIONS:
                    value = next(rest, None)
                    if word == "-C" and value:
                        git_dirs.append(value)
                elif not word.startswith("-"):
                    if not is_literal(word):
                        # A subcommand the shell expands, such as "$(echo commit)", may be commit.
                        raise UnclearTarget
                    if word == "commit" or (word in RECORDS_ON_CONTINUE and "--continue" in rest):
                        if base_unknown or not all(is_literal(path) for path in git_dirs):
                            raise UnclearTarget
                        actions.append(("commit", joined_all(base, git_dirs)))
                    break
        words = []
        if token == ")":
            base_unknown = base_unknown or cds > 0
    return actions


def scan_commit(repo: Path) -> tuple[list[str], list[str]]:
    """Credentials the commit in ``repo`` could record (certain, possible): its added lines and
    credential files.

    Unstaged changes are read too, since `git commit -a` and `git commit <path>` record them, and
    so are new untracked files, since `git add new.py && git commit` records them.
    """
    root = repo_root(repo)
    if root is None:
        return [], []
    diff = ("diff", "--no-color", "--no-ext-diff", "--no-textconv", "-U0")
    texts = [git(root, *diff, "--cached"), git(root, *diff)]
    certain: list[str] = []
    possible: list[str] = []
    untracked = untracked_files(root)
    for name in untracked:
        path = root / name
        # A symlink could reach outside the repository, and a huge file would stall the hook.
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                continue
            if info.st_size > MAX_SCAN_BYTES:
                possible.append(f"{name}: a new file too large to scan ({info.st_size} bytes)")
                continue
            lines = path.read_text(encoding="utf-8").split("\n")
        except UnicodeDecodeError:
            continue
        except OSError:
            possible.append(f"{name}: a new file the gate could not read")
            continue
        # The whole new file, shaped as the one added hunk git would show for it.
        texts.append(f"+++ b/{name}\n@@ -0,0 +1,{len(lines)} @@\n" + "".join(f"+{line}\n" for line in lines))
    for text in texts:
        found_certain, found_possible = scan_diff(text)
        certain += found_certain
        possible += found_possible
    for path in names(root, "diff", "--cached", "--name-only", "--diff-filter=A") + untracked:
        if ENV_FILE.search(path):
            certain.append(f"{path}: an environment file")
        elif KEY_FILE.search(path):
            possible.append(f"{path}: a key file (fine only if it is a mutual-TLS client key)")
    return certain, possible


def main(stdin: str) -> int:
    """Run the gate for one hook payload and return the hook's exit code."""
    mode = environ.get(MODE_VARIABLE, "off").strip().lower() or "off"
    if mode not in MODES:
        # Exit 2, not 1: Claude Code runs the call after a non-blocking error, so a typo would
        # turn the gate off unnoticed.
        print(
            f"{MODE_VARIABLE}={mode!r} is not one of {', '.join(MODES)}. Fix the setting, "
            "or set it to off; until then the plugin gate stops every call it covers.",
            file=sys.stderr,
        )
        return 2
    if mode == "off":
        return 0
    payload = json.loads(stdin or "{}")
    cwd = Path(payload.get("cwd") or ".").resolve()
    plugin_dirs: list[Path] = []
    commit_repos: list[Path] = []
    try:
        actions = bash_actions(str((payload.get("tool_input") or {}).get("command", "")))
        for action in actions:
            touched = target_dirs(payload, action)
            plugin_dirs += [plugin for plugin in touched if plugin not in plugin_dirs]
            if action[0] == "commit" and touched:
                repo = inside(cwd / action[1], cwd) if action[1] else cwd
                commit_repos += [repo] if repo not in commit_repos else []
    except OutsideSession as refused:
        if mode == "block":
            print(f"CPA plugin gate: {refused.reason}", file=sys.stderr)
            return 2
        return 0
    if not plugin_dirs:
        return 0
    names = ", ".join(plugin.name for plugin in plugin_dirs)
    problems: list[str] = []
    advisories: list[str] = []
    certain: list[str] = []
    possible: list[str] = []
    for repo in commit_repos:
        found_certain, found_possible = scan_commit(repo)
        certain += found_certain
        possible += found_possible
    if commit_repos:
        if certain:
            problems.append(
                "the changes this commit can record add what look like live credentials. Remove "
                "each, store it as a manifest secret read with `self.secrets[...]`, and rotate it:\n"
                + "\n".join(certain)
            )
        if possible:
            advisories.append(
                f"CPA plugin gate, for {names}: the changes this commit can record may add "
                "credentials. Check each, and move any real one to a manifest secret:\n" + "\n".join(possible)
            )
    warning_parts: list[str] = []
    for plugin in plugin_dirs:
        problem, warnings = run_validate(plugin)
        if problem is not None:
            problems.append(f"{plugin.name}: {problem}" if len(plugin_dirs) > 1 else problem)
        if warnings:
            warning_parts.append(
                f"CPA plugin gate: `canvas validate` passed for {plugin.name} with warnings. They do not "
                "block; fix them unless the code is intended:\n" + "\n".join(warnings)
            )
    if problems and mode == "block":
        print(
            f"CPA plugin gate ({names}): " + "\n\n".join(problems) + "\n\nFix these, then try again.",
            file=sys.stderr,
        )
        return 2
    context_parts = [
        f"CPA plugin gate, advisory only ({MODE_VARIABLE}=advise), for {names}: {found}" for found in problems
    ]
    context_parts += warning_parts + advisories
    if not context_parts:
        return 0
    context = "\n\n".join(context_parts)
    print(
        json.dumps(
            {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": context}}
        )
    )
    return 0


def run(stdin: str) -> int:
    """`main`, failing closed: Claude Code runs the call after an uncaught error (exit 1), so in
    `block` mode a crash in the gate stops the call instead."""
    try:
        return main(stdin)
    except Exception as error:
        if environ.get(MODE_VARIABLE, "").strip().lower() != "block":
            return 0
        if isinstance(error, GitFailed):
            failure = f"it could not read the changes this commit can record ({error})"
        else:
            failure = f"the check failed ({type(error).__name__}: {error})"
        print(f"CPA plugin gate: {failure}, so it stopped this call.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run(sys.stdin.read()))
