"""Tests for the clean-checkout bootstrap and verify CLIs.

The expensive part of bootstrap is training, which is covered by
tests/test_train_baseline.py. These tests cover the parts a clean checkout
depends on: refusing politely when no bundle exists, and defining "complete"
as the required artifacts plus a manifest.
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import config
from scripts import bootstrap_artifacts, verify_bundle


def test_verify_bundle_cli_returns_one_when_the_manifest_is_missing(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(config, "SAVED_MODELS_DIR", tmp_path)

    assert verify_bundle.main([]) == 1
    output = capsys.readouterr().out
    assert "No bundle manifest" in output


def test_bootstrap_verify_only_fails_without_a_bundle(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(config, "SAVED_MODELS_DIR", tmp_path)

    assert bootstrap_artifacts.main(["--verify-only", "--skip-smoke"]) == 1
    output = capsys.readouterr().out
    assert "Bundle verification FAILED" in output


def test_bundle_completeness_requires_required_artifacts_and_a_manifest(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(config, "SAVED_MODELS_DIR", tmp_path)

    assert bootstrap_artifacts._bundle_is_complete("") is False
    for name, path in config.artifact_paths("").items():
        if name == "calibrator":
            continue
        path.write_bytes(b"placeholder")
    assert bootstrap_artifacts._bundle_is_complete("") is False

    config.manifest_path("").write_text("{}", encoding="utf-8")
    assert bootstrap_artifacts._bundle_is_complete("") is True
