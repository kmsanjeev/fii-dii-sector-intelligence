from __future__ import annotations

from pathlib import Path

from engines.ops import backup_runner as br


def test_no_cli_target_delegates_to_backup_default(tmp_path):
    repo = tmp_path / "repo"
    target, err = br.resolve_backup_target(None, None, repo)
    assert target is None and err == ""
    target, err = br.resolve_backup_target("", str(tmp_path / "backups"), repo)
    assert target is None and err == ""


def test_explicit_target_requires_configured_env(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    target = tmp_path / "backups"
    target_arg = str(target)
    resolved, err = br.resolve_backup_target(target_arg, None, repo)
    assert resolved is None and "FII_DII_BACKUP_TARGET" in err


def test_explicit_target_must_match_env(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    allowed = tmp_path / "backups"
    other = tmp_path / "other"
    resolved, err = br.resolve_backup_target(str(other), str(allowed), repo)
    assert resolved is None
    assert "does not match" in err

    resolved, err = br.resolve_backup_target(str(allowed), str(allowed), repo)
    assert err == ""
    assert resolved == str(allowed)


def test_target_case_and_separator_normalisation(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    allowed = tmp_path / "Backups"
    arg = str(allowed).replace("\\", "/") + "/"
    resolved, err = br.resolve_backup_target(arg, str(allowed), repo)
    assert err == ""
    assert resolved == arg


def test_target_must_be_absolute_and_safe(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    allowed = tmp_path / "backups"
    for bad in ["relative/path", str(allowed) + "/*", str(allowed) + "\nnext"]:
        resolved, err = br.resolve_backup_target(bad, str(allowed), repo)
        assert resolved is None and err


def test_target_inside_repo_is_rejected(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    inside = repo / "data" / "backup"
    resolved, err = br.resolve_backup_target(str(inside), str(inside), repo)
    assert resolved is None
    assert "outside the repository" in err


def test_main_rejects_bad_target_without_spawning(tmp_path, monkeypatch, capsys):
    fake_ps1 = tmp_path / "backup.ps1"
    fake_ps1.write_text("Write-Host noop", encoding="utf-8")
    monkeypatch.setattr(br, "BACKUP_PS1", fake_ps1)
    monkeypatch.setattr(br, "ROOT", tmp_path / "repo")
    (tmp_path / "repo").mkdir()
    monkeypatch.delenv("FII_DII_BACKUP_TARGET", raising=False)
    monkeypatch.setattr(br.sys, "argv", ["backup_runner.py", str(tmp_path / "elsewhere")])

    def _boom(*args, **kwargs):
        raise AssertionError("subprocess must not be spawned for a rejected target")

    monkeypatch.setattr(br.subprocess, "Popen", _boom)
    assert br.main() == 2
    assert "ERROR:" in capsys.readouterr().out
