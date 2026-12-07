"""
Validates CPA environment variables before commands are executed.

Each variable may be exported before starting Claude. When one is unset, it is
inferred from the working directory, so a session that was started without them
can still run CPA commands:

- CPA_RUNNING defaults to 1. Set it to anything else to switch CPA commands off.
- CPA_PLUGIN_DIR is the nearest folder, at or above the working directory, that
  holds `<package>/CANVAS_MANIFEST.json`. With --plugin-dir-optional nothing found
  means a new plugin.
- CPA_WORKSPACE_DIR is the folder above the plugin, or the working directory.

The resolved values are printed so the calling command can use them in place of
the unset variables.

Usage:
    uv run python validate_cpa_environment.py --require-plugin-dir
    uv run python validate_cpa_environment.py --plugin-dir-optional
"""

import argparse
import os
import sys
from pathlib import Path

from constants import Constants

MANIFEST = "CANVAS_MANIFEST.json"


class CpaEnvironmentValidator:
    """Validates CPA environment variables for Canvas plugin commands."""

    @classmethod
    def find_plugin_dir(cls, start: Path) -> Path | None:
        """Return the plugin folder (the one holding `<package>/CANVAS_MANIFEST.json`) at or above start."""
        for folder in (start, *start.parents):
            if (folder / MANIFEST).is_file():
                # Inside the inner package: the plugin folder is the one above it
                return folder.parent
            if len(list(folder.glob(f"*/{MANIFEST}"))) == 1:
                return folder
        return None

    @classmethod
    def resolve(cls, environ: dict[str, str], cwd: Path) -> tuple[str, str, str, list[str]]:
        """Return (cpa_running, workspace_dir, plugin_dir, inferred variable names)."""
        inferred: list[str] = []

        cpa_running = environ.get(Constants.CPA_RUNNING, "")
        if not cpa_running:
            cpa_running = "1"
            inferred.append(Constants.CPA_RUNNING)

        plugin_dir = environ.get(Constants.CPA_PLUGIN_DIR, "")
        if not plugin_dir:
            found = cls.find_plugin_dir(cwd)
            if found is not None:
                plugin_dir = str(found)
                inferred.append(Constants.CPA_PLUGIN_DIR)

        workspace_dir = environ.get(Constants.CPA_WORKSPACE_DIR, "")
        if not workspace_dir:
            workspace_dir = str(Path(plugin_dir).parent if plugin_dir else cwd)
            inferred.append(Constants.CPA_WORKSPACE_DIR)

        return cpa_running, workspace_dir, plugin_dir, inferred

    @classmethod
    def run(
        cls,
        cpa_running: str,
        workspace_dir: str,
        plugin_dir: str,
        require_plugin_dir: bool,
        inferred: list[str] | None = None,
    ) -> None:
        """
        Validate environment variables and exit with appropriate code.

        Args:
            cpa_running: Value of CPA_RUNNING (resolved)
            workspace_dir: Value of CPA_WORKSPACE_DIR (resolved)
            plugin_dir: Value of CPA_PLUGIN_DIR (resolved)
            require_plugin_dir: Whether CPA_PLUGIN_DIR is required
            inferred: Names of the variables that were inferred rather than set
        """
        inferred = inferred or []

        # Check CPA_RUNNING
        if cpa_running != "1":
            cls.exit_with_error(f"""{Constants.CPA_RUNNING} is set to "{cpa_running}", which switches CPA commands off.

Unset it, or set it to 1, to use CPA.""")

        # Check CPA_WORKSPACE_DIR
        if not workspace_dir or not Path(workspace_dir).is_dir():
            cls.exit_with_error(f"""{Constants.CPA_WORKSPACE_DIR} directory doesn't exist: {workspace_dir}""")

        # Check CPA_PLUGIN_DIR
        if require_plugin_dir and not plugin_dir:
            cls.exit_with_error(f"""No plugin found.

This command works on an existing plugin. Run it from inside the plugin's folder
(the one holding <package>/{MANIFEST}), or set {Constants.CPA_PLUGIN_DIR} to that folder.""")

        if plugin_dir:
            plugin_path = Path(plugin_dir)
            workspace_path = Path(workspace_dir)

            if not plugin_path.is_dir():
                cls.exit_with_error(f"{Constants.CPA_PLUGIN_DIR} directory doesn't exist: {plugin_dir}")

            if workspace_path not in plugin_path.parents:
                cls.exit_with_error(f"""{Constants.CPA_PLUGIN_DIR} must be a subdirectory of {Constants.CPA_WORKSPACE_DIR}
  {Constants.CPA_PLUGIN_DIR}: {plugin_dir}
  {Constants.CPA_WORKSPACE_DIR}: {workspace_dir}""")

        # Validation passed
        if plugin_dir:
            print(f"Environment validated. Working in plugin: {Path(plugin_dir).name}")
        else:
            print("Environment validated. Ready for new plugin creation.")

        print(f"{Constants.CPA_WORKSPACE_DIR}={workspace_dir}")
        print(f"{Constants.CPA_PLUGIN_DIR}={plugin_dir}")
        if inferred:
            print(
                f"Inferred from the working directory: {', '.join(inferred)}. "
                "Where this command uses $CPA_WORKSPACE_DIR or $CPA_PLUGIN_DIR, use the paths above."
            )

        sys.exit(0)

    @classmethod
    def exit_with_error(cls, message: str) -> None:
        """Print error message and exit with code 1."""
        print(f"ERROR: {message}")
        sys.exit(1)

    @classmethod
    def main(cls) -> None:
        """Parse arguments, resolve environment variables, and run validation."""
        parser = argparse.ArgumentParser(description="Validate CPA environment variables")
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--require-plugin-dir", action="store_true")
        group.add_argument("--plugin-dir-optional", action="store_true")
        args = parser.parse_args()

        cpa_running, workspace_dir, plugin_dir, inferred = cls.resolve(dict(os.environ), Path.cwd())
        cls.run(
            cpa_running=cpa_running,
            workspace_dir=workspace_dir,
            plugin_dir=plugin_dir,
            require_plugin_dir=args.require_plugin_dir,
            inferred=inferred,
        )


if __name__ == "__main__":
    CpaEnvironmentValidator.main()
