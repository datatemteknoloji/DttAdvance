"""
Post-restore Alembic reconciliation helpers.

After a SQL restore, the database schema can be newer than the restored
alembic_version row. This service repairs only cases that can be verified from
the live schema, then runs Alembic normally again.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Connection, URL

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class MigrationReconciliationService:
    """Reconcile Alembic metadata after an application DB restore."""

    DUPLICATE_MARKERS = (
        "duplicatetable",
        "duplicatecolumn",
        "duplicateobject",
        "already exists",
    )

    SUPPORTED_OPS = {
        "add_column",
        "create_foreign_key",
        "create_index",
        "create_table",
        "create_unique_constraint",
        "drop_column",
        "drop_constraint",
        "drop_index",
        "drop_table",
    }

    @classmethod
    def reconcile_after_restore(cls) -> Dict[str, Any]:
        """Run Alembic upgrade and repair stale alembic_version when safe."""
        config = cls._alembic_config()
        script = ScriptDirectory.from_config(config)
        head = cls._single_script_head(script)
        before = cls._current_revision()

        result: Dict[str, Any] = {
            "success": True,
            "status": "not_needed",
            "before_revision": before,
            "head_revision": head,
            "after_revision": before,
            "actions": [],
            "errors": [],
            "warnings": [],
            "verified_revisions": [],
            "manual_intervention_required": False,
        }

        if before == head:
            return result

        try:
            command.upgrade(config, "head")
            result["status"] = "upgraded"
            result["after_revision"] = cls._current_revision()
            result["actions"].append("upgrade_head")
            return cls._verify_at_head(result, head)
        except Exception as exc:
            if not cls._is_duplicate_schema_error(exc):
                logger.error("Post-restore Alembic upgrade failed", exc_info=True)
                return cls._failed_result(
                    result,
                    f"Alembic upgrade failed before reconciliation: {cls._brief_error(exc)}",
                )

            result["warnings"].append(
                "Alembic upgrade hit an already-existing schema object; attempting verified stamp reconciliation."
            )
            logger.warning("Alembic upgrade hit duplicate schema object; attempting reconciliation")

        pending_revisions = cls._pending_revisions(script, before, head)
        if not pending_revisions:
            return cls._failed_result(result, "No pending Alembic revisions found for reconciliation")

        verified_revisions = []
        for revision in pending_revisions:
            ok, reason = cls._revision_schema_satisfied(revision.path)
            if not ok:
                return cls._failed_result(
                    result,
                    f"Cannot safely stamp {revision.revision}: {reason}",
                )
            verified_revisions.append(revision.revision)

        result["verified_revisions"] = verified_revisions
        stamp_target = pending_revisions[-1].revision

        # Stamp only after every pending revision has been verified. If any
        # verification fails, alembic_version stays untouched for manual repair.
        try:
            command.stamp(config, stamp_target)
            result["actions"].append(f"stamp:{stamp_target}")
            logger.info("Stamped verified restored revisions through: %s", stamp_target)
        except Exception as exc:
            logger.error("Alembic stamp failed after reconciliation verification", exc_info=True)
            return cls._failed_result(
                result,
                f"Alembic stamp failed after verified reconciliation: {cls._brief_error(exc)}",
            )

        try:
            command.upgrade(config, "head")
            result["actions"].append("upgrade_head")
        except Exception as exc:
            logger.error("Alembic upgrade failed after reconciliation", exc_info=True)
            return cls._failed_result(
                result,
                f"Alembic upgrade failed after reconciliation: {cls._brief_error(exc)}",
            )

        result["status"] = "reconciled"
        result["after_revision"] = cls._current_revision()
        return cls._verify_at_head(result, head)

    @classmethod
    def _alembic_config(cls) -> Config:
        backend_root = Path(__file__).resolve().parents[2]
        config = Config(str(backend_root / "alembic.ini"))
        config.set_main_option("script_location", str(backend_root / "migrations"))
        return config

    @classmethod
    def _database_password_candidates(cls) -> List[str]:
        candidates = [settings.resolved_postgres_password, settings.POSTGRES_PASSWORD]
        unique_candidates = []
        for candidate in candidates:
            if candidate and candidate not in unique_candidates:
                unique_candidates.append(candidate)
        return unique_candidates

    @classmethod
    def _engine(cls, password: str):
        url = URL.create(
            "postgresql+psycopg2",
            username=settings.POSTGRES_USER,
            password=password,
            host=settings.POSTGRES_HOST,
            port=settings.POSTGRES_PORT,
            database=settings.POSTGRES_DB,
        )
        return create_engine(url, pool_pre_ping=True)

    @classmethod
    def _current_revision(cls) -> Optional[str]:
        last_error = None
        for password in cls._database_password_candidates():
            engine = cls._engine(password)
            try:
                with engine.connect() as connection:
                    heads = MigrationContext.configure(connection).get_current_heads()
                    if not heads:
                        return None
                    if len(heads) > 1:
                        raise RuntimeError(f"Multiple Alembic heads in database are not supported: {heads}")
                    return heads[0]
            except Exception as exc:
                last_error = exc
            finally:
                engine.dispose()

        if last_error:
            raise last_error
        raise RuntimeError("No PostgreSQL password candidates configured")

    @staticmethod
    def _single_script_head(script: ScriptDirectory) -> str:
        heads = script.get_heads()
        if len(heads) != 1:
            raise RuntimeError(f"Expected a single Alembic script head, found: {heads}")
        return heads[0]

    @staticmethod
    def _pending_revisions(script: ScriptDirectory, current: Optional[str], head: str):
        revisions = list(script.iterate_revisions(head, current))
        return list(reversed(revisions))

    @classmethod
    def _revision_schema_satisfied(cls, revision_path: str) -> Tuple[bool, str]:
        try:
            operations = cls._extract_verifiable_operations(revision_path)
        except Exception as exc:
            return False, str(exc)

        if not operations:
            return False, "migration has no schema operations that can be verified automatically"

        last_error = None
        for password in cls._database_password_candidates():
            engine = cls._engine(password)
            try:
                with engine.connect() as connection:
                    for operation in operations:
                        ok, reason = cls._operation_satisfied(connection, operation)
                        if not ok:
                            return False, reason
                    return True, "schema objects already match migration"
            except Exception as exc:
                last_error = exc
            finally:
                engine.dispose()

        return False, str(last_error or "No PostgreSQL password candidates configured")

    @classmethod
    def _extract_verifiable_operations(cls, revision_path: str) -> List[Dict[str, Any]]:
        source = Path(revision_path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=revision_path)
        upgrade = next(
            (node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "upgrade"),
            None,
        )
        if upgrade is None:
            raise RuntimeError(f"Migration has no upgrade() function: {revision_path}")

        operations: List[Dict[str, Any]] = []
        for statement in upgrade.body:
            if isinstance(statement, ast.Pass):
                continue
            if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
                raise RuntimeError("migration contains data or control-flow logic that cannot be auto-verified")

            call = statement.value
            op_name = cls._op_call_name(call)
            if op_name not in cls.SUPPORTED_OPS:
                raise RuntimeError(f"unsupported Alembic operation for auto-verification: {op_name or 'unknown'}")

            operations.append(cls._operation_from_call(op_name, call))

        return operations

    @staticmethod
    def _op_call_name(call: ast.Call) -> Optional[str]:
        if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
            if call.func.value.id == "op":
                return call.func.attr
        return None

    @classmethod
    def _operation_from_call(cls, op_name: str, call: ast.Call) -> Dict[str, Any]:
        if op_name == "create_table":
            table = cls._literal_arg(call, 0)
            columns = cls._columns_from_create_table(call)
            constraints = cls._constraints_from_create_table(call)
            return {"op": op_name, "table": table, "columns": columns, "constraints": constraints}

        if op_name == "add_column":
            table = cls._literal_arg(call, 0)
            column = cls._column_name(call.args[1]) if len(call.args) > 1 else None
            return {"op": op_name, "table": table, "column": column}

        if op_name == "create_index":
            return {
                "op": op_name,
                "name": cls._literal_arg(call, 0),
                "table": cls._literal_arg(call, 1),
                "columns": cls._literal_arg(call, 2, default=[]),
            }

        if op_name == "create_unique_constraint":
            return {
                "op": op_name,
                "name": cls._literal_arg(call, 0),
                "table": cls._literal_arg(call, 1),
                "columns": cls._literal_arg(call, 2, default=[]),
            }

        if op_name == "create_foreign_key":
            return {
                "op": op_name,
                "name": cls._literal_arg(call, 0),
                "table": cls._literal_arg(call, 1),
            }

        if op_name == "drop_table":
            return {"op": op_name, "table": cls._literal_arg(call, 0)}

        if op_name == "drop_column":
            return {
                "op": op_name,
                "table": cls._literal_arg(call, 0),
                "column": cls._literal_arg(call, 1),
            }

        if op_name == "drop_index":
            return {
                "op": op_name,
                "name": cls._literal_arg(call, 0),
                "table": cls._kw_literal(call, "table_name"),
            }

        if op_name == "drop_constraint":
            return {
                "op": op_name,
                "name": cls._literal_arg(call, 0),
                "table": cls._kw_literal(call, "table_name") or cls._literal_arg(call, 1, default=None),
            }

        raise RuntimeError(f"unsupported Alembic operation: {op_name}")

    @staticmethod
    def _literal_arg(call: ast.Call, index: int, default: Any = None) -> Any:
        if len(call.args) <= index:
            return default
        return ast.literal_eval(call.args[index])

    @staticmethod
    def _kw_literal(call: ast.Call, keyword_name: str, default: Any = None) -> Any:
        for keyword in call.keywords:
            if keyword.arg == keyword_name:
                return ast.literal_eval(keyword.value)
        return default

    @classmethod
    def _columns_from_create_table(cls, call: ast.Call) -> List[str]:
        columns: List[str] = []
        for arg in call.args[1:]:
            column_name = cls._column_name(arg)
            if column_name:
                columns.append(column_name)
        return columns

    @classmethod
    def _constraints_from_create_table(cls, call: ast.Call) -> List[Dict[str, Any]]:
        constraints: List[Dict[str, Any]] = []
        for arg in call.args[1:]:
            if not isinstance(arg, ast.Call) or not isinstance(arg.func, ast.Attribute):
                continue

            if arg.func.attr == "UniqueConstraint":
                constraints.append(
                    {
                        "type": "unique",
                        "name": cls._kw_literal(arg, "name"),
                        "columns": [ast.literal_eval(item) for item in arg.args],
                    }
                )
            elif arg.func.attr == "ForeignKeyConstraint":
                constraints.append(
                    {
                        "type": "foreign_key",
                        "name": cls._kw_literal(arg, "name"),
                        "columns": cls._literal_arg(arg, 0, default=[]),
                        "referred_columns": cls._literal_arg(arg, 1, default=[]),
                    }
                )

        return constraints

    @staticmethod
    def _column_name(node: ast.AST) -> Optional[str]:
        if not isinstance(node, ast.Call):
            return None
        if not isinstance(node.func, ast.Attribute) or node.func.attr != "Column":
            return None
        if not node.args:
            return None
        return ast.literal_eval(node.args[0])

    @classmethod
    def _operation_satisfied(cls, connection: Connection, operation: Dict[str, Any]) -> Tuple[bool, str]:
        inspector = inspect(connection)
        op_name = operation["op"]
        table = operation.get("table")

        if op_name in {"create_table", "add_column", "create_index", "create_unique_constraint", "create_foreign_key"}:
            if not table or not inspector.has_table(table):
                return False, f"expected table does not exist: {table}"

        if op_name == "create_table":
            existing_columns = cls._column_names(inspector, table)
            missing_columns = [column for column in operation["columns"] if column not in existing_columns]
            if missing_columns:
                return False, f"table {table} is missing columns: {missing_columns}"
            for constraint in operation.get("constraints", []):
                if constraint["type"] == "unique" and not cls._unique_constraint_exists(
                    inspector, table, constraint.get("name"), constraint.get("columns", [])
                ):
                    return False, f"table {table} is missing unique constraint: {constraint.get('name')}"
                if constraint["type"] == "foreign_key" and not cls._foreign_key_exists(
                    inspector,
                    table,
                    constraint.get("name"),
                    constraint.get("columns"),
                    constraint.get("referred_columns"),
                ):
                    return False, f"table {table} is missing foreign key: {constraint.get('name')}"
            return True, "table exists"

        if op_name == "add_column":
            column = operation.get("column")
            if column not in cls._column_names(inspector, table):
                return False, f"table {table} is missing column: {column}"
            return True, "column exists"

        if op_name == "create_index":
            if not cls._index_exists(inspector, table, operation["name"]):
                return False, f"index does not exist: {operation['name']}"
            return True, "index exists"

        if op_name == "create_unique_constraint":
            if not cls._unique_constraint_exists(inspector, table, operation["name"], operation["columns"]):
                return False, f"unique constraint does not exist: {operation['name']}"
            return True, "unique constraint exists"

        if op_name == "create_foreign_key":
            if not cls._foreign_key_exists(inspector, table, operation["name"]):
                return False, f"foreign key does not exist: {operation['name']}"
            return True, "foreign key exists"

        if op_name == "drop_table":
            if inspector.has_table(table):
                return False, f"table still exists but migration expects it dropped: {table}"
            return True, "table is absent"

        if op_name == "drop_column":
            if inspector.has_table(table) and operation.get("column") in cls._column_names(inspector, table):
                return False, f"column still exists but migration expects it dropped: {table}.{operation.get('column')}"
            return True, "column is absent"

        if op_name == "drop_index":
            if table and inspector.has_table(table) and cls._index_exists(inspector, table, operation["name"]):
                return False, f"index still exists but migration expects it dropped: {operation['name']}"
            return True, "index is absent"

        if op_name == "drop_constraint":
            if table and inspector.has_table(table) and cls._constraint_exists(inspector, table, operation["name"]):
                return False, f"constraint still exists but migration expects it dropped: {operation['name']}"
            return True, "constraint is absent"

        return False, f"unsupported operation: {op_name}"

    @staticmethod
    def _column_names(inspector, table: str) -> set:
        return {column["name"] for column in inspector.get_columns(table)}

    @staticmethod
    def _index_exists(inspector, table: str, index_name: str) -> bool:
        return any(index.get("name") == index_name for index in inspector.get_indexes(table))

    @classmethod
    def _unique_constraint_exists(cls, inspector, table: str, constraint_name: Optional[str], columns: List[str]) -> bool:
        constraints = inspector.get_unique_constraints(table)
        if constraint_name and any(constraint.get("name") == constraint_name for constraint in constraints):
            return True
        expected_columns = list(columns or [])
        return any(constraint.get("column_names") == expected_columns for constraint in constraints)

    @staticmethod
    def _foreign_key_exists(
        inspector,
        table: str,
        constraint_name: Optional[str],
        columns: Optional[List[str]] = None,
        referred_columns: Optional[List[str]] = None,
    ) -> bool:
        expected_referred = [str(column).split(".")[-1] for column in (referred_columns or [])]
        for fk in inspector.get_foreign_keys(table):
            if constraint_name and fk.get("name") == constraint_name:
                return True
            if columns and fk.get("constrained_columns") == list(columns):
                if not expected_referred or fk.get("referred_columns") == expected_referred:
                    return True
        return False

    @classmethod
    def _constraint_exists(cls, inspector, table: str, constraint_name: str) -> bool:
        if cls._foreign_key_exists(inspector, table, constraint_name):
            return True
        if any(item.get("name") == constraint_name for item in inspector.get_unique_constraints(table)):
            return True
        if any(item.get("name") == constraint_name for item in inspector.get_check_constraints(table)):
            return True
        return False

    @classmethod
    def _is_duplicate_schema_error(cls, exc: Exception) -> bool:
        message = cls._brief_error(exc).lower()
        return any(marker in message for marker in cls.DUPLICATE_MARKERS)

    @staticmethod
    def _brief_error(exc: Exception, max_length: int = 1000) -> str:
        message = str(exc).replace("\n", " ").strip()
        if len(message) > max_length:
            return f"{message[:max_length]}..."
        return message

    @classmethod
    def _verify_at_head(cls, result: Dict[str, Any], head: str) -> Dict[str, Any]:
        after = cls._current_revision()
        result["after_revision"] = after
        if after != head:
            return cls._failed_result(result, f"Alembic revision is {after}, expected head {head}")
        return result

    @staticmethod
    def _failed_result(result: Dict[str, Any], message: str) -> Dict[str, Any]:
        result["success"] = False
        result["status"] = "failed"
        result["errors"].append(message)
        result["manual_intervention_required"] = True
        try:
            result["after_revision"] = MigrationReconciliationService._current_revision()
        except Exception as exc:
            result["warnings"].append(
                f"Could not read Alembic revision after failure: {MigrationReconciliationService._brief_error(exc)}"
            )
        return result
