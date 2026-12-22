"""
LakeModel AI — Authoritative Multi-Platform Physical Datatype Registry & Validator.

Single source of truth for:
  1. Valid native physical datatypes per target platform (Databricks, Snowflake, BigQuery, Iceberg, PostgreSQL)
  2. Strict write-time / MCP / UI datatype validation with best native suggestions
  3. Cross-platform physical datatype translation (used by Retarget Platform & Multi-Dialect DDL)
  4. Platform-aware class-word datatype compatibility for the Standards Linter
"""

from __future__ import annotations

import re
from typing import Any

SUPPORTED_PLATFORMS = ("databricks", "snowflake", "bigquery", "iceberg", "postgres")

PLATFORM_METADATA: dict[str, dict[str, Any]] = {
    "databricks": {
        "id": "databricks",
        "label": "Databricks Unity Catalog",
        "short_label": "Databricks",
        "badge_color": "orange",
        "default_string": "STRING",
        "default_bigint": "BIGINT",
        "default_int": "INT",
        "default_double": "DOUBLE",
        "default_boolean": "BOOLEAN",
        "default_date": "DATE",
        "default_timestamp": "TIMESTAMP",
        "default_timestamp_ntz": "TIMESTAMP_NTZ",
        "default_decimal": "DECIMAL(18,2)",
        "default_semi_structured": "VARIANT",
        "default_binary": "BINARY",
        "common_types": [
            "STRING",
            "BIGINT",
            "INT",
            "DOUBLE",
            "DECIMAL(18,2)",
            "BOOLEAN",
            "DATE",
            "TIMESTAMP",
            "TIMESTAMP_NTZ",
            "VARIANT",
            "BINARY",
            "ARRAY<STRING>",
        ],
    },
    "snowflake": {
        "id": "snowflake",
        "label": "Snowflake Data Cloud",
        "short_label": "Snowflake",
        "badge_color": "sky",
        "default_string": "VARCHAR",
        "default_bigint": "NUMBER(38,0)",
        "default_int": "INTEGER",
        "default_double": "FLOAT",
        "default_boolean": "BOOLEAN",
        "default_date": "DATE",
        "default_timestamp": "TIMESTAMP_LTZ",
        "default_timestamp_ntz": "TIMESTAMP_NTZ",
        "default_decimal": "DECIMAL(18,2)",
        "default_semi_structured": "VARIANT",
        "default_binary": "BINARY",
        "common_types": [
            "VARCHAR",
            "NUMBER(38,0)",
            "INTEGER",
            "FLOAT",
            "DECIMAL(18,2)",
            "BOOLEAN",
            "DATE",
            "TIMESTAMP_NTZ",
            "TIMESTAMP_LTZ",
            "TIMESTAMP_TZ",
            "VARIANT",
            "OBJECT",
            "ARRAY",
            "BINARY",
        ],
    },
    "bigquery": {
        "id": "bigquery",
        "label": "Google BigQuery",
        "short_label": "BigQuery",
        "badge_color": "blue",
        "default_string": "STRING",
        "default_bigint": "INT64",
        "default_int": "INT64",
        "default_double": "FLOAT64",
        "default_boolean": "BOOL",
        "default_date": "DATE",
        "default_timestamp": "TIMESTAMP",
        "default_timestamp_ntz": "DATETIME",
        "default_decimal": "NUMERIC",
        "default_semi_structured": "JSON",
        "default_binary": "BYTES",
        "common_types": [
            "STRING",
            "INT64",
            "FLOAT64",
            "NUMERIC",
            "BIGNUMERIC",
            "BOOL",
            "DATE",
            "DATETIME",
            "TIMESTAMP",
            "JSON",
            "BYTES",
            "ARRAY<STRING>",
        ],
    },
    "iceberg": {
        "id": "iceberg",
        "label": "Apache Iceberg (Spark / Trino)",
        "short_label": "Iceberg",
        "badge_color": "cyan",
        "default_string": "STRING",
        "default_bigint": "BIGINT",
        "default_int": "INT",
        "default_double": "DOUBLE",
        "default_boolean": "BOOLEAN",
        "default_date": "DATE",
        "default_timestamp": "TIMESTAMP",
        "default_timestamp_ntz": "TIMESTAMP_NTZ",
        "default_decimal": "DECIMAL(18,2)",
        "default_semi_structured": "STRING",
        "default_binary": "BINARY",
        "common_types": [
            "STRING",
            "BIGINT",
            "INT",
            "DOUBLE",
            "DECIMAL(18,2)",
            "BOOLEAN",
            "DATE",
            "TIMESTAMP",
            "TIMESTAMP_NTZ",
            "TIMESTAMPTZ",
            "BINARY",
            "UUID",
        ],
    },
    "postgres": {
        "id": "postgres",
        "label": "PostgreSQL",
        "short_label": "PostgreSQL",
        "badge_color": "indigo",
        "default_string": "TEXT",
        "default_bigint": "BIGINT",
        "default_int": "INTEGER",
        "default_double": "DOUBLE PRECISION",
        "default_boolean": "BOOLEAN",
        "default_date": "DATE",
        "default_timestamp": "TIMESTAMPTZ",
        "default_timestamp_ntz": "TIMESTAMP",
        "default_decimal": "NUMERIC(18,2)",
        "default_semi_structured": "JSONB",
        "default_binary": "BYTEA",
        "common_types": [
            "TEXT",
            "VARCHAR(255)",
            "BIGINT",
            "INTEGER",
            "DOUBLE PRECISION",
            "NUMERIC(18,2)",
            "BOOLEAN",
            "DATE",
            "TIMESTAMP",
            "TIMESTAMPTZ",
            "JSONB",
            "BYTEA",
            "UUID",
        ],
    },
}


