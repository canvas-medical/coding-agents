"""Tests for validate_cpa_environment module."""

from types import SimpleNamespace
from unittest.mock import call, patch

import pytest

from validate_cpa_environment import CpaEnvironmentValidator


class TestRun:
    """Tests for CpaEnvironmentValidator.run method."""

    def test_run__cpa_running_not_set(self, capsys):
        """Test run exits with error when CPA_RUNNING is not set to 1."""
        tested = CpaEnvironmentValidator

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="",
                workspace_dir="/some/dir",
                plugin_dir="",
                require_plugin_dir=False,
            )

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert 'CPA_RUNNING is set to ""' in captured.out
        assert "Unset it, or set it to 1" in captured.out

    def test_run__cpa_running_wrong_value(self, capsys):
        """Test run exits with error when CPA_RUNNING has wrong value."""
        tested = CpaEnvironmentValidator

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="0",
                workspace_dir="/some/dir",
                plugin_dir="",
                require_plugin_dir=False,
            )

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert 'CPA_RUNNING is set to "0"' in captured.out

    def test_run__workspace_dir_empty(self, capsys):
        """Test run exits with error when CPA_WORKSPACE_DIR is empty."""
        tested = CpaEnvironmentValidator

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir="",
                plugin_dir="",
                require_plugin_dir=False,
            )

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert "CPA_WORKSPACE_DIR directory doesn't exist" in captured.out

    def test_run__workspace_dir_not_exists(self, capsys):
        """Test run exits with error when CPA_WORKSPACE_DIR directory doesn't exist."""
        tested = CpaEnvironmentValidator

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir="/nonexistent/directory/path",
                plugin_dir="",
                require_plugin_dir=False,
            )

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert "CPA_WORKSPACE_DIR directory doesn't exist" in captured.out

    def test_run__plugin_dir_required_but_not_set(self, tmp_path, capsys):
        """Test run exits with error when plugin dir is required but not set."""
        tested = CpaEnvironmentValidator
        workspace_dir = str(tmp_path)

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir=workspace_dir,
                plugin_dir="",
                require_plugin_dir=True,
            )

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert "No plugin found" in captured.out
        assert "This command works on an existing plugin" in captured.out

    def test_run__plugin_dir_not_exists(self, tmp_path, capsys):
        """Test run exits with error when plugin dir doesn't exist."""
        tested = CpaEnvironmentValidator
        workspace_dir = str(tmp_path)
        plugin_dir = str(tmp_path / "nonexistent_plugin")

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir=workspace_dir,
                plugin_dir=plugin_dir,
                require_plugin_dir=True,
            )

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert "CPA_PLUGIN_DIR directory doesn't exist" in captured.out
        assert plugin_dir in captured.out

    def test_run__plugin_dir_not_under_workspace(self, tmp_path, capsys):
        """Test run exits with error when plugin dir is not under workspace."""
        tested = CpaEnvironmentValidator
        workspace_dir = tmp_path / "workspace"
        workspace_dir.mkdir()
        plugin_dir = tmp_path / "other_location"
        plugin_dir.mkdir()

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir=str(workspace_dir),
                plugin_dir=str(plugin_dir),
                require_plugin_dir=True,
            )

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert "CPA_PLUGIN_DIR must be a subdirectory of CPA_WORKSPACE_DIR" in captured.out

    def test_run__success_with_plugin_dir(self, tmp_path, capsys):
        """Test run succeeds with valid plugin directory."""
        tested = CpaEnvironmentValidator
        workspace_dir = tmp_path / "workspace"
        workspace_dir.mkdir()
        plugin_dir = workspace_dir / "my_plugin"
        plugin_dir.mkdir()

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir=str(workspace_dir),
                plugin_dir=str(plugin_dir),
                require_plugin_dir=True,
            )

        result = exc_info.value.code
        expected = 0
        assert result == expected

        captured = capsys.readouterr()
        assert "Environment validated. Working in plugin: my_plugin" in captured.out

    def test_run__success_without_plugin_dir(self, tmp_path, capsys):
        """Test run succeeds without plugin directory when not required."""
        tested = CpaEnvironmentValidator
        workspace_dir = str(tmp_path)

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir=workspace_dir,
                plugin_dir="",
                require_plugin_dir=False,
            )

        result = exc_info.value.code
        expected = 0
        assert result == expected

        captured = capsys.readouterr()
        assert "Environment validated. Ready for new plugin creation." in captured.out

    def test_run__plugin_dir_optional_but_provided(self, tmp_path, capsys):
        """Test run succeeds when plugin dir is optional and provided."""
        tested = CpaEnvironmentValidator
        workspace_dir = tmp_path / "workspace"
        workspace_dir.mkdir()
        plugin_dir = workspace_dir / "optional_plugin"
        plugin_dir.mkdir()

        with pytest.raises(SystemExit) as exc_info:
            tested.run(
                cpa_running="1",
                workspace_dir=str(workspace_dir),
                plugin_dir=str(plugin_dir),
                require_plugin_dir=False,
            )

        result = exc_info.value.code
        expected = 0
        assert result == expected

        captured = capsys.readouterr()
        assert "Environment validated. Working in plugin: optional_plugin" in captured.out


