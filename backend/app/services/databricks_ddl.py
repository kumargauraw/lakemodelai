import io
import json
import zipfile
from typing import Any
import sqlglot


def _escape_sql_str(val: str) -> str:
    return (val or "").replace("'", "''")


def generate_entity_ddl(entity: Any, target_env: str = "dev") -> str:
    """
    Generates production-ready Databricks Unity Catalog Delta Lake DDL:
    - 3-level namespace (catalog.schema.table)
    - Column types, NOT NULL, COMMENTs
    - Primary Key constraint (NOT ENFORCED RELY)
    - USING DELTA, CLUSTER BY (Liquid Clustering), TBLPROPERTIES, UC TAGS
    """
    catalog = entity.catalog_name
    if catalog.startswith(("dev_", "qa_", "preprod_", "prod_")):
        suffix = catalog.split("_", 1)[1]
        catalog = f"{target_env}_{suffix}"

    fqn = f"`{catalog}`.`{entity.schema_name}`.`{entity.physical_name}`"
    col_lines: list[str] = []
    pk_cols: list[str] = []

    for col in entity.columns:
        parts = [f"  `{col.physical_name}` {col.data_type}"]
        if not col.nullable or col.is_pk:
            parts.append("NOT NULL")
        if col.description:
            parts.append(f"COMMENT '{_escape_sql_str(col.description)}'")
        col_lines.append(" ".join(parts))
        if col.is_pk:
            pk_cols.append(col.physical_name)

    if pk_cols:
        pk_name = f"pk_{entity.physical_name}"
        pk_cols_sql = ", ".join(f"`{c}`" for c in pk_cols)
        col_lines.append(f"  CONSTRAINT `{pk_name}` PRIMARY KEY ({pk_cols_sql}) RELY")

    ddl = f"CREATE TABLE IF NOT EXISTS {fqn} (\n" + ",\n".join(col_lines) + "\n)\nUSING DELTA"

    clustering = json.loads(entity.liquid_clustering_json or "[]")
    if clustering:
        cluster_sql = ", ".join(f"`{c}`" for c in clustering)
        ddl += f"\nCLUSTER BY ({cluster_sql})"

    if entity.description:
        ddl += f"\nCOMMENT '{_escape_sql_str(entity.description)}'"

    tbl_props = [
        "'delta.enableChangeDataFeed' = 'true'",
        f"'lakemodel.layer' = '{entity.layer}'",
        f"'lakemodel.table_kind' = '{entity.table_kind}'",
    ]
    if entity.scd_type and entity.scd_type != "NONE":
        tbl_props.append(f"'lakemodel.scd_type' = '{entity.scd_type}'")

    ddl += "\nTBLPROPERTIES (\n  " + ",\n  ".join(tbl_props) + "\n);"

    # Unity Catalog Governance Tags
    tags: dict[str, str] = json.loads(entity.tags_json or "{}")
    if tags:
        tag_pairs = ", ".join(f"'{_escape_sql_str(k)}' = '{_escape_sql_str(str(v))}'" for k, v in tags.items())
        ddl += f"\nALTER TABLE {fqn} SET TAGS ({tag_pairs});"

    # PII Column Tags
    for col in entity.columns:
        if col.is_pii:
            ddl += f"\nALTER TABLE {fqn} ALTER COLUMN `{col.physical_name}` SET TAGS ('pii' = 'true', 'classification' = 'confidential');"

    return ddl


def generate_relationship_fk_ddl(rel: Any, entity_by_id: dict[str, Any], target_env: str = "dev") -> str | None:
    parent = entity_by_id.get(rel.parent_entity_id)
    child = entity_by_id.get(rel.child_entity_id)
    if not parent or not child:
        return None

    def _fqn(e: Any) -> str:
        cat = e.catalog_name
        if cat.startswith(("dev_", "qa_", "preprod_", "prod_")):
            cat = f"{target_env}_{cat.split('_', 1)[1]}"
        return f"`{cat}`.`{e.schema_name}`.`{e.physical_name}`"

    fk_name = rel.name or f"fk_{child.physical_name}_{parent.physical_name}"
    rely_clause = " RELY" if rel.rely else ""
    return (
        f"ALTER TABLE {_fqn(child)} "
        f"ADD CONSTRAINT `{fk_name}` FOREIGN KEY (`{rel.child_column}`) "
        f"REFERENCES {_fqn(parent)} (`{rel.parent_column}`) NOT ENFORCED{rely_clause};"
    )