def normalize_platform(platform: str | None) -> str:
    p = (platform or "databricks").strip().lower()
    if p in ("postgresql", "pg"):
        return "postgres"
    if p in ("delta", "databricks_delta", "unity_catalog", "uc"):
        return "databricks"
    if p in ("bq", "google_bigquery"):
        return "bigquery"
    if p in ("sf",):
        return "snowflake"
    return p if p in SUPPORTED_PLATFORMS else "databricks"


def _normalize_type_str(raw_type: str | None) -> str:
    s = re.sub(r"\s+", " ", (raw_type or "STRING").strip()).upper()
    # Normalize spaces around parentheses: DECIMAL ( 18 , 2 ) -> DECIMAL(18,2)
    s = re.sub(r"\s*\(\s*", "(", s)
    s = re.sub(r"\s*,\s*", ",", s)
    s = re.sub(r"\s*\)", ")", s)
    return s


# Strict native type regex patterns per platform
_NATIVE_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "databricks": [
        re.compile(r"^(STRING|BIGINT|LONG|INT|INTEGER|SMALLINT|SHORT|TINYINT|BYTE|DOUBLE|FLOAT|BOOLEAN|DATE|TIMESTAMP|TIMESTAMP_NTZ|BINARY|VARIANT|VOID)$"),
        re.compile(r"^(DECIMAL|DEC|NUMERIC)(\(\d+(,\d+)?\))?$"),
        re.compile(r"^(VARCHAR|CHAR)\(\d+\)$"),
        re.compile(r"^(ARRAY|MAP|STRUCT)<.+>$"),
        re.compile(r"^INTERVAL(\s+[A-Z]+(\s+TO\s+[A-Z]+)?)?$"),
    ],
    "snowflake": [
        re.compile(r"^(VARCHAR|STRING|TEXT|CHAR|CHARACTER|BINARY|VARBINARY|VARIANT|OBJECT|ARRAY|BOOLEAN|DATE|TIME|DATETIME|TIMESTAMP|TIMESTAMP_NTZ|TIMESTAMP_LTZ|TIMESTAMP_TZ|INT|INTEGER|BIGINT|SMALLINT|TINYINT|BYTEINT|FLOAT|FLOAT4|FLOAT8|DOUBLE|DOUBLE PRECISION|REAL|GEOGRAPHY|GEOMETRY)$"),
        re.compile(r"^(VARCHAR|CHAR|CHARACTER|BINARY|VARBINARY)\(\d+\)$"),
        re.compile(r"^(NUMBER|DECIMAL|NUMERIC)(\(\d+(,\d+)?\))?$"),
        re.compile(r"^(TIME|TIMESTAMP|TIMESTAMP_NTZ|TIMESTAMP_LTZ|TIMESTAMP_TZ)\([0-9]\)$"),
        re.compile(r"^VECTOR\((INT|FLOAT),\d+\)$"),
    ],
    "bigquery": [
        re.compile(r"^(STRING|INT64|FLOAT64|NUMERIC|BIGNUMERIC|BOOL|BYTES|DATE|DATETIME|TIME|TIMESTAMP|JSON|GEOGRAPHY|INTERVAL)$"),
        re.compile(r"^(STRING|BYTES)\(\d+\)$"),
        re.compile(r"^(NUMERIC|BIGNUMERIC)\(\d+(,\d+)?\)$"),
        re.compile(r"^(ARRAY|STRUCT)<.+>$"),
    ],
    "iceberg": [
        re.compile(r"^(STRING|BOOLEAN|INT|INTEGER|LONG|BIGINT|FLOAT|DOUBLE|DATE|TIME|TIMESTAMP|TIMESTAMP_NTZ|TIMESTAMPTZ|BINARY|UUID)$"),
        re.compile(r"^DECIMAL\(\d+(,\d+)?\)$"),
        re.compile(r"^FIXED\(\d+\)$"),
        re.compile(r"^(ARRAY|MAP|STRUCT)<.+>$"),
    ],
    "postgres": [
        re.compile(r"^(TEXT|VARCHAR|CHAR|CHARACTER VARYING|CHARACTER|SMALLINT|INT2|INT|INTEGER|INT4|BIGINT|INT8|SERIAL|BIGSERIAL|NUMERIC|DECIMAL|REAL|FLOAT4|DOUBLE PRECISION|FLOAT8|BOOLEAN|BOOL|DATE|TIME|TIMESTAMP|TIMESTAMPTZ|TIMESTAMP WITHOUT TIME ZONE|TIMESTAMP WITH TIME ZONE|TIME WITHOUT TIME ZONE|TIME WITH TIME ZONE|BYTEA|JSON|JSONB|UUID|INET|CIDR|MACADDR|INTERVAL|XML)$"),
        re.compile(r"^(VARCHAR|CHAR|CHARACTER VARYING|CHARACTER)\(\d+\)$"),
        re.compile(r"^(NUMERIC|DECIMAL)\(\d+(,\d+)?\)$"),
        re.compile(r"^(TIME|TIMESTAMP|TIMESTAMPTZ)\([0-6]\)$"),
        re.compile(r"^[A-Z0-9_ ]+\[\]$"),
    ],
}


