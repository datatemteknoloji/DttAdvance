from types import SimpleNamespace

import app.services.migration_reconciliation_service as reconciliation_module
from app.services.migration_reconciliation_service import MigrationReconciliationService


class FakeScript:
    def __init__(self, revisions):
        self._revisions = revisions

    def iterate_revisions(self, head, current):
        return list(reversed(self._revisions))


def _install_reconcile_fakes(monkeypatch, revisions, current_revision="base", head_revision="head"):
    state = {"revision": current_revision}
    fake_script = FakeScript(revisions)

    monkeypatch.setattr(MigrationReconciliationService, "_alembic_config", classmethod(lambda cls: object()))
    monkeypatch.setattr(
        reconciliation_module.ScriptDirectory,
        "from_config",
        staticmethod(lambda config: fake_script),
    )
    monkeypatch.setattr(
        MigrationReconciliationService,
        "_single_script_head",
        staticmethod(lambda script: head_revision),
    )
    monkeypatch.setattr(
        MigrationReconciliationService,
        "_current_revision",
        classmethod(lambda cls: state["revision"]),
    )

    return state


def test_reconciliation_stamps_once_after_all_pending_revisions_are_verified(monkeypatch):
    revisions = [
        SimpleNamespace(revision="rev1", path="/tmp/rev1.py"),
        SimpleNamespace(revision="rev2", path="/tmp/rev2.py"),
        SimpleNamespace(revision="head", path="/tmp/head.py"),
    ]
    state = _install_reconcile_fakes(monkeypatch, revisions)
    stamps = []
    upgrades = []

    def fake_upgrade(config, target):
        upgrades.append(target)
        if len(upgrades) == 1:
            raise Exception("DuplicateTable: relation already exists")

    def fake_stamp(config, target):
        stamps.append(target)
        state["revision"] = target

    monkeypatch.setattr(
        MigrationReconciliationService,
        "_revision_schema_satisfied",
        classmethod(lambda cls, path: (True, "ok")),
    )
    monkeypatch.setattr(reconciliation_module.command, "upgrade", fake_upgrade)
    monkeypatch.setattr(reconciliation_module.command, "stamp", fake_stamp)

    result = MigrationReconciliationService.reconcile_after_restore()

    assert result["success"] is True
    assert result["status"] == "reconciled"
    assert result["verified_revisions"] == ["rev1", "rev2", "head"]
    assert stamps == ["head"]
    assert result["actions"] == ["stamp:head", "upgrade_head"]


def test_reconciliation_does_not_stamp_when_any_pending_revision_is_not_verified(monkeypatch):
    revisions = [
        SimpleNamespace(revision="rev1", path="/tmp/rev1.py"),
        SimpleNamespace(revision="rev2", path="/tmp/rev2.py"),
        SimpleNamespace(revision="head", path="/tmp/head.py"),
    ]
    state = _install_reconcile_fakes(monkeypatch, revisions)
    stamps = []

    def fake_upgrade(config, target):
        raise Exception("DuplicateColumn: column already exists")

    def fake_stamp(config, target):
        stamps.append(target)
        state["revision"] = target

    def fake_revision_schema_satisfied(cls, path):
        if path.endswith("rev2.py"):
            return False, "partial schema detected"
        return True, "ok"

    monkeypatch.setattr(
        MigrationReconciliationService,
        "_revision_schema_satisfied",
        classmethod(fake_revision_schema_satisfied),
    )
    monkeypatch.setattr(reconciliation_module.command, "upgrade", fake_upgrade)
    monkeypatch.setattr(reconciliation_module.command, "stamp", fake_stamp)

    result = MigrationReconciliationService.reconcile_after_restore()

    assert result["success"] is False
    assert result["manual_intervention_required"] is True
    assert "partial schema detected" in result["errors"][0]
    assert stamps == []
    assert result["after_revision"] == "base"


def test_reconciliation_uses_normal_upgrade_when_schema_is_missing(monkeypatch):
    revisions = [SimpleNamespace(revision="head", path="/tmp/head.py")]
    state = _install_reconcile_fakes(monkeypatch, revisions)
    stamps = []

    def fake_upgrade(config, target):
        state["revision"] = "head"

    def fake_stamp(config, target):
        stamps.append(target)

    monkeypatch.setattr(reconciliation_module.command, "upgrade", fake_upgrade)
    monkeypatch.setattr(reconciliation_module.command, "stamp", fake_stamp)

    result = MigrationReconciliationService.reconcile_after_restore()

    assert result["success"] is True
    assert result["status"] == "upgraded"
    assert result["after_revision"] == "head"
    assert result["actions"] == ["upgrade_head"]
    assert stamps == []
