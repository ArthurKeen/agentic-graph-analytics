"""The ad-tech demo scripts find their requirements document through a setting."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name, monkeypatch, document=None):
    """Import a script without reading `.env`, so it cannot reach a real database."""

    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("ARANGO_ENDPOINT", "http://localhost:1")
    monkeypatch.setenv("ARANGO_USER", "nobody")
    if document is None:
        monkeypatch.delenv("ADTECH_REQUIREMENTS_DOC", raising=False)
    else:
        monkeypatch.setenv("ADTECH_REQUIREMENTS_DOC", str(document))
    monkeypatch.setattr(sys, "path", [str(SCRIPTS), *sys.path])
    spec = importlib.util.spec_from_file_location(
        f"_{name}_under_test", SCRIPTS / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["run_adtech_demo", "seed_adtech_workspace"])
def test_document_path_comes_from_the_setting(name, monkeypatch, tmp_path):
    document = tmp_path / "requirements.md"

    assert _load(name, monkeypatch, document).REQUIREMENTS_DOC == document
    default = _load(name, monkeypatch).REQUIREMENTS_DOC
    assert default == SCRIPTS.parent / "docs" / "AdTech_business_requirements.md"


def test_seed_keeps_the_workspace_when_the_document_is_missing(monkeypatch, tmp_path):
    module = _load("seed_adtech_workspace", monkeypatch, tmp_path / "missing.md")
    resets = []
    monkeypatch.setattr(module, "ensure_clean_workspace_db", lambda: resets.append(1))

    with pytest.raises(SystemExit, match="ADTECH_REQUIREMENTS_DOC"):
        module.main()

    assert resets == []


def test_seed_resets_the_workspace_once_the_document_is_found(monkeypatch, tmp_path):
    document = tmp_path / "requirements.md"
    document.write_text("# Requirements")
    module = _load("seed_adtech_workspace", monkeypatch, document)

    class Reset(Exception):
        """Stands in for the reset, and stops the script there."""

    def reset():
        raise Reset

    monkeypatch.setattr(module, "ensure_clean_workspace_db", reset)

    with pytest.raises(Reset):
        module.main()