def _classify_canonical(dt: str) -> tuple[str, str | None]:
    """
    Classifies any SQL/lakehouse datatype string into a canonical semantic family + optional params.
    Families: string, bigint, int, smallint, double, float, decimal, boolean, date, time,
              timestamp_tz, timestamp_ntz, semi_structured, binary, uuid, array, struct, map, unknown.
    """
    # Parameterized decimal / numeric / number
    m_dec = re.match(r"^(DECIMAL|DEC|NUMERIC|BIGNUMERIC|NUMBER)\((\d+)(?:,(\d+))?\)$", dt)
    if m_dec:
        prec = int(m_dec.group(2))
        scale = int(m_dec.group(3) or "0")
        if m_dec.group(1) == "NUMBER" and scale == 0:
            if prec >= 10:
                return "bigint", None
            return "int", None
        return "decimal", f"({prec},{scale})"

    if dt in ("DECIMAL", "NUMERIC", "BIGNUMERIC", "NUMBER", "MONEY"):
        return "decimal", "(18,2)"

    # Timestamps (distinguish NTZ vs TZ carefully!)
    if dt in ("TIMESTAMP_NTZ", "DATETIME", "DATETIME2", "SMALLDATETIME", "TIMESTAMP WITHOUT TIME ZONE") or dt.startswith("TIMESTAMP_NTZ("):
        return "timestamp_ntz", None
    if dt in ("TIMESTAMP_LTZ", "TIMESTAMP_TZ", "TIMESTAMPTZ", "TIMESTAMP WITH TIME ZONE", "DATETIMEOFFSET") or dt.startswith(("TIMESTAMP_LTZ(", "TIMESTAMP_TZ(", "TIMESTAMPTZ(")):
        return "timestamp_tz", None
    if dt == "TIMESTAMP" or dt.startswith("TIMESTAMP("):
        return "timestamp_generic", None
    if dt == "DATE":
        return "date", None
    if dt == "TIME" or dt.startswith("TIME(") or dt in ("TIME WITHOUT TIME ZONE", "TIME WITH TIME ZONE"):
        return "time", None

    # Semi-structured
    if dt in ("VARIANT", "JSON", "JSONB", "OBJECT", "SUPER"):
        return "semi_structured", None
    if dt.startswith("ARRAY<") or dt == "ARRAY" or dt.endswith("[]"):
        return "array", dt
    if dt.startswith("STRUCT<"):
        return "struct", dt
    if dt.startswith("MAP<"):
        return "map", dt

    # Strings
    m_str = re.match(r"^(?:N?VARCHAR2?|CHARACTER VARYING|N?CHAR|CHARACTER)\((\d+)\)$", dt)
    if m_str:
        return "string", f"({m_str.group(1)})"
    if dt in ("STRING", "TEXT", "VARCHAR", "NVARCHAR", "VARCHAR2", "CLOB", "NCLOB", "CHAR", "CHARACTER VARYING"):
        return "string", None

    # Integers
    if dt in ("BIGINT", "LONG", "INT64", "INT8", "BIGSERIAL"):
        return "bigint", None
    if dt in ("INT", "INTEGER", "INT4", "SERIAL"):
        return "int", None
    if dt in ("SMALLINT", "SHORT", "TINYINT", "BYTE", "BYTEINT", "INT2"):
        return "smallint", None

    # Floating point
    if dt in ("DOUBLE", "DOUBLE PRECISION", "FLOAT64", "FLOAT8"):
        return "double", None
    if dt in ("FLOAT", "REAL", "FLOAT4"):
        return "float", None

    # Boolean
    if dt in ("BOOLEAN", "BOOL", "BIT"):
        return "boolean", None

    # Binary
    if dt in ("BINARY", "VARBINARY", "BYTES", "BYTEA", "BLOB", "RAW") or dt.startswith(("BINARY(", "VARBINARY(", "BYTES(", "FIXED(")):
        return "binary", None

    if dt in ("UUID", "UNIQUEIDENTIFIER"):
        return "uuid", None

    return "unknown", None