class TestExitWithError:
    """Tests for CpaEnvironmentValidator.exit_with_error method."""

    def test_exit_with_error(self, capsys):
        """Test exit_with_error prints message and exits with code 1."""
        tested = CpaEnvironmentValidator

        with pytest.raises(SystemExit) as exc_info:
            tested.exit_with_error("Test error message")

        result = exc_info.value.code
        expected = 1
        assert result == expected

        captured = capsys.readouterr()
        assert "ERROR: Test error message" in captured.out


class TestMain:
    """Tests for CpaEnvironmentValidator.main method."""

    @patch("validate_cpa_environment.CpaEnvironmentValidator.run")
    def test_main__require_plugin_dir(self, mock_run, monkeypatch, tmp_path):
        """Test main with --require-plugin-dir flag."""
        tested = CpaEnvironmentValidator
        workspace_dir = tmp_path / "workspace"
        workspace_dir.mkdir()
        plugin_dir = workspace_dir / "test_plugin"
        plugin_dir.mkdir()

        monkeypatch.setenv("CPA_RUNNING", "1")
        monkeypatch.setenv("CPA_WORKSPACE_DIR", str(workspace_dir))
        monkeypatch.setenv("CPA_PLUGIN_DIR", str(plugin_dir))
        monkeypatch.setattr("sys.argv", ["validate_cpa_environment.py", "--require-plugin-dir"])
        mock_run.side_effect = [None]

        tested.main()

        exp_run_calls = [
            call(
                cpa_running="1",
                workspace_dir=str(workspace_dir),
                plugin_dir=str(plugin_dir),
                require_plugin_dir=True,
                inferred=[],
            )
        ]
        assert mock_run.mock_calls == exp_run_calls

    @patch("validate_cpa_environment.CpaEnvironmentValidator.run")
    def test_main__plugin_dir_optional(self, mock_run, monkeypatch, tmp_path):
        """Test main with --plugin-dir-optional flag."""
        tested = CpaEnvironmentValidator
        workspace_dir = str(tmp_path)

        monkeypatch.setenv("CPA_RUNNING", "1")
        monkeypatch.setenv("CPA_WORKSPACE_DIR", workspace_dir)
        monkeypatch.delenv("CPA_PLUGIN_DIR", raising=False)
        monkeypatch.setattr("sys.argv", ["validate_cpa_environment.py", "--plugin-dir-optional"])
        mock_run.side_effect = [None]

        tested.main()

        exp_run_calls = [
            call(
                cpa_running="1",
                workspace_dir=workspace_dir,
                plugin_dir="",
                require_plugin_dir=False,
                inferred=[],
            )
        ]
        assert mock_run.mock_calls == exp_run_calls