def generate_metric_view_ddl(mv: Any, entity_by_id: dict[str, Any], target_env: str = "dev") -> str:
    """
    Generates Databricks Unity Catalog Metric View DDL (`CREATE OR REPLACE VIEW ... WITH METRICS LANGUAGE YAML`).
    """
    catalog = mv.catalog_name
    if catalog.startswith(("dev_", "qa_", "preprod_", "prod_")):
        catalog = f"{target_env}_{catalog.split('_', 1)[1]}"

    fqn = f"`{catalog}`.`{mv.schema_name}`.`{mv.physical_name}`"
    src_ent = entity_by_id.get(mv.source_entity_id) if mv.source_entity_id else None
    if src_ent:
        src_cat = src_ent.catalog_name
        if src_cat.startswith(("dev_", "qa_", "preprod_", "prod_")):
            src_cat = f"{target_env}_{src_cat.split('_', 1)[1]}"
        source_fqn = f"{src_cat}.{src_ent.schema_name}.{src_ent.physical_name}"
    else:
        source_fqn = f"{catalog}.{mv.schema_name}.fact_source"

    dims = json.loads(mv.dimensions_json or "[]")
    measures = json.loads(mv.measures_json or "[]")
    joins = json.loads(mv.joins_json or "[]")

    yaml_lines = [
        "version: 0.1",
        f"source: {source_fqn}",
    ]
    if joins:
        yaml_lines.append("joins:")
        for j in joins:
            j_src = j.get("source", "")
            if j_src.startswith(("dev_", "qa_", "preprod_", "prod_")):
                j_src = f"{target_env}_{j_src.split('_', 1)[1]}"
            yaml_lines.append(f"  - name: {j.get('name', 'dim')}")
            yaml_lines.append(f"    source: {j_src}")
            yaml_lines.append(f"    on: {j.get('on', '1=1')}")
    if dims:
        yaml_lines.append("dimensions:")
        for d in dims:
            yaml_lines.append(f"  - name: {d.get('name')}")
            yaml_lines.append(f"    expr: {d.get('expr')}")
    if measures:
        yaml_lines.append("measures:")
        for m in measures:
            yaml_lines.append(f"  - name: {m.get('name')}")
            yaml_lines.append(f"    expr: {m.get('expr')}")

    yaml_body = "\n".join(yaml_lines)
    return (
        f"-- Databricks Unity Catalog Metric View: {mv.logical_name}\n"
        f"CREATE OR REPLACE VIEW {fqn}\n"
        f"WITH METRICS\n"
        f"LANGUAGE YAML\n"
        f"COMMENT '{_escape_sql_str(mv.description)}'\n"
        f"AS $$\n{yaml_body}\n$$;"
    )