def is_native_datatype(raw_type: str, platform: str) -> bool:
    """Returns True iff raw_type is a valid native physical datatype on the target platform."""
    p = normalize_platform(platform)
    dt = _normalize_type_str(raw_type)
    for pat in _NATIVE_PATTERNS[p]:
        if pat.match(dt):
            return True
    return False


def translate_datatype(
    raw_type: str,
    target_platform: str,
    prefer_canonical: bool = False,
) -> tuple[str, bool, str]:
    """
    Translates any datatype to the best native physical datatype for `target_platform`.
    - When `prefer_canonical=False` (default): keeps any valid native alias verbatim (e.g. BIGINT or NUMBER(38,0) on Snowflake).
    - When `prefer_canonical=True` (used for cross-platform Retarget & DDL export): maps cross-platform types to each engine's idiomatic canonical type (e.g. Databricks BIGINT -> Snowflake NUMBER(38,0), STRING -> VARCHAR).
    Returns: (mapped_type, was_changed, reason)
    """
    p = normalize_platform(target_platform)
    dt = _normalize_type_str(raw_type)

    # If already natively valid on target_platform and caller doesn't want cross-platform canonicalization, keep verbatim
    if not prefer_canonical and is_native_datatype(dt, p):
        return dt, False, f"Native {PLATFORM_METADATA[p]['short_label']} datatype"

    family, param = _classify_canonical(dt)
    if prefer_canonical and family == "unknown" and is_native_datatype(dt, p):
        return dt, False, f"Native {PLATFORM_METADATA[p]['short_label']} datatype"

    if p == "databricks":
        mapping = {
            "string": "STRING",
            "bigint": "BIGINT",
            "int": "INT",
            "smallint": "SMALLINT",
            "double": "DOUBLE",
            "float": "FLOAT",
            "decimal": f"DECIMAL{param or '(18,2)'}",
            "boolean": "BOOLEAN",
            "date": "DATE",
            "time": "STRING",
            "timestamp_ntz": "TIMESTAMP_NTZ",
            "timestamp_tz": "TIMESTAMP",
            "timestamp_generic": "TIMESTAMP",
            "semi_structured": "VARIANT",
            "binary": "BINARY",
            "uuid": "STRING",
            "array": "ARRAY<STRING>",
            "struct": "VARIANT",
            "map": "MAP<STRING,STRING>",
        }
        res = mapping.get(family, "STRING")
        return res, res != dt, f"{dt} is not native in Databricks; mapped to {res}"

    if p == "snowflake":
        mapping = {
            "string": f"VARCHAR{param}" if param else "VARCHAR",
            "bigint": "NUMBER(38,0)",
            "int": "INTEGER",
            "smallint": "SMALLINT",
            "double": "FLOAT",
            "float": "FLOAT",
            "decimal": f"DECIMAL{param or '(18,2)'}",
            "boolean": "BOOLEAN",
            "date": "DATE",
            "time": "TIME",
            "timestamp_ntz": "TIMESTAMP_NTZ",
            "timestamp_tz": "TIMESTAMP_TZ",
            "timestamp_generic": "TIMESTAMP_NTZ",
            "semi_structured": "VARIANT",
            "binary": "BINARY",
            "uuid": "VARCHAR(36)",
            "array": "ARRAY",
            "struct": "VARIANT",
            "map": "OBJECT",
        }
        res = mapping.get(family, "VARCHAR")
        return res, res != dt, f"{dt} is not native in Snowflake; mapped to {res}"

    if p == "bigquery":
        mapping = {
            "string": "STRING",
            "bigint": "INT64",
            "int": "INT64",
            "smallint": "INT64",
            "double": "FLOAT64",
            "float": "FLOAT64",
            "decimal": "NUMERIC",
            "boolean": "BOOL",
            "date": "DATE",
            "time": "TIME",
            "timestamp_ntz": "DATETIME",
            "timestamp_tz": "TIMESTAMP",
            "timestamp_generic": "TIMESTAMP",
            "semi_structured": "JSON",
            "binary": "BYTES",
            "uuid": "STRING",
            "array": "ARRAY<STRING>",
            "struct": "JSON",
            "map": "JSON",
        }
        res = mapping.get(family, "STRING")
        return res, res != dt, f"{dt} is not native in BigQuery; mapped to {res}"

    if p == "iceberg":
        mapping = {
            "string": "STRING",
            "bigint": "BIGINT",
            "int": "INT",
            "smallint": "INT",
            "double": "DOUBLE",
            "float": "FLOAT",
            "decimal": f"DECIMAL{param or '(18,2)'}",
            "boolean": "BOOLEAN",
            "date": "DATE",
            "time": "TIME",
            "timestamp_ntz": "TIMESTAMP_NTZ",
            "timestamp_tz": "TIMESTAMPTZ",
            "timestamp_generic": "TIMESTAMP",
            "semi_structured": "STRING",
            "binary": "BINARY",
            "uuid": "UUID",
            "array": "ARRAY<STRING>",
            "struct": "STRING",
            "map": "MAP<STRING,STRING>",
        }
        res = mapping.get(family, "STRING")
        return res, res != dt, f"{dt} is not native in Apache Iceberg v2; mapped to {res}"

    if p == "postgres":
        mapping = {
            "string": f"VARCHAR{param}" if param else "TEXT",
            "bigint": "BIGINT",
            "int": "INTEGER",
            "smallint": "SMALLINT",
            "double": "DOUBLE PRECISION",
            "float": "REAL",
            "decimal": f"NUMERIC{param or '(18,2)'}",
            "boolean": "BOOLEAN",
            "date": "DATE",
            "time": "TIME",
            "timestamp_ntz": "TIMESTAMP",
            "timestamp_tz": "TIMESTAMPTZ",
            "timestamp_generic": "TIMESTAMPTZ",
            "semi_structured": "JSONB",
            "binary": "BYTEA",
            "uuid": "UUID",
            "array": "TEXT[]",
            "struct": "JSONB",
            "map": "JSONB",
        }
        res = mapping.get(family, "TEXT")
        return res, res != dt, f"{dt} is not native in PostgreSQL; mapped to {res}"

    return dt, False, "Native datatype"


