import json
from typing import Any
from sqlalchemy.orm import Session

from app.models import (
    ColumnDef,
    ColumnMapping,
    Entity,
    MetricView,
    ModelVersionSnapshot,
    Project,
    Relationship,
)
from app.services.multi_dialect import map_delta_type_to_dialect


def project_to_snapshot_dict(project: Project) -> dict[str, Any]:
    """Serializes a Project into a canonical, immutable dictionary for Complete Compare & Rollback."""
    ent_name_by_id = {e.id: e.physical_name for e in project.entities}
    ent_layer_by_id = {e.id: e.layer for e in project.entities}
    return {
        "project_id": project.id,
        "name": project.name,
        "domain": project.domain,
        "version_tag": project.version_tag,
        "revision": project.revision or 1,
        "status": project.status,
        "entities": [
            {
                "layer": e.layer,
                "table_kind": e.table_kind,
                "logical_name": e.logical_name,
                "physical_name": e.physical_name,
                "catalog_name": e.catalog_name,
                "schema_name": e.schema_name,
                "description": e.description,
                "source_system": e.source_system,
                "source_format": e.source_format,
                "subject_area": e.subject_area,
                "scd_type": e.scd_type,
                "liquid_clustering": json.loads(e.liquid_clustering_json or "[]"),
                "tags": json.loads(e.tags_json or "{}"),
                "pos_x": e.pos_x,
                "pos_y": e.pos_y,
                "columns": [
                    {
                        "ordinal": c.ordinal,
                        "logical_name": c.logical_name,
                        "physical_name": c.physical_name,
                        "data_type": c.data_type,
                        "nullable": c.nullable,
                        "is_pk": c.is_pk,
                        "is_fk": c.is_fk,
                        "is_pii": c.is_pii,
                        "default_value": c.default_value,
                        "description": c.description,
                        "source_path": c.source_path,
                    }
                    for c in e.columns
                ],
            }
            for e in project.entities
        ],
        "relationships": [
            {
                "name": r.name,
                "parent_table": ent_name_by_id.get(r.parent_entity_id, ""),
                "parent_layer": ent_layer_by_id.get(r.parent_entity_id, ""),
                "parent_column": r.parent_column,
                "child_table": ent_name_by_id.get(r.child_entity_id, ""),
                "child_layer": ent_layer_by_id.get(r.child_entity_id, ""),
                "child_column": r.child_column,
                "cardinality": r.cardinality,
                "rely": r.rely,
                "description": r.description,
            }
            for r in project.relationships
        ],
        "mappings": [
            {
                "mapping_stage": m.mapping_stage,
                "source_table": ent_name_by_id.get(m.source_entity_id, ""),
                "source_layer": ent_layer_by_id.get(m.source_entity_id, ""),
                "source_column_name": m.source_column_name,
                "target_table": ent_name_by_id.get(m.target_entity_id, ""),
                "target_layer": ent_layer_by_id.get(m.target_entity_id, ""),
                "target_column_name": m.target_column_name,
                "transformation_rule": m.transformation_rule,
                "dq_rule": m.dq_rule,
                "notes": m.notes,
            }
            for m in project.mappings
        ],
        "metric_views": [
            {
                "logical_name": mv.logical_name,
                "physical_name": mv.physical_name,
                "catalog_name": mv.catalog_name,
                "schema_name": mv.schema_name,
                "source_table": ent_name_by_id.get(mv.source_entity_id, "") if mv.source_entity_id else "",
                "description": mv.description,
                "dimensions": json.loads(mv.dimensions_json or "[]"),
                "measures": json.loads(mv.measures_json or "[]"),
                "joins": json.loads(mv.joins_json or "[]"),
                "filters": json.loads(mv.filters_json or "[]"),
                "pos_x": mv.pos_x,
                "pos_y": mv.pos_y,
            }
            for mv in project.metric_views
        ],
    }


