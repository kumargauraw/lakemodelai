import json
import re
from typing import Any
import sqlglot

from app.services.databricks_ddl import generate_project_ddl_bundle
from app.services.platform_types import (
    PLATFORM_METADATA,
    SUPPORTED_PLATFORMS,
    normalize_platform,
    translate_datatype,
)

SUPPORTED_DIALECTS = SUPPORTED_PLATFORMS


def _escape_sql(val: str) -> str:
    return (val or "").replace("'", "''")


def _escape_dq(val: str) -> str:
    return (val or "").replace("\\", "\\\\").replace('"', '\\"')


def _env_catalog(catalog: str, target_env: str) -> str:
    if catalog.startswith(("dev_", "qa_", "preprod_", "prod_")):
        return f"{target_env}_{catalog.split('_', 1)[1]}"
    return catalog


def map_delta_type_to_dialect(delta_type: str, dialect: str) -> str:
    """Single-source-of-truth physical datatype translator delegating to platform_types.translate_datatype."""
    mapped, _, _ = translate_datatype(delta_type, dialect, prefer_canonical=True)
    return mapped


def _quote_ident(name: str, dialect: str) -> str:
    d = dialect.lower()
    if d in ("databricks", "bigquery", "iceberg"):
        return f"`{name}`"
    return f'"{name}"'