def validate_datatype(raw_type: str, target_platform: str) -> dict[str, Any]:
    """
    Validates a physical datatype against `target_platform`.
    Returns:
      {
        "valid": bool,
        "platform": str,
        "platform_label": str,
        "input_type": str,
        "suggested_type": str,
        "message": str,
      }
    """
    p = normalize_platform(target_platform)
    dt = _normalize_type_str(raw_type)
    label = PLATFORM_METADATA[p]["short_label"]
    if is_native_datatype(dt, p):
        return {
            "valid": True,
            "platform": p,
            "platform_label": label,
            "input_type": dt,
            "suggested_type": dt,
            "message": f"Valid native {label} datatype.",
        }
    suggested, _, _ = translate_datatype(dt, p)
    return {
        "valid": False,
        "platform": p,
        "platform_label": label,
        "input_type": dt,
        "suggested_type": suggested,
        "message": f"'{dt}' is NOT a valid native datatype for {label}. Suggested {label} datatype: '{suggested}'.",
    }


def get_allowed_types_for_class_word(
    suffix: str,
    target_platform: str,
    configured_standard: str | None = None,
) -> tuple[set[str], str]:
    """
    Returns (allowed_uppercase_types, preferred_display_type) for a class word suffix (e.g. `_ts`, `_amt`, `_key`)
    adapted to `target_platform`.
    - For `_ts` on Databricks: accepts both TIMESTAMP and TIMESTAMP_NTZ natively!
    - For `_ts` on Snowflake: accepts TIMESTAMP_NTZ, TIMESTAMP_LTZ, TIMESTAMP_TZ, TIMESTAMP.
    - For `_ts` on BigQuery: accepts TIMESTAMP and DATETIME.
    - For `_ts` on Iceberg: accepts TIMESTAMP, TIMESTAMP_NTZ, TIMESTAMPTZ.
    - For `_ts` on PostgreSQL: accepts TIMESTAMPTZ, TIMESTAMP, TIMESTAMP WITHOUT TIME ZONE, TIMESTAMP WITH TIME ZONE.
    """
    p = normalize_platform(target_platform)
    s = (suffix or "").lower().strip()
    meta = PLATFORM_METADATA[p]

    if s == "ts":
        by_plat = {
            "databricks": ({"TIMESTAMP", "TIMESTAMP_NTZ"}, "TIMESTAMP or TIMESTAMP_NTZ"),
            "snowflake": ({"TIMESTAMP_NTZ", "TIMESTAMP_LTZ", "TIMESTAMP_TZ", "TIMESTAMP"}, "TIMESTAMP_NTZ / TIMESTAMP_LTZ"),
            "bigquery": ({"TIMESTAMP", "DATETIME"}, "TIMESTAMP or DATETIME"),
            "iceberg": ({"TIMESTAMP", "TIMESTAMP_NTZ", "TIMESTAMPTZ"}, "TIMESTAMP or TIMESTAMP_NTZ"),
            "postgres": ({"TIMESTAMPTZ", "TIMESTAMP", "TIMESTAMP WITHOUT TIME ZONE", "TIMESTAMP WITH TIME ZONE"}, "TIMESTAMPTZ or TIMESTAMP"),
        }
        return by_plat[p]

    if s == "dt":
        return ({"DATE"}, "DATE")

    if s in ("ind", "flg"):
        if p == "bigquery":
            return ({"BOOL"}, "BOOL")
        return ({"BOOLEAN", "BOOL"} if p == "postgres" else {"BOOLEAN"}, meta["default_boolean"])

    if s == "key":
        by_plat = {
            "databricks": ({"BIGINT", "LONG", "INT", "INTEGER"}, "BIGINT"),
            "snowflake": ({"NUMBER(38,0)", "BIGINT", "INTEGER", "INT", "NUMBER"}, "NUMBER(38,0) or BIGINT"),
            "bigquery": ({"INT64"}, "INT64"),
            "iceberg": ({"BIGINT", "LONG", "INT"}, "BIGINT"),
            "postgres": ({"BIGINT", "INT8", "BIGSERIAL", "INTEGER"}, "BIGINT"),
        }
        return by_plat[p]

    if s == "qty":
        by_plat = {
            "databricks": ({"INT", "INTEGER", "BIGINT", "DECIMAL(18,2)", "DECIMAL(18,4)"}, "INT"),
            "snowflake": ({"INTEGER", "INT", "NUMBER(38,0)", "BIGINT", "DECIMAL(18,2)"}, "INTEGER"),
            "bigquery": ({"INT64", "NUMERIC"}, "INT64"),
            "iceberg": ({"INT", "INTEGER", "BIGINT"}, "INT"),
            "postgres": ({"INTEGER", "INT", "BIGINT", "NUMERIC(18,2)"}, "INTEGER"),
        }
        return by_plat[p]

    if s == "amt":
        if p == "bigquery":
            return ({"NUMERIC", "BIGNUMERIC", "NUMERIC(18,2)"}, "NUMERIC")
        if p == "postgres":
            return ({"NUMERIC(18,2)", "NUMERIC", "DECIMAL(18,2)"}, "NUMERIC(18,2)")
        return ({"DECIMAL(18,2)", "DECIMAL(18,4)", "DECIMAL(19,4)", "NUMBER(18,2)"}, "DECIMAL(18,2)")

    if configured_standard:
        mapped, _, _ = translate_datatype(configured_standard, p)
        return ({mapped}, mapped)

    return (set(), "")


