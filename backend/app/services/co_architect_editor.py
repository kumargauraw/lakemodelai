import asyncio
import json
import re
import time
from typing import Any
from sqlalchemy.orm import Session

from app.models import ColumnDef, ColumnMapping, Entity, MetricView, Project, Relationship
from app.services.llm_orchestrator import call_configured_llm
from app.services.naming_engine import (
    ensure_complete_standards,
    split_identifier_tokens,
    standardize_column_name,
    standardize_table_name,
)
from app.services.platform_types import (
    PLATFORM_METADATA,
    normalize_platform,
    validate_datatype,
)


LAYER_X = {
    "SOURCE": 40.0,
    "BRONZE_RAW": 60.0,
    "BRONZE": 360.0,
    "BRONZE_HYDRATE": 440.0,
    "SILVER": 860.0,
    "GOLD": 1300.0,
}


def _humanize(name: str) -> str:
    return " ".join(t.capitalize() for t in split_identifier_tokens(name)) or name


def _find_entity(project: Project, table_ref: str, layer_hint: str | None = None) -> Entity | None:
    if not table_ref:
        return None
    ref = table_ref.strip().lower()
    ref_words = ref.replace("_", " ")
    # Strip catalog.schema. if provided
    short_ref = ref.rsplit(".", 1)[-1].strip("`")
    short_words = short_ref.replace("_", " ")
    candidates = []
    for e in project.entities:
        if (
            e.physical_name.lower() == short_ref
            or e.logical_name.lower() in (ref, ref_words, short_words)
        ):
            candidates.append(e)
    if not candidates:
        for e in project.entities:
            if (
                short_ref in e.physical_name.lower()
                or short_ref in e.logical_name.lower()
                or short_words in e.logical_name.lower()
            ):
                candidates.append(e)
    if not candidates:
        return None
    if layer_hint:
        lh = layer_hint.strip().upper()
        for c in candidates:
            if c.layer.upper() == lh or lh in c.layer.upper():
                return c
    # Prefer SILVER > GOLD > BRONZE > BRONZE_HYDRATE > BRONZE_RAW when ambiguous
    order = {"SILVER": 0, "GOLD": 1, "BRONZE": 2, "BRONZE_HYDRATE": 3, "BRONZE_RAW": 4, "SOURCE": 5}
    candidates.sort(key=lambda e: order.get(e.layer, 9))
    return candidates[0]


