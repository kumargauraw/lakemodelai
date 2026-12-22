import csv
import io
import json
import re
from pathlib import Path
from typing import Any
from lxml import etree
import sqlglot
from sqlglot import exp

from app.services.naming_engine import (
    format_bronze_identifier,
    split_identifier_tokens,
    standardize_table_name,
)


ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}")
STRING_FORCE_KEYWORDS = (
    "version", "ver", "code", "cd", "postal", "zip", "phone", "number", "num",
    "account", "acct", "id", "lsn", "batch", "flag", "flg", "type", "status", "channel",
)


def _infer_type_from_null_field(field_name: str) -> str:
    """Smart Databricks Delta type inference when a sample JSON field value is null."""
    lower = (field_name or "").lower()
    if lower in ("previous", "before", "oldvalue", "old_value", "rawpayload", "payload"):
        return "VARIANT"
    if lower.endswith(("at", "timestamp", "datetime", "ts")):
        return "TIMESTAMP"
    if lower.endswith(("date", "dt")):
        return "DATE"
    if any(k in lower for k in ("amount", "amt", "price", "cost", "fee", "tax", "discount", "balance", "freight")):
        return "DECIMAL(18,2)"
    if lower.endswith(("qty", "quantity", "count", "cnt")):
        return "INT"
    if lower.endswith(("sequence", "seq")):
        return "BIGINT"
    return "STRING"


def _infer_scalar_databricks_type(value: Any, field_name: str = "") -> str:
    lower = (field_name or "").lower()
    if value is None:
        return _infer_type_from_null_field(field_name)
    if isinstance(value, bool):
        return "BOOLEAN"
    if isinstance(value, int):
        return "BIGINT" if abs(value) > 2_147_483_647 else "INT"
    if isinstance(value, float):
        if any(k in lower for k in ("amount", "amt", "price", "cost", "fee", "tax", "discount", "total", "freight")):
            return "DECIMAL(18,2)"
        return "DOUBLE"
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return _infer_type_from_null_field(field_name)
        if stripped.lower() in ("true", "false"):
            return "BOOLEAN"
        if ISO_DATE_RE.match(stripped):
            return "DATE"
        if ISO_TS_RE.match(stripped):
            return "TIMESTAMP"
        # Never coerce semantic version strings ("1.0"), account numbers, zip codes, or IDs to numeric!
        if any(k in lower for k in STRING_FORCE_KEYWORDS):
            return "STRING"
        if re.match(r"^-?\d+$", stripped) and len(stripped) < 12:
            return "INT"
        if re.match(r"^-?\d+\.\d+$", stripped):
            if any(k in lower for k in ("amount", "amt", "price", "cost", "fee", "tax", "discount", "total", "freight")):
                return "DECIMAL(18,2)"
            return "DOUBLE"
        return "STRING"
    return "STRING"


def _humanize_name(source_name: str) -> str:
    tokens = split_identifier_tokens(source_name)
    return " ".join(t.capitalize() for t in tokens) if tokens else source_name


def _infer_struct_type(obj: dict[str, Any]) -> str:
    fields = []
    for k, v in obj.items():
        if isinstance(v, dict):
            fields.append(f"{k}: {_infer_struct_type(v)}")
        elif isinstance(v, list):
            if v and isinstance(v[0], dict):
                fields.append(f"{k}: ARRAY<{_infer_struct_type(v[0])}>")
            elif v:
                fields.append(f"{k}: ARRAY<{_infer_scalar_databricks_type(v[0], k)}>")
            else:
                fields.append(f"{k}: ARRAY<STRING>")
        else:
            fields.append(f"{k}: {_infer_scalar_databricks_type(v, k)}")
    return f"STRUCT<{', '.join(fields)}>"