def capture_project_snapshot(
    db: Session,
    project: Project,
    label: str = "",
    created_by: str = "System",
) -> ModelVersionSnapshot:
    """Persists an immutable snapshot of the project's current schema state."""
    state = project_to_snapshot_dict(project)
    snap = ModelVersionSnapshot(
        project_id=project.id,
        version_tag=project.version_tag,
        revision=project.revision or 1,
        label=label.strip() or f"{project.version_tag} ({project.status})",
        status_at_snapshot=project.status,
        created_by=created_by or project.created_by or "System",
        entity_count=len(state["entities"]),
        relationship_count=len(state["relationships"]),
        mapping_count=len(state["mappings"]),
        metric_view_count=len(state["metric_views"]),
        snapshot_json=json.dumps(state),
    )
    db.add(snap)
    db.flush()
    return snap


def _esc(val: str) -> str:
    return (val or "").replace("'", "''")


def _fmt_fqn(ent: dict[str, Any], dialect: str, target_env: str) -> str:
    cat = ent.get("catalog_name", f"{target_env}_silver")
    if cat.startswith(("dev_", "qa_", "preprod_", "prod_")):
        cat = f"{target_env}_{cat.split('_', 1)[1]}"
    schema = ent.get("schema_name", "core")
    tbl = ent.get("physical_name", "")
    d = dialect.lower()
    if d == "postgres":
        return f'"{schema}"."{tbl}"'
    if d == "bigquery":
        return f"`{cat}.{schema}.{tbl}`"
    if d == "snowflake":
        return f'"{cat}"."{schema}"."{tbl}"'
    return f"`{cat}`.`{schema}`.`{tbl}`"


def _fmt_col(col_name: str, dialect: str) -> str:
    return f'"{col_name}"' if dialect.lower() in ("snowflake", "postgres") else f"`{col_name}`"


def _is_breaking_type_change(old_t: str, new_t: str) -> bool:
    o, n = (old_t or "").upper().strip(), (new_t or "").upper().strip()
    if o == n:
        return False
    safe_widenings = {
        ("INT", "BIGINT"),
        ("INT", "DOUBLE"),
        ("INT", "STRING"),
        ("BIGINT", "STRING"),
        ("DATE", "TIMESTAMP"),
        ("FLOAT", "DOUBLE"),
    }
    return (o, n) not in safe_widenings