def audit_project_datatypes(project: Any, target_platform: str | None = None) -> dict[str, Any]:
    """
    Audits every column in a project against `target_platform` (defaults to project.target_platform).
    Used for:
      - Governance approval readiness gate (blocking invalid datatypes)
      - 1-click Erwin-style Retarget / Clone Platform preview
      - DDL generation safety check
    """
    p = normalize_platform(target_platform or getattr(project, "target_platform", "databricks"))
    meta = PLATFORM_METADATA[p]
    total_cols = 0
    valid_cols = 0
    conversions: list[dict[str, Any]] = []

    for ent in getattr(project, "entities", []):
        for col in getattr(ent, "columns", []):
            total_cols += 1
            check = validate_datatype(col.data_type, p)
            if check["valid"]:
                valid_cols += 1
            else:
                conversions.append(
                    {
                        "entity_id": ent.id,
                        "layer": ent.layer,
                        "table": ent.physical_name,
                        "column": col.physical_name,
                        "current_type": check["input_type"],
                        "suggested_type": check["suggested_type"],
                        "message": check["message"],
                    }
                )

    return {
        "target_platform": p,
        "platform_label": meta["label"],
        "total_columns": total_cols,
        "valid_columns": valid_cols,
        "invalid_columns": len(conversions),
        "all_valid": len(conversions) == 0,
        "conversions": conversions,
    }


def list_supported_platforms() -> list[dict[str, Any]]:
    return [PLATFORM_METADATA[p] for p in SUPPORTED_PLATFORMS]