def infer_bronze_from_json(
    payload_text: str,
    source_system: str,
    root_table_name: str,
    catalog_name: str,
    schema_name: str,
    standards: dict[str, Any],
) -> dict[str, Any]:
    """
    Deterministically parses a JSON sample payload into:
      1) BRONZE_RAW table (envelope + _raw_payload VARIANT)
      2) BRONZE_HYDRATE root table + child array hydrate tables (preserving exact source field names!)
      3) RAW_TO_HYDRATE column-level S2T mappings
    """
    data = json.loads(payload_text)
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        raise ValueError("JSON sample must be an object or array of objects.")

    modeling_rules = standards.get("modeling_rules") or {}
    bronze_rules = modeling_rules.get("bronze") or {}
    silver_rules = modeling_rules.get("silver") or {}
    raw_payload_type = bronze_rules.get("raw_payload_type", "VARIANT")
    explode_arrays = bronze_rules.get("explode_nested_arrays", True)
    pii_keywords = tuple(
        silver_rules.get("pii_detection_keywords")
        or ("email", "phone", "ssn", "street", "address", "accountnumber", "firstname", "lastname", "dob", "tax_id")
    )

    # Auto-detect CDC source table metadata if embedded in the Event Hub envelope (e.g. source.table = "PaymentEventNotification")
    cdc_source = data.get("source") if isinstance(data.get("source"), dict) else {}
    detected_source_table = str(cdc_source.get("table") or "").strip()
    detected_source_db = str(cdc_source.get("database") or "").strip()
    detected_source_schema = str(cdc_source.get("schema") or "").strip()
    effective_root_name = detected_source_table or root_table_name
    effective_source_sys = detected_source_db or source_system

    envelope = standards.get("bronze_raw_envelope_columns") or [
        {"name": "raw_payload", "data_type": raw_payload_type, "nullable": False, "description": "Raw unaltered Event Hub / file JSON message"},
        {"name": "ingest_ts", "data_type": "TIMESTAMP", "nullable": False, "description": "UTC timestamp when message landed in Bronze Raw"},
        {"name": "enqueued_ts", "data_type": "TIMESTAMP", "nullable": True, "description": "Azure Event Hub enqueuedTime (UTC)"},
        {"name": "sequence_num", "data_type": "BIGINT", "nullable": True, "description": "Azure Event Hub partition sequenceNumber"},
        {"name": "event_offset", "data_type": "STRING", "nullable": True, "description": "Azure Event Hub offset or file path"},
        {"name": "partition_id", "data_type": "STRING", "nullable": True, "description": "Azure Event Hub partition ID"},
        {"name": "source_system", "data_type": "STRING", "nullable": False, "description": "Originating source system name"},
        {"name": "source_format", "data_type": "STRING", "nullable": False, "description": "Source payload format"},
        {"name": "record_hash", "data_type": "STRING", "nullable": False, "description": "SHA-256 deduplication hash"},
    ]

    raw_phys = standardize_table_name(effective_root_name, "BRONZE_RAW", "TABLE", standards)
    hydrate_root_phys = format_bronze_identifier(effective_root_name, standards)
    source_desc_extra = (
        f" (CDC source: {detected_source_db}.{detected_source_schema}.{detected_source_table})"
        if detected_source_table
        else ""
    )
    bronze_raw = {
        "layer": "BRONZE_RAW",
        "table_kind": "TABLE",
        "logical_name": f"{_humanize_name(effective_root_name)} Raw Landing",
        "physical_name": raw_phys,
        "catalog_name": catalog_name,
        "schema_name": f"{schema_name}_raw",
        "description": f"As-is Azure Event Hub / streaming ingestion table for {effective_source_sys} JSON messages{source_desc_extra}.",
        "source_system": effective_source_sys,
        "source_format": "JSON",
        "subject_area": schema_name.title(),
        "liquid_clustering": [],
        "tags": {
            "layer": "bronze_raw",
            "source_system": effective_source_sys,
            "format": "json",
            **({"source_table": detected_source_table} if detected_source_table else {}),
        },
        "columns": [
            {
                "logical_name": _humanize_name(c["name"].lstrip("_")),
                "physical_name": format_bronze_identifier(c["name"].lstrip("_"), standards),
                "data_type": c["data_type"],
                "nullable": c.get("nullable", True),
                "is_pk": c["name"].lstrip("_") == "record_hash",
                "is_fk": False,
                "is_pii": False,
                "description": c.get("description", ""),
                "source_path": "$" if c["name"].lstrip("_") == "raw_payload" else f"meta.{c['name'].lstrip('_')}",
            }
            for c in envelope
        ],
    }

    hydrate_entities: list[dict[str, Any]] = []
    raw_to_hydrate_mappings: list[dict[str, Any]] = []

    root_cols: list[dict[str, Any]] = []
    child_arrays: list[tuple[str, dict[str, Any], str]] = []

    # Wrapper containers whose children ARE the actual source entity columns (must NOT get an artificial 'data_' prefix!)
    TRANSPARENT_WRAPPERS = {"orderheader", "shipmentheader", "eventmetadata", "data", "current", "after", "record", "payload"}

    def _walk_object(obj: dict[str, Any], prefix_path: str, prefix_col: str = ""):
        for key, val in obj.items():
            json_path = f"{prefix_path}.{key}"
            key_l = key.lower()

            # Handle CDC before-image ('previous' / 'before') explicitly as VARIANT
            if key_l in ("previous", "before") and (val is None or isinstance(val, dict)):
                cdc_prev_name = format_bronze_identifier("cdc_previous_payload", standards)
                root_cols.append(
                    {
                        "logical_name": "CDC Previous Payload",
                        "physical_name": cdc_prev_name,
                        "data_type": "VARIANT",
                        "nullable": True,
                        "is_pk": False,
                        "is_fk": False,
                        "is_pii": False,
                        "description": f"CDC before-image JSON payload for UPDATE/DELETE events from {json_path}",
                        "source_path": json_path,
                    }
                )
                continue

            col_name = key if not prefix_col else f"{prefix_col}_{key}"
            if isinstance(val, dict):
                if len(prefix_path.split(".")) <= 4:
                    if key_l in TRANSPARENT_WRAPPERS:
                        next_prefix = prefix_col
                    else:
                        next_prefix = key if not prefix_col else prefix_col
                    _walk_object(val, json_path, prefix_col=next_prefix)
                else:
                    root_cols.append(
                        {
                            "logical_name": _humanize_name(col_name),
                            "physical_name": format_bronze_identifier(col_name, standards),
                            "data_type": _infer_struct_type(val),
                            "nullable": True,
                            "is_pk": False,
                            "is_fk": False,
                            "is_pii": False,
                            "description": f"Source nested object from {json_path}",
                            "source_path": json_path,
                        }
                    )
            elif isinstance(val, list) and val and isinstance(val[0], dict):
                if explode_arrays:
                    child_arrays.append((key, val[0], json_path))
                else:
                    root_cols.append(
                        {
                            "logical_name": _humanize_name(col_name),
                            "physical_name": format_bronze_identifier(col_name, standards),
                            "data_type": f"ARRAY<{_infer_struct_type(val[0])}>",
                            "nullable": True,
                            "is_pk": False,
                            "is_fk": False,
                            "is_pii": False,
                            "description": f"Source nested array kept inline per Bronze rule from {json_path}",
                            "source_path": json_path,
                        }
                    )
            else:
                dtype = _infer_scalar_databricks_type(val, key)
                if isinstance(val, list):
                    elem_t = _infer_scalar_databricks_type(val[0], key) if val else "STRING"
                    dtype = f"ARRAY<{elem_t}>"
                lower_k = key.lower()
                is_pii = any(p.lower() in lower_k for p in pii_keywords)
                is_pk = lower_k in ("eventid", "ordernumber", "shipmentnumber", "id") and not any(c["is_pk"] for c in root_cols)
                root_cols.append(
                    {
                        "logical_name": _humanize_name(col_name),
                        "physical_name": format_bronze_identifier(col_name, standards),
                        "data_type": dtype,
                        "nullable": not is_pk,
                        "is_pk": is_pk,
                        "is_fk": False,
                        "is_pii": is_pii,
                        "description": f"Source-faithful field '{key}' hydrated from {json_path}",
                        "source_path": json_path,
                    }
                )

    _walk_object(data, "$")

    ingest_col = format_bronze_identifier("ingest_ts", standards)
    raw_payload_col = format_bronze_identifier("raw_payload", standards)
    root_cols.append(
        {
            "logical_name": "Bronze Ingest Timestamp",
            "physical_name": ingest_col,
            "data_type": "TIMESTAMP",
            "nullable": False,
            "is_pk": False,
            "is_fk": False,
            "is_pii": False,
            "description": "Inherited ingestion timestamp from Bronze Raw.",
            "source_path": "meta.ingest_ts",
        }
    )

    root_hydrate = {
        "layer": "BRONZE_HYDRATE",
        "table_kind": "TABLE",
        "logical_name": f"{_humanize_name(effective_root_name)} Hydrated",
        "physical_name": hydrate_root_phys,
        "catalog_name": catalog_name,
        "schema_name": f"{schema_name}_hydrate",
        "description": f"Hydrated Bronze table preserving exact source column definitions from {effective_source_sys}{source_desc_extra} with global casing applied.",
        "source_system": effective_source_sys,
        "source_format": "JSON",
        "subject_area": schema_name.title(),
        "liquid_clustering": [],
        "tags": {
            "layer": "bronze_hydrate",
            "source_system": effective_source_sys,
            "naming_policy": "source_faithful",
            **({"source_table": detected_source_table} if detected_source_table else {}),
        },
        "columns": root_cols,
    }
    hydrate_entities.append(root_hydrate)

    for c in root_cols:
        is_meta_col = c["source_path"].startswith("meta.")
        raw_to_hydrate_mappings.append(
            {
                "mapping_stage": "RAW_TO_HYDRATE",
                "source_table": raw_phys,
                "source_column": c["physical_name"] if is_meta_col else raw_payload_col,
                "target_table": hydrate_root_phys,
                "target_column": c["physical_name"],
                "transformation_rule": (
                    "Direct metadata pass-through from Bronze Raw"
                    if is_meta_col
                    else f"CAST({raw_payload_col}:{c['source_path'].lstrip('$.')} AS {c['data_type']})"
                ),
                "dq_rule": "NOT NULL" if not c["nullable"] else "Schema type validation",
                "notes": "Source-faithful Bronze Hydrate extraction",
            }
        )

    # Create child hydrate tables for nested repeating arrays (e.g., orderLineItems)
    parent_key = next((c["physical_name"] for c in root_cols if c["is_pk"]), root_cols[0]["physical_name"] if root_cols else format_bronze_identifier("eventId", standards))
    for arr_name, sample_item, arr_path in child_arrays:
        child_phys_tbl = format_bronze_identifier(arr_name, standards)
        child_cols = [
            {
                "logical_name": _humanize_name(parent_key),
                "physical_name": parent_key,
                "data_type": "STRING",
                "nullable": False,
                "is_pk": True,
                "is_fk": True,
                "is_pii": False,
                "description": f"Parent link key from {hydrate_root_phys}",
                "source_path": f"$.{parent_key}",
            }
        ]
        for k, v in sample_item.items():
            dtype = _infer_struct_type(v) if isinstance(v, dict) else _infer_scalar_databricks_type(v, k)
            is_pk_child = k.lower() in ("linenumber", "stopsequence", "id", "seq")
            child_cols.append(
                {
                    "logical_name": _humanize_name(k),
                    "physical_name": format_bronze_identifier(k, standards),
                    "data_type": dtype,
                    "nullable": not is_pk_child,
                    "is_pk": is_pk_child,
                    "is_fk": False,
                    "is_pii": False,
                    "description": f"Exploded source array element '{k}' from {arr_path}[*].{k}",
                    "source_path": f"{arr_path}[*].{k}",
                }
            )
        child_cols.append(
            {
                "logical_name": "Bronze Ingest Timestamp",
                "physical_name": ingest_col,
                "data_type": "TIMESTAMP",
                "nullable": False,
                "is_pk": False,
                "is_fk": False,
                "is_pii": False,
                "description": "Inherited ingestion timestamp from Bronze Raw.",
                "source_path": "meta._ingest_ts",
            }
        )
        hydrate_entities.append(
            {
                "layer": "BRONZE_HYDRATE",
                "table_kind": "TABLE",
                "logical_name": f"{_humanize_name(arr_name)} Hydrated",
                "physical_name": child_phys_tbl,
                "catalog_name": catalog_name,
                "schema_name": f"{schema_name}_hydrate",
                "description": f"Exploded child Bronze Hydrate table for {arr_path}[*] preserving source definitions.",
                "source_system": source_system,
                "source_format": "JSON",
                "subject_area": schema_name.title(),
                "liquid_clustering": [parent_key],
                "tags": {"layer": "bronze_hydrate", "source_system": source_system, "naming_policy": "source_faithful"},
                "columns": child_cols,
            }
        )
        for c in child_cols:
            raw_to_hydrate_mappings.append(
                {
                    "mapping_stage": "RAW_TO_HYDRATE",
                    "source_table": raw_phys,
                    "source_column": raw_payload_col if not c["physical_name"].startswith("_") else c["physical_name"],
                    "target_table": child_phys_tbl,
                    "target_column": c["physical_name"],
                    "transformation_rule": (
                        f"EXPLODE({arr_path}) -> CAST(item:{c['source_path'].rsplit('.', 1)[-1]} AS {c['data_type']})"
                        if not c["physical_name"].startswith("_") and c["physical_name"] != parent_key
                        else f"Parent key / metadata pass-through ({c['source_path']})"
                    ),
                    "dq_rule": "NOT NULL" if not c["nullable"] else "",
                    "notes": "Exploded array Bronze Hydrate extraction",
                }
            )

    return {
        "bronze_raw": bronze_raw,
        "bronze_hydrate": hydrate_entities,
        "mappings": raw_to_hydrate_mappings,
    }