def compute_model_diff(
    base_state: dict[str, Any],
    target_state: dict[str, Any],
    base_label: str = "Baseline",
    target_label: str = "Target",
    dialect: str = "databricks",
    target_env: str = "dev",
) -> dict[str, Any]:
    """
    Erwin-style Complete Compare structural diff engine.
    Compares base_state -> target_state across tables, columns, data types, constraints, tags,
    relationships, and UC Metric Views, flagging breaking changes and emitting safe ALTER TABLE migration SQL.
    """
    d = (dialect or "databricks").lower()
    base_ents = {(e.get("layer", ""), e.get("physical_name", "").lower()): e for e in base_state.get("entities", [])}
    tgt_ents = {(e.get("layer", ""), e.get("physical_name", "").lower()): e for e in target_state.get("entities", [])}

    changes: list[dict[str, Any]] = []
    alter_stmts: list[str] = [
        f"-- =====================================================================",
        f"-- LakeModel AI — Complete Compare Migration Script ({d.upper()})",
        f"-- From: {base_label}  -->  To: {target_label}  (Env: {target_env.upper()})",
        f"-- =====================================================================",
        "",
    ]

    counts = {
        "added_tables": 0,
        "removed_tables": 0,
        "modified_tables": 0,
        "added_columns": 0,
        "removed_columns": 0,
        "modified_columns": 0,
        "relationship_changes": 0,
        "metric_view_changes": 0,
        "breaking_changes": 0,
    }

    # 1. Added & Modified Tables
    for key, t_ent in sorted(tgt_ents.items()):
        fqn = _fmt_fqn(t_ent, d, target_env)
        if key not in base_ents:
            counts["added_tables"] += 1
            changes.append(
                {
                    "category": "TABLE",
                    "action": "ADDED",
                    "breaking": False,
                    "layer": t_ent.get("layer", ""),
                    "table": t_ent.get("physical_name", ""),
                    "summary": f"Added [{t_ent.get('layer')}] table `{t_ent.get('physical_name')}` ({len(t_ent.get('columns', []))} columns)",
                    "column_changes": [],
                }
            )
            col_defs = []
            for c in t_ent.get("columns", []):
                dt = map_delta_type_to_dialect(c.get("data_type", "STRING"), d)
                nn = " NOT NULL" if (not c.get("nullable", True) or c.get("is_pk")) else ""
                col_defs.append(f"  {_fmt_col(c['physical_name'], d)} {dt}{nn}")
            using_clause = "\nUSING DELTA" if d == "databricks" else ("\nUSING ICEBERG" if d == "iceberg" else "")
            alter_stmts.append(
                f"-- [ADDED TABLE] {t_ent.get('physical_name')}\n"
                f"CREATE TABLE IF NOT EXISTS {fqn} (\n" + ",\n".join(col_defs) + f"\n){using_clause};\n"
            )
            continue

        b_ent = base_ents[key]
        table_prop_diffs: list[dict[str, Any]] = []
        col_diffs: list[dict[str, Any]] = []
        table_alters: list[str] = []

        # Compare table-level properties
        if (b_ent.get("description") or "") != (t_ent.get("description") or ""):
            table_prop_diffs.append(
                {"property": "description", "before": b_ent.get("description") or "", "after": t_ent.get("description") or ""}
            )
            if d == "databricks":
                table_alters.append(f"COMMENT ON TABLE {fqn} IS '{_esc(t_ent.get('description', ''))}';")
            elif d == "snowflake":
                table_alters.append(f"ALTER TABLE {fqn} SET COMMENT = '{_esc(t_ent.get('description', ''))}';")
            elif d == "postgres":
                table_alters.append(f"COMMENT ON TABLE {fqn} IS '{_esc(t_ent.get('description', ''))}';")

        if (b_ent.get("liquid_clustering") or []) != (t_ent.get("liquid_clustering") or []):
            table_prop_diffs.append(
                {
                    "property": "clustering_keys",
                    "before": ", ".join(b_ent.get("liquid_clustering") or []),
                    "after": ", ".join(t_ent.get("liquid_clustering") or []),
                }
            )
            new_cl = t_ent.get("liquid_clustering") or []
            if d == "databricks":
                cl_sql = f"({', '.join(_fmt_col(x, d) for x in new_cl)})" if new_cl else "NONE"
                table_alters.append(f"ALTER TABLE {fqn} CLUSTER BY {cl_sql};")
            elif d == "snowflake" and new_cl:
                table_alters.append(f"ALTER TABLE {fqn} CLUSTER BY ({', '.join(_fmt_col(x, d) for x in new_cl)});")

        if (b_ent.get("scd_type") or "NONE") != (t_ent.get("scd_type") or "NONE"):
            table_prop_diffs.append(
                {"property": "scd_type", "before": b_ent.get("scd_type") or "NONE", "after": t_ent.get("scd_type") or "NONE"}
            )
            if d == "databricks":
                table_alters.append(f"ALTER TABLE {fqn} SET TBLPROPERTIES ('lakemodel.scd_type' = '{t_ent.get('scd_type', 'NONE')}');")

        # Compare columns
        b_cols = {c["physical_name"].lower(): c for c in b_ent.get("columns", [])}
        t_cols = {c["physical_name"].lower(): c for c in t_ent.get("columns", [])}

        for ck, tc in t_cols.items():
            c_name = tc["physical_name"]
            c_type = map_delta_type_to_dialect(tc.get("data_type", "STRING"), d)
            if ck not in b_cols:
                counts["added_columns"] += 1
                col_diffs.append(
                    {
                        "action": "ADDED",
                        "breaking": False,
                        "column": c_name,
                        "before": "",
                        "after": f"{tc.get('data_type')}{' NOT NULL' if not tc.get('nullable', True) else ''}{' [PII]' if tc.get('is_pii') else ''}",
                    }
                )
                if d in ("databricks", "iceberg"):
                    cmt = f" COMMENT '{_esc(tc.get('description', ''))}'" if tc.get("description") else ""
                    table_alters.append(f"ALTER TABLE {fqn} ADD COLUMNS ({_fmt_col(c_name, d)} {c_type}{cmt});")
                else:
                    table_alters.append(f"ALTER TABLE {fqn} ADD COLUMN {_fmt_col(c_name, d)} {c_type};")
                if tc.get("is_pii") and d == "databricks":
                    table_alters.append(
                        f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} SET TAGS ('pii' = 'true', 'classification' = 'confidential');"
                    )
            else:
                bc = b_cols[ck]
                diffs_for_col: list[str] = []
                is_brk = False
                if (bc.get("data_type") or "").upper() != (tc.get("data_type") or "").upper():
                    brk_t = _is_breaking_type_change(bc.get("data_type", ""), tc.get("data_type", ""))
                    is_brk = is_brk or brk_t
                    diffs_for_col.append(f"type: {bc.get('data_type')} → {tc.get('data_type')}")
                    if d == "databricks":
                        if brk_t:
                            table_alters.append(
                                f"-- BREAKING TYPE CHANGE: {c_name} ({bc.get('data_type')} -> {tc.get('data_type')}); requires column mapping or backfill"
                            )
                        table_alters.append(f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} TYPE {c_type};")
                    elif d == "snowflake":
                        table_alters.append(f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} SET DATA TYPE {c_type};")
                    elif d == "postgres":
                        table_alters.append(f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} TYPE {c_type};")
                    else:
                        table_alters.append(f"-- ALTER COLUMN TYPE ({d}): {fqn}.{c_name} -> {c_type}")

                if bool(bc.get("nullable", True)) != bool(tc.get("nullable", True)):
                    if bc.get("nullable", True) and not tc.get("nullable", True):
                        is_brk = True
                    diffs_for_col.append(f"nullable: {bc.get('nullable')} → {tc.get('nullable')}")
                    if d == "databricks":
                        action_nn = "SET NOT NULL" if not tc.get("nullable", True) else "DROP NOT NULL"
                        table_alters.append(f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} {action_nn};")
                    elif d in ("snowflake", "postgres"):
                        action_nn = "SET NOT NULL" if not tc.get("nullable", True) else "DROP NOT NULL"
                        table_alters.append(f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} {action_nn};")

                if bool(bc.get("is_pk", False)) != bool(tc.get("is_pk", False)):
                    is_brk = True
                    diffs_for_col.append(f"PK: {bc.get('is_pk')} → {tc.get('is_pk')}")

                if bool(bc.get("is_pii", False)) != bool(tc.get("is_pii", False)):
                    diffs_for_col.append(f"PII: {bc.get('is_pii')} → {tc.get('is_pii')}")
                    if d == "databricks":
                        if tc.get("is_pii"):
                            table_alters.append(
                                f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} SET TAGS ('pii' = 'true', 'classification' = 'confidential');"
                            )
                        else:
                            table_alters.append(
                                f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} UNSET TAGS ('pii', 'classification');"
                            )

                if (bc.get("description") or "") != (tc.get("description") or ""):
                    diffs_for_col.append("description updated")
                    if d == "databricks":
                        table_alters.append(
                            f"ALTER TABLE {fqn} ALTER COLUMN {_fmt_col(c_name, d)} COMMENT '{_esc(tc.get('description', ''))}';"
                        )

                if diffs_for_col:
                    counts["modified_columns"] += 1
                    if is_brk:
                        counts["breaking_changes"] += 1
                    col_diffs.append(
                        {
                            "action": "MODIFIED",
                            "breaking": is_brk,
                            "column": c_name,
                            "before": f"{bc.get('data_type')}",
                            "after": "; ".join(diffs_for_col),
                        }
                    )

        for ck, bc in b_cols.items():
            if ck not in t_cols:
                counts["removed_columns"] += 1
                counts["breaking_changes"] += 1
                c_name = bc["physical_name"]
                col_diffs.append(
                    {
                        "action": "REMOVED",
                        "breaking": True,
                        "column": c_name,
                        "before": f"{bc.get('data_type')}",
                        "after": "(dropped)",
                    }
                )
                table_alters.append(
                    f"-- BREAKING CHANGE: Dropping column `{c_name}` from {fqn} (verify downstream S2T/BI impact first!)"
                )
                if d == "databricks":
                    table_alters.append(
                        f"-- Requires delta.columnMapping.mode = 'name'\n"
                        f"ALTER TABLE {fqn} DROP COLUMN {_fmt_col(c_name, d)};"
                    )
                else:
                    table_alters.append(f"ALTER TABLE {fqn} DROP COLUMN {_fmt_col(c_name, d)};")

        if table_prop_diffs or col_diffs:
            counts["modified_tables"] += 1
            has_brk = any(c["breaking"] for c in col_diffs)
            changes.append(
                {
                    "category": "TABLE",
                    "action": "MODIFIED",
                    "breaking": has_brk,
                    "layer": t_ent.get("layer", ""),
                    "table": t_ent.get("physical_name", ""),
                    "summary": f"Modified [{t_ent.get('layer')}] `{t_ent.get('physical_name')}`: {len(col_diffs)} column diff(s), {len(table_prop_diffs)} property diff(s)",
                    "property_changes": table_prop_diffs,
                    "column_changes": col_diffs,
                }
            )
            if table_alters:
                alter_stmts.append(f"-- [MODIFIED TABLE] {t_ent.get('physical_name')}\n" + "\n".join(table_alters) + "\n")

    # 2. Removed Tables
    for key, b_ent in sorted(base_ents.items()):
        if key not in tgt_ents:
            counts["removed_tables"] += 1
            counts["breaking_changes"] += 1
            fqn = _fmt_fqn(b_ent, d, target_env)
            changes.append(
                {
                    "category": "TABLE",
                    "action": "REMOVED",
                    "breaking": True,
                    "layer": b_ent.get("layer", ""),
                    "table": b_ent.get("physical_name", ""),
                    "summary": f"Removed [{b_ent.get('layer')}] table `{b_ent.get('physical_name')}` ({len(b_ent.get('columns', []))} columns)",
                    "column_changes": [],
                }
            )
            alter_stmts.append(
                f"-- BREAKING CHANGE [REMOVED TABLE]: Uncomment only after draining downstream consumers\n"
                f"-- DROP TABLE IF EXISTS {fqn};\n"
            )

    # 3. Relationships Diff
    def _rel_sig(r: dict[str, Any]) -> tuple[str, str, str, str]:
        return (
            (r.get("parent_table") or "").lower(),
            (r.get("parent_column") or "").lower(),
            (r.get("child_table") or "").lower(),
            (r.get("child_column") or "").lower(),
        )

    b_rels = {_rel_sig(r): r for r in base_state.get("relationships", [])}
    t_rels = {_rel_sig(r): r for r in target_state.get("relationships", [])}
    for sig, r in t_rels.items():
        if sig not in b_rels:
            counts["relationship_changes"] += 1
            changes.append(
                {
                    "category": "RELATIONSHIP",
                    "action": "ADDED",
                    "breaking": False,
                    "layer": r.get("child_layer", "SILVER"),
                    "table": r.get("child_table", ""),
                    "summary": f"Added FK `{r.get('parent_table')}.{r.get('parent_column')}` ({r.get('cardinality', '1:N')}) → `{r.get('child_table')}.{r.get('child_column')}`",
                }
            )
    for sig, r in b_rels.items():
        if sig not in t_rels:
            counts["relationship_changes"] += 1
            changes.append(
                {
                    "category": "RELATIONSHIP",
                    "action": "REMOVED",
                    "breaking": False,
                    "layer": r.get("child_layer", "SILVER"),
                    "table": r.get("child_table", ""),
                    "summary": f"Removed FK `{r.get('parent_table')}.{r.get('parent_column')}` → `{r.get('child_table')}.{r.get('child_column')}`",
                }
            )

    # 4. Metric Views Diff
    b_mvs = {mv.get("physical_name", "").lower(): mv for mv in base_state.get("metric_views", [])}
    t_mvs = {mv.get("physical_name", "").lower(): mv for mv in target_state.get("metric_views", [])}
    for k, mv in t_mvs.items():
        if k not in b_mvs:
            counts["metric_view_changes"] += 1
            changes.append(
                {
                    "category": "METRIC_VIEW",
                    "action": "ADDED",
                    "breaking": False,
                    "layer": "GOLD",
                    "table": mv.get("physical_name", ""),
                    "summary": f"Added UC Metric View `{mv.get('physical_name')}` ({len(mv.get('measures', []))} measures)",
                }
            )
        elif b_mvs[k].get("measures") != mv.get("measures") or b_mvs[k].get("dimensions") != mv.get("dimensions"):
            counts["metric_view_changes"] += 1
            changes.append(
                {
                    "category": "METRIC_VIEW",
                    "action": "MODIFIED",
                    "breaking": False,
                    "layer": "GOLD",
                    "table": mv.get("physical_name", ""),
                    "summary": f"Updated UC Metric View `{mv.get('physical_name')}` dimensions/measures",
                }
            )
    for k, mv in b_mvs.items():
        if k not in t_mvs:
            counts["metric_view_changes"] += 1
            counts["breaking_changes"] += 1
            changes.append(
                {
                    "category": "METRIC_VIEW",
                    "action": "REMOVED",
                    "breaking": True,
                    "layer": "GOLD",
                    "table": mv.get("physical_name", ""),
                    "summary": f"Removed UC Metric View `{mv.get('physical_name')}`",
                }
            )

    total_changes = (
        counts["added_tables"]
        + counts["removed_tables"]
        + counts["modified_tables"]
        + counts["relationship_changes"]
        + counts["metric_view_changes"]
    )
    if total_changes == 0:
        alter_stmts.append("-- No structural differences detected between baseline and target.\n")

    return {
        "base_label": base_label,
        "target_label": target_label,
        "dialect": d,
        "target_env": target_env,
        "summary": {**counts, "total_changes": total_changes},
        "changes": changes,
        "migration_sql": "\n".join(alter_stmts),
    }


