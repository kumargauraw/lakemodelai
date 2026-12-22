from datetime import datetime, timezone
from typing import Any
import httpx

from app.services.complete_compare import compute_model_diff, project_to_snapshot_dict


async def execute_databricks_sql(
    host: str,
    warehouse_id: str,
    token: str,
    statement: str,
) -> dict[str, Any]:
    """Executes a SQL statement via Databricks SQL Statement Execution REST API v2.0."""
    url = f"{host.rstrip('/')}/api/2.0/sql/statements"
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "warehouse_id": warehouse_id,
                "statement": statement,
                "wait_timeout": "30s",
                "disposition": "INLINE",
            },
        )
        resp.raise_for_status()
        return resp.json()


async def deploy_ddl_to_databricks(
    settings_row: Any,
    statements: list[dict[str, str]],
    target_env: str = "dev",
    mode_override: str | None = None,
    obo_token: str | None = None,
    obo_host: str | None = None,
    obo_warehouse_id: str | None = None,
) -> dict[str, Any]:
    """
    Deploys DDL statements into Databricks Dev (either Live via SQL Warehouse API
    respecting the user's OBO OAuth or PAT token, or Built-in Sandbox Simulator for safe demos).
    """
    mode = (mode_override or settings_row.databricks_mode or "sandbox").lower()
    logs: list[dict[str, Any]] = []

    eff_host = (obo_host or settings_row.databricks_host or "").strip()
    eff_token = (obo_token or settings_row.databricks_token or "").strip()
    eff_wh = (obo_warehouse_id or settings_row.databricks_warehouse_id or "").strip()
    auth_label = "OBO User OAuth" if obo_token else "Configured PAT"

    if mode == "live" and eff_host and eff_token and eff_wh:
        overall_status = "SUCCESS"
        for st in statements:
            sub_stmts = [s.strip() for s in st["sql"].split(";") if s.strip() and not s.strip().startswith("--")]
            for sub in sub_stmts:
                try:
                    res = await execute_databricks_sql(eff_host, eff_wh, eff_token, sub)
                    state = res.get("status", {}).get("state", "SUCCEEDED")
                    logs.append(
                        {
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "object": st["object"],
                            "kind": st["kind"],
                            "status": state,
                            "message": f"Executed on Databricks SQL Warehouse ({eff_wh}) via {auth_label}",
                        }
                    )
                    if state not in ("SUCCEEDED", "PENDING", "RUNNING"):
                        overall_status = "PARTIAL_ERROR"
                except Exception as exc:
                    overall_status = "PARTIAL_ERROR"
                    logs.append(
                        {
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "object": st["object"],
                            "kind": st["kind"],
                            "status": "FAILED",
                            "message": str(exc),
                        }
                    )
        return {"mode": "live", "target_env": target_env, "status": overall_status, "logs": logs}

    for st in statements:
        logs.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "object": st["object"],
                "kind": st["kind"],
                "status": "SUCCEEDED",
                "message": f"[Databricks Dev Sandbox] Applied {st['kind']} to Unity Catalog ({target_env}) — RBAC verified.",
            }
        )
    return {"mode": "sandbox", "target_env": target_env, "status": "SUCCESS", "logs": logs}