def _xml_to_dict(elem: etree._Element) -> Any:
    children = list(elem)
    if not children:
        return (elem.text or "").strip()
    result: dict[str, Any] = {}
    for child in children:
        tag = etree.QName(child).localname
        val = _xml_to_dict(child)
        if tag in result:
            if not isinstance(result[tag], list):
                result[tag] = [result[tag]]
            result[tag].append(val)
        else:
            result[tag] = val
    # Unwrap single wrapper list like <TrackingStops><Stop>...</Stop></TrackingStops>
    if len(result) == 1:
        sole_val = next(iter(result.values()))
        if isinstance(sole_val, list):
            return sole_val
        if isinstance(sole_val, dict):
            return [sole_val]
    return result


def infer_bronze_from_xml(
    xml_text: str,
    source_system: str,
    root_table_name: str,
    catalog_name: str,
    schema_name: str,
    standards: dict[str, Any],
) -> dict[str, Any]:
    root = etree.fromstring(xml_text.encode("utf-8"))
    as_dict = _xml_to_dict(root)
    if not isinstance(as_dict, dict):
        as_dict = {etree.QName(root).localname: as_dict}
    res = infer_bronze_from_json(
        json.dumps(as_dict),
        source_system=source_system,
        root_table_name=root_table_name or etree.QName(root).localname,
        catalog_name=catalog_name,
        schema_name=schema_name,
        standards=standards,
    )
    res["bronze_raw"]["source_format"] = "XML"
    res["bronze_raw"]["tags"]["format"] = "xml"
    for h in res["bronze_hydrate"]:
        h["source_format"] = "XML"
    for m in res["mappings"]:
        m["transformation_rule"] = m["transformation_rule"].replace("CAST(_raw_payload:", "xpath_string(_raw_payload, '")
    return res