def generate_multi_dialect_ddl(
    project: Any,
    dialect: str = "databricks",
    target_env: str = "dev",
    layers: list[str] | None = None,
    include_metric_views: bool = True,
) -> dict[str, Any]:
    """
    Platform-independent DDL generator for Databricks, Snowflake, BigQuery, Apache Iceberg, and PostgreSQL.
    Delegates to the canonical Databricks generator when dialect == 'databricks'.
    """
    d = normalize_platform(dialect)
    model_platform = normalize_platform(getattr(project, "target_platform", "databricks"))
    type_conversions_applied: list[dict[str, str]] = []

    if d == "databricks":
        # If this model targets another platform (e.g. Snowflake/BigQuery), temporarily translate types for safe Databricks DDL preview
        orig_types: list[tuple[Any, str]] = []
        for ent in getattr(project, "entities", []):
            for col in getattr(ent, "columns", []):
                mapped, changed, reason = translate_datatype(col.data_type, "databricks")
                if changed:
                    type_conversions_applied.append(
                        {"table": ent.physical_name, "column": col.physical_name, "from": col.data_type, "to": mapped, "reason": reason}
                    )
                    orig_types.append((col, col.data_type))
                    col.data_type = mapped
        try:
            bundle = generate_project_ddl_bundle(
                project,
                layers=layers,
                include_metric_views=include_metric_views,
                target_env=target_env,
            )
        finally:
            for col, old_dt in orig_types:
                col.data_type = old_dt
        if type_conversions_applied:
            conv_header = (
                f"-- [CROSS-PLATFORM TRANSLATION] Model platform: {model_platform.upper()} -> DDL dialect: DATABRICKS "
                f"({len(type_conversions_applied)} column type(s) auto-mapped)\n"
                + "\n".join(
                    f"--   [TYPE MAPPED] {c['table']}.{c['column']}: {c['from']} -> {c['to']}"
                    for c in type_conversions_applied[:12]
                )
                + "\n\n"
            )
            bundle["full_script"] = conv_header + bundle["full_script"]
        bundle["dialect"] = "databricks"
        bundle["model_platform"] = model_platform
        bundle["native_platform_match"] = model_platform == "databricks"
        bundle["type_conversions_count"] = len(type_conversions_applied)
        bundle["type_conversions_applied"] = type_conversions_applied
        return bundle

    selected_layers = set(layers or ["BRONZE_RAW", "BRONZE", "BRONZE_HYDRATE", "SILVER", "GOLD"])
    layer_order = {"BRONZE_RAW": 1, "BRONZE": 2, "BRONZE_HYDRATE": 2, "SILVER": 3, "GOLD": 4}
    entities = [e for e in project.entities if e.layer in selected_layers]
    entities.sort(key=lambda e: (layer_order.get(e.layer, 9), 0 if e.table_kind == "DIM" else 1, e.physical_name))
    entity_by_id = {e.id: e for e in project.entities}

    statements: list[dict[str, str]] = []
    schemas_seen: set[tuple[str, str]] = set()

    def _fqn(e: Any) -> str:
        cat = _env_catalog(e.catalog_name, target_env)
        if d == "postgres":
            return f"{_quote_ident(e.schema_name, d)}.{_quote_ident(e.physical_name, d)}"
        if d == "bigquery":
            return f"`{cat}.{e.schema_name}.{e.physical_name}`"
        return f"{_quote_ident(cat, d)}.{_quote_ident(e.schema_name, d)}.{_quote_ident(e.physical_name, d)}"

    for ent in entities:
        cat = _env_catalog(ent.catalog_name, target_env)
        key = (cat, ent.schema_name)
        if key not in schemas_seen:
            schemas_seen.add(key)
            if d == "postgres":
                schema_sql = f'CREATE SCHEMA IF NOT EXISTS "{ent.schema_name}";'
            elif d == "bigquery":
                schema_sql = f"CREATE SCHEMA IF NOT EXISTS `{cat}.{ent.schema_name}`;"
            else:
                schema_sql = f"CREATE SCHEMA IF NOT EXISTS {_quote_ident(cat, d)}.{_quote_ident(ent.schema_name, d)};"
            statements.append(
                {"layer": ent.layer, "object": f"{cat}.{ent.schema_name}", "kind": "SCHEMA", "sql": schema_sql}
            )

        fqn = _fqn(ent)
        col_lines: list[str] = []
        pk_cols: list[str] = []
        post_stmts: list[str] = []

        for col in ent.columns:
            mapped_type, was_mapped, map_reason = translate_datatype(
                col.data_type, d, prefer_canonical=(model_platform != d)
            )
            if was_mapped:
                type_conversions_applied.append(
                    {
                        "table": ent.physical_name,
                        "column": col.physical_name,
                        "from": col.data_type,
                        "to": mapped_type,
                        "reason": map_reason,
                    }
                )
            parts = [f"  {_quote_ident(col.physical_name, d)} {mapped_type}"]
            if not col.nullable or col.is_pk:
                parts.append("NOT NULL")
            if col.description:
                if d == "bigquery":
                    parts.append(f'OPTIONS(description="{_escape_dq(col.description)}")')
                elif d in ("snowflake", "iceberg"):
                    parts.append(f"COMMENT '{_escape_sql(col.description)}'")
                elif d == "postgres":
                    post_stmts.append(
                        f"COMMENT ON COLUMN {fqn}.{_quote_ident(col.physical_name, d)} IS '{_escape_sql(col.description)}';"
                    )
            col_lines.append(" ".join(parts))
            if col.is_pk:
                pk_cols.append(col.physical_name)
            if col.is_pii and d == "snowflake":
                post_stmts.append(
                    f"ALTER TABLE {fqn} MODIFY COLUMN {_quote_ident(col.physical_name, d)} SET TAG governance.pii = 'true';"
                )

        if pk_cols:
            pk_name = f"pk_{ent.physical_name}"
            pk_sql = ", ".join(_quote_ident(c, d) for c in pk_cols)
            if d == "bigquery":
                col_lines.append(f"  PRIMARY KEY ({pk_sql}) NOT ENFORCED")
            elif d == "snowflake":
                col_lines.append(f'  CONSTRAINT "{pk_name}" PRIMARY KEY ({pk_sql}) NOT ENFORCED RELY')
            elif d == "postgres":
                col_lines.append(f'  CONSTRAINT "{pk_name}" PRIMARY KEY ({pk_sql})')
            elif d == "iceberg":
                # Spark/Iceberg models PKs via identifier fields / comments
                post_stmts.append(f"-- Iceberg identifier key: ({', '.join(pk_cols)})")

        ddl = f"CREATE TABLE IF NOT EXISTS {fqn} (\n" + ",\n".join(col_lines) + "\n)"
        clustering = json.loads(ent.liquid_clustering_json or "[]")

        if d == "snowflake":
            if clustering:
                ddl += f"\nCLUSTER BY ({', '.join(_quote_ident(c, d) for c in clustering)})"
            if ent.description:
                ddl += f"\nCOMMENT = '{_escape_sql(ent.description)}'"
            ddl += ";"
        elif d == "bigquery":
            if clustering:
                ddl += f"\nCLUSTER BY {', '.join(clustering)}"
            opts = [f'labels=[("layer", "{ent.layer.lower()}"), ("kind", "{ent.table_kind.lower()}")]']
            if ent.description:
                opts.insert(0, f'description="{_escape_dq(ent.description)}"')
            ddl += f"\nOPTIONS(\n  " + ",\n  ".join(opts) + "\n);"
        elif d == "iceberg":
            ddl += "\nUSING ICEBERG"
            if clustering:
                ddl += f"\nPARTITIONED BY ({', '.join(_quote_ident(c, d) for c in clustering[:2])})"
            if ent.description:
                ddl += f"\nCOMMENT '{_escape_sql(ent.description)}'"
            ddl += "\nTBLPROPERTIES (\n  'format-version' = '2',\n  'write.object-storage.enabled' = 'true',\n  'lakemodel.layer' = '" + ent.layer + "'\n);"
        elif d == "postgres":
            ddl += ";"
            if ent.description:
                post_stmts.insert(0, f"COMMENT ON TABLE {fqn} IS '{_escape_sql(ent.description)}';")

        if post_stmts:
            ddl += "\n" + "\n".join(post_stmts)

        statements.append(
            {"layer": ent.layer, "object": f"{cat}.{ent.schema_name}.{ent.physical_name}", "kind": "TABLE", "sql": ddl}
        )

    # Foreign Keys
    selected_ids = {e.id for e in entities}
    for rel in project.relationships:
        if rel.parent_entity_id in selected_ids and rel.child_entity_id in selected_ids:
            p = entity_by_id[rel.parent_entity_id]
            c = entity_by_id[rel.child_entity_id]
            fk_name = rel.name or f"fk_{c.physical_name}_{p.physical_name}"
            if d == "snowflake":
                rely = " RELY" if rel.rely else ""
                fk_sql = (
                    f"ALTER TABLE {_fqn(c)} ADD CONSTRAINT \"{_escape_sql(fk_name)}\" "
                    f"FOREIGN KEY ({_quote_ident(rel.child_column, d)}) "
                    f"REFERENCES {_fqn(p)} ({_quote_ident(rel.parent_column, d)}) NOT ENFORCED{rely};"
                )
            elif d == "bigquery":
                fk_sql = (
                    f"ALTER TABLE {_fqn(c)} ADD FOREIGN KEY ({_quote_ident(rel.child_column, d)}) "
                    f"REFERENCES {_fqn(p)} ({_quote_ident(rel.parent_column, d)}) NOT ENFORCED;"
                )
            elif d == "postgres":
                fk_sql = (
                    f'ALTER TABLE {_fqn(c)} ADD CONSTRAINT "{fk_name}" '
                    f"FOREIGN KEY ({_quote_ident(rel.child_column, d)}) "
                    f"REFERENCES {_fqn(p)} ({_quote_ident(rel.parent_column, d)});"
                )
            else:
                fk_sql = (
                    f"-- Logical FK ({rel.cardinality}): {_fqn(c)}.{rel.child_column} "
                    f"REFERENCES {_fqn(p)}.{rel.parent_column}"
                )
            statements.append({"layer": c.layer, "object": fk_name, "kind": "CONSTRAINT", "sql": fk_sql})

    # Semantic Views / Metric Views adaptation for non-Databricks platforms
    if include_metric_views and project.metric_views:
        for mv in project.metric_views:
            src_ent = entity_by_id.get(mv.source_entity_id) if mv.source_entity_id else None
            src_fqn = _fqn(src_ent) if src_ent else f"{mv.schema_name}.fact_source"
            dims = json.loads(mv.dimensions_json or "[]")
            measures = json.loads(mv.measures_json or "[]")
            sel_cols = [f"  {d_item.get('expr')} AS {_quote_ident(d_item.get('name', 'dim'), d)}" for d_item in dims]
            sel_cols += [f"  {m_item.get('expr')} AS {_quote_ident(m_item.get('name', 'kpi'), d)}" for m_item in measures]
            group_clause = (
                "\nGROUP BY " + ", ".join(str(i) for i in range(1, len(dims) + 1))
                if dims and measures
                else ""
            )
            cat = _env_catalog(mv.catalog_name, target_env)
            mv_fqn = (
                f"{_quote_ident(mv.schema_name, d)}.{_quote_ident(mv.physical_name, d)}"
                if d == "postgres"
                else (f"`{cat}.{mv.schema_name}.{mv.physical_name}`" if d == "bigquery" else f"{_quote_ident(cat, d)}.{_quote_ident(mv.schema_name, d)}.{_quote_ident(mv.physical_name, d)}")
            )
            mv_sql = (
                f"-- Semantic Metric View ({d.upper()}): {mv.logical_name}\n"
                f"CREATE OR REPLACE VIEW {mv_fqn} AS\nSELECT\n"
                + (",\n".join(sel_cols) if sel_cols else "  *")
                + f"\nFROM {src_fqn}{group_clause};"
            )
            statements.append(
                {"layer": "GOLD", "object": f"{cat}.{mv.schema_name}.{mv.physical_name}", "kind": "METRIC_VIEW", "sql": mv_sql}
            )

    # Validate SQL statements using sqlglot target dialect
    sg_dialect = "spark" if d == "iceberg" else d
    validated = 0
    for st in statements:
        if st["kind"] in ("SCHEMA", "TABLE"):
            first_stmt = st["sql"].split(";")[0]
            try:
                sqlglot.parse_one(first_stmt, read=sg_dialect)
                validated += 1
            except Exception:
                pass

    conv_note = ""
    if type_conversions_applied:
        conv_note = (
            f"-- Cross-Platform Datatype Translation: {model_platform.upper()} -> {d.upper()} "
            f"({len(type_conversions_applied)} column(s) safely mapped to native {d.upper()} types)\n"
            + "\n".join(
                f"--   [TYPE MAPPED] {c['table']}.{c['column']}: {c['from']} -> {c['to']}"
                for c in type_conversions_applied[:12]
            )
            + ("\n--   ... (see full conversion list in API payload)" if len(type_conversions_applied) > 12 else "")
            + "\n"
        )

    full_script = (
        f"-- =====================================================================\n"
        f"-- LakeModel AI — Multi-Platform DDL Bundle ({d.upper()})\n"
        f"-- Project: {project.name} ({project.version_tag}) | Model Platform: {model_platform.upper()}\n"
        f"-- Target Environment: {target_env.upper()}\n"
        + conv_note
        + f"-- =====================================================================\n\n"
        + "\n\n".join(s["sql"] for s in statements)
        + "\n"
    )
    return {
        "dialect": d,
        "model_platform": model_platform,
        "native_platform_match": model_platform == d,
        "target_env": target_env,
        "statements_count": len(statements),
        "sqlglot_validated": validated,
        "type_conversions_count": len(type_conversions_applied),
        "type_conversions_applied": type_conversions_applied,
        "statements": statements,
        "full_script": full_script,
    }


