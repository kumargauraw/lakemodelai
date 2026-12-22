import json
import re
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.platform_types import (
    PLATFORM_METADATA,
    get_allowed_types_for_class_word,
    normalize_platform,
    translate_datatype,
    validate_datatype,
)


def load_default_naming_standards() -> dict[str, Any]:
    path = Path(settings.fixtures_dir) / "sample_naming_standards.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "profile_name": "Enterprise Databricks Lakehouse Naming Standards",
        "bronze_source_faithful": True,
        "case_style": "snake_case",
        "catalog_templates": {
            "BRONZE_RAW": "{env}_bronze",
            "BRONZE_HYDRATE": "{env}_bronze",
            "SILVER": "{env}_silver",
            "GOLD": "{env}_gold",
        },
        "table_prefixes": {
            "BRONZE_RAW": "raw_",
            "BRONZE_HYDRATE": "",
            "SILVER": "",
            "GOLD_DIM": "dim_",
            "GOLD_FACT": "fact_",
            "GOLD_METRIC_VIEW": "mv_",
        },
        "abbreviations": {
            "customer": "cust",
            "account": "acct",
            "transaction": "txn",
            "amount": "amt",
            "quantity": "qty",
            "number": "num",
            "identifier": "id",
            "indicator": "ind",
            "code": "cd",
            "name": "nm",
            "date": "dt",
            "timestamp": "ts",
            "address": "addr",
            "status": "stat",
            "product": "prod",
            "shipment": "shp",
        },
        "class_word_suffixes": {
            "id": "Identifier",
            "key": "Dimensional surrogate key",
            "num": "Business number",
            "cd": "Code",
            "nm": "Name",
            "dt": "Date",
            "ts": "Timestamp",
            "amt": "Amount",
            "qty": "Quantity",
            "ind": "Indicator",
            "flg": "Flag",
        },
        "type_standards": {
            "amt": "DECIMAL(18,2)",
            "dt": "DATE",
            "ts": "TIMESTAMP",
            "ind": "BOOLEAN",
            "flg": "BOOLEAN",
            "key": "BIGINT",
            "qty": "INT",
        },
        "audit_columns_silver": [],
        "bronze_raw_envelope_columns": [],
        "modeling_rules": {
            "identifier_styling": {
                "global_case": "lowercase",
                "bronze_word_separator": "none",
                "silver_gold_word_separator": "underscore",
                "apply_abbreviations_silver_gold": True,
            },
            "bronze": {
                "source_faithful_naming": True,
                "raw_payload_type": "VARIANT",
                "explode_nested_arrays": True,
                "enable_change_data_feed": True,
                "dedup_hash_column": "_record_hash",
            },
            "silver": {
                "methodology": "BUSINESS_RELATIONAL",
                "require_audit_columns": True,
                "enforce_pk_fk_rely": True,
                "default_liquid_clustering": True,
                "pii_detection_keywords": ["email", "phone", "ssn", "street", "firstname", "lastname", "dob"],
            },
            "gold": {
                "methodology": "KIMBALL_STAR",
                "auto_include_dim_date": True,
                "default_dim_scd_type": "SCD2",
                "scd2_tracking_columns": ["eff_strt_ts", "eff_end_ts", "curr_rec_ind"],
                "require_metric_views_for_facts": True,
                "tag_genie_ready": True,
            },
            "custom_ai_rules": [],
        },
    }


def ensure_complete_standards(standards: dict[str, Any] | None) -> dict[str, Any]:
    """Deep-merges default keys (including modeling_rules) without overwriting user customizations."""
    defaults = load_default_naming_standards()
    if not standards:
        return defaults
    merged = {**defaults, **standards}
    default_mr = defaults.get("modeling_rules", {})
    curr_mr = standards.get("modeling_rules") or {}
    merged_mr = {**default_mr, **curr_mr}
    for sub in ("identifier_styling", "bronze", "silver", "gold"):
        merged_mr[sub] = {**default_mr.get(sub, {}), **(curr_mr.get(sub) or {})}
    if "custom_ai_rules" not in curr_mr:
        merged_mr["custom_ai_rules"] = default_mr.get("custom_ai_rules", [])
    merged["modeling_rules"] = merged_mr
    return merged


def bump_standards_version(current_version: str) -> str:
    m = re.match(r"^v?(\d+)\.(\d+)$", (current_version or "v2.0").strip())
    if m:
        return f"v{int(m.group(1))}.{int(m.group(2)) + 1}"
    return "v2.1"