def infer_bronze_from_parquet_bytes(
    parquet_bytes: bytes,
    source_system: str,
    root_table_name: str,
    catalog_name: str,
    schema_name: str,
    standards: dict[str, Any],
    direct_bronze: bool = True,
) -> dict[str, Any]:
    import pyarrow.parquet as pq

    table_schema = pq.read_schema(io.BytesIO(parquet_bytes))
    cols: list[dict[str, Any]] = []
    for field in table_schema:
        t_str = str(field.type).lower()
        if "int64" in t_str:
            dbx_t = "BIGINT"
        elif "int" in t_str:
            dbx_t = "INT"
        elif "double" in t_str or "float" in t_str:
            dbx_t = "DOUBLE"
        elif "decimal" in t_str:
            dbx_t = "DECIMAL(18,2)"
        elif "bool" in t_str:
            dbx_t = "BOOLEAN"
        elif "timestamp" in t_str:
            dbx_t = "TIMESTAMP"
        elif "date" in t_str:
            dbx_t = "DATE"
        else:
            dbx_t = "STRING"
        phys = format_bronze_identifier(field.name, standards)
        cols.append(
            {
                "logical_name": _humanize_name(field.name),
                "physical_name": phys,
                "data_type": dbx_t,
                "nullable": bool(field.nullable),
                "is_pk": False,
                "is_fk": False,
                "is_pii": _looks_like_pii(field.name),
                "description": f"Parquet source column '{field.name}' ({field.type}).",
                "source_path": f"parquet.{field.name}",
            }
        )

    return _build_direct_bronze_result(
        tables=[
            {
                "table_name": root_table_name,
                "description": f"Direct Bronze table ingested from {source_system} Parquet file (source-faithful schema).",
                "columns": cols,
            }
        ],
        relationships=[],
        source_system=source_system,
        source_format="PARQUET",
        catalog_name=catalog_name,
        schema_name=schema_name,
        standards=standards,
    )


def _looks_like_pii(col_name: str) -> bool:
    low = (col_name or "").lower()
    return any(
        k in low
        for k in (
            "email",
            "phone",
            "mobile",
            "ssn",
            "tax_id",
            "tin",
            "dob",
            "birth",
            "address",
            "street",
            "postal",
            "zip",
            "first_name",
            "last_name",
            "full_name",
            "firstname",
            "lastname",
            "card_num",
            "account_num",
            "iban",
        )
    )