def generate_dbml(project: Any) -> str:
    """Exports the model as standard DBML (Database Markup Language) for GitOps & ecosystem interop."""
    lines = [
        f'Project "{project.name}" {{',
        "  database_type: 'Databricks'",
        f"  Note: '{_escape_sql(project.description or project.source_summary or project.domain)}'",
        "}",
        "",
    ]
    entity_by_id = {e.id: e for e in project.entities}

    for ent in project.entities:
        tbl_ref = f"{ent.schema_name}.{ent.physical_name}"
        lines.append(f'Table "{tbl_ref}" {{ // [{ent.layer} · {ent.table_kind}]')
        for col in ent.columns:
            settings_parts = []
            if col.is_pk:
                settings_parts.append("pk")
            if not col.nullable or col.is_pk:
                settings_parts.append("not null")
            note_bits = []
            if col.is_pii:
                note_bits.append("PII")
            if col.description:
                note_bits.append(col.description)
            if note_bits:
                settings_parts.append(f"note: '{_escape_sql(' | '.join(note_bits))}'")
            suffix = f" [{', '.join(settings_parts)}]" if settings_parts else ""
            safe_type = re.sub(r"\s+", "_", col.data_type.strip())
            lines.append(f'  "{col.physical_name}" {safe_type}{suffix}')
        if ent.description:
            lines.append(f"  Note: '{_escape_sql(ent.description)}'")
        lines.append("}")
        lines.append("")

    for rel in project.relationships:
        p = entity_by_id.get(rel.parent_entity_id)
        c = entity_by_id.get(rel.child_entity_id)
        if p and c:
            op = "-" if rel.cardinality == "1:1" else ("<>" if rel.cardinality == "N:M" else "<")
            lines.append(
                f'Ref "{rel.name or f"fk_{c.physical_name}_{p.physical_name}"}": '
                f'"{p.schema_name}.{p.physical_name}"."{rel.parent_column}" {op} '
                f'"{c.schema_name}.{c.physical_name}"."{rel.child_column}"'
            )

    return "\n".join(lines).strip() + "\n"