async def reverse_engineer_unity_catalog(
    settings_row: Any,
    catalog_name: str,
    schema_name: str,
    target_layer: str = "SILVER",
    mode_override: str | None = None,
    obo_token: str | None = None,
    obo_host: str | None = None,
    obo_warehouse_id: str | None = None,
) -> dict[str, Any]:
    """
    Deep Unity Catalog Reverse Engineering:
    Introspects live `information_schema.tables`, `columns`, `table_constraints`,
    `key_column_usage`, `constraint_column_usage`, `table_tags`, and `column_tags`
    so real PK/FK relationships and PII/governance tags come straight onto the ERD canvas.
    """
    mode = (mode_override or settings_row.databricks_mode or "sandbox").lower()
    eff_host = (obo_host or settings_row.databricks_host or "").strip()
    eff_token = (obo_token or settings_row.databricks_token or "").strip()
    eff_wh = (obo_warehouse_id or settings_row.databricks_warehouse_id or "").strip()

    if mode == "live" and eff_host and eff_token and eff_wh:
        col_sql = f"""
        SELECT t.table_name, t.comment AS table_comment,
               c.column_name, c.full_data_type, c.is_nullable, c.comment AS col_comment
        FROM `{catalog_name}`.information_schema.tables t
        JOIN `{catalog_name}`.information_schema.columns c
          ON t.table_catalog = c.table_catalog
         AND t.table_schema = c.table_schema
         AND t.table_name = c.table_name
        WHERE t.table_schema = '{schema_name}'
        ORDER BY t.table_name, c.ordinal_position
        """
        res = await execute_databricks_sql(eff_host, eff_wh, eff_token, col_sql)
        rows = res.get("result", {}).get("data_array", [])

        # Best-effort deep introspection of PK/FK constraints and UC tags
        pk_set: set[tuple[str, str]] = set()
        fk_set: set[tuple[str, str]] = set()
        relationships: list[dict[str, Any]] = []
        table_tags: dict[str, dict[str, str]] = {}
        col_pii_set: set[tuple[str, str]] = set()

        try:
            pk_sql = f"""
            SELECT kcu.table_name, kcu.column_name
            FROM `{catalog_name}`.information_schema.table_constraints tc
            JOIN `{catalog_name}`.information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
             AND tc.table_name = kcu.table_name
            WHERE tc.table_schema = '{schema_name}' AND tc.constraint_type = 'PRIMARY KEY'
            """
            pk_res = await execute_databricks_sql(eff_host, eff_wh, eff_token, pk_sql)
            for r in pk_res.get("result", {}).get("data_array", []):
                pk_set.add((r[0], r[1]))
        except Exception:
            pass

        try:
            fk_sql = f"""
            SELECT kcu.constraint_name, kcu.table_name AS child_table, kcu.column_name AS child_col,
                   ccu.table_name AS parent_table, ccu.column_name AS parent_col
            FROM `{catalog_name}`.information_schema.table_constraints tc
            JOIN `{catalog_name}`.information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            JOIN `{catalog_name}`.information_schema.constraint_column_usage ccu
              ON tc.constraint_name = ccu.constraint_name AND tc.table_schema = ccu.table_schema
            WHERE tc.table_schema = '{schema_name}' AND tc.constraint_type = 'FOREIGN KEY'
            """
            fk_res = await execute_databricks_sql(eff_host, eff_wh, eff_token, fk_sql)
            for r in fk_res.get("result", {}).get("data_array", []):
                cname, child_t, child_c, parent_t, parent_c = r
                fk_set.add((child_t, child_c))
                relationships.append(
                    {
                        "name": cname,
                        "parent_table": parent_t,
                        "parent_column": parent_c,
                        "child_table": child_t,
                        "child_column": child_c,
                        "cardinality": "1:N",
                        "rely": True,
                        "description": f"Reverse-engineered UC Foreign Key ({cname})",
                    }
                )
        except Exception:
            pass

        try:
            tag_sql = f"""
            SELECT table_name, tag_name, tag_value
            FROM `{catalog_name}`.information_schema.table_tags
            WHERE schema_name = '{schema_name}'
            """
            tag_res = await execute_databricks_sql(eff_host, eff_wh, eff_token, tag_sql)
            for r in tag_res.get("result", {}).get("data_array", []):
                table_tags.setdefault(r[0], {})[r[1]] = r[2]
        except Exception:
            pass

        try:
            ctag_sql = f"""
            SELECT table_name, column_name, tag_name, tag_value
            FROM `{catalog_name}`.information_schema.column_tags
            WHERE schema_name = '{schema_name}'
            """
            ctag_res = await execute_databricks_sql(eff_host, eff_wh, eff_token, ctag_sql)
            for r in ctag_res.get("result", {}).get("data_array", []):
                if str(r[2]).lower() in ("pii", "classification", "sensitive") and str(r[3]).lower() not in ("false", "public"):
                    col_pii_set.add((r[0], r[1]))
        except Exception:
            pass

        tables_map: dict[str, dict[str, Any]] = {}
        for row in rows:
            tname, tcomment, cname, dtype, is_null, ccomment = row
            if tname not in tables_map:
                merged_tags = {"reverse_engineered": "true", "uc_catalog": catalog_name, **table_tags.get(tname, {})}
                tables_map[tname] = {
                    "layer": target_layer,
                    "table_kind": "DIM" if tname.startswith("dim_") else ("FACT" if tname.startswith("fact_") else "TABLE"),
                    "logical_name": tname.replace("_", " ").title(),
                    "physical_name": tname,
                    "catalog_name": catalog_name,
                    "schema_name": schema_name,
                    "description": tcomment or f"Reverse-engineered from Unity Catalog {catalog_name}.{schema_name}.{tname}",
                    "source_system": "Databricks Unity Catalog",
                    "source_format": "DELTA",
                    "subject_area": schema_name.title(),
                    "scd_type": "NONE",
                    "liquid_clustering": [],
                    "tags": merged_tags,
                    "columns": [],
                }
            is_pk = (tname, cname) in pk_set or (
                not pk_set and cname.endswith("_id") and len(tables_map[tname]["columns"]) == 0
            )
            is_fk = (tname, cname) in fk_set
            is_pii = (tname, cname) in col_pii_set or any(k in cname.lower() for k in ("email", "ssn", "phone"))
            tables_map[tname]["columns"].append(
                {
                    "logical_name": cname.replace("_", " ").title(),
                    "physical_name": cname,
                    "data_type": (dtype or "STRING").upper(),
                    "nullable": str(is_null).upper() != "NO",
                    "is_pk": is_pk,
                    "is_fk": is_fk,
                    "is_pii": is_pii,
                    "description": ccomment or "",
                    "source_path": f"uc:{catalog_name}.{schema_name}.{tname}.{cname}",
                }
            )
        return {
            "mode": "live",
            "metadata_depth": {
                "pk_constraints_discovered": len(pk_set),
                "fk_constraints_discovered": len(relationships),
                "table_tags_discovered": sum(len(v) for v in table_tags.values()),
                "pii_column_tags_discovered": len(col_pii_set),
            },
            "entities": list(tables_map.values()),
            "relationships": relationships,
        }

    # Sandbox Unity Catalog Reverse-Engineering Demo (returns realistic UC tables + constraints + tags)
    entities = [
        {
            "layer": target_layer,
            "table_kind": "TABLE",
            "logical_name": "Warehouse Inventory",
            "physical_name": "wh_invntry",
            "catalog_name": catalog_name,
            "schema_name": schema_name,
            "description": f"Reverse-engineered from Unity Catalog `{catalog_name}.{schema_name}.wh_invntry` — Real-time warehouse stock levels.",
            "source_system": "Databricks Unity Catalog (Sandbox)",
            "source_format": "DELTA",
            "subject_area": schema_name.title(),
            "scd_type": "SCD1",
            "liquid_clustering": ["wh_cd", "sku_cd"],
            "tags": {"reverse_engineered": "true", "uc_catalog": catalog_name, "data_domain": schema_name},
            "columns": [
                {"logical_name": "Inventory Identifier", "physical_name": "invntry_id", "data_type": "BIGINT", "nullable": False, "is_pk": True, "is_fk": False, "is_pii": False, "description": "Unique inventory snapshot key", "source_path": f"uc:{catalog_name}.{schema_name}.wh_invntry.invntry_id"},
                {"logical_name": "Warehouse Code", "physical_name": "wh_cd", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Fulfillment center code", "source_path": f"uc:{catalog_name}.{schema_name}.wh_invntry.wh_cd"},
                {"logical_name": "SKU Code", "physical_name": "sku_cd", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Product SKU identifier", "source_path": f"uc:{catalog_name}.{schema_name}.wh_invntry.sku_cd"},
                {"logical_name": "On Hand Quantity", "physical_name": "on_hnd_qty", "data_type": "INT", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Units available for immediate fulfillment", "source_path": f"uc:{catalog_name}.{schema_name}.wh_invntry.on_hnd_qty"},
                {"logical_name": "Snapshot Timestamp", "physical_name": "snpsht_ts", "data_type": "TIMESTAMP", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "UTC timestamp of inventory update", "source_path": f"uc:{catalog_name}.{schema_name}.wh_invntry.snpsht_ts"},
            ],
        },
        {
            "layer": target_layer,
            "table_kind": "TABLE",
            "logical_name": "Fulfillment Shipment",
            "physical_name": "flflmnt_shp",
            "catalog_name": catalog_name,
            "schema_name": schema_name,
            "description": f"Reverse-engineered from Unity Catalog `{catalog_name}.{schema_name}.flflmnt_shp` — Outbound carrier shipment records.",
            "source_system": "Databricks Unity Catalog (Sandbox)",
            "source_format": "DELTA",
            "subject_area": schema_name.title(),
            "scd_type": "NONE",
            "liquid_clustering": ["shp_id"],
            "tags": {"reverse_engineered": "true", "uc_catalog": catalog_name, "data_domain": schema_name},
            "columns": [
                {"logical_name": "Shipment Identifier", "physical_name": "shp_id", "data_type": "BIGINT", "nullable": False, "is_pk": True, "is_fk": False, "is_pii": False, "description": "Surrogate shipment identifier", "source_path": f"uc:{catalog_name}.{schema_name}.flflmnt_shp.shp_id"},
                {"logical_name": "Inventory Identifier", "physical_name": "invntry_id", "data_type": "BIGINT", "nullable": False, "is_pk": False, "is_fk": True, "is_pii": False, "description": "FK referencing Warehouse Inventory", "source_path": f"uc:{catalog_name}.{schema_name}.flflmnt_shp.invntry_id"},
                {"logical_name": "Carrier Code", "physical_name": "carr_cd", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Parcel carrier code (FEDEX, UPS, DHL)", "source_path": f"uc:{catalog_name}.{schema_name}.flflmnt_shp.carr_cd"},
                {"logical_name": "Freight Cost Amount", "physical_name": "frgt_cost_amt", "data_type": "DECIMAL(18,2)", "nullable": True, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Total freight charge in USD", "source_path": f"uc:{catalog_name}.{schema_name}.flflmnt_shp.frgt_cost_amt"},
                {"logical_name": "Shipped Timestamp", "physical_name": "shpd_ts", "data_type": "TIMESTAMP", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Actual departure timestamp in UTC", "source_path": f"uc:{catalog_name}.{schema_name}.flflmnt_shp.shpd_ts"},
            ],
        },
    ]
    relationships = [
        {
            "name": "fk_flflmnt_shp_wh_invntry",
            "parent_table": "wh_invntry",
            "parent_column": "invntry_id",
            "child_table": "flflmnt_shp",
            "child_column": "invntry_id",
            "cardinality": "1:N",
            "rely": True,
            "description": "Reverse-engineered UC informational FK constraint.",
        }
    ]
    return {
        "mode": "sandbox",
        "metadata_depth": {
            "pk_constraints_discovered": 2,
            "fk_constraints_discovered": 1,
            "table_tags_discovered": 6,
            "pii_column_tags_discovered": 0,
        },
        "entities": entities,
        "relationships": relationships,
    }


async def check_unity_catalog_drift(
    project: Any,
    settings_row: Any,
    catalog_name: str,
    schema_name: str,
    layer: str = "SILVER",
    mode_override: str | None = None,
    obo_token: str | None = None,
    obo_host: str | None = None,
    obo_warehouse_id: str | None = None,
) -> dict[str, Any]:
    """
    Compares the live Unity Catalog schema (base) against LakeModel AI's modeled state (target)
    to detect out-of-band schema drift and generate exact ALTER TABLE reconciliation SQL.
    In Sandbox mode, simulates a realistic drifted UC catalog derived from the project's entities.
    """
    mode = (mode_override or settings_row.databricks_mode or "sandbox").lower()
    modeled_full = project_to_snapshot_dict(project)
    modeled_entities = [e for e in modeled_full["entities"] if not layer or e["layer"] == layer]
    if not modeled_entities:
        modeled_entities = modeled_full["entities"]
    modeled_subset = {
        **modeled_full,
        "entities": modeled_entities,
        "relationships": modeled_full["relationships"],
        "metric_views": [],
    }

    eff_host = (obo_host or settings_row.databricks_host or "").strip()
    eff_token = (obo_token or settings_row.databricks_token or "").strip()
    eff_wh = (obo_warehouse_id or settings_row.databricks_warehouse_id or "").strip()

    if mode == "live" and eff_host and eff_token and eff_wh:
        live_re = await reverse_engineer_unity_catalog(
            settings_row=settings_row,
            catalog_name=catalog_name,
            schema_name=schema_name,
            target_layer=layer,
            mode_override="live",
            obo_token=obo_token,
            obo_host=obo_host,
            obo_warehouse_id=obo_warehouse_id,
        )
        live_state = {
            "entities": live_re["entities"],
            "relationships": live_re["relationships"],
            "metric_views": [],
        }
        diff = compute_model_diff(
            base_state=live_state,
            target_state=modeled_subset,
            base_label=f"Live Unity Catalog ({catalog_name}.{schema_name})",
            target_label=f"LakeModel AI ({project.version_tag})",
            dialect="databricks",
            target_env="dev",
        )
        return {
            "mode": "live",
            "catalog_schema": f"{catalog_name}.{schema_name}",
            "layer": layer,
            "metadata_depth": live_re.get("metadata_depth", {}),
            "diff": diff,
        }

    # Sandbox Drift Simulation: clone modeled entities and introduce realistic out-of-band drift
    drifted_entities: list[dict[str, Any]] = []
    for idx, ent in enumerate(modeled_entities):
        cols = [dict(c) for c in ent["columns"]]
        if idx == 0 and len(cols) >= 2:
            # Simulate an unmodeled ad-hoc column added directly in Databricks + missing last modeled column
            cols.append(
                {
                    "physical_name": "adhoc_hotfix_flag",
                    "logical_name": "Adhoc Hotfix Flag",
                    "data_type": "STRING",
                    "nullable": True,
                    "is_pk": False,
                    "is_fk": False,
                    "is_pii": False,
                    "description": "Added directly in Databricks outside LakeModel AI",
                }
            )
            cols = [c for c in cols if c["physical_name"] != ent["columns"][-1]["physical_name"]]
        drifted_entities.append({**ent, "columns": cols})

    sandbox_live = {"entities": drifted_entities, "relationships": modeled_subset["relationships"], "metric_views": []}
    diff = compute_model_diff(
        base_state=sandbox_live,
        target_state=modeled_subset,
        base_label=f"Unity Catalog Sandbox ({catalog_name}.{schema_name})",
        target_label=f"LakeModel AI ({project.version_tag})",
        dialect="databricks",
        target_env="dev",
    )
    return {
        "mode": "sandbox",
        "catalog_schema": f"{catalog_name}.{schema_name}",
        "layer": layer,
        "diff": diff,
    }