def map_source_type_to_delta(raw_type: str, length: str | int | None = None, scale: str | int | None = None) -> str:
    """Maps SQL Server, Oracle, PostgreSQL, MySQL, Snowflake, Teradata, or spreadsheet types to Databricks Delta types."""
    t = (raw_type or "STRING").strip().upper()
    if not t:
        return "STRING"

    # Preserve existing precision/scale inside parentheses if present
    m_dec = re.match(r"^(?:DECIMAL|NUMERIC|NUMBER|DEC)\s*\(\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)", t)
    if m_dec:
        prec = int(m_dec.group(1))
        sc = int(m_dec.group(2)) if m_dec.group(2) is not None else 0
        if sc == 0 and prec <= 9:
            return "INT"
        if sc == 0 and prec <= 18:
            return "BIGINT"
        return f"DECIMAL({min(prec, 38)},{min(sc, 38)})"

    base = re.sub(r"\(.*\)", "", t).strip()

    if base in ("VARCHAR", "VARCHAR2", "NVARCHAR", "NVARCHAR2", "CHAR", "NCHAR", "TEXT", "NTEXT", "CLOB", "NCLOB", "STRING", "CHARACTER VARYING", "CHARACTER", "UUID", "UNIQUEIDENTIFIER", "SYSNAME"):
        return "STRING"
    if base in ("BIGINT", "INT8", "INT64", "LONG", "BIGSERIAL"):
        return "BIGINT"
    if base in ("INT", "INTEGER", "INT4", "INT32", "MEDIUMINT", "SERIAL", "SMALLINT", "TINYINT", "INT2", "BYTEINT", "SHORT"):
        return "INT"
    if base in ("DECIMAL", "NUMERIC", "NUMBER", "DEC", "FIXED"):
        if length is not None and str(length).strip().isdigit():
            prec = min(int(str(length).strip()), 38)
            sc = int(str(scale).strip()) if scale is not None and str(scale).strip().isdigit() else 0
            if sc == 0 and prec <= 9:
                return "INT"
            if sc == 0 and prec <= 18:
                return "BIGINT"
            return f"DECIMAL({prec},{min(sc, prec)})"
        return "DECIMAL(18,2)"
    if base in ("MONEY", "SMALLMONEY", "CURRENCY"):
        return "DECIMAL(19,4)"
    if base in ("FLOAT", "DOUBLE", "DOUBLE PRECISION", "REAL", "FLOAT4", "FLOAT8", "BINARY_DOUBLE", "BINARY_FLOAT"):
        return "DOUBLE"
    if base in ("BOOL", "BOOLEAN", "BIT"):
        return "BOOLEAN"
    if base in ("DATE",):
        return "DATE"
    if "TIMESTAMP" in base or base in ("DATETIME", "DATETIME2", "SMALLDATETIME", "DATETIMEOFFSET", "TIME"):
        return "TIMESTAMP"
    if base in ("BINARY", "VARBINARY", "BLOB", "BYTEA", "IMAGE", "RAW"):
        return "BINARY"
    if base in ("VARIANT", "JSON", "JSONB", "XML", "SUPER", "OBJECT"):
        return "VARIANT"
    if base.startswith(("ARRAY", "STRUCT", "MAP")):
        return t
    return "STRING"


def _build_direct_bronze_result(
    tables: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
    source_system: str,
    source_format: str,
    catalog_name: str,
    schema_name: str,
    standards: dict[str, Any],
) -> dict[str, Any]:
    """
    Constructs direct Bronze tables (layer='BRONZE', NO BRONZE_RAW landing table, NO 'Hydrate' label)
    for structured tabular sources such as SQL DDL scripts, CSV files, Excel source specs, and Parquet.
    """
    ingest_col = format_bronze_identifier("ingest_ts", standards)
    bronze_entities: list[dict[str, Any]] = []

    for tbl in tables:
        raw_name = tbl["table_name"]
        phys_name = format_bronze_identifier(raw_name, standards)
        cols = list(tbl.get("columns") or [])
        existing_lower = {c["physical_name"].lower() for c in cols}
        if ingest_col.lower() not in existing_lower:
            cols.append(
                {
                    "logical_name": "Bronze Ingest Timestamp",
                    "physical_name": ingest_col,
                    "data_type": "TIMESTAMP",
                    "nullable": False,
                    "is_pk": False,
                    "is_fk": False,
                    "is_pii": False,
                    "description": "UTC timestamp when structured source record landed in Bronze.",
                    "source_path": "meta.ingest_ts",
                }
            )
        pk_cols = [c["physical_name"] for c in cols if c.get("is_pk")]
        clustering = pk_cols[:2] if pk_cols else [ingest_col]
        bronze_entities.append(
            {
                "layer": "BRONZE",
                "table_kind": "TABLE",
                "logical_name": tbl.get("logical_name") or _humanize_name(raw_name),
                "physical_name": phys_name,
                "catalog_name": catalog_name,
                "schema_name": schema_name,
                "description": tbl.get("description")
                or f"Direct Bronze table for {source_system} ({source_format}) preserving exact source definitions.",
                "source_system": source_system,
                "source_format": source_format,
                "subject_area": schema_name,
                "scd_type": "NONE",
                "liquid_clustering": clustering,
                "tags": {
                    "layer": "bronze",
                    "source_system": source_system,
                    "format": source_format.lower(),
                    "naming_policy": "source_faithful",
                },
                "columns": cols,
            }
        )

    return {
        "bronze_raw": None,
        "bronze_hydrate": bronze_entities,
        "relationships": relationships,
        "mappings": [],
    }