def generate_odcs_yaml(project: Any) -> str:
    """
    Exports the model as an Open Data Contract Standard (ODCS v3.0.0) YAML specification
    (Bitol / Linux Foundation AI & Data standard) including schema, PII classification, and DQ rules.
    """
    dq_by_target: dict[tuple[str, str], list[str]] = {}
    entity_by_id = {e.id: e for e in project.entities}
    for m in project.mappings:
        tgt = entity_by_id.get(m.target_entity_id)
        if tgt and m.dq_rule:
            dq_by_target.setdefault((tgt.physical_name, m.target_column_name), []).append(m.dq_rule)

    lines = [
        'apiVersion: "v3.0.0"',
        "kind: DataContract",
        f"id: {project.slug}",
        f'name: "{_escape_dq(project.name)}"',
        f'version: "{project.version_tag}"',
        f'status: "{project.status.lower()}"',
        f'domain: "{_escape_dq(project.domain)}"',
        "description:",
        f'  purpose: "{_escape_dq(project.description or "Enterprise Lakehouse data contract generated by LakeModel AI.")}"',
        "team:",
        f'  - username: "{_escape_dq(project.created_by)}"',
        '    role: "Model Owner / Data Architect"',
        "schema:",
    ]

    for ent in project.entities:
        lines.extend(
            [
                f"  - name: {ent.physical_name}",
                f'    logicalName: "{_escape_dq(ent.logical_name)}"',
                f'    physicalName: "{ent.catalog_name}.{ent.schema_name}.{ent.physical_name}"',
                "    physicalType: table",
                f'    description: "{_escape_dq(ent.description)}"',
                f"    tags: [layer:{ent.layer.lower()}, kind:{ent.table_kind.lower()}, scd:{ent.scd_type.lower()}]",
                "    properties:",
            ]
        )
        for col in ent.columns:
            lines.extend(
                [
                    f"      - name: {col.physical_name}",
                    f'        logicalName: "{_escape_dq(col.logical_name)}"',
                    f'        physicalType: "{col.data_type}"',
                    f"        required: {'true' if (not col.nullable or col.is_pk) else 'false'}",
                    f"        primaryKey: {'true' if col.is_pk else 'false'}",
                    f"        classification: {'pii' if col.is_pii else 'internal'}",
                    f'        description: "{_escape_dq(col.description)}"',
                ]
            )
            dq_rules = dq_by_target.get((ent.physical_name, col.physical_name), [])
            if dq_rules:
                lines.append("        quality:")
                for rule in dq_rules[:3]:
                    lines.append(f'          - rule: "{_escape_dq(rule)}"')
                    lines.append("            type: text")

    return "\n".join(lines) + "\n"


