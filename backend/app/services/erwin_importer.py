import re
from typing import Any
from lxml import etree


LEGACY_TO_DATABRICKS_TYPES = [
    (re.compile(r"^VARCHAR2?\s*\(.*\)$", re.I), "STRING"),
    (re.compile(r"^NVARCHAR\s*\(.*\)$", re.I), "STRING"),
    (re.compile(r"^CHAR\s*\(1\)$", re.I), "BOOLEAN"),
    (re.compile(r"^CHAR\s*\(.*\)$", re.I), "STRING"),
    (re.compile(r"^CLOB$|^TEXT$|^NTEXT$", re.I), "STRING"),
    (re.compile(r"^NUMBER\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)$", re.I), "DECIMAL({0},{1})"),
    (re.compile(r"^NUMERIC\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)$", re.I), "DECIMAL({0},{1})"),
    (re.compile(r"^DECIMAL\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)$", re.I), "DECIMAL({0},{1})"),
    (re.compile(r"^NUMBER\s*\(\s*(\d+)\s*\)$", re.I), "_INT_BY_PRECISION"),
    (re.compile(r"^NUMBER$", re.I), "DOUBLE"),
    (re.compile(r"^BIGINT$|^INT8$", re.I), "BIGINT"),
    (re.compile(r"^INTEGER$|^INT$|^INT4$|^SMALLINT$", re.I), "INT"),
    (re.compile(r"^FLOAT.*|^BINARY_DOUBLE$", re.I), "DOUBLE"),
    (re.compile(r"^TIMESTAMP.*", re.I), "TIMESTAMP"),
    (re.compile(r"^DATETIME.*", re.I), "TIMESTAMP"),
    (re.compile(r"^DATE$", re.I), "DATE"),
    (re.compile(r"^BIT$|^BOOL.*", re.I), "BOOLEAN"),
    (re.compile(r"^BLOB$|^VARBINARY.*|^RAW.*", re.I), "BINARY"),
]


def map_legacy_datatype_to_databricks(legacy_type: str) -> tuple[str, bool]:
    """Maps Oracle / SQL Server / Teradata / DB2 Erwin types to Databricks Delta Lake types."""
    cleaned = (legacy_type or "STRING").strip()
    for pattern, target in LEGACY_TO_DATABRICKS_TYPES:
        m = pattern.match(cleaned)
        if m:
            if target == "_INT_BY_PRECISION":
                prec = int(m.group(1))
                return ("BIGINT" if prec > 9 else "INT"), True
            if "{" in target:
                return target.format(*m.groups()), cleaned.upper() != target.format(*m.groups()).upper()
            return target, cleaned.upper() != target.upper()
    return cleaned.upper(), False


def _child_text(elem: etree._Element | None, *tag_names: str, default: str = "") -> str:
    if elem is None:
        return default
    for tag in tag_names:
        node = elem.find(tag)
        if node is not None and node.text:
            return node.text.strip()
        # Case-insensitive fallback ignoring XML namespaces
        for child in elem:
            local = etree.QName(child).localname
            if local.lower() == tag.lower() and child.text:
                return child.text.strip()
    return default