def _make_plugin(root):
    """A plugin folder in the canvas init layout: <plugin>/<package>/CANVAS_MANIFEST.json."""
    plugin = root / "my_plugin"
    package = plugin / "acme__my_plugin"
    package.mkdir(parents=True)
    (package / "CANVAS_MANIFEST.json").write_text("{}")
    (plugin / "tests").mkdir()
    return plugin, package


class TestFindPluginDir:
    """Tests for CpaEnvironmentValidator.find_plugin_dir."""

    def test_find_plugin_dir__from_plugin_folder(self, tmp_path):
        plugin, _ = _make_plugin(tmp_path)

        assert CpaEnvironmentValidator.find_plugin_dir(plugin) == plugin

    def test_find_plugin_dir__from_inner_package(self, tmp_path):
        plugin, package = _make_plugin(tmp_path)

        assert CpaEnvironmentValidator.find_plugin_dir(package) == plugin

    def test_find_plugin_dir__from_nested_folder(self, tmp_path):
        plugin, _ = _make_plugin(tmp_path)

        assert CpaEnvironmentValidator.find_plugin_dir(plugin / "tests") == plugin

    def test_find_plugin_dir__none_outside_a_plugin(self, tmp_path):
        _make_plugin(tmp_path)
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()

        assert CpaEnvironmentValidator.find_plugin_dir(elsewhere) is None


class TestResolve:
    """Tests for CpaEnvironmentValidator.resolve."""

    def test_resolve__set_variables_are_used_as_is(self, tmp_path):
        plugin, _ = _make_plugin(tmp_path)
        environ = {
            "CPA_RUNNING": "1",
            "CPA_WORKSPACE_DIR": "/ws",
            "CPA_PLUGIN_DIR": "/ws/other",
        }

        result = CpaEnvironmentValidator.resolve(environ, plugin)

        assert result == ("1", "/ws", "/ws/other", [])

    def test_resolve__all_inferred_inside_a_plugin(self, tmp_path):
        plugin, package = _make_plugin(tmp_path)

        result = CpaEnvironmentValidator.resolve({}, package)

        assert result == (
            "1",
            str(tmp_path),
            str(plugin),
            ["CPA_RUNNING", "CPA_PLUGIN_DIR", "CPA_WORKSPACE_DIR"],
        )

    def test_resolve__explicit_off_is_kept(self, tmp_path):
        plugin, _ = _make_plugin(tmp_path)

        cpa_running, *_ = CpaEnvironmentValidator.resolve(
            {"CPA_RUNNING": "0"}, plugin
        )

        assert cpa_running == "0"

    def test_resolve__no_plugin_found(self, tmp_path):
        result = CpaEnvironmentValidator.resolve({}, tmp_path)

        assert result == ("1", str(tmp_path), "", ["CPA_RUNNING", "CPA_WORKSPACE_DIR"])


class TestMainEndToEnd:
    """main() with no CPA variables set, run from inside a plugin."""

    def test_main__inferred_from_cwd(self, tmp_path, monkeypatch, capsys):
        plugin, package = _make_plugin(tmp_path)
        for name in ("CPA_RUNNING", "CPA_WORKSPACE_DIR", "CPA_PLUGIN_DIR"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.chdir(package)
        monkeypatch.setattr("sys.argv", ["validate_cpa_environment.py", "--require-plugin-dir"])

        with pytest.raises(SystemExit) as exc_info:
            CpaEnvironmentValidator.main()

        assert exc_info.value.code == 0
        out = capsys.readouterr().out
        assert "Working in plugin: my_plugin" in out
        assert f"CPA_PLUGIN_DIR={plugin}" in out
        assert f"CPA_WORKSPACE_DIR={tmp_path}" in out
        assert "Inferred from the working directory" in out

    def test_main__no_plugin_found_fails(self, tmp_path, monkeypatch, capsys):
        for name in ("CPA_RUNNING", "CPA_WORKSPACE_DIR", "CPA_PLUGIN_DIR"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("sys.argv", ["validate_cpa_environment.py", "--require-plugin-dir"])

        with pytest.raises(SystemExit) as exc_info:
            CpaEnvironmentValidator.main()

        assert exc_info.value.code == 1
        assert "No plugin found" in capsys.readouterr().out