def generate_dbt_schema_yml(project: Any) -> str:
    """Exports dbt v1.9+ schema.yml with enforced model contracts, PK/FK relationship tests, and PII meta tags."""
    entity_by_id = {e.id: e for e in project.entities}
    fk_by_child_col: dict[tuple[str, str], tuple[str, str]] = {}
    for rel in project.relationships:
        p = entity_by_id.get(rel.parent_entity_id)
        c = entity_by_id.get(rel.child_entity_id)
        if p and c:
            fk_by_child_col[(c.id, rel.child_column)] = (p.physical_name, rel.parent_column)

    lines = [
        "version: 2",
        "",
        "models:",
    ]
    for ent in project.entities:
        lines.extend(
            [
                f"  - name: {ent.physical_name}",
                f'    description: "{_escape_dq(ent.description or ent.logical_name)}"',
                "    config:",
                "      contract:",
                "        enforced: true",
                f"      materialized: {'table' if ent.layer in ('SILVER', 'GOLD') else 'incremental'}",
                "      meta:",
                f"        lakemodel_layer: {ent.layer}",
                f"        table_kind: {ent.table_kind}",
                f"        scd_type: {ent.scd_type}",
                "    columns:",
            ]
        )
        for col in ent.columns:
            lines.extend(
                [
                    f"      - name: {col.physical_name}",
                    f'        data_type: "{col.data_type.lower()}"',
                    f'        description: "{_escape_dq(col.description or col.logical_name)}"',
                ]
            )
            if col.is_pii:
                lines.append("        meta:")
                lines.append("          pii: true")
            tests: list[str] = []
            if col.is_pk:
                tests.extend(["unique", "not_null"])
            elif not col.nullable:
                tests.append("not_null")
            fk_ref = fk_by_child_col.get((ent.id, col.physical_name))
            if tests or fk_ref:
                lines.append("        data_tests:")
                for t in tests:
                    lines.append(f"          - {t}")
                if fk_ref:
                    lines.append("          - relationships:")
                    lines.append(f"              to: ref('{fk_ref[0]}')")
                    lines.append(f"              field: {fk_ref[1]}")

    return "\n".join(lines) + "\n"