def compute_standards_diff(current: dict[str, Any], proposed: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Computes a clean, human-readable structured diff between the Active Published standards
    and a Proposed Change Request for multi-architect peer review.
    """
    diffs: list[dict[str, Any]] = []
    cur = ensure_complete_standards(current)
    prop = ensure_complete_standards(proposed)

    # Top-level scalars
    for field, label in (
        ("profile_name", "Profile Name"),
        ("bronze_source_faithful", "Bronze Source-Faithful Policy"),
        ("case_style", "Identifier Case Style"),
    ):
        if cur.get(field) != prop.get(field):
            diffs.append(
                {
                    "section": "General Policy",
                    "action": "MODIFIED",
                    "key": label,
                    "before": str(cur.get(field)),
                    "after": str(prop.get(field)),
                }
            )

    # Dictionary sections
    dict_sections = [
        ("abbreviations", "Glossary Abbreviations"),
        ("class_word_suffixes", "Class Word Suffixes"),
        ("type_standards", "Databricks Type Standards"),
        ("catalog_templates", "Unity Catalog Templates"),
        ("table_prefixes", "Table Naming Prefixes"),
    ]
    for field, label in dict_sections:
        c_map = cur.get(field) or {}
        p_map = prop.get(field) or {}
        all_keys = sorted(set(c_map.keys()) | set(p_map.keys()))
        for k in all_keys:
            if k not in c_map:
                diffs.append({"section": label, "action": "ADDED", "key": k, "before": "", "after": str(p_map[k])})
            elif k not in p_map:
                diffs.append({"section": label, "action": "REMOVED", "key": k, "before": str(c_map[k]), "after": ""})
            elif c_map[k] != p_map[k]:
                diffs.append(
                    {"section": label, "action": "MODIFIED", "key": k, "before": str(c_map[k]), "after": str(p_map[k])}
                )

    # Column lists (Bronze Raw envelope & Silver audit columns)
    for field, label in (
        ("bronze_raw_envelope_columns", "Bronze Raw Envelope Columns"),
        ("audit_columns_silver", "Silver Audit Columns"),
    ):
        c_list = {x["name"]: x for x in (cur.get(field) or []) if isinstance(x, dict) and x.get("name")}
        p_list = {x["name"]: x for x in (prop.get(field) or []) if isinstance(x, dict) and x.get("name")}
        for k in sorted(set(c_list.keys()) | set(p_list.keys())):
            if k not in c_list:
                diffs.append(
                    {
                        "section": label,
                        "action": "ADDED",
                        "key": k,
                        "before": "",
                        "after": f"{p_list[k].get('data_type', 'STRING')} — {p_list[k].get('description', '')}",
                    }
                )
            elif k not in p_list:
                diffs.append(
                    {
                        "section": label,
                        "action": "REMOVED",
                        "key": k,
                        "before": f"{c_list[k].get('data_type', 'STRING')} — {c_list[k].get('description', '')}",
                        "after": "",
                    }
                )
            elif c_list[k] != p_list[k]:
                diffs.append(
                    {
                        "section": label,
                        "action": "MODIFIED",
                        "key": k,
                        "before": f"{c_list[k].get('data_type')} (nullable={c_list[k].get('nullable')})",
                        "after": f"{p_list[k].get('data_type')} (nullable={p_list[k].get('nullable')})",
                    }
                )

    # Medallion Modeling Rules (identifier_styling / bronze / silver / gold)
    c_mr = cur.get("modeling_rules") or {}
    p_mr = prop.get("modeling_rules") or {}
    for layer_key, label in (
        ("identifier_styling", "Global Table & Column Naming Style"),
        ("bronze", "Bronze Modeling Rules"),
        ("silver", "Silver Modeling Rules"),
        ("gold", "Gold Kimball Modeling Rules"),
    ):
        cm = c_mr.get(layer_key) or {}
        pm = p_mr.get(layer_key) or {}
        for k in sorted(set(cm.keys()) | set(pm.keys())):
            if cm.get(k) != pm.get(k):
                diffs.append(
                    {
                        "section": label,
                        "action": "MODIFIED",
                        "key": k,
                        "before": json.dumps(cm.get(k)) if isinstance(cm.get(k), (list, dict)) else str(cm.get(k)),
                        "after": json.dumps(pm.get(k)) if isinstance(pm.get(k), (list, dict)) else str(pm.get(k)),
                    }
                )

    # Custom AI Guardrail Rules
    c_rules = {r.get("id", r.get("title")): r for r in (c_mr.get("custom_ai_rules") or [])}
    p_rules = {r.get("id", r.get("title")): r for r in (p_mr.get("custom_ai_rules") or [])}
    for rid in sorted(set(c_rules.keys()) | set(p_rules.keys())):
        if rid not in c_rules:
            r = p_rules[rid]
            diffs.append(
                {
                    "section": "AI Architecture Guardrails",
                    "action": "ADDED",
                    "key": f"[{r.get('layer', 'ALL')}] {r.get('title', rid)}",
                    "before": "",
                    "after": r.get("rule_text", ""),
                }
            )
        elif rid not in p_rules:
            r = c_rules[rid]
            diffs.append(
                {
                    "section": "AI Architecture Guardrails",
                    "action": "REMOVED",
                    "key": f"[{r.get('layer', 'ALL')}] {r.get('title', rid)}",
                    "before": r.get("rule_text", ""),
                    "after": "",
                }
            )
        elif c_rules[rid] != p_rules[rid]:
            cr, pr = c_rules[rid], p_rules[rid]
            diffs.append(
                {
                    "section": "AI Architecture Guardrails",
                    "action": "MODIFIED",
                    "key": f"[{pr.get('layer', 'ALL')}] {pr.get('title', rid)}",
                    "before": f"enabled={cr.get('enabled')} | {cr.get('rule_text', '')}",
                    "after": f"enabled={pr.get('enabled')} | {pr.get('rule_text', '')}",
                }
            )

    return diffs


KNOWN_ACRONYMS = {"sor", "gmf", "lsn", "sku", "cdc", "pii", "api", "url", "uri", "xml", "json", "ach", "eft", "iso", "utc"}


def split_identifier_tokens(name: str) -> list[str]:
    """Split camelCase, PascalCase, snake_case, kebab-case, or space-separated words into lowercase tokens, preserving acronyms like SoR."""
    if not name:
        return []
    # Preserve standalone known mixed-case acronyms such as SoR -> sor
    if name.strip().lower() in KNOWN_ACRONYMS:
        return [name.strip().lower()]
    cleaned = re.sub(r"[^A-Za-z0-9]+", " ", name)
    # Protect known mixed-case acronyms inside compound names (e.g. SoRCode -> Sor Code)
    cleaned = re.sub(r"\bSoR\b", "Sor", cleaned)
    cleaned = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", cleaned)
    cleaned = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", cleaned)
    return [tok.lower() for tok in cleaned.split() if tok]


def get_identifier_styling(standards: dict[str, Any]) -> dict[str, Any]:
    mr = (standards or {}).get("modeling_rules") or {}
    styling = mr.get("identifier_styling") or {}
    return {
        "global_case": (styling.get("global_case") or "lowercase").strip(),  # lowercase | UPPERCASE | preserve
        "bronze_word_separator": (styling.get("bronze_word_separator") or "none").strip(),  # none | underscore
        "silver_gold_word_separator": (styling.get("silver_gold_word_separator") or "underscore").strip(),  # underscore | none
        "apply_abbreviations_silver_gold": bool(styling.get("apply_abbreviations_silver_gold", True)),
    }


def apply_global_case(identifier: str, global_case: str) -> str:
    if not identifier:
        return identifier
    if global_case == "UPPERCASE":
        return identifier.upper()
    if global_case == "lowercase":
        return identifier.lower()
    return identifier


def format_bronze_identifier(raw_name: str, standards: dict[str, Any]) -> str:
    """
    Formats a Bronze Raw or Bronze Hydrate table/column identifier:
    - Preserves source-system words (never abbreviates).
    - Applies global_case (lowercase -> productName becomes productname; UPPERCASE -> PRODUCTNAME).
    - Applies bronze_word_separator ('none' keeps words joined; 'underscore' splits camelCase with '_').
    """
    if not raw_name:
        return raw_name
    styling = get_identifier_styling(standards)
    gcase = styling["global_case"]
    sep = styling["bronze_word_separator"]

    leading_underscore = "_" if raw_name.startswith("_") else ""
    body = raw_name.lstrip("_")

    if sep == "underscore":
        tokens = split_identifier_tokens(body)
        formatted = f"{leading_underscore}{'_'.join(tokens)}" if tokens else raw_name
    else:
        # Preserve source characters/underscores as-is without inserting underscores between camelCase words
        formatted = f"{leading_underscore}{re.sub(r'[^A-Za-z0-9_]+', '', body)}"

    return apply_global_case(formatted, gcase)


def standardize_column_name(
    raw_name: str,
    layer: str,
    standards: dict[str, Any],
    data_type: str = "STRING",
    is_pk: bool = False,
    table_kind: str = "TABLE",
    target_platform: str = "databricks",
) -> tuple[str, str]:
    """
    Returns (standardized_physical_name, standardized_data_type).
    In Bronze layers, preserves source words while applying global casing & bronze word separator
    and ensuring the physical datatype is native to `target_platform`.
    In Silver and Gold, separates words with underscores (productName -> product_name or prod_nm),
    applies optional corporate abbreviations, platform-aware class-word types, and global casing.
    """
    plat = normalize_platform(target_platform)
    styling = get_identifier_styling(standards)
    gcase = styling["global_case"]
    mapped_dt, _, _ = translate_datatype(data_type, plat)

    if layer in ("SOURCE", "BRONZE", "BRONZE_RAW", "BRONZE_HYDRATE") and standards.get("bronze_source_faithful", True):
        return format_bronze_identifier(raw_name, standards), mapped_dt

    abbrevs: dict[str, str] = standards.get("abbreviations", {})
    type_stds: dict[str, str] = standards.get("type_standards", {})
    use_abbrevs = styling["apply_abbreviations_silver_gold"]
    sg_sep = "_" if styling["silver_gold_word_separator"] == "underscore" else ""

    tokens = split_identifier_tokens(raw_name)
    if not tokens:
        return apply_global_case(raw_name, gcase), data_type

    # Handle leading boolean prefixes like isPriorityShipment -> prio_shp_ind / priority_shipment_ind
    is_bool_prefix = tokens[0] in ("is", "has") and len(tokens) > 1
    if is_bool_prefix:
        tokens = tokens[1:]

    mapped: list[str] = [abbrevs.get(tok, tok) if use_abbrevs else tok for tok in tokens]

    if is_bool_prefix and mapped[-1] not in ("flg", "ind", "flag", "indicator"):
        mapped.append("ind" if use_abbrevs else "indicator")

    # Apply Kimball surrogate key suffix for Gold Dimension PKs if named *_id
    if layer == "GOLD" and table_kind == "DIM" and is_pk and mapped[-1] in ("id", "identifier"):
        mapped[-1] = "key"

    std_name = sg_sep.join(mapped)
    std_name = re.sub(r"_+", "_", std_name).strip("_")
    std_name = apply_global_case(std_name, gcase)

    # Enforce platform-aware physical type standards based on class word suffix (case-insensitive)
    suffix = mapped[-1].lower() if mapped else ""
    std_type = mapped_dt
    if suffix in type_stds and not mapped_dt.upper().startswith(("STRUCT", "ARRAY", "MAP", "VARIANT", "JSON")):
        allowed_set, _ = get_allowed_types_for_class_word(suffix, plat, type_stds[suffix])
        if allowed_set and mapped_dt.upper() not in allowed_set:
            std_type, _, _ = translate_datatype(type_stds[suffix], plat)

    return std_name, std_type


def standardize_table_name(
    logical_or_source_name: str,
    layer: str,
    table_kind: str,
    standards: dict[str, Any],
) -> str:
    styling = get_identifier_styling(standards)
    gcase = styling["global_case"]
    use_abbrevs = styling["apply_abbreviations_silver_gold"]
    sg_sep = "_" if styling["silver_gold_word_separator"] == "underscore" else ""

    if layer in ("SOURCE", "BRONZE", "BRONZE_HYDRATE") and standards.get("bronze_source_faithful", True):
        return format_bronze_identifier(logical_or_source_name, standards)

    prefixes: dict[str, str] = standards.get("table_prefixes", {})
    abbrevs: dict[str, str] = standards.get("abbreviations", {})
    tokens = split_identifier_tokens(logical_or_source_name)
    # Remove redundant existing prefixes
    if tokens and tokens[0] in ("raw", "dim", "fact", "mv", "stg"):
        tokens = tokens[1:]

    if layer == "BRONZE_RAW":
        sep = "_" if styling["bronze_word_separator"] == "underscore" else ""
        base = sep.join(tokens) if tokens else logical_or_source_name
        prefix = prefixes.get("BRONZE_RAW", "raw_")
        out = f"{prefix}{base}" if prefix and not base.lower().startswith(prefix.lower()) else base
        return apply_global_case(out, gcase)

    mapped = [abbrevs.get(t, t) if use_abbrevs else t for t in tokens]
    base = sg_sep.join(mapped)

    if layer == "GOLD":
        if table_kind == "DIM":
            prefix = prefixes.get("GOLD_DIM", "dim_")
        elif table_kind == "FACT":
            prefix = prefixes.get("GOLD_FACT", "fact_")
        else:
            prefix = ""
        out = f"{prefix}{base}" if prefix and not base.lower().startswith(prefix.lower()) else base
        return apply_global_case(out, gcase)

    prefix = prefixes.get("SILVER", "")
    out = f"{prefix}{base}" if prefix and not base.lower().startswith(prefix.lower()) else base
    return apply_global_case(out, gcase)


def lint_entity(
    entity_dict: dict[str, Any],
    standards: dict[str, Any],
    target_platform: str = "databricks",
) -> dict[str, Any]:
    """
    Deterministically lint an entity and its columns against enterprise naming, styling,
    AND strict target-platform physical datatype suitability rules.
    - Bronze layers: validate Global Casing, Bronze Word Separator, and native platform datatypes.
    - Silver & Gold layers: validate Global Casing, Word Underscore Separation, prefixes,
      abbreviations, native platform datatypes, and platform-aware class-word type rules.
    """
    plat = normalize_platform(target_platform)
    plat_label = PLATFORM_METADATA[plat]["short_label"]
    layer = entity_dict.get("layer", "SILVER")
    table_kind = entity_dict.get("table_kind", "TABLE")
    phys_table = entity_dict.get("physical_name", "")
    issues: list[dict[str, Any]] = []

    styling = get_identifier_styling(standards)
    gcase = styling["global_case"]
    use_abbrevs = styling["apply_abbreviations_silver_gold"]

    def _matches_case(name: str) -> bool:
        if gcase == "lowercase":
            return name == name.lower()
        if gcase == "UPPERCASE":
            return name == name.upper()
        return True

    if layer in ("SOURCE", "BRONZE", "BRONZE_RAW", "BRONZE_HYDRATE") and standards.get("bronze_source_faithful", True):
        expected_tbl = standardize_table_name(phys_table, layer, table_kind, standards) if layer == "BRONZE_RAW" else format_bronze_identifier(phys_table, standards)
        if not _matches_case(phys_table) or (styling["bronze_word_separator"] == "underscore" and phys_table != expected_tbl):
            issues.append(
                {
                    "scope": "table",
                    "target": phys_table,
                    "severity": "error",
                    "message": f"Bronze table name violates global '{gcase}' styling policy.",
                    "suggestion": expected_tbl,
                }
            )
        columns = entity_dict.get("columns", [])
        for col in columns:
            c_name = col.get("physical_name", "")
            c_type = col.get("data_type", "STRING")
            expected_col = format_bronze_identifier(c_name, standards)
            if not _matches_case(c_name) or (styling["bronze_word_separator"] == "underscore" and c_name != expected_col):
                issues.append(
                    {
                        "scope": "column",
                        "target": c_name,
                        "severity": "warning",
                        "message": f"Bronze column violates global '{gcase}' styling (source words preserved).",
                        "suggestion": expected_col,
                    }
                )
            dt_chk = validate_datatype(c_type, plat)
            if not dt_chk["valid"]:
                issues.append(
                    {
                        "scope": "platform_datatype",
                        "target": c_name,
                        "severity": "error",
                        "message": dt_chk["message"],
                        "suggestion": dt_chk["suggested_type"],
                    }
                )
        total = max(1, len(columns) + 1)
        score = max(0, min(100, round(100 * (1 - len(issues) / total))))
        return {
            "entity_id": entity_dict.get("id"),
            "physical_name": phys_table,
            "layer": layer,
            "target_platform": plat,
            "policy": f"Bronze Source-Faithful ({gcase}, {plat_label})",
            "score": score,
            "issues": issues,
        }

    # Silver & Gold validation
    valid_pattern = r"^[a-z][a-z0-9_]*$" if gcase == "lowercase" else (r"^[A-Z][A-Z0-9_]*$" if gcase == "UPPERCASE" else r"^[A-Za-z][A-Za-z0-9_]*$")

    if not re.match(valid_pattern, phys_table):
        suggested_tbl = standardize_table_name(phys_table, layer, table_kind, standards)
        issues.append(
            {
                "scope": "table",
                "target": phys_table,
                "severity": "error",
                "message": f"Table physical name must follow global '{gcase}' style with underscore word separation.",
                "suggestion": suggested_tbl,
            }
        )

    prefixes = standards.get("table_prefixes", {})
    if layer == "GOLD" and table_kind == "DIM":
        req_p = apply_global_case(prefixes.get("GOLD_DIM", "dim_"), gcase)
        if req_p and not phys_table.startswith(req_p):
            issues.append(
                {
                    "scope": "table",
                    "target": phys_table,
                    "severity": "warning",
                    "message": f"Gold Dimension tables must start with '{req_p}'",
                    "suggestion": standardize_table_name(phys_table, layer, table_kind, standards),
                }
            )
    elif layer == "GOLD" and table_kind == "FACT":
        req_p = apply_global_case(prefixes.get("GOLD_FACT", "fact_"), gcase)
        if req_p and not phys_table.startswith(req_p):
            issues.append(
                {
                    "scope": "table",
                    "target": phys_table,
                    "severity": "warning",
                    "message": f"Gold Fact tables must start with '{req_p}'",
                    "suggestion": standardize_table_name(phys_table, layer, table_kind, standards),
                }
            )

    abbrevs: dict[str, str] = standards.get("abbreviations", {})
    class_words: dict[str, str] = standards.get("class_word_suffixes", {})
    type_stds: dict[str, str] = standards.get("type_standards", {})

    columns = entity_dict.get("columns", [])
    total_checks = max(1, len(columns) + 1)
    failed_checks = len(issues)

    for col in columns:
        c_name = col.get("physical_name", "")
        c_type = col.get("data_type", "STRING")
        suggested_name, suggested_type = standardize_column_name(
            c_name, layer, standards, c_type, col.get("is_pk", False), table_kind, target_platform=plat
        )

        col_has_issue = False
        dt_chk = validate_datatype(c_type, plat)
        if not dt_chk["valid"]:
            issues.append(
                {
                    "scope": "platform_datatype",
                    "target": c_name,
                    "severity": "error",
                    "message": dt_chk["message"],
                    "suggestion": dt_chk["suggested_type"],
                }
            )
            col_has_issue = True

        if not re.match(valid_pattern, c_name):
            issues.append(
                {
                    "scope": "column",
                    "target": c_name,
                    "severity": "error",
                    "message": f"Column must follow global '{gcase}' naming style.",
                    "suggestion": suggested_name,
                }
            )
            col_has_issue = True
        else:
            parts = c_name.lower().split("_")
            if use_abbrevs:
                unabbrev = [p for p in parts if p in abbrevs and abbrevs[p] != p]
                if unabbrev:
                    issues.append(
                        {
                            "scope": "column",
                            "target": c_name,
                            "severity": "warning",
                            "message": f"Unabbreviated enterprise term(s): {', '.join(unabbrev)}",
                            "suggestion": suggested_name,
                        }
                    )
                    col_has_issue = True
            suffix = parts[-1] if parts else ""
            if suffix not in class_words and not c_name.startswith("_"):
                issues.append(
                    {
                        "scope": "column",
                        "target": c_name,
                        "severity": "info",
                        "message": f"Suffix '_{suffix}' is not a standard class word ({', '.join(list(class_words.keys())[:8])}...).",
                        "suggestion": suggested_name,
                    }
                )
            if suffix in type_stds and dt_chk["valid"]:
                allowed_types, display_expected = get_allowed_types_for_class_word(suffix, plat, type_stds[suffix])
                if allowed_types and c_type.strip().upper() not in allowed_types:
                    issues.append(
                        {
                            "scope": "datatype",
                            "target": c_name,
                            "severity": "warning",
                            "message": f"Class word '_{suffix}' expects {plat_label} type {display_expected} (found {c_type}).",
                            "suggestion": suggested_type,
                        }
                    )
                    col_has_issue = True

        if col_has_issue:
            failed_checks += 1

    score = max(0, min(100, round(100 * (1 - failed_checks / (total_checks + 1)))))
    return {
        "entity_id": entity_dict.get("id"),
        "physical_name": phys_table,
        "layer": layer,
        "target_platform": plat,
        "policy": f"Company Standards ({gcase}, {plat_label})",
        "score": score,
        "issues": issues,
    }