def parse_erwin_xml(
    xml_bytes: bytes,
    target_layer: str = "SILVER",
    catalog_name: str = "dev_silver",
    schema_name: str = "erwin_migrated",
) -> dict[str, Any]:
    """
    Parses Erwin Data Modeler XML exports (Standard XML / BMT / XSD-based exports).
    Extracts Logical & Physical Entity/Attribute names, PK/FK flags, legacy data types
    mapped to Databricks Delta Lake types, Comments, Subject Areas, UDPs, and Relationships.
    """
    parser = etree.XMLParser(recover=True, remove_comments=True)
    root = etree.fromstring(xml_bytes, parser=parser)

    model_elem = root.find(".//Model")
    if model_elem is None:
        model_elem = root
    model_props = model_elem.find("ModelProps")
    model_name = _child_text(model_props, "Name", default=model_elem.get("Name", "Imported Erwin Model"))
    model_desc = _child_text(model_props, "Definition", "Comment", default="Imported from Erwin Data Modeler XML.")
    source_db = _child_text(model_props, "Target_Server", default="Legacy RDBMS")

    entities: list[dict[str, Any]] = []
    entity_ref_map: dict[str, str] = {}  # Erwin id -> physical_name
    type_conversions: list[dict[str, str]] = []

    entity_nodes = root.xpath(".//*[local-name()='Entity']")
    for idx, ent_node in enumerate(entity_nodes):
        ent_id = ent_node.get("id") or ent_node.get("ID") or f"ent_{idx}"
        props = None
        for child in ent_node:
            if etree.QName(child).localname.lower() == "entityprops":
                props = child
                break

        logical_name = _child_text(props, "Name", default=ent_node.get("Name", f"Entity {idx + 1}"))
        physical_name = _child_text(props, "Physical_Name", "PhysicalName", default=logical_name.lower().replace(" ", "_")).lower()
        comment = _child_text(props, "Comment", "Definition", default="")
        subject_area = _child_text(props, "Subject_Area", "SubjectArea", default="Erwin Imported")

        entity_ref_map[ent_id] = physical_name
        entity_ref_map[logical_name] = physical_name

        # Detect Kimball roles if names start with dim_ / fact_
        table_kind = "TABLE"
        if physical_name.startswith("dim_"):
            table_kind = "DIM"
        elif physical_name.startswith("fact_"):
            table_kind = "FACT"

        cols: list[dict[str, Any]] = []
        attr_nodes = ent_node.xpath(".//*[local-name()='Attribute']")
        for a_idx, attr_node in enumerate(attr_nodes):
            aprops = None
            for child in attr_node:
                if etree.QName(child).localname.lower() == "attributeprops":
                    aprops = child
                    break

            a_logical = _child_text(aprops, "Name", default=attr_node.get("Name", f"Column {a_idx + 1}"))
            a_phys = _child_text(aprops, "Physical_Name", "PhysicalName", default=a_logical.lower().replace(" ", "_")).lower()
            legacy_dt = _child_text(aprops, "Datatype", "Physical_Data_Type", "Logical_Data_Type", default="STRING")
            dbx_dt, converted = map_legacy_datatype_to_databricks(legacy_dt)
            if converted:
                type_conversions.append(
                    {
                        "table": physical_name,
                        "column": a_phys,
                        "legacy_type": legacy_dt,
                        "databricks_type": dbx_dt,
                    }
                )

            null_opt = _child_text(aprops, "Null_Option", "Null_Option_Type", default="NULL").upper()
            nullable = "NOT NULL" not in null_opt and null_opt != "1"
            key_type = _child_text(aprops, "Type", "Key_Type", default="").upper()
            is_pk = "PK" in key_type or key_type == "0"
            is_fk = "FK" in key_type or "FOREIGN" in key_type
            a_comment = _child_text(aprops, "Comment", "Definition", default="")
            udp_pii = _child_text(aprops, "UDP_PII", default="").lower() == "true" or "pii" in a_comment.lower()

            cols.append(
                {
                    "ordinal": a_idx,
                    "logical_name": a_logical,
                    "physical_name": a_phys,
                    "data_type": dbx_dt,
                    "nullable": False if is_pk else nullable,
                    "is_pk": is_pk,
                    "is_fk": is_fk,
                    "is_pii": udp_pii,
                    "description": a_comment,
                    "source_path": f"erwin:{source_db}:{physical_name}.{a_phys}",
                }
            )

        pk_cols = [c["physical_name"] for c in cols if c["is_pk"]]
        entities.append(
            {
                "layer": target_layer,
                "table_kind": table_kind,
                "logical_name": logical_name,
                "physical_name": physical_name,
                "catalog_name": catalog_name,
                "schema_name": schema_name,
                "description": comment,
                "source_system": f"Erwin ({source_db})",
                "source_format": "ERWIN_XML",
                "subject_area": subject_area,
                "scd_type": "NONE",
                "liquid_clustering": pk_cols[:2],
                "tags": {"imported_from": "erwin_xml", "legacy_db": source_db, "subject_area": subject_area},
                "pos_x": 120.0 + (idx % 3) * 380.0,
                "pos_y": 100.0 + (idx // 3) * 340.0,
                "columns": cols,
            }
        )

    relationships: list[dict[str, Any]] = []
    rel_nodes = root.xpath(".//*[local-name()='Relationship']")
    for r_idx, rel_node in enumerate(rel_nodes):
        rprops = None
        for child in rel_node:
            if etree.QName(child).localname.lower() == "relationshipprops":
                rprops = child
                break
        r_name = _child_text(rprops, "Name", default=rel_node.get("Name", f"fk_rel_{r_idx + 1}"))
        parent_ref = _child_text(rprops, "Parent_Entity_Ref", "Parent_Entity")
        child_ref = _child_text(rprops, "Child_Entity_Ref", "Child_Entity")
        parent_col = _child_text(rprops, "Parent_Column", default="id").lower()
        child_col = _child_text(rprops, "Child_Column", default=parent_col).lower()
        cardinality = _child_text(rprops, "Cardinality", default="1:N")

        parent_tbl = entity_ref_map.get(parent_ref)
        child_tbl = entity_ref_map.get(child_ref)
        if parent_tbl and child_tbl:
            relationships.append(
                {
                    "name": r_name,
                    "parent_table": parent_tbl,
                    "parent_column": parent_col,
                    "child_table": child_tbl,
                    "child_column": child_col,
                    "cardinality": cardinality,
                    "rely": True,
                    "description": f"Imported Erwin relationship ({r_name})",
                }
            )

    return {
        "model_name": model_name,
        "model_description": model_desc,
        "source_db": source_db,
        "entities": entities,
        "relationships": relationships,
        "type_conversions": type_conversions,
        "summary": {
            "entities_imported": len(entities),
            "columns_imported": sum(len(e["columns"]) for e in entities),
            "relationships_imported": len(relationships),
            "types_converted_to_delta": len(type_conversions),
        },
    }