def infer_bronze_from_sql_ddl(
    sql_text: str,
    source_system: str,
    catalog_name: str,
    schema_name: str,
    standards: dict[str, Any],
) -> dict[str, Any]:
    """
    Deterministically parses single or multi-table SQL CREATE TABLE scripts (SQL Server, Oracle,
    PostgreSQL, MySQL, Snowflake, Databricks) directly into Bronze tables (no Raw/Hydrate staging).
    """
    cleaned = (sql_text or "").strip()
    if not cleaned:
        raise ValueError("SQL table script is empty.")

    # Remove SQL Server batch separators ('GO' on its own line) so sqlglot parses multi-table scripts cleanly
    cleaned = re.sub(r"(?im)^\s*GO\s*$", ";", cleaned)

    parsed_stmts: list[exp.Expression] = []
    for dialect in ("databricks", "tsql", "postgres", "oracle", "snowflake", "mysql", None):
        try:
            stmts = [s for s in sqlglot.parse(cleaned, read=dialect) if s is not None]
            creates = [s for s in stmts if isinstance(s, exp.Create) and s.this]
            if creates:
                parsed_stmts = creates
                break
        except Exception:
            continue

    tables: list[dict[str, Any]] = []
    relationships: list[dict[str, Any]] = []

    for stmt in parsed_stmts:
        schema_expr = stmt.this
        table_expr = schema_expr.this if isinstance(schema_expr, exp.Schema) else schema_expr
        if not isinstance(table_expr, exp.Table):
            continue
        raw_tbl_name = table_expr.name
        if not raw_tbl_name:
            continue

        phys_tbl = format_bronze_identifier(raw_tbl_name, standards)
        tbl_pk_cols: set[str] = set()
        fk_col_names: set[str] = set()
        raw_cols: list[dict[str, Any]] = []

        # Collect table-level PK & FK constraints first
        expressions = schema_expr.expressions if isinstance(schema_expr, exp.Schema) else []
        for expr_node in expressions:
            if isinstance(expr_node, exp.PrimaryKey):
                for pk_c in expr_node.expressions:
                    tbl_pk_cols.add(pk_c.name.lower())
            elif isinstance(expr_node, exp.Constraint):
                for sub in expr_node.expressions:
                    if isinstance(sub, exp.PrimaryKey):
                        for pk_c in sub.expressions:
                            tbl_pk_cols.add(pk_c.name.lower())
                    elif isinstance(sub, exp.ForeignKey):
                        child_cols = [c.name for c in sub.expressions]
                        ref = sub.args.get("reference")
                        if ref and isinstance(ref, exp.Reference):
                            ref_schema = ref.this
                            ref_tbl_expr = ref_schema.this if isinstance(ref_schema, exp.Schema) else ref_schema
                            ref_cols = [c.name for c in ref_schema.expressions] if isinstance(ref_schema, exp.Schema) else []
                            if isinstance(ref_tbl_expr, exp.Table) and child_cols and ref_cols:
                                for cc in child_cols:
                                    fk_col_names.add(cc.lower())
                                relationships.append(
                                    {
                                        "name": f"fk_{phys_tbl}_{format_bronze_identifier(ref_tbl_expr.name, standards)}",
                                        "parent_table": format_bronze_identifier(ref_tbl_expr.name, standards),
                                        "parent_column": format_bronze_identifier(ref_cols[0], standards),
                                        "child_table": phys_tbl,
                                        "child_column": format_bronze_identifier(child_cols[0], standards),
                                        "cardinality": "1:N",
                                        "rely": True,
                                        "description": f"Foreign key parsed from {source_system} SQL DDL.",
                                    }
                                )
            elif isinstance(expr_node, exp.ForeignKey):
                child_cols = [c.name for c in expr_node.expressions]
                ref = expr_node.args.get("reference")
                if ref and isinstance(ref, exp.Reference):
                    ref_schema = ref.this
                    ref_tbl_expr = ref_schema.this if isinstance(ref_schema, exp.Schema) else ref_schema
                    ref_cols = [c.name for c in ref_schema.expressions] if isinstance(ref_schema, exp.Schema) else []
                    if isinstance(ref_tbl_expr, exp.Table) and child_cols and ref_cols:
                        for cc in child_cols:
                            fk_col_names.add(cc.lower())
                        relationships.append(
                            {
                                "name": f"fk_{phys_tbl}_{format_bronze_identifier(ref_tbl_expr.name, standards)}",
                                "parent_table": format_bronze_identifier(ref_tbl_expr.name, standards),
                                "parent_column": format_bronze_identifier(ref_cols[0], standards),
                                "child_table": phys_tbl,
                                "child_column": format_bronze_identifier(child_cols[0], standards),
                                "cardinality": "1:N",
                                "rely": True,
                                "description": f"Foreign key parsed from {source_system} SQL DDL.",
                            }
                        )

        # Collect ColumnDef entries
        for expr_node in expressions:
            if not isinstance(expr_node, exp.ColumnDef):
                continue
            col_raw = expr_node.name
            if not col_raw:
                continue
            kind = expr_node.args.get("kind")
            raw_type_sql = kind.sql() if kind else "STRING"
            delta_type = map_source_type_to_delta(raw_type_sql)

            nullable = True
            is_pk = col_raw.lower() in tbl_pk_cols
            is_fk = col_raw.lower() in fk_col_names
            comment_text = ""

            for con in expr_node.args.get("constraints") or []:
                ckind = con.kind
                if isinstance(ckind, exp.NotNullColumnConstraint):
                    if not ckind.args.get("allow_null"):
                        nullable = False
                elif isinstance(ckind, exp.PrimaryKeyColumnConstraint):
                    is_pk = True
                    nullable = False
                elif isinstance(ckind, exp.CommentColumnConstraint):
                    comment_text = str(ckind.this.name if hasattr(ckind.this, "name") else ckind.this).strip("'\"")
                elif isinstance(ckind, exp.Reference):
                    is_fk = True
                    ref_schema = ckind.this
                    ref_tbl_expr = ref_schema.this if isinstance(ref_schema, exp.Schema) else ref_schema
                    ref_cols = [c.name for c in ref_schema.expressions] if isinstance(ref_schema, exp.Schema) else []
                    if isinstance(ref_tbl_expr, exp.Table) and ref_cols:
                        relationships.append(
                            {
                                "name": f"fk_{phys_tbl}_{format_bronze_identifier(ref_tbl_expr.name, standards)}",
                                "parent_table": format_bronze_identifier(ref_tbl_expr.name, standards),
                                "parent_column": format_bronze_identifier(ref_cols[0], standards),
                                "child_table": phys_tbl,
                                "child_column": format_bronze_identifier(col_raw, standards),
                                "cardinality": "1:N",
                                "rely": True,
                                "description": f"Inline FK parsed from {source_system} SQL DDL.",
                            }
                        )

            if is_pk:
                nullable = False

            raw_cols.append(
                {
                    "logical_name": _humanize_name(col_raw),
                    "physical_name": format_bronze_identifier(col_raw, standards),
                    "data_type": delta_type,
                    "nullable": nullable,
                    "is_pk": is_pk,
                    "is_fk": is_fk,
                    "is_pii": _looks_like_pii(col_raw),
                    "description": comment_text or f"Source SQL column '{col_raw}' ({raw_type_sql}).",
                    "source_path": f"sql.{raw_tbl_name}.{col_raw}",
                }
            )

        if raw_cols:
            tables.append(
                {
                    "table_name": raw_tbl_name,
                    "description": f"Direct Bronze table parsed from {source_system} SQL DDL ({len(raw_cols)} source columns).",
                    "columns": raw_cols,
                }
            )

    if not tables:
        raise ValueError("No valid CREATE TABLE statements found in the SQL script.")

    return _build_direct_bronze_result(
        tables=tables,
        relationships=relationships,
        source_system=source_system,
        source_format="SQL_DDL",
        catalog_name=catalog_name,
        schema_name=schema_name,
        standards=standards,
    )


