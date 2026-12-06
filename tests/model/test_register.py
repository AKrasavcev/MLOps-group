"""Registry aliases (adapted from MLOps-BERT_Tiny tests/test_register.py)."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from mlflow.exceptions import MlflowException

from captionguard import register as reg


class FakeClient:
    """Keeps aliases in a dict, like the registry does."""

    def __init__(self, aliases=None):
        self.aliases = dict(aliases or {})

    def get_model_version_by_alias(self, name, alias):
        if alias not in self.aliases:
            raise MlflowException(f"alias {alias} not found")
        return SimpleNamespace(version=self.aliases[alias])

    def set_registered_model_alias(self, name, alias, version):
        self.aliases[alias] = str(version)

    def delete_registered_model_alias(self, name, alias):
        del self.aliases[alias]

    def get_model_version(self, name, version):
        if int(version) > 99:
            raise MlflowException(f"version {version} not found")
        return SimpleNamespace(version=str(version))


def test_first_promotion_has_no_previous():
    assert reg.promote(FakeClient(), "m", "1") == {"champion": "1", "previous": None, "candidate": None}


def test_promote_candidate_moves_old_champion_to_previous():
    client = FakeClient({"champion": "3", "previous": "2", "candidate": "4"})
    result = reg.promote_candidate(client, "m")
    assert result == {"promoted": "4", "champion": "4", "previous": "3", "candidate": None}


def test_promote_without_candidate_fails():
    with pytest.raises(SystemExit, match="no @candidate"):
        reg.promote_candidate(FakeClient({"champion": "1"}), "m")


def test_rollback_and_undo():
    client = FakeClient({"champion": "4", "previous": "3"})
    assert reg.rollback(client, "m")["champion"] == "3"
    assert client.aliases == {"champion": "3", "previous": "4"}
    assert reg.rollback(client, "m")["champion"] == "4"  # second rollback undoes the first


def test_rollback_errors():
    with pytest.raises(SystemExit, match="no @previous"):
        reg.rollback(FakeClient({"champion": "1"}), "m")
    with pytest.raises(SystemExit, match="already @champion"):
        reg.rollback(FakeClient({"champion": "2", "previous": "1"}), "m", to_version="2")
    with pytest.raises(MlflowException):
        reg.rollback(FakeClient({"champion": "2"}), "m", to_version="100")


@pytest.fixture
def run():
    return SimpleNamespace(
        info=SimpleNamespace(run_id="abc123"),
        data=SimpleNamespace(
            tags={"git_commit": "deadbeef", "dvc_data_md5": "md5.dir", "model_type": "tfidf"},
            params={"threshold": "0.5"},
            metrics={"test_f1_ai": 0.99, "test_fpr_human": 0.017, "val_f1_ai": 0.5},
        ),
    )


def test_version_tags(run):
    tags = reg.version_tags(run)
    assert tags["git_commit"] == "deadbeef" and tags["dvc_data_md5"] == "md5.dir"
    assert tags["f1_ai"] == "0.9900" and tags["fpr_human"] == "0.0170" and tags["threshold"] == "0.5"
    assert tags["seed"] == "unknown" and "val_f1_ai" not in tags


@pytest.mark.parametrize(("to_champion", "alias"), [(False, "candidate"), (True, "champion")])
def test_register_sets_alias(run, monkeypatch, to_champion, alias):
    client = MagicMock()
    client.get_run.return_value = run
    client.get_model_version_by_alias.side_effect = MlflowException("no alias")
    register_model = MagicMock(return_value=SimpleNamespace(version=5))
    monkeypatch.setattr(reg.mlflow, "register_model", register_model)

    result = reg.register({"run_id": "abc123", "model_uri": "models:/m-1"}, name="m", to_champion=to_champion,
                          client=client)

    register_model.assert_called_once_with("models:/m-1", "m")
    client.set_registered_model_alias.assert_any_call("m", alias, "5")
    assert result["version"] == "5"


def test_local_run_info_refused_on_server(tmp_path, monkeypatch):
    path = tmp_path / "run.json"
    path.write_text('{"run_id": "x", "model_uri": "models:/m-1", "tracking_uri": "local"}')
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    with pytest.raises(SystemExit, match="local"):
        reg.load_run_info(path)


def test_register_if_new_skips_known_run(run, monkeypatch):
    """CD on a code-only push: the run in models/run.json already has a version -> no new version, aliases kept."""
    client = FakeClient({"champion": "7", "previous": "6"})
    client.search_model_versions = MagicMock(return_value=[SimpleNamespace(version="3"), SimpleNamespace(version="5")])
    register_model = MagicMock()
    monkeypatch.setattr(reg.mlflow, "register_model", register_model)

    result = reg.register({"run_id": "abc123", "model_uri": "models:/m-1"}, name="m", to_champion=True,
                          client=client, if_new=True)

    register_model.assert_not_called()
    assert result["registered"] is False and result["version"] == "5"
    assert client.aliases == {"champion": "7", "previous": "6"}
    assert result["champion_before"] == "7"


def test_register_if_new_registers_unknown_run(run, monkeypatch):
    client = FakeClient({"champion": "2"})
    client.search_model_versions = MagicMock(return_value=[])
    client.get_run = MagicMock(return_value=run)
    client.set_model_version_tag = MagicMock()
    client.update_model_version = MagicMock()
    monkeypatch.setattr(reg.mlflow, "register_model", MagicMock(return_value=SimpleNamespace(version=3)))

    result = reg.register({"run_id": "abc123", "model_uri": "models:/m-1"}, name="m", to_champion=True,
                          client=client, if_new=True)

    assert result["registered"] is True and result["version"] == "3" and result["champion_before"] == "2"
    assert client.aliases == {"champion": "3", "previous": "2"}