def generate_mermaid_erd(project: Any) -> str:
    """Exports a clean GitHub/Notion/Confluence-ready Mermaid erDiagram block."""
    lines = ["erDiagram"]
    entity_by_id = {e.id: e for e in project.entities}

    for rel in project.relationships:
        p = entity_by_id.get(rel.parent_entity_id)
        c = entity_by_id.get(rel.child_entity_id)
        if p and c:
            sym = "||--||" if rel.cardinality == "1:1" else ("}o--o{" if rel.cardinality == "N:M" else "||--o{")
            lbl = rel.name or f"{rel.parent_column}_to_{rel.child_column}"
            lines.append(f'    {p.physical_name} {sym} {c.physical_name} : "{lbl}"')

    lines.append("")
    for ent in project.entities:
        lines.append(f"    {ent.physical_name} {{")
        for col in ent.columns:
            safe_dt = re.sub(r"[^A-Za-z0-9_]", "_", col.data_type)
            keys = []
            if col.is_pk:
                keys.append("PK")
            if col.is_fk:
                keys.append("FK")
            key_str = f" {','.join(keys)}" if keys else ""
            comment = f' "{_escape_dq(col.description[:50])}"' if col.description else ""
            lines.append(f"        {safe_dt} {col.physical_name}{key_str}{comment}")
        lines.append("    }")

    return "\n".join(lines) + "\n"


