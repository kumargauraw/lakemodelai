import json
from pathlib import Path
from typing import Any
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ColumnDef, ColumnMapping, Entity, MetricView, Project, Relationship, WorkspaceSettings
from app.services.llm_orchestrator import build_deterministic_silver_gold
from app.services.naming_engine import load_default_naming_standards
from app.services.platform_types import normalize_platform, translate_datatype
from app.services.schema_inferrer import infer_bronze_from_json


def get_or_create_settings(db: Session) -> WorkspaceSettings:
    row = db.query(WorkspaceSettings).filter(WorkspaceSettings.id == "default").first()
    if not row:
        standards = load_default_naming_standards()
        row = WorkspaceSettings(
            id="default",
            organization_name="Enterprise Data Architecture",
            llm_provider="demo",
            llm_model="gpt-4.1",
            databricks_mode="sandbox",
            databricks_default_env="dev",
            naming_standards_json=json.dumps(standards, indent=2),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def persist_generated_medallion(
    db: Session,
    project: Project,
    bronze_raw: dict[str, Any] | None,
    bronze_hydrates: list[dict[str, Any]],
    silver_entities: list[dict[str, Any]],
    gold_entities: list[dict[str, Any]],
    relationships_data: list[dict[str, Any]],
    mappings_data: list[dict[str, Any]],
    metric_views_data: list[dict[str, Any]],
) -> dict[str, int]:
    """Persists a complete Medallion graph with crisp left-to-right swimlane coordinates."""
    layer_x = {
        "SOURCE": 40.0,
        "BRONZE_RAW": 60.0,
        "BRONZE": 360.0,
        "BRONZE_HYDRATE": 440.0,
        "SILVER": 860.0,
        "GOLD": 1300.0,
    }
    layer_counts: dict[str, int] = {}
    layer_next_y: dict[str, float] = {}
    for existing in project.entities:
        layer_counts[existing.layer] = layer_counts.get(existing.layer, 0) + 1
        est_h = max(240.0, 110.0 + len(existing.columns) * 26.0)
        layer_next_y[existing.layer] = max(layer_next_y.get(existing.layer, 70.0), (existing.pos_y or 70.0) + est_h + 70.0)
    entity_by_phys: dict[str, Entity] = {e.physical_name: e for e in project.entities}
    entity_by_layer_phys: dict[tuple[str, str], Entity] = {(e.layer, e.physical_name): e for e in project.entities}

    all_to_create: list[dict[str, Any]] = []
    if bronze_raw:
        all_to_create.append(bronze_raw)
    all_to_create.extend(bronze_hydrates)
    all_to_create.extend(silver_entities)
    all_to_create.extend(gold_entities)

    created_entities = 0
    created_names: list[str] = []
    for ent_data in all_to_create:
        layer = ent_data["layer"]
        idx_in_layer = layer_counts.get(layer, 0)
        layer_counts[layer] = idx_in_layer + 1
        next_y = layer_next_y.get(layer, 70.0)
        est_new_h = max(240.0, 110.0 + len(ent_data.get("columns", [])) * 26.0)
        layer_next_y[layer] = next_y + est_new_h + 70.0

        ent = Entity(
            project_id=project.id,
            layer=layer,
            table_kind=ent_data.get("table_kind", "TABLE"),
            logical_name=ent_data.get("logical_name", ent_data["physical_name"]),
            physical_name=ent_data["physical_name"],
            catalog_name=ent_data.get("catalog_name", "dev_silver"),
            schema_name=ent_data.get("schema_name", "core"),
            description=ent_data.get("description", ""),
            source_system=ent_data.get("source_system", ""),
            source_format=ent_data.get("source_format", ""),
            subject_area=ent_data.get("subject_area", project.domain),
            scd_type=ent_data.get("scd_type", "NONE"),
            liquid_clustering_json=json.dumps(ent_data.get("liquid_clustering", [])),
            tags_json=json.dumps(ent_data.get("tags", {})),
            pos_x=ent_data.get("pos_x", layer_x.get(layer, 400.0)),
            pos_y=ent_data.get("pos_y", next_y),
        )
        db.add(ent)
        db.flush()

        target_plat = normalize_platform(getattr(project, "target_platform", "databricks"))
        for c_idx, c in enumerate(ent_data.get("columns", [])):
            final_dt, _, _ = translate_datatype(c.get("data_type", "STRING"), target_plat)
            db.add(
                ColumnDef(
                    entity_id=ent.id,
                    ordinal=c.get("ordinal", c_idx),
                    logical_name=c.get("logical_name", c["physical_name"]),
                    physical_name=c["physical_name"],
                    data_type=final_dt,
                    nullable=c.get("nullable", True),
                    is_pk=c.get("is_pk", False),
                    is_fk=c.get("is_fk", False),
                    is_pii=c.get("is_pii", False),
                    default_value=c.get("default_value", ""),
                    description=c.get("description", ""),
                    source_path=c.get("source_path", ""),
                )
            )
        entity_by_phys[ent.physical_name] = ent
        entity_by_layer_phys[(ent.layer, ent.physical_name)] = ent
        created_entities += 1
        created_names.append(f"{layer}: {ent.physical_name}")

    def _resolve_ent(phys_name: str, preferred_layers: tuple[str, ...] = ()) -> Entity | None:
        if not phys_name:
            return None
        for lyr in preferred_layers:
            found = entity_by_layer_phys.get((lyr, phys_name))
            if found:
                return found
        return entity_by_phys.get(phys_name)

    created_rels = 0
    for r in relationships_data:
        p_ent = _resolve_ent(r.get("parent_table", ""), ("GOLD", "SILVER", "BRONZE", "BRONZE_HYDRATE"))
        c_ent = _resolve_ent(r.get("child_table", ""), ("GOLD", "SILVER", "BRONZE", "BRONZE_HYDRATE"))
        if p_ent and c_ent:
            db.add(
                Relationship(
                    project_id=project.id,
                    name=r.get("name", f"fk_{c_ent.physical_name}_{p_ent.physical_name}"),
                    parent_entity_id=p_ent.id,
                    parent_column=r.get("parent_column", "id"),
                    child_entity_id=c_ent.id,
                    child_column=r.get("child_column", "id"),
                    cardinality=r.get("cardinality", "1:N"),
                    rely=r.get("rely", True),
                    description=r.get("description", ""),
                )
            )
            created_rels += 1

    created_maps = 0
    for m in mappings_data:
        stage = (m.get("mapping_stage") or "BRONZE_TO_SILVER").upper()
        if stage == "RAW_TO_HYDRATE":
            src_pref, tgt_pref = ("BRONZE_RAW",), ("BRONZE_HYDRATE", "BRONZE")
        elif stage == "SILVER_TO_GOLD":
            src_pref, tgt_pref = ("SILVER",), ("GOLD",)
        else:
            src_pref, tgt_pref = ("BRONZE", "BRONZE_HYDRATE", "BRONZE_RAW"), ("SILVER",)
        s_ent = _resolve_ent(m.get("source_table", ""), src_pref)
        t_ent = _resolve_ent(m.get("target_table", ""), tgt_pref)
        if s_ent and t_ent:
            db.add(
                ColumnMapping(
                    project_id=project.id,
                    mapping_stage=stage,
                    source_entity_id=s_ent.id,
                    source_column_name=m.get("source_column", ""),
                    target_entity_id=t_ent.id,
                    target_column_name=m.get("target_column", ""),
                    transformation_rule=m.get("transformation_rule", ""),
                    dq_rule=m.get("dq_rule", ""),
                    notes=m.get("notes", ""),
                )
            )
            created_maps += 1

    created_mvs = 0
    mv_start_y = 70.0 + layer_counts.get("GOLD", 0) * 330.0
    for mv_idx, mv in enumerate(metric_views_data):
        src_ent = _resolve_ent(mv.get("source_table", ""), ("GOLD", "SILVER"))
        db.add(
            MetricView(
                project_id=project.id,
                logical_name=mv.get("logical_name", mv["physical_name"]),
                physical_name=mv["physical_name"],
                catalog_name=mv.get("catalog_name", "dev_gold"),
                schema_name=mv.get("schema_name", "commerce"),
                source_entity_id=src_ent.id if src_ent else None,
                description=mv.get("description", ""),
                dimensions_json=json.dumps(mv.get("dimensions", [])),
                measures_json=json.dumps(mv.get("measures", [])),
                joins_json=json.dumps(mv.get("joins", [])),
                filters_json=json.dumps(mv.get("filters", [])),
                pos_x=1720.0,
                pos_y=70.0 + mv_idx * 260.0 if mv_idx < 3 else mv_start_y,
            )
        )
        created_mvs += 1

    db.commit()
    return {
        "entities_created": created_entities,
        "entity_names": created_names,
        "relationships_created": created_rels,
        "mappings_created": created_maps,
        "metric_views_created": created_mvs,
    }


def seed_initial_demo_data(db: Session) -> None:
    ws = get_or_create_settings(db)
    if db.query(Project).count() > 0:
        return

    standards = json.loads(ws.naming_standards_json or "{}")
    sample_json_path = Path(settings.fixtures_dir) / "sample_eventhub_orders.json"
    if not sample_json_path.exists():
        return

    project = Project(
        name="Enterprise Retail Event Hub Lakehouse",
        slug="enterprise-retail-eventhub",
        domain="commerce",
        description=(
            "Reference Databricks Medallion Architecture modeled from Azure Event Hub JSON streaming order events: "
            "Bronze Raw (as-is VARIANT) → Bronze Hydrate (source-faithful) → Silver (business-requirement relational "
            "with enterprise naming standards) → Gold (Kimball Star Schema + Unity Catalog Metric Views)."
        ),
        source_summary="Azure Event Hub streaming JSON events from OMS_CLOUD_US (OrderPlaced header + nested Customer, Shipping Address, and Order Line Items).",
        status="APPROVED",
        version_tag="v1.0.0",
        is_published=True,
        published_slug="retail-eventhub-lakehouse",
        created_by="Principal Data Architect",
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    bronze_res = infer_bronze_from_json(
        payload_text=sample_json_path.read_text(encoding="utf-8"),
        source_system="OMS_CLOUD_US",
        root_table_name="oms_order_events",
        catalog_name="dev_bronze",
        schema_name="commerce",
        standards=standards,
    )
    sg_res = build_deterministic_silver_gold(
        bronze_hydrates=bronze_res["bronze_hydrate"],
        scenario_description=project.source_summary,
        domain="commerce",
        env="dev",
        standards=standards,
        include_silver=True,
        include_gold=True,
        include_metric_views=True,
    )

    persist_generated_medallion(
        db=db,
        project=project,
        bronze_raw=bronze_res["bronze_raw"],
        bronze_hydrates=bronze_res["bronze_hydrate"],
        silver_entities=sg_res["silver_entities"],
        gold_entities=sg_res["gold_entities"],
        relationships_data=sg_res["relationships"],
        mappings_data=[*bronze_res["mappings"], *sg_res["mappings"]],
        metric_views_data=sg_res["metric_views"],
    )