def _merge_inferred_column_types(values: list[str], col_name: str) -> tuple[str, bool]:
    """Infers a single consistent Databricks Delta type and nullability from sample CSV column values."""
    nullable = False
    non_empty: list[str] = []
    for v in values:
        s = (v or "").strip()
        if not s or s.lower() in ("null", "none", "na", "n/a", "\\n"):
            nullable = True
        else:
            non_empty.append(s)

    if not non_empty:
        return _infer_type_from_null_field(col_name), True

    inferred_set = {_infer_scalar_databricks_type(v, col_name) for v in non_empty}
    if len(inferred_set) == 1:
        return next(iter(inferred_set)), nullable
    if inferred_set <= {"INT", "BIGINT"}:
        return "BIGINT", nullable
    if inferred_set <= {"INT", "BIGINT", "DOUBLE"}:
        return "DOUBLE", nullable
    if inferred_set <= {"INT", "BIGINT", "DECIMAL(18,2)", "DOUBLE"}:
        return "DECIMAL(18,2)", nullable
    if inferred_set <= {"DATE", "TIMESTAMP"}:
        return "TIMESTAMP", nullable
    return "STRING", nullable


def infer_bronze_from_csv(
    csv_text: str,
    source_system: str,
    root_table_name: str,
    catalog_name: str,
    schema_name: str,
    standards: dict[str, Any],
) -> dict[str, Any]:
    """
    Deterministically infers a direct Bronze table from a sample CSV file (header + data rows).
    Auto-detects delimiter (comma, tab, pipe, semicolon) and column Databricks Delta types.
    """
    cleaned = (csv_text or "").strip().lstrip("\ufeff")
    if not cleaned:
        raise ValueError("CSV content is empty.")

    sample_head = "\n".join(cleaned.splitlines()[:20])
    try:
        dialect = csv.Sniffer().sniff(sample_head, delimiters=",|\t;")
    except Exception:
        dialect = csv.excel

    reader = csv.DictReader(io.StringIO(cleaned), dialect=dialect)
    headers = [h.strip() for h in (reader.fieldnames or []) if h and h.strip()]
    if not headers:
        raise ValueError("CSV file has no header row.")

    col_values: dict[str, list[str]] = {h: [] for h in headers}
    row_count = 0
    for row in reader:
        if row_count >= 500:
            break
        row_count += 1
        for h in headers:
            col_values[h].append(row.get(h, "") or "")

    cols: list[dict[str, Any]] = []
    for idx, h in enumerate(headers):
        dt, nullable = _merge_inferred_column_types(col_values[h], h)
        low = h.lower()
        is_pk = idx == 0 and (low == "id" or low.endswith("_id") or low.endswith("id"))
        cols.append(
            {
                "logical_name": _humanize_name(h),
                "physical_name": format_bronze_identifier(h, standards),
                "data_type": dt,
                "nullable": False if is_pk else nullable,
                "is_pk": is_pk,
                "is_fk": False,
                "is_pii": _looks_like_pii(h),
                "description": f"CSV source column '{h}' (inferred from {row_count} sample row(s)).",
                "source_path": f"csv.{h}",
            }
        )

    return _build_direct_bronze_result(
        tables=[
            {
                "table_name": root_table_name or "csv_source",
                "description": f"Direct Bronze table inferred from {source_system} CSV sample ({len(headers)} columns, {row_count} sample rows).",
                "columns": cols,
            }
        ],
        relationships=[],
        source_system=source_system,
        source_format="CSV",
        catalog_name=catalog_name,
        schema_name=schema_name,
        standards=standards,
    )


def _match_spec_header(headers: list[str], aliases: tuple[str, ...]) -> str | None:
    norm_map = {re.sub(r"[^a-z0-9]+", "", h.lower()): h for h in headers if h}
    for alias in aliases:
        key = re.sub(r"[^a-z0-9]+", "", alias.lower())
        if key in norm_map:
            return norm_map[key]
    for alias in aliases:
        key = re.sub(r"[^a-z0-9]+", "", alias.lower())
        for nk, orig in norm_map.items():
            if key in nk:
                return orig
    return None