def generate_lakeflow_dlt_sql(project: Any, target_env: str = "dev") -> str:
    """
    Generates starter Databricks Lakeflow Declarative Pipelines (DLT) SQL
    directly from the model's Medallion layers, S2T column mappings, and DQ rules.
    """
    entity_by_id = {e.id: e for e in project.entities}
    maps_by_target: dict[str, list[Any]] = {}
    for m in project.mappings:
        maps_by_target.setdefault(m.target_entity_id, []).append(m)

    lines = [
        f"-- =====================================================================",
        f"-- LakeModel AI — Databricks Lakeflow Declarative Pipelines (DLT) Starter",
        f"-- Project: {project.name} ({project.version_tag}) | Env: {target_env.upper()}",
        f"-- =====================================================================",
        "",
    ]
    for ent in project.entities:
        cat = _env_catalog(ent.catalog_name, target_env)
        fqn = f"`{cat}`.`{ent.schema_name}`.`{ent.physical_name}`"
        kind = "STREAMING TABLE" if ent.layer.startswith("BRONZE") else "MATERIALIZED VIEW"
        ent_maps = maps_by_target.get(ent.id, [])

        dq_clauses: list[str] = []
        for idx, m in enumerate(ent_maps):
            if m.dq_rule and ("NOT NULL" in m.dq_rule.upper() or ">" in m.dq_rule or "IN (" in m.dq_rule.upper()):
                safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", f"dq_{m.target_column_name}_{idx+1}")
                dq_clauses.append(f"  CONSTRAINT {safe_name} EXPECT ({m.target_column_name} IS NOT NULL) ON VIOLATION DROP ROW")

        lines.append(f"-- [{ent.layer}] {ent.logical_name}")
        if dq_clauses:
            lines.append(f"CREATE OR REFRESH {kind} {fqn} (")
            lines.append(",\n".join(dq_clauses[:5]))
            lines.append(")")
        else:
            lines.append(f"CREATE OR REFRESH {kind} {fqn}")

        if ent.description:
            lines.append(f"COMMENT '{_escape_sql(ent.description)}'")

        if ent_maps:
            first_src = entity_by_id.get(ent_maps[0].source_entity_id)
            src_fqn = (
                f"`{_env_catalog(first_src.catalog_name, target_env)}`.`{first_src.schema_name}`.`{first_src.physical_name}`"
                if first_src
                else "STREAM(raw_landing_source)"
            )
            sel_lines = []
            for m in ent_maps:
                rule = (m.transformation_rule or "").strip()
                expr = m.source_column_name
                if rule and any(k in rule.upper() for k in ("CAST(", "COALESCE(", "TRIM(", "UPPER(", "LOWER(", "SUM(", "COUNT(", "CASE ")):
                    expr = rule
                sel_lines.append(f"  {expr} AS `{m.target_column_name}`")
            lines.append("AS SELECT")
            lines.append(",\n".join(sel_lines))
            lines.append(f"FROM {'STREAM(' + src_fqn + ')' if ent.layer.startswith('BRONZE') else src_fqn};")
        else:
            col_sel = ",\n".join(f"  CAST(NULL AS {c.data_type}) AS `{c.physical_name}`" for c in ent.columns) or "  1 AS placeholder"
            lines.append("AS SELECT")
            lines.append(col_sel)
            lines.append("-- Replace with upstream source query / Auto Loader cloud_files();")
            lines.append(";")
        lines.append("")

    return "\n".join(lines)