def restore_project_from_snapshot(db: Session, project: Project, snapshot: ModelVersionSnapshot) -> dict[str, int]:
    """Restores a DRAFT project's entities, columns, relationships, mappings, and metric views from an immutable snapshot."""
    state = json.loads(snapshot.snapshot_json or "{}")

    db.query(ColumnMapping).filter(ColumnMapping.project_id == project.id).delete()
    db.query(Relationship).filter(Relationship.project_id == project.id).delete()
    db.query(MetricView).filter(MetricView.project_id == project.id).delete()
    db.query(Entity).filter(Entity.project_id == project.id).delete()
    db.flush()

    ent_map: dict[tuple[str, str], Entity] = {}
    ent_by_name: dict[str, Entity] = {}

    for e in state.get("entities", []):
        ent = Entity(
            project_id=project.id,
            layer=e.get("layer", "SILVER"),
            table_kind=e.get("table_kind", "TABLE"),
            logical_name=e.get("logical_name", e.get("physical_name", "table")),
            physical_name=e.get("physical_name", "table"),
            catalog_name=e.get("catalog_name", "dev_silver"),
            schema_name=e.get("schema_name", project.domain or "core"),
            description=e.get("description", ""),
            source_system=e.get("source_system", ""),
            source_format=e.get("source_format", ""),
            subject_area=e.get("subject_area", "General"),
            scd_type=e.get("scd_type", "NONE"),
            liquid_clustering_json=json.dumps(e.get("liquid_clustering", [])),
            tags_json=json.dumps(e.get("tags", {})),
            pos_x=float(e.get("pos_x", 0.0)),
            pos_y=float(e.get("pos_y", 0.0)),
        )
        db.add(ent)
        db.flush()
        for idx, c in enumerate(e.get("columns", [])):
            db.add(
                ColumnDef(
                    entity_id=ent.id,
                    ordinal=c.get("ordinal", idx),
                    logical_name=c.get("logical_name", c.get("physical_name", "col")),
                    physical_name=c.get("physical_name", f"col_{idx}"),
                    data_type=c.get("data_type", "STRING"),
                    nullable=bool(c.get("nullable", True)),
                    is_pk=bool(c.get("is_pk", False)),
                    is_fk=bool(c.get("is_fk", False)),
                    is_pii=bool(c.get("is_pii", False)),
                    default_value=c.get("default_value", ""),
                    description=c.get("description", ""),
                    source_path=c.get("source_path", ""),
                )
            )
        ent_map[(ent.layer, ent.physical_name.lower())] = ent
        ent_by_name[ent.physical_name.lower()] = ent

    rels_created = 0
    for r in state.get("relationships", []):
        p = ent_map.get((r.get("parent_layer", ""), (r.get("parent_table") or "").lower())) or ent_by_name.get(
            (r.get("parent_table") or "").lower()
        )
        c = ent_map.get((r.get("child_layer", ""), (r.get("child_table") or "").lower())) or ent_by_name.get(
            (r.get("child_table") or "").lower()
        )
        if p and c:
            db.add(
                Relationship(
                    project_id=project.id,
                    name=r.get("name", ""),
                    parent_entity_id=p.id,
                    parent_column=r.get("parent_column", "id"),
                    child_entity_id=c.id,
                    child_column=r.get("child_column", "id"),
                    cardinality=r.get("cardinality", "1:N"),
                    rely=bool(r.get("rely", True)),
                    description=r.get("description", ""),
                )
            )
            rels_created += 1

    maps_created = 0
    for m in state.get("mappings", []):
        s = ent_map.get((m.get("source_layer", ""), (m.get("source_table") or "").lower())) or ent_by_name.get(
            (m.get("source_table") or "").lower()
        )
        t = ent_map.get((m.get("target_layer", ""), (m.get("target_table") or "").lower())) or ent_by_name.get(
            (m.get("target_table") or "").lower()
        )
        if s and t:
            db.add(
                ColumnMapping(
                    project_id=project.id,
                    mapping_stage=m.get("mapping_stage", "BRONZE_TO_SILVER"),
                    source_entity_id=s.id,
                    source_column_name=m.get("source_column_name", ""),
                    target_entity_id=t.id,
                    target_column_name=m.get("target_column_name", ""),
                    transformation_rule=m.get("transformation_rule", ""),
                    dq_rule=m.get("dq_rule", ""),
                    notes=m.get("notes", ""),
                )
            )
            maps_created += 1

    mvs_created = 0
    for mv in state.get("metric_views", []):
        src = ent_by_name.get((mv.get("source_table") or "").lower())
        db.add(
            MetricView(
                project_id=project.id,
                logical_name=mv.get("logical_name", mv.get("physical_name", "mv")),
                physical_name=mv.get("physical_name", "mv"),
                catalog_name=mv.get("catalog_name", "dev_gold"),
                schema_name=mv.get("schema_name", project.domain or "analytics"),
                source_entity_id=src.id if src else None,
                description=mv.get("description", ""),
                dimensions_json=json.dumps(mv.get("dimensions", [])),
                measures_json=json.dumps(mv.get("measures", [])),
                joins_json=json.dumps(mv.get("joins", [])),
                filters_json=json.dumps(mv.get("filters", [])),
                pos_x=float(mv.get("pos_x", 1200.0)),
                pos_y=float(mv.get("pos_y", 100.0)),
            )
        )
        mvs_created += 1

    project.revision = (project.revision or 1) + 1
    db.commit()
    db.refresh(project)
    return {
        "entities_restored": len(ent_map),
        "relationships_restored": rels_created,
        "mappings_restored": maps_created,
        "metric_views_restored": mvs_created,
    }