def _deterministic_parse_edit_prompt(
    project: Project,
    prompt: str,
    standards: dict[str, Any],
    env: str,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Deterministic surgical command parser used in Demo Mode or as fallback when LLM is unavailable.
    Handles common architect feedback: remove/delete table, remove column, add column, rename table/column,
    mark PII, change column datatype, add new table, link tables.
    """
    ops: list[dict[str, Any]] = []
    text = prompt.strip()
    lower = text.lower()

    # 1. Remove all Gold tables / Metric Views
    if re.search(r"\b(remove|delete|drop)\s+(all\s+)?gold\b", lower):
        for e in project.entities:
            if e.layer == "GOLD":
                ops.append({"op": "remove_entity", "table": e.physical_name, "layer": "GOLD"})

    # 2. Remove/Delete specific table(s): "remove table X" or "delete X table"
    for m in re.finditer(
        r"\b(?:remove|delete|drop)\s+(?:the\s+)?(?:(?:bronze|silver|gold)\s+)?(?:table|entity)\s+[`'\"]?([a-zA-Z0-9_]+)[`'\"]?",
        text,
        re.I,
    ):
        tbl = m.group(1)
        ent = _find_entity(project, tbl)
        if ent and not any(o["op"] == "remove_entity" and o["table"] == ent.physical_name for o in ops):
            ops.append({"op": "remove_entity", "table": ent.physical_name, "layer": ent.layer})

    for m in re.finditer(
        r"\b(?:remove|delete|drop)\s+(?:the\s+)?[`'\"]?([a-zA-Z0-9_]+)[`'\"]?\s+(?:table|entity)\b",
        text,
        re.I,
    ):
        tbl = m.group(1)
        ent = _find_entity(project, tbl)
        if ent and not any(o["op"] == "remove_entity" and o["table"] == ent.physical_name for o in ops):
            ops.append({"op": "remove_entity", "table": ent.physical_name, "layer": ent.layer})

    # 3. Remove/Delete column from table: "remove column X from Y" or "delete X from Y"
    for m in re.finditer(
        r"\b(?:remove|delete|drop)\s+(?:the\s+)?(?:column|field)\s+[`'\"]?([a-zA-Z0-9_]+)[`'\"]?(?:\s+(?:from|in)\s+(?:table\s+)?[`'\"]?([a-zA-Z0-9_]+)[`'\"]?)?",
        text,
        re.I,
    ):
        col_name = m.group(1)
        tbl_hint = m.group(2)
        target_ent = _find_entity(project, tbl_hint) if tbl_hint else None
        if not target_ent:
            # Find first entity containing that column
            for e in project.entities:
                if any(c.physical_name.lower() == col_name.lower() for c in e.columns):
                    target_ent = e
                    break
        if target_ent:
            ops.append({"op": "remove_column", "table": target_ent.physical_name, "layer": target_ent.layer, "column_name": col_name})

    # 4. Add column to table: "add column X (TYPE) to Y" or "add field X STRING to Y"
    _DT_PAT = r"(STRING|VARCHAR(?:\(\d+\))?|TEXT|BIGINT|INT64|INT|INTEGER|DOUBLE(?:\s+PRECISION)?|FLOAT64|FLOAT|BOOLEAN|BOOL|DATE|DATETIME|TIMESTAMP_NTZ|TIMESTAMP_LTZ|TIMESTAMP_TZ|TIMESTAMPTZ|TIMESTAMP|VARIANT|JSONB|JSON|BINARY|BYTES|BYTEA|DECIMAL\(\d+,\d+\)|NUMERIC(?:\(\d+,\d+\))?|NUMBER\(\d+,\d+\))"
    for m in re.finditer(
        rf"\badd\s+(?:a\s+)?(?:new\s+)?(?:column|field)\s+[`'\"]?([a-zA-Z0-9_]+)[`'\"]?(?:\s*\(?\s*{_DT_PAT}(?:\s+(NOT\s+NULL))?\s*\)?)?(?:\s+(?:to|in|into)\s+(?:the\s+)?(?:table\s+)?[`'\"]?([a-zA-Z0-9_]+)[`'\"]?)?",
        text,
        re.I,
    ):
        col_raw = m.group(1)
        dtype = (m.group(2) or "STRING").upper()
        not_null = bool(m.group(3))
        tbl_hint = m.group(4)
        target_ent = _find_entity(project, tbl_hint) if tbl_hint else (
            next((e for e in project.entities if e.layer == "SILVER"), project.entities[0] if project.entities else None)
        )
        if target_ent:
            ops.append(
                {
                    "op": "add_column",
                    "table": target_ent.physical_name,
                    "layer": target_ent.layer,
                    "column": {
                        "physical_name": col_raw,
                        "logical_name": _humanize(col_raw),
                        "data_type": dtype,
                        "nullable": not not_null,
                        "is_pk": False,
                        "is_fk": False,
                        "is_pii": "pii" in lower,
                        "description": f"Added via Co-Architect: {_humanize(col_raw)}",
                    },
                }
            )

    # 5. Rename table: "rename table A to B"
    for m in re.finditer(
        r"\brename\s+(?:the\s+)?(?:table|entity)\s+[`'\"]?([a-zA-Z0-9_]+)[`'\"]?\s+to\s+[`'\"]?([a-zA-Z0-9_]+)[`'\"]?",
        text,
        re.I,
    ):
        ent = _find_entity(project, m.group(1))
        if ent:
            new_name = m.group(2)
            ops.append(
                {
                    "op": "update_entity",
                    "table": ent.physical_name,
                    "layer": ent.layer,
                    "updates": {"physical_name": new_name, "logical_name": _humanize(new_name)},
                }
            )

    # 6. Mark column as PII: "mark X as PII"
    for m in re.finditer(
        r"\b(?:mark|flag|tag|set)\s+(?:column\s+|field\s+)?[`'\"]?([a-zA-Z0-9_]+)[`'\"]?\s+as\s+pii\b",
        text,
        re.I,
    ):
        col_name = m.group(1)
        for e in project.entities:
            if any(c.physical_name.lower() == col_name.lower() for c in e.columns):
                ops.append(
                    {
                        "op": "update_column",
                        "table": e.physical_name,
                        "layer": e.layer,
                        "column_name": col_name,
                        "updates": {"is_pii": True},
                    }
                )

    # 7. Change column data type: "change X to DECIMAL(18,4)" or "change X to TIMESTAMP_NTZ"
    for m in re.finditer(
        rf"\b(?:change|update|set)\s+(?:column\s+|field\s+)?[`'\"]?([a-zA-Z0-9_]+)[`'\"]?(?:\s+type)?\s+to\s+{_DT_PAT}",
        text,
        re.I,
    ):
        col_name = m.group(1)
        new_t = m.group(2).upper()
        for e in project.entities:
            if any(c.physical_name.lower() == col_name.lower() for c in e.columns):
                ops.append(
                    {
                        "op": "update_column",
                        "table": e.physical_name,
                        "layer": e.layer,
                        "column_name": col_name,
                        "updates": {"data_type": new_t},
                    }
                )

    # 8. Add new table: "add/create a new silver/gold table X"
    for m in re.finditer(
        r"\b(?:add|create)\s+(?:a\s+)?(?:new\s+)?(bronze_raw|bronze_hydrate|bronze|silver|gold)?\s*(?:dim|fact|kimball)?\s*(?:table|entity)\s+(?:named\s+|called\s+)?[`'\"]?([a-zA-Z0-9_]+)[`'\"]?",
        text,
        re.I,
    ):
        layer_raw = (m.group(1) or "SILVER").upper()
        layer = "BRONZE_HYDRATE" if layer_raw == "BRONZE" else layer_raw
        tname = m.group(2)
        if tname.lower() in ("named", "called", "with", "in", "to"):
            continue
        tkind = "DIM" if (layer == "GOLD" and "dim" in lower) else ("FACT" if (layer == "GOLD" and "fact" in lower) else "TABLE")
        cat = standards.get("catalog_templates", {}).get(layer, f"{env}_{layer.lower()}").format(env=env)
        pk_name = f"{tname}_key" if tkind == "DIM" else f"{tname}_id"
        ops.append(
            {
                "op": "add_entity",
                "entity": {
                    "layer": layer,
                    "table_kind": tkind,
                    "physical_name": tname,
                    "logical_name": _humanize(tname),
                    "catalog_name": cat,
                    "schema_name": project.domain or "core",
                    "description": f"Created by Co-Architect per architect request: {text[:160]}",
                    "scd_type": "SCD2" if tkind == "DIM" else "NONE",
                    "columns": [
                        {
                            "physical_name": pk_name,
                            "logical_name": _humanize(pk_name),
                            "data_type": "BIGINT",
                            "nullable": False,
                            "is_pk": True,
                            "is_fk": False,
                            "is_pii": False,
                            "description": f"Surrogate primary key for {tname}",
                        }
                    ],
                },
            }
        )

    if ops:
        msg = f"Prepared {len(ops)} surgical model modification(s) based on your feedback. Review the checklist below and click Apply Changes."
    else:
        msg = (
            "I couldn't map that feedback to specific table/column operations in Deterministic Demo Mode. "
            "Try explicit phrasing like 'Add column settlement_ts (TIMESTAMP) to pymt_event_notification', "
            "'Remove column metadata_version from pymt_event_notification', 'Remove table cust', or configure a live BYO-LLM in Settings for open-ended refactoring."
        )
    return msg, ops


def _standardize_operations(
    project: Project,
    operations: list[dict[str, Any]],
    standards: dict[str, Any],
) -> list[dict[str, Any]]:
    """Deterministically applies approved corporate naming & global casing standards to proposed AI edits."""
    cleaned: list[dict[str, Any]] = []
    for op in operations:
        kind = (op.get("op") or "").strip().lower()
        if kind == "add_column":
            ent = _find_entity(project, op.get("table", ""), op.get("layer"))
            layer = (ent.layer if ent else (op.get("layer") or "SILVER")).upper()
            tkind = ent.table_kind if ent else "TABLE"
            col = dict(op.get("column") or {})
            raw_c = col.get("physical_name") or col.get("logical_name") or "new_col"
            std_name, std_type = standardize_column_name(
                raw_c, layer, standards, col.get("data_type", "STRING"), col.get("is_pk", False), tkind
            )
            col["physical_name"] = std_name
            col["data_type"] = col.get("data_type") or std_type
            col["logical_name"] = col.get("logical_name") or _humanize(raw_c)
            cleaned.append({**op, "op": "add_column", "layer": layer, "column": col})
        elif kind == "add_entity":
            ent_data = dict(op.get("entity") or {})
            layer = (ent_data.get("layer") or "SILVER").upper()
            tkind = (ent_data.get("table_kind") or "TABLE").upper()
            raw_t = ent_data.get("physical_name") or ent_data.get("logical_name") or "new_table"
            ent_data["layer"] = layer
            ent_data["table_kind"] = tkind
            ent_data["physical_name"] = standardize_table_name(raw_t, layer, tkind, standards)
            ent_data["logical_name"] = ent_data.get("logical_name") or _humanize(raw_t)
            std_cols = []
            for c in ent_data.get("columns", []):
                c_copy = dict(c)
                raw_c = c_copy.get("physical_name") or c_copy.get("logical_name") or "col"
                sn, st = standardize_column_name(
                    raw_c, layer, standards, c_copy.get("data_type", "STRING"), c_copy.get("is_pk", False), tkind
                )
                c_copy["physical_name"] = sn
                c_copy["data_type"] = c_copy.get("data_type") or st
                c_copy["logical_name"] = c_copy.get("logical_name") or _humanize(raw_c)
                std_cols.append(c_copy)
            ent_data["columns"] = std_cols
            cleaned.append({"op": "add_entity", "entity": ent_data})
        elif kind in (
            "update_column",
            "remove_column",
            "update_entity",
            "remove_entity",
            "add_relationship",
            "remove_relationship",
            "add_mapping",
            "add_metric_view",
        ):
            cleaned.append({**op, "op": kind})
    return cleaned


def describe_operations(operations: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Produces crisp UI preview badges for each surgical operation."""
    items: list[dict[str, str]] = []
    for op in operations:
        k = op.get("op")
        if k == "add_entity":
            e = op.get("entity") or {}
            items.append(
                {
                    "action": "ADD",
                    "summary": f"Add [{e.get('layer')}] table `{e.get('physical_name')}` ({len(e.get('columns', []))} columns)",
                }
            )
        elif k == "update_entity":
            u = op.get("updates") or {}
            items.append(
                {
                    "action": "UPDATE",
                    "summary": f"Update table `{op.get('table')}` → {', '.join(f'{x}={y}' for x, y in u.items())}",
                }
            )
        elif k == "remove_entity":
            items.append(
                {
                    "action": "REMOVE",
                    "summary": f"Remove table `{op.get('table')}`" + (f" ({op.get('layer')})" if op.get("layer") else ""),
                }
            )
        elif k == "add_column":
            c = op.get("column") or {}
            nn = " NOT NULL" if not c.get("nullable", True) else ""
            pii = " [PII]" if c.get("is_pii") else ""
            items.append(
                {
                    "action": "ADD",
                    "summary": f"Add column `{c.get('physical_name')}` ({c.get('data_type')}{nn}{pii}) to `{op.get('table')}`",
                }
            )
        elif k == "update_column":
            u = op.get("updates") or {}
            items.append(
                {
                    "action": "UPDATE",
                    "summary": f"Update `{op.get('table')}.{op.get('column_name')}` → {', '.join(f'{x}={y}' for x, y in u.items())}",
                }
            )
        elif k == "remove_column":
            items.append(
                {
                    "action": "REMOVE",
                    "summary": f"Remove column `{op.get('column_name')}` from `{op.get('table')}`",
                }
            )
        elif k == "add_relationship":
            items.append(
                {
                    "action": "ADD",
                    "summary": f"Link `{op.get('parent_table')}.{op.get('parent_column')}` ({op.get('cardinality', '1:N')}) → `{op.get('child_table')}.{op.get('child_column')}`",
                }
            )
        elif k == "remove_relationship":
            items.append(
                {
                    "action": "REMOVE",
                    "summary": f"Remove relationship `{op.get('parent_table')}` → `{op.get('child_table')}`",
                }
            )
        elif k == "add_mapping":
            items.append(
                {
                    "action": "ADD",
                    "summary": f"Map [{op.get('mapping_stage', 'BRONZE_TO_SILVER')}] `{op.get('source_table')}.{op.get('source_column')}` → `{op.get('target_table')}.{op.get('target_column')}`",
                }
            )
        elif k == "add_metric_view":
            mv = op.get("metric_view") or op
            items.append(
                {
                    "action": "ADD",
                    "summary": f"Create UC Metric View `{mv.get('physical_name')}` over `{mv.get('source_table', '')}`",
                }
            )
    return items


async def plan_surgical_model_edits(
    project: Project,
    settings_row: Any,
    prompt: str,
    use_llm: bool = True,
) -> dict[str, Any]:
    standards = ensure_complete_standards(json.loads(settings_row.naming_standards_json or "{}"))
    env = settings_row.databricks_default_env or "dev"

    plat = normalize_platform(getattr(project, "target_platform", "databricks"))
    plat_meta = PLATFORM_METADATA[plat]
    compact_model = {
        "project_name": project.name,
        "domain": project.domain,
        "target_platform": plat,
        "allowed_native_types": plat_meta["common_types"],
        "entities": [
            {
                "layer": e.layer,
                "table_kind": e.table_kind,
                "physical_name": e.physical_name,
                "logical_name": e.logical_name,
                "catalog_name": e.catalog_name,
                "schema_name": e.schema_name,
                "scd_type": e.scd_type,
                "columns": [
                    {
                        "physical_name": c.physical_name,
                        "data_type": c.data_type,
                        "nullable": c.nullable,
                        "is_pk": c.is_pk,
                        "is_fk": c.is_fk,
                        "is_pii": c.is_pii,
                    }
                    for c in e.columns
                ],
            }
            for e in project.entities
        ],
        "relationships": [
            {
                "name": r.name,
                "parent_table": next((e.physical_name for e in project.entities if e.id == r.parent_entity_id), ""),
                "parent_column": r.parent_column,
                "child_table": next((e.physical_name for e in project.entities if e.id == r.child_entity_id), ""),
                "child_column": r.child_column,
                "cardinality": r.cardinality,
            }
            for r in project.relationships
        ],
    }

    system_prompt = (
        f"You are an expert Principal Data Warehouse Co-Architect surgically modifying an EXISTING {plat_meta['label']} data model. "
        f"STRICT PLATFORM RULE: Every column data_type MUST be a valid native {plat_meta['short_label']} datatype (e.g., {', '.join(plat_meta['common_types'][:10])}). Never output datatypes from another DBMS. "
        "Return ONLY valid JSON with two keys: 'assistant_message' (concise explanation) and 'operations' (list of atomic ops). "
        "Allowed operation schemas:\n"
        "1) {\"op\":\"add_column\",\"table\":\"<physical_name>\",\"layer\":\"BRONZE_RAW|BRONZE_HYDRATE|SILVER|GOLD\",\"column\":{\"physical_name\":\"...\",\"logical_name\":\"...\",\"data_type\":\"STRING|BIGINT|INT|DECIMAL(18,2)|DATE|TIMESTAMP|BOOLEAN|VARIANT\",\"nullable\":true,\"is_pk\":false,\"is_fk\":false,\"is_pii\":false,\"description\":\"...\"}}\n"
        "2) {\"op\":\"update_column\",\"table\":\"<physical_name>\",\"layer\":\"...\",\"column_name\":\"<existing_col>\",\"updates\":{\"physical_name\":\"...\",\"logical_name\":\"...\",\"data_type\":\"...\",\"nullable\":false,\"is_pk\":false,\"is_fk\":false,\"is_pii\":true,\"description\":\"...\"}}\n"
        "3) {\"op\":\"remove_column\",\"table\":\"<physical_name>\",\"layer\":\"...\",\"column_name\":\"<existing_col>\"}\n"
        "4) {\"op\":\"add_entity\",\"entity\":{\"layer\":\"BRONZE_RAW|BRONZE_HYDRATE|SILVER|GOLD\",\"table_kind\":\"TABLE|DIM|FACT\",\"physical_name\":\"...\",\"logical_name\":\"...\",\"catalog_name\":\"dev_silver\",\"schema_name\":\"...\",\"description\":\"...\",\"scd_type\":\"NONE|SCD1|SCD2\",\"columns\":[...]}}\n"
        "5) {\"op\":\"update_entity\",\"table\":\"<existing_table>\",\"layer\":\"...\",\"updates\":{\"physical_name\":\"...\",\"logical_name\":\"...\",\"description\":\"...\",\"scd_type\":\"...\",\"table_kind\":\"...\"}}\n"
        "6) {\"op\":\"remove_entity\",\"table\":\"<existing_table>\",\"layer\":\"...\"}\n"
        "7) {\"op\":\"add_relationship\",\"parent_table\":\"...\",\"parent_column\":\"...\",\"child_table\":\"...\",\"child_column\":\"...\",\"cardinality\":\"1:N\",\"rely\":true}\n"
        "8) {\"op\":\"remove_relationship\",\"parent_table\":\"...\",\"child_table\":\"...\"}\n"
        "Only modify what the architect asked for. Preserve untouched tables and columns. Obey the provided naming & styling standards."
    )
    user_prompt = json.dumps(
        {
            "current_model": compact_model,
            "identifier_styling": (standards.get("modeling_rules") or {}).get("identifier_styling", {}),
            "catalog_templates": standards.get("catalog_templates", {}),
            "table_prefixes": standards.get("table_prefixes", {}),
            "architect_feedback": prompt,
        }
    )

    provider = (settings_row.llm_provider or "demo").lower()
    warning: str | None = None
    if use_llm and provider != "demo" and (settings_row.llm_api_key or "").strip():
        t0 = time.perf_counter()
        print(f"[Co-Architect Edit] Calling {provider}:{settings_row.llm_model}...", flush=True)
        try:
            llm_out = await asyncio.wait_for(
                call_configured_llm(settings_row, system_prompt, user_prompt),
                timeout=90.0,
            )
            elapsed = round(time.perf_counter() - t0, 1)
            if llm_out and isinstance(llm_out.get("operations"), list):
                ops = _standardize_operations(project, llm_out["operations"], standards)
                return {
                    "assistant_message": llm_out.get("assistant_message")
                    or f"Prepared {len(ops)} surgical model edit(s).",
                    "operations": ops,
                    "preview": describe_operations(ops),
                    "engine_used": f"{provider}:{settings_row.llm_model} ({elapsed}s)",
                    "warning": None,
                }
            warning = f"LLM ({provider}:{settings_row.llm_model}) did not return an operations list; fell back to Smart Parser."
        except asyncio.TimeoutError:
            warning = f"LLM ({provider}:{settings_row.llm_model}) timed out after 90s; used Smart Parser fallback."
        except Exception as exc:
            warning = f"LLM ({provider}:{settings_row.llm_model}) error: {str(exc)[:180]}; used Smart Parser fallback."
            print(f"[Co-Architect Edit] ERROR: {exc}", flush=True)

    msg, raw_ops = _deterministic_parse_edit_prompt(project, prompt, standards, env)
    ops = _standardize_operations(project, raw_ops, standards)
    return {
        "assistant_message": msg,
        "operations": ops,
        "preview": describe_operations(ops),
        "engine_used": "Co-Architect Smart Parser (Deterministic)",
        "warning": warning,
    }


def validate_operations_datatypes(project: Project, operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Validates every column datatype inside a batch of surgical operations against `project.target_platform`.
    Returns a list of structured violation dicts (empty list means 100% valid for the target platform).
    """
    plat = normalize_platform(getattr(project, "target_platform", "databricks"))
    violations: list[dict[str, Any]] = []
    for op in operations:
        kind = (op.get("op") or "").strip().lower()
        if kind == "add_entity":
            e = op.get("entity") or {}
            tname = e.get("physical_name", "new_table")
            for c in e.get("columns") or []:
                dt = c.get("data_type") or PLATFORM_METADATA[plat]["default_string"]
                chk = validate_datatype(dt, plat)
                if not chk["valid"]:
                    violations.append(
                        {
                            "op": kind,
                            "table": tname,
                            "column": c.get("physical_name", ""),
                            **chk,
                        }
                    )
        elif kind == "add_column":
            c = op.get("column") or {}
            dt = c.get("data_type") or PLATFORM_METADATA[plat]["default_string"]
            chk = validate_datatype(dt, plat)
            if not chk["valid"]:
                violations.append(
                    {
                        "op": kind,
                        "table": op.get("table", ""),
                        "column": c.get("physical_name", ""),
                        **chk,
                    }
                )
        elif kind == "update_column":
            u = op.get("updates") or {}
            if "data_type" in u and u["data_type"] is not None:
                chk = validate_datatype(u["data_type"], plat)
                if not chk["valid"]:
                    violations.append(
                        {
                            "op": kind,
                            "table": op.get("table", ""),
                            "column": op.get("column_name", ""),
                            **chk,
                        }
                    )
    return violations


def apply_surgical_model_edits(
    db: Session,
    project: Project,
    operations: list[dict[str, Any]],
    strict_datatypes: bool = True,
) -> dict[str, Any]:
    """Atomically applies a validated list of surgical operations to the open project."""
    if strict_datatypes:
        violations = validate_operations_datatypes(project, operations)
        if violations:
            plat = normalize_platform(getattr(project, "target_platform", "databricks"))
            details = "; ".join(
                f"{v['table']}.{v['column']}: {v['message']}" for v in violations[:6]
            )
            raise ValueError(
                f"Blocked invalid physical datatype(s) for target platform '{PLATFORM_METADATA[plat]['short_label']}': {details}"
            )
    applied_log: list[str] = []

    for op in operations:
        kind = (op.get("op") or "").strip().lower()

        if kind == "remove_entity":
            ent = _find_entity(project, op.get("table", ""), op.get("layer"))
            if ent:
                db.query(Relationship).filter(
                    (Relationship.parent_entity_id == ent.id) | (Relationship.child_entity_id == ent.id)
                ).delete(synchronize_session=False)
                db.query(ColumnMapping).filter(
                    (ColumnMapping.source_entity_id == ent.id) | (ColumnMapping.target_entity_id == ent.id)
                ).delete(synchronize_session=False)
                db.query(MetricView).filter(MetricView.source_entity_id == ent.id).update(
                    {"source_entity_id": None}, synchronize_session=False
                )
                name_str = f"[{ent.layer}] {ent.physical_name}"
                db.delete(ent)
                db.flush()
                db.refresh(project)
                applied_log.append(f"Removed table {name_str}")

        elif kind == "add_entity":
            e = op.get("entity") or {}
            layer = (e.get("layer") or "SILVER").upper()
            same_layer = [x for x in project.entities if x.layer == layer]
            next_y = (
                max((x.pos_y or 70.0) + max(240.0, 110.0 + len(x.columns) * 26.0) + 70.0 for x in same_layer)
                if same_layer
                else 70.0
            )
            ent = Entity(
                project_id=project.id,
                layer=layer,
                table_kind=(e.get("table_kind") or "TABLE").upper(),
                logical_name=e.get("logical_name") or _humanize(e.get("physical_name", "table")),
                physical_name=e.get("physical_name") or "new_table",
                catalog_name=e.get("catalog_name") or f"dev_{layer.lower().split('_')[0]}",
                schema_name=e.get("schema_name") or project.domain or "core",
                description=e.get("description") or "",
                source_system=e.get("source_system") or "Co-Architect",
                source_format=e.get("source_format") or "DELTA",
                subject_area=project.domain or "General",
                scd_type=e.get("scd_type") or "NONE",
                liquid_clustering_json=json.dumps(e.get("liquid_clustering", [])),
                tags_json=json.dumps({"layer": layer.lower(), "authored_by": "co_architect"}),
                pos_x=LAYER_X.get(layer, 860.0),
                pos_y=next_y,
            )
            db.add(ent)
            db.flush()
            for idx, c in enumerate(e.get("columns", [])):
                db.add(
                    ColumnDef(
                        entity_id=ent.id,
                        ordinal=idx,
                        logical_name=c.get("logical_name") or _humanize(c.get("physical_name", "col")),
                        physical_name=c.get("physical_name") or f"col_{idx}",
                        data_type=c.get("data_type") or "STRING",
                        nullable=c.get("nullable", True),
                        is_pk=c.get("is_pk", False),
                        is_fk=c.get("is_fk", False),
                        is_pii=c.get("is_pii", False),
                        description=c.get("description") or "",
                        source_path=c.get("source_path") or "",
                    )
                )
            db.flush()
            db.refresh(project)
            applied_log.append(f"Added table [{layer}] {ent.physical_name} ({len(e.get('columns', []))} cols)")

        elif kind == "update_entity":
            ent = _find_entity(project, op.get("table", ""), op.get("layer"))
            u = op.get("updates") or {}
            if ent and u:
                old_name = ent.physical_name
                for f in ("physical_name", "logical_name", "description", "scd_type", "table_kind", "catalog_name", "schema_name"):
                    if f in u and u[f] is not None:
                        setattr(ent, f, u[f])
                db.flush()
                applied_log.append(f"Updated table {old_name} → {ent.physical_name}")

        elif kind == "add_column":
            ent = _find_entity(project, op.get("table", ""), op.get("layer"))
            c = op.get("column") or {}
            if ent and c.get("physical_name"):
                exists = any(x.physical_name.lower() == c["physical_name"].lower() for x in ent.columns)
                if not exists:
                    db.add(
                        ColumnDef(
                            entity_id=ent.id,
                            ordinal=len(ent.columns),
                            logical_name=c.get("logical_name") or _humanize(c["physical_name"]),
                            physical_name=c["physical_name"],
                            data_type=c.get("data_type") or "STRING",
                            nullable=c.get("nullable", True),
                            is_pk=c.get("is_pk", False),
                            is_fk=c.get("is_fk", False),
                            is_pii=c.get("is_pii", False),
                            description=c.get("description") or "",
                            source_path=c.get("source_path") or "",
                        )
                    )
                    db.flush()
                    db.refresh(ent)
                    applied_log.append(f"Added column {ent.physical_name}.{c['physical_name']} ({c.get('data_type', 'STRING')})")

        elif kind == "update_column":
            ent = _find_entity(project, op.get("table", ""), op.get("layer"))
            u = op.get("updates") or {}
            col_ref = (op.get("column_name") or "").lower()
            if ent and col_ref and u:
                col = next((x for x in ent.columns if x.physical_name.lower() == col_ref), None)
                if col:
                    old_c = col.physical_name
                    for f in ("physical_name", "logical_name", "data_type", "nullable", "is_pk", "is_fk", "is_pii", "description"):
                        if f in u and u[f] is not None:
                            setattr(col, f, u[f])
                    db.flush()
                    applied_log.append(f"Updated column {ent.physical_name}.{old_c}")

        elif kind == "remove_column":
            ent = _find_entity(project, op.get("table", ""), op.get("layer"))
            col_ref = (op.get("column_name") or "").lower()
            if ent and col_ref:
                col = next((x for x in ent.columns if x.physical_name.lower() == col_ref), None)
                if col:
                    db.query(ColumnMapping).filter(
                        ((ColumnMapping.source_entity_id == ent.id) & (ColumnMapping.source_column_name == col.physical_name))
                        | ((ColumnMapping.target_entity_id == ent.id) & (ColumnMapping.target_column_name == col.physical_name))
                    ).delete(synchronize_session=False)
                    db.delete(col)
                    db.flush()
                    db.refresh(ent)
                    applied_log.append(f"Removed column {ent.physical_name}.{col_ref}")

        elif kind == "add_relationship":
            p_ent = _find_entity(project, op.get("parent_table", ""))
            c_ent = _find_entity(project, op.get("child_table", ""))
            if p_ent and c_ent:
                p_col = op.get("parent_column") or next((c.physical_name for c in p_ent.columns if c.is_pk), "id")
                c_col = op.get("child_column") or p_col
                db.add(
                    Relationship(
                        project_id=project.id,
                        name=op.get("name") or f"fk_{c_ent.physical_name}_{p_ent.physical_name}",
                        parent_entity_id=p_ent.id,
                        parent_column=p_col,
                        child_entity_id=c_ent.id,
                        child_column=c_col,
                        cardinality=op.get("cardinality") or "1:N",
                        rely=op.get("rely", True),
                        description="Created by Co-Architect",
                    )
                )
                db.flush()
                applied_log.append(f"Linked {p_ent.physical_name}.{p_col} → {c_ent.physical_name}.{c_col}")

        elif kind == "remove_relationship":
            p_ent = _find_entity(project, op.get("parent_table", ""))
            c_ent = _find_entity(project, op.get("child_table", ""))
            if p_ent and c_ent:
                deleted = (
                    db.query(Relationship)
                    .filter(Relationship.parent_entity_id == p_ent.id, Relationship.child_entity_id == c_ent.id)
                    .delete(synchronize_session=False)
                )
                if deleted:
                    applied_log.append(f"Removed link {p_ent.physical_name} → {c_ent.physical_name}")

        elif kind == "add_mapping":
            stage = (op.get("mapping_stage") or "BRONZE_TO_SILVER").strip().upper()
            src_layer = op.get("source_layer") or ("BRONZE_RAW" if stage == "RAW_TO_HYDRATE" else ("SILVER" if stage == "SILVER_TO_GOLD" else "BRONZE"))
            tgt_layer = op.get("target_layer") or ("BRONZE_HYDRATE" if stage == "RAW_TO_HYDRATE" else ("GOLD" if stage == "SILVER_TO_GOLD" else "SILVER"))
            s_ent = _find_entity(project, op.get("source_table", ""), src_layer) or _find_entity(project, op.get("source_table", ""))
            t_ent = _find_entity(project, op.get("target_table", ""), tgt_layer) or _find_entity(project, op.get("target_table", ""))
            if s_ent and t_ent and op.get("source_column") and op.get("target_column"):
                db.add(
                    ColumnMapping(
                        project_id=project.id,
                        mapping_stage=stage,
                        source_entity_id=s_ent.id,
                        source_column_name=op["source_column"],
                        target_entity_id=t_ent.id,
                        target_column_name=op["target_column"],
                        transformation_rule=op.get("transformation_rule") or "Direct mapping",
                        dq_rule=op.get("dq_rule") or "",
                        notes=op.get("notes") or "Authored via IDE Co-Architect",
                    )
                )
                db.flush()
                applied_log.append(
                    f"Mapped {s_ent.physical_name}.{op['source_column']} → {t_ent.physical_name}.{op['target_column']} ({stage})"
                )

        elif kind == "add_metric_view":
            mv = op.get("metric_view") or op
            phys = (mv.get("physical_name") or "").strip()
            if phys:
                src_ent = _find_entity(project, mv.get("source_table", ""), "GOLD") or _find_entity(project, mv.get("source_table", ""))
                mv_y = 70.0 + len(project.metric_views) * 260.0
                db.add(
                    MetricView(
                        project_id=project.id,
                        logical_name=mv.get("logical_name") or _humanize(phys),
                        physical_name=phys,
                        catalog_name=mv.get("catalog_name") or "dev_gold",
                        schema_name=mv.get("schema_name") or project.domain or "commerce",
                        source_entity_id=src_ent.id if src_ent else None,
                        description=mv.get("description") or f"Unity Catalog Metric View {phys}.",
                        dimensions_json=json.dumps(mv.get("dimensions") or []),
                        measures_json=json.dumps(mv.get("measures") or []),
                        joins_json=json.dumps(mv.get("joins") or []),
                        filters_json=json.dumps(mv.get("filters") or []),
                        pos_x=1720.0,
                        pos_y=mv_y,
                    )
                )
                db.flush()
                db.refresh(project)
                applied_log.append(f"Created UC Metric View {phys}")

    db.commit()
    db.refresh(project)
    return {"applied_count": len(applied_log), "applied_log": applied_log}