def _parse_bool_cell(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    s = str(val or "").strip().lower()
    if not s:
        return default
    if s in ("y", "yes", "true", "1", "pk", "primary", "primary key", "pii", "required", "mandatory", "not null", "nn"):
        return True
    if s in ("n", "no", "false", "0", "optional", "null", "nullable"):
        return False
    return default


def infer_bronze_from_spreadsheet_spec(
    file_bytes: bytes,
    filename: str,
    source_system: str,
    catalog_name: str,
    schema_name: str,
    standards: dict[str, Any],
) -> dict[str, Any]:
    """
    Parses a source file specification spreadsheet (.xlsx or .csv data dictionary) into direct Bronze tables.
    Supports multi-table sheets (via 'Table Name' column) and multi-sheet Excel workbooks.
    """
    ext = Path(filename or "spec.xlsx").suffix.lower()
    sheet_rows_map: list[tuple[str, list[dict[str, Any]]]] = []

    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
        for ws in wb.worksheets:
            raw_rows = list(ws.iter_rows(values_only=True))
            if not raw_rows:
                continue
            # Find the first non-empty header row
            header_idx = 0
            headers: list[str] = []
            for idx, r in enumerate(raw_rows[:10]):
                vals = [str(c).strip() if c is not None else "" for c in r]
                if sum(1 for v in vals if v) >= 2:
                    header_idx = idx
                    headers = vals
                    break
            if not headers:
                continue
            dict_rows: list[dict[str, Any]] = []
            for r in raw_rows[header_idx + 1 :]:
                row_d = {headers[i]: (r[i] if i < len(r) else None) for i in range(len(headers)) if headers[i]}
                if any(v is not None and str(v).strip() != "" for v in row_d.values()):
                    dict_rows.append(row_d)
            if dict_rows:
                sheet_rows_map.append((ws.title, dict_rows))
    else:
        text = file_bytes.decode("utf-8-sig", errors="replace").strip()
        if not text:
            raise ValueError("Specification file is empty.")
        sample_head = "\n".join(text.splitlines()[:20])
        try:
            dialect = csv.Sniffer().sniff(sample_head, delimiters=",|\t;")
        except Exception:
            dialect = csv.excel
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
        rows = [r for r in reader if any((v or "").strip() for v in r.values())]
        sheet_rows_map.append((Path(filename or "source_spec").stem, rows))

    grouped_tables: dict[str, list[dict[str, Any]]] = {}

    for sheet_name, rows in sheet_rows_map:
        if not rows:
            continue
        headers = list(rows[0].keys())
        col_tbl = _match_spec_header(headers, ("table_name", "table", "entity_name", "entity", "file_name", "dataset"))
        col_name = _match_spec_header(headers, ("column_name", "field_name", "attribute_name", "column", "field", "attribute", "name"))
        col_type = _match_spec_header(headers, ("data_type", "datatype", "source_type", "type", "sql_type", "format"))
        col_len = _match_spec_header(headers, ("length", "precision", "max_length", "size"))
        col_scale = _match_spec_header(headers, ("scale", "decimal_places"))
        col_null = _match_spec_header(headers, ("nullable", "is_nullable", "allow_null", "nulls"))
        col_req = _match_spec_header(headers, ("required", "mandatory", "not_null"))
        col_pk = _match_spec_header(headers, ("is_pk", "primary_key", "pk", "key"))
        col_fk = _match_spec_header(headers, ("is_fk", "foreign_key", "fk"))
        col_pii = _match_spec_header(headers, ("is_pii", "pii", "sensitive", "confidential"))
        col_desc = _match_spec_header(headers, ("description", "definition", "business_definition", "comment", "notes", "remarks"))
        col_logical = _match_spec_header(headers, ("logical_name", "business_name", "display_name"))

        if not col_name:
            continue

        default_tbl = re.sub(r"[^a-zA-Z0-9_]+", "_", sheet_name.strip()).strip("_") or "source_table"

        for r in rows:
            raw_col = str(r.get(col_name) or "").strip()
            if not raw_col:
                continue
            tbl_name = str(r.get(col_tbl) or "").strip() if col_tbl else default_tbl
            if not tbl_name:
                tbl_name = default_tbl

            raw_dt = str(r.get(col_type) or "STRING").strip() if col_type else "STRING"
            raw_len = r.get(col_len) if col_len else None
            raw_scale = r.get(col_scale) if col_scale else None
            delta_type = map_source_type_to_delta(raw_dt, raw_len, raw_scale)

            is_pk = _parse_bool_cell(r.get(col_pk), False) if col_pk else False
            is_fk = _parse_bool_cell(r.get(col_fk), False) if col_fk else False
            if is_pk:
                nullable = False
            elif col_null:
                nullable = _parse_bool_cell(r.get(col_null), True)
            elif col_req:
                nullable = not _parse_bool_cell(r.get(col_req), False)
            else:
                nullable = True

            is_pii = _parse_bool_cell(r.get(col_pii), False) if col_pii else _looks_like_pii(raw_col)
            desc = str(r.get(col_desc) or "").strip() if col_desc else ""
            logical = str(r.get(col_logical) or "").strip() if col_logical else _humanize_name(raw_col)

            grouped_tables.setdefault(tbl_name, []).append(
                {
                    "logical_name": logical or _humanize_name(raw_col),
                    "physical_name": format_bronze_identifier(raw_col, standards),
                    "data_type": delta_type,
                    "nullable": nullable,
                    "is_pk": is_pk,
                    "is_fk": is_fk,
                    "is_pii": is_pii,
                    "description": desc or f"Source spec field '{raw_col}' ({raw_dt}).",
                    "source_path": f"spec.{tbl_name}.{raw_col}",
                }
            )

    if not grouped_tables:
        raise ValueError(
            "Could not find a valid column specification in the spreadsheet. "
            "Include at least a 'Column Name' (or 'Field Name') column, plus optional 'Table Name', 'Data Type', 'Nullable', 'PK', and 'Description'."
        )

    tables = [
        {
            "table_name": tname,
            "description": f"Direct Bronze table defined from {source_system} spreadsheet specification ({len(tcols)} columns).",
            "columns": tcols,
        }
        for tname, tcols in grouped_tables.items()
    ]

    return _build_direct_bronze_result(
        tables=tables,
        relationships=[],
        source_system=source_system,
        source_format="SPREADSHEET_SPEC",
        catalog_name=catalog_name,
        schema_name=schema_name,
        standards=standards,
    )