def generate_project_ddl_bundle(
    project: Any,
    layers: list[str] | None = None,
    include_metric_views: bool = True,
    target_env: str = "dev",
) -> dict[str, Any]:
    """Generates full ordered DDL statements + sqlglot syntax validation summary."""
    selected_layers = set(layers or ["BRONZE_RAW", "BRONZE", "BRONZE_HYDRATE", "SILVER", "GOLD"])
    layer_order = {"BRONZE_RAW": 1, "BRONZE": 2, "BRONZE_HYDRATE": 2, "SILVER": 3, "GOLD": 4}

    entities = [e for e in project.entities if e.layer in selected_layers]
    entities.sort(key=lambda e: (layer_order.get(e.layer, 9), 0 if e.table_kind == "DIM" else 1, e.physical_name))
    entity_by_id = {e.id: e for e in project.entities}

    statements: list[dict[str, str]] = []
    schemas_seen: set[tuple[str, str]] = set()

    for ent in entities:
        cat = ent.catalog_name
        if cat.startswith(("dev_", "qa_", "preprod_", "prod_")):
            cat = f"{target_env}_{cat.split('_', 1)[1]}"
        key = (cat, ent.schema_name)
        if key not in schemas_seen:
            schemas_seen.add(key)
            statements.append(
                {
                    "layer": ent.layer,
                    "object": f"{cat}.{ent.schema_name}",
                    "kind": "SCHEMA",
                    "sql": f"CREATE SCHEMA IF NOT EXISTS `{cat}`.`{ent.schema_name}`;",
                }
            )
        statements.append(
            {
                "layer": ent.layer,
                "object": f"{cat}.{ent.schema_name}.{ent.physical_name}",
                "kind": "TABLE",
                "sql": generate_entity_ddl(ent, target_env=target_env),
            }
        )

    # Foreign Keys across selected entities
    selected_ids = {e.id for e in entities}
    for rel in project.relationships:
        if rel.parent_entity_id in selected_ids and rel.child_entity_id in selected_ids:
            fk_sql = generate_relationship_fk_ddl(rel, entity_by_id, target_env=target_env)
            if fk_sql:
                statements.append(
                    {
                        "layer": entity_by_id[rel.child_entity_id].layer,
                        "object": rel.name or "foreign_key",
                        "kind": "CONSTRAINT",
                        "sql": fk_sql,
                    }
                )

    if include_metric_views:
        for mv in project.metric_views:
            statements.append(
                {
                    "layer": "GOLD",
                    "object": f"{mv.catalog_name}.{mv.schema_name}.{mv.physical_name}",
                    "kind": "METRIC_VIEW",
                    "sql": generate_metric_view_ddl(mv, entity_by_id, target_env=target_env),
                }
            )

    # Validate standard table DDL via sqlglot databricks dialect
    validated = 0
    for st in statements:
        if st["kind"] in ("SCHEMA", "TABLE"):
            first_stmt = st["sql"].split(";")[0]
            try:
                sqlglot.parse_one(first_stmt, read="databricks")
                validated += 1
            except Exception:
                pass

    full_script = (
        f"-- =====================================================================\n"
        f"-- LakeModel AI — Databricks Unity Catalog DDL Bundle\n"
        f"-- Project: {project.name} ({project.version_tag})\n"
        f"-- Target Environment: {target_env.upper()}\n"
        f"-- =====================================================================\n\n"
        + "\n\n".join(s["sql"] for s in statements)
        + "\n"
    )

    return {
        "target_env": target_env,
        "statements_count": len(statements),
        "sqlglot_validated": validated,
        "statements": statements,
        "full_script": full_script,
    }


def build_cicd_promotion_zip(project: Any) -> bytes:
    """
    Exports a CI/CD-ready ZIP package structured for Dev -> QA -> Pre-Prod -> Prod promotion
    with per-layer Databricks SQL migrations and a Databricks Asset Bundle (databricks.yml) skeleton.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for env in ("dev", "qa", "preprod", "prod"):
            bundle = generate_project_ddl_bundle(project, target_env=env)
            zf.writestr(f"migrations/{env}/00_full_medallion_ddl.sql", bundle["full_script"])

        for idx, layer in enumerate(("BRONZE_RAW", "BRONZE_HYDRATE", "SILVER", "GOLD"), start=1):
            b = generate_project_ddl_bundle(
                project,
                layers=[layer],
                include_metric_views=(layer == "GOLD"),
                target_env="${var.env}",
            )
            zf.writestr(f"sql/0{idx}_{layer.lower()}.sql", b["full_script"])

        dab_yaml = f"""bundle:
  name: {project.slug}_data_model

variables:
  env:
    description: Target environment (dev, qa, preprod, prod)
    default: dev

targets:
  dev:
    mode: development
    variables:
      env: dev
  qa:
    variables:
      env: qa
  preprod:
    variables:
      env: preprod
  prod:
    mode: production
    variables:
      env: prod
"""
        zf.writestr("databricks.yml", dab_yaml)
        zf.writestr(
            "README_CICD.md",
            f"# {project.name} — CI/CD Promotion Pack\n\n"
            "Generated by LakeModel AI.\n"
            "- `sql/` contains parameterized Databricks Unity Catalog DDL by Medallion layer.\n"
            "- `migrations/{dev,qa,preprod,prod}/` contains environment-bound scripts.\n"
            "- `databricks.yml` provides a starter Databricks Asset Bundle configuration.\n",
        )
    return buf.getvalue()
