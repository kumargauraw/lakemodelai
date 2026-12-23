import asyncio
import ipaddress
import json
import os
import re
import socket
import time
from typing import Any
from urllib.parse import urlparse
import httpx

from app.services.naming_engine import (
    apply_global_case,
    get_identifier_styling,
    split_identifier_tokens,
    standardize_column_name,
    standardize_table_name,
)


def _strip_think_tags(text: str) -> str:
    """Removes <think>...</think> reasoning blocks emitted by models like DeepSeek-R1 / V4-Pro."""
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def _extract_json_block(text: str) -> dict[str, Any]:
    """
    Robustly extracts a JSON object from LLM output, ignoring prose placeholders like '{env}_silver',
    markdown code fences, and trailing text.
    """
    cleaned = _strip_think_tags(text)
    if not cleaned:
        raise ValueError("LLM returned empty content (reasoning tokens may have exhausted max_tokens).")

    # 1. Try direct parse first
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    # 2. Try fenced ```json ... ``` blocks (largest first)
    fences = re.findall(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL)
    for block in sorted(fences, key=len, reverse=True):
        try:
            obj = json.loads(block.strip())
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass

    # 3. Scan every '{' with JSONDecoder.raw_decode so prose like '{env}_silver' is skipped cleanly
    decoder = json.JSONDecoder()
    candidates: list[dict[str, Any]] = []
    pos = 0
    while True:
        idx = cleaned.find("{", pos)
        if idx == -1:
            break
        try:
            obj, end_idx = decoder.raw_decode(cleaned, idx)
            if isinstance(obj, dict):
                candidates.append(obj)
                pos = end_idx
                continue
        except Exception:
            pass
        pos = idx + 1

    if candidates:
        # Prefer the richest JSON object (most likely the full model payload)
        candidates.sort(key=lambda d: len(json.dumps(d)), reverse=True)
        return candidates[0]

    preview = cleaned[:220].replace("\n", " ")
    raise ValueError(f"LLM output was not valid JSON (possibly truncated). Preview: {preview!r}")


def _validate_outbound_url(url: str) -> str:
    """Blocks non-HTTP(S) schemes and prevents SSRF to EC2 IMDS / loopback / private networks in production."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Invalid outbound endpoint URL: must start with https:// or http://.")
    host = parsed.hostname.strip().lower()
    is_local_env = (os.environ.get("APP_ENV") or "").strip().lower() == "local"

    # Always block cloud instance metadata IP (AWS/GCP/Azure IMDS) even locally
    if host in ("169.254.169.254", "metadata.google.internal", "metadata"):
        raise ValueError("Outbound requests to cloud metadata endpoints are blocked.")

    if not is_local_env:
        if parsed.scheme != "https":
            raise ValueError("Outbound endpoints in production must use https://.")
        if host in ("localhost", "localhost.localdomain") or host.endswith(".internal") or host.endswith(".local"):
            raise ValueError("Outbound requests to local/internal hostnames are blocked in production.")
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            for info in infos:
                ip = ipaddress.ip_address(info[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                    raise ValueError("Outbound requests to private/loopback network addresses are blocked in production.")
        except ValueError:
            raise
        except Exception:
            pass
    return url


def _scrub_secret(text: str, secret: str) -> str:
    if not secret or not text:
        return text
    return text.replace(secret, "[REDACTED]")


async def call_configured_llm_text(
    settings_row: Any,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    timeout_seconds: float = 90.0,
    max_tokens: int = 12000,
) -> str | None:
    """
    Calls the configured BYO-LLM provider (OpenRouter, OpenAI, Anthropic, Gemini,
    Azure AI Foundry, Databricks Foundation Model API, or Custom OpenAI-compatible).
    Returns raw response text, or None if in 'demo' mode or no key is set.
    """
    provider = (settings_row.llm_provider or "demo").lower()
    api_key = (settings_row.llm_api_key or "").strip()
    model = (settings_row.llm_model or "gpt-4.1").strip()
    base_url = (settings_row.llm_base_url or "").strip().rstrip("/")

    if provider == "demo" or not api_key:
        return None

    if base_url:
        _validate_outbound_url(base_url)

    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        if provider == "openrouter":
            url = f"{base_url or 'https://openrouter.ai/api/v1'}/chat/completions"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://lakemodel.ai",
                "X-Title": "LakeModel AI",
            }
            payload: dict[str, Any] = {
                "model": model or "deepseek/deepseek-chat",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.1,
                "max_tokens": max_tokens,
            }
            # Avoid forcing json_object on reasoning models like deepseek-r1 / v4-pro that may reject or stall on it
            is_reasoning_model = any(
                tag in (model or "").lower() for tag in ("r1", "reasoner", "thinking", "v4-pro")
            )
            if json_mode and not is_reasoning_model:
                payload["response_format"] = {"type": "json_object"}
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code == 400 and "response_format" in payload:
                payload.pop("response_format", None)
                resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                try:
                    err_body = resp.json()
                    err_msg = err_body.get("error", {}).get("message") or resp.text
                except Exception:
                    err_msg = resp.text
                raise RuntimeError(f"HTTP {resp.status_code}: {err_msg}")
            data = resp.json()
            choice = (data.get("choices") or [{}])[0]
            msg_obj = choice.get("message") or {}
            finish_reason = choice.get("finish_reason", "")
            content = (msg_obj.get("content") or "").strip()
            if not content and not json_mode:
                content = (msg_obj.get("reasoning") or "").strip()
            if not content and json_mode:
                raise RuntimeError(
                    f"Model '{model}' returned empty content (finish_reason={finish_reason!r}) — reasoning tokens likely consumed max_tokens."
                )
            print(f"[LakeModel AI] OpenRouter content len={len(content)} finish_reason={finish_reason}", flush=True)
            return _strip_think_tags(content)

        if provider in ("openai", "custom", "databricks"):
            url = f"{base_url or 'https://api.openai.com/v1'}/chat/completions"
            if provider == "databricks" and base_url and not base_url.endswith("/serving-endpoints"):
                url = f"{base_url}/serving-endpoints/{model}/invocations"
                payload: dict[str, Any] = {
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.2,
                }
            else:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.2,
                }
                if json_mode:
                    payload["response_format"] = {"type": "json_object"}
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

        if provider == "azure_foundry":
            api_ver = settings_row.llm_api_version or "2024-10-21"
            url = f"{base_url}/openai/deployments/{model}/chat/completions?api-version={api_ver}"
            payload = {
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.2,
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            resp = await client.post(
                url,
                headers={"api-key": api_key, "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

        if provider == "anthropic":
            url = f"{base_url or 'https://api.anthropic.com'}/v1/messages"
            resp = await client.post(
                url,
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 4096,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
            )
            resp.raise_for_status()
            return resp.json()["content"][0]["text"]

        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            gen_cfg: dict[str, Any] = {"temperature": 0.2}
            if json_mode:
                gen_cfg["responseMimeType"] = "application/json"
            resp = await client.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"parts": [{"text": user_prompt}]}],
                    "generationConfig": gen_cfg,
                },
            )
            resp.raise_for_status()
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    return None


async def call_configured_llm(
    settings_row: Any,
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any] | None:
    text = await call_configured_llm_text(settings_row, system_prompt, user_prompt, json_mode=True)
    if not text:
        return None
    return _extract_json_block(text)


async def test_llm_connection(settings_row: Any) -> dict[str, Any]:
    """Tests connectivity and auth for the configured BYO-LLM provider."""
    provider = (settings_row.llm_provider or "demo").lower()
    model = (settings_row.llm_model or "gpt-4.1").strip()
    start = time.perf_counter()

    if provider == "demo":
        return {
            "ok": True,
            "provider": "demo",
            "model": "LakeModel Smart Demo Engine",
            "latency_ms": 1,
            "message": "Smart Demo Mode is active (deterministic modeling engine — no external API key required).",
        }

    if not (settings_row.llm_api_key or "").strip():
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": 0,
            "message": f"No API key configured for provider '{provider}'. Enter an API key or switch to Smart Demo Mode.",
        }

    try:
        reply = await call_configured_llm_text(
            settings_row,
            system_prompt="You are a connection health probe. Reply briefly in under 10 words.",
            user_prompt="Confirm LakeModel AI Databricks connection is ready.",
            json_mode=False,
            timeout_seconds=20.0,
            max_tokens=512,
        )
        ms = round((time.perf_counter() - start) * 1000)
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "latency_ms": ms,
            "message": f"Connected to {provider}:{model} in {ms}ms — \"{(reply or 'OK').strip()[:120]}\"",
        }
    except httpx.HTTPStatusError as exc:
        ms = round((time.perf_counter() - start) * 1000)
        secret = (settings_row.llm_api_key or "").strip()
        detail = _scrub_secret(exc.response.text[:250] if exc.response is not None else str(exc), secret)
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": ms,
            "message": f"Connection failed ({provider}:{model}) — HTTP {exc.response.status_code if exc.response else ''}: {detail}",
        }
    except Exception as exc:
        ms = round((time.perf_counter() - start) * 1000)
        secret = (settings_row.llm_api_key or "").strip()
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": ms,
            "message": f"Connection failed ({provider}:{model}): {_scrub_secret(str(exc), secret)}",
        }


def _humanize(name: str) -> str:
    return " ".join(t.capitalize() for t in split_identifier_tokens(name)) or name


def build_deterministic_silver_gold(
    bronze_hydrates: list[dict[str, Any]],
    scenario_description: str,
    domain: str,
    env: str,
    standards: dict[str, Any],
    include_silver: bool = True,
    include_gold: bool = True,
    include_metric_views: bool = True,
    existing_silver_entities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    High-intelligence deterministic Lakehouse Architect engine (used both in Demo AI Mode
    and as fallback/validator alongside live LLMs).
    Promotes source-faithful Bronze Hydrate -> Silver Relational (company standards + PK/FK)
    -> Gold Kimball Star Schema (Dims + Facts + SCD2) + Databricks Unity Catalog Metric Views.
    """
    silver_catalog = standards.get("catalog_templates", {}).get("SILVER", "{env}_silver").format(env=env)
    gold_catalog = standards.get("catalog_templates", {}).get("GOLD", "{env}_gold").format(env=env)
    modeling_rules = standards.get("modeling_rules") or {}
    silver_rules = modeling_rules.get("silver") or {}
    gold_rules = modeling_rules.get("gold") or {}
    gcase = get_identifier_styling(standards)["global_case"]
    audit_cols = standards.get("audit_columns_silver", []) if silver_rules.get("require_audit_columns", True) else []
    auto_dim_date = gold_rules.get("auto_include_dim_date", True)
    default_dim_scd = gold_rules.get("default_dim_scd_type", "SCD2")

    def _word_source(col_dict: dict[str, Any]) -> str:
        """Uses logical_name when present so word boundaries survive Bronze lowercase concatenation (productname -> Product Name -> product_name)."""
        return col_dict.get("logical_name") or col_dict.get("physical_name", "")

    silver_entities: list[dict[str, Any]] = []
    gold_entities: list[dict[str, Any]] = []
    relationships: list[dict[str, Any]] = []
    mappings: list[dict[str, Any]] = []
    metric_views: list[dict[str, Any]] = []

    if not bronze_hydrates and not existing_silver_entities:
        # Build a rich synthetic silver/gold model from the scenario description alone
        tokens = [t for t in split_identifier_tokens(scenario_description) if len(t) > 3]
        entity_base = tokens[0] if tokens else domain
        bronze_hydrates = [
            {
                "physical_name": f"{entity_base}_events",
                "logical_name": f"{_humanize(entity_base)} Events",
                "source_system": "SOURCE_STREAM",
                "source_format": "JSON",
                "columns": [
                    {"physical_name": f"{entity_base}Number", "logical_name": f"{_humanize(entity_base)} Number", "data_type": "STRING", "nullable": False, "is_pk": True, "is_fk": False, "is_pii": False, "description": "Primary source business number"},
                    {"physical_name": "customerAccountNumber", "logical_name": "Customer Account Number", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Customer account reference"},
                    {"physical_name": "eventTimestamp", "logical_name": "Event Timestamp", "data_type": "TIMESTAMP", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Event timestamp"},
                    {"physical_name": "statusCode", "logical_name": "Status Code", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Lifecycle status"},
                    {"physical_name": "totalAmount", "logical_name": "Total Amount", "data_type": "DECIMAL(18,2)", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Monetary total amount"},
                ],
            }
        ]

    # Identify distinct conceptual groups inside Bronze columns (when promoting from Bronze)
    primary_bronze = bronze_hydrates[0] if bronze_hydrates else None
    customer_cols = (
        [c for c in primary_bronze["columns"] if c["physical_name"].lower().startswith("customer")]
        if primary_bronze
        else []
    )
    core_cols = (
        [
            c
            for c in primary_bronze["columns"]
            if not c["physical_name"].startswith("_")
            and c["physical_name"].lower() != "ingest_ts"
            and not c["physical_name"].lower().startswith("customer")
        ]
        if primary_bronze
        else []
    )

    if primary_bronze:
        primary_silver_name = standardize_table_name(
            primary_bronze.get("logical_name", primary_bronze["physical_name"]).replace(" Hydrated", ""),
            "SILVER",
            "TABLE",
            standards,
        )
        primary_silver_pk = apply_global_case(f"{primary_silver_name}_id", gcase)
        silver_cust_name = standardize_table_name("customer", "SILVER", "TABLE", standards) if customer_cols else None
    else:
        primary_silver_name = ""
        primary_silver_pk = ""
        silver_cust_name = None

    # 1. SILVER LAYER (Pragmatic Business-Requirement Relational + Company Naming Standards)
    if include_silver and primary_bronze:
        if customer_cols and silver_cust_name:
            cust_pk_col = apply_global_case("cust_id", gcase)
            cust_silver_cols = [
                {
                    "logical_name": "Customer Identifier",
                    "physical_name": cust_pk_col,
                    "data_type": "BIGINT",
                    "nullable": False,
                    "is_pk": True,
                    "is_fk": False,
                    "is_pii": False,
                    "description": "Enterprise surrogate identifier for Customer.",
                    "source_path": "",
                }
            ]
            for c in customer_cols:
                std_name, std_type = standardize_column_name(_word_source(c), "SILVER", standards, c["data_type"])
                cust_silver_cols.append(
                    {
                        "logical_name": _humanize(c["physical_name"]),
                        "physical_name": std_name,
                        "data_type": std_type,
                        "nullable": c.get("nullable", True),
                        "is_pk": False,
                        "is_fk": False,
                        "is_pii": c.get("is_pii", False),
                        "description": f"Standardized enterprise attribute derived from {primary_bronze['physical_name']}.{c['physical_name']}.",
                        "source_path": "",
                    }
                )
                mappings.append(
                    {
                        "mapping_stage": "BRONZE_TO_SILVER",
                        "source_table": primary_bronze["physical_name"],
                        "source_column": c["physical_name"],
                        "target_table": silver_cust_name,
                        "target_column": std_name,
                        "transformation_rule": f"TRIM(CAST({c['physical_name']} AS {std_type})) — Deduplicate on natural account key",
                        "dq_rule": "Standardized company naming & PII tagging" if c.get("is_pii") else "NOT NULL check on natural key",
                        "notes": "Extracted customer entity per business requirements",
                    }
                )
            for ac in audit_cols:
                cust_silver_cols.append(
                    {
                        "logical_name": _humanize(ac["name"]),
                        "physical_name": ac["name"],
                        "data_type": ac["data_type"],
                        "nullable": ac.get("nullable", False),
                        "is_pk": False,
                        "is_fk": False,
                        "is_pii": False,
                        "description": ac.get("description", ""),
                        "source_path": "",
                    }
                )
            silver_entities.append(
                {
                    "layer": "SILVER",
                    "table_kind": "TABLE",
                    "logical_name": "Customer",
                    "physical_name": silver_cust_name,
                    "catalog_name": silver_catalog,
                    "schema_name": domain,
                    "description": "Conformed Silver customer relational entity with company naming standards applied.",
                    "source_system": primary_bronze.get("source_system", ""),
                    "source_format": "DELTA",
                    "subject_area": domain.title(),
                    "scd_type": "SCD2",
                    "liquid_clustering": ["cust_id"],
                    "tags": {"layer": "silver", "domain": domain, "pii": "true"},
                    "columns": cust_silver_cols,
                }
            )

        # Primary Silver entity
        prim_cols = [
            {
                "logical_name": f"{_humanize(primary_silver_name)} Identifier",
                "physical_name": primary_silver_pk,
                "data_type": "BIGINT",
                "nullable": False,
                "is_pk": True,
                "is_fk": False,
                "is_pii": False,
                "description": f"Surrogate primary key for {primary_silver_name}.",
                "source_path": "",
            }
        ]
        if silver_cust_name:
            prim_cols.append(
                {
                    "logical_name": "Customer Identifier",
                    "physical_name": "cust_id",
                    "data_type": "BIGINT",
                    "nullable": False,
                    "is_pk": False,
                    "is_fk": True,
                    "is_pii": False,
                    "description": f"Foreign key linking to Silver {silver_cust_name}.",
                    "source_path": "",
                }
            )
            relationships.append(
                {
                    "name": f"fk_{primary_silver_name}_cust",
                    "parent_table": silver_cust_name,
                    "parent_column": "cust_id",
                    "child_table": primary_silver_name,
                    "child_column": "cust_id",
                    "cardinality": "1:N",
                    "rely": True,
                    "description": "Customer places zero or more business transactions.",
                }
            )

        for c in core_cols:
            std_name, std_type = standardize_column_name(_word_source(c), "SILVER", standards, c["data_type"])
            if any(x["physical_name"] == std_name for x in prim_cols):
                continue
            prim_cols.append(
                {
                    "logical_name": _humanize(c["physical_name"]),
                    "physical_name": std_name,
                    "data_type": std_type,
                    "nullable": c.get("nullable", True),
                    "is_pk": False,
                    "is_fk": False,
                    "is_pii": c.get("is_pii", False),
                    "description": f"Standardized Silver column mapped from {primary_bronze['physical_name']}.{c['physical_name']}.",
                    "source_path": "",
                }
            )
            mappings.append(
                {
                    "mapping_stage": "BRONZE_TO_SILVER",
                    "source_table": primary_bronze["physical_name"],
                    "source_column": c["physical_name"],
                    "target_table": primary_silver_name,
                    "target_column": std_name,
                    "transformation_rule": f"CAST({c['physical_name']} AS {std_type}) — Company naming standard applied",
                    "dq_rule": "NOT NULL" if not c.get("nullable", True) else "Valid domain check",
                    "notes": "Promoted from Bronze Hydrate to Silver",
                }
            )
        for ac in audit_cols:
            prim_cols.append(
                {
                    "logical_name": _humanize(ac["name"]),
                    "physical_name": ac["name"],
                    "data_type": ac["data_type"],
                    "nullable": ac.get("nullable", False),
                    "is_pk": False,
                    "is_fk": False,
                    "is_pii": False,
                    "description": ac.get("description", ""),
                    "source_path": "",
                }
            )

        silver_entities.append(
            {
                "layer": "SILVER",
                "table_kind": "TABLE",
                "logical_name": _humanize(primary_bronze["physical_name"]),
                "physical_name": primary_silver_name,
                "catalog_name": silver_catalog,
                "schema_name": domain,
                "description": f"Business-requirement Silver relational table for {domain}. {scenario_description[:200]}",
                "source_system": primary_bronze.get("source_system", ""),
                "source_format": "DELTA",
                "subject_area": domain.title(),
                "scd_type": "SCD1",
                "liquid_clustering": [primary_silver_pk],
                "tags": {"layer": "silver", "domain": domain},
                "columns": prim_cols,
            }
        )

        # Child Bronze Hydrate tables -> Silver child relational tables
        for child_b in bronze_hydrates[1:]:
            child_s_name = standardize_table_name(child_b.get("logical_name", child_b["physical_name"]).replace(" Hydrated", ""), "SILVER", "TABLE", standards)
            child_s_pk = apply_global_case(f"{child_s_name}_id", gcase)
            c_cols = [
                {
                    "logical_name": f"{_humanize(child_s_name)} Identifier",
                    "physical_name": child_s_pk,
                    "data_type": "BIGINT",
                    "nullable": False,
                    "is_pk": True,
                    "is_fk": False,
                    "is_pii": False,
                    "description": f"Surrogate PK for {child_s_name}.",
                    "source_path": "",
                },
                {
                    "logical_name": f"{_humanize(primary_silver_name)} Identifier",
                    "physical_name": primary_silver_pk,
                    "data_type": "BIGINT",
                    "nullable": False,
                    "is_pk": False,
                    "is_fk": True,
                    "is_pii": False,
                    "description": f"FK referencing {primary_silver_name}.",
                    "source_path": "",
                },
            ]
            for c in child_b["columns"]:
                if c["physical_name"].startswith("_") or c["physical_name"].lower() == "ingest_ts" or c.get("is_fk"):
                    continue
                std_name, std_type = standardize_column_name(_word_source(c), "SILVER", standards, c["data_type"])
                if any(x["physical_name"] == std_name for x in c_cols):
                    continue
                c_cols.append(
                    {
                        "logical_name": _humanize(c["physical_name"]),
                        "physical_name": std_name,
                        "data_type": std_type,
                        "nullable": c.get("nullable", True),
                        "is_pk": False,
                        "is_fk": False,
                        "is_pii": c.get("is_pii", False),
                        "description": f"Standardized Silver child column from {child_b['physical_name']}.{c['physical_name']}.",
                        "source_path": "",
                    }
                )
                mappings.append(
                    {
                        "mapping_stage": "BRONZE_TO_SILVER",
                        "source_table": child_b["physical_name"],
                        "source_column": c["physical_name"],
                        "target_table": child_s_name,
                        "target_column": std_name,
                        "transformation_rule": f"CAST({c['physical_name']} AS {std_type})",
                        "dq_rule": "Referential integrity to parent header",
                        "notes": "Child line entity standardized",
                    }
                )
            silver_entities.append(
                {
                    "layer": "SILVER",
                    "table_kind": "TABLE",
                    "logical_name": _humanize(child_b["physical_name"]),
                    "physical_name": child_s_name,
                    "catalog_name": silver_catalog,
                    "schema_name": domain,
                    "description": f"Silver detail table linked to {primary_silver_name}.",
                    "source_system": child_b.get("source_system", ""),
                    "source_format": "DELTA",
                    "subject_area": domain.title(),
                    "scd_type": "NONE",
                    "liquid_clustering": [primary_silver_pk],
                    "tags": {"layer": "silver", "domain": domain},
                    "columns": c_cols,
                }
            )
            relationships.append(
                {
                    "name": f"fk_{child_s_name}_{primary_silver_name}",
                    "parent_table": primary_silver_name,
                    "parent_column": primary_silver_pk,
                    "child_table": child_s_name,
                    "child_column": primary_silver_pk,
                    "cardinality": "1:N",
                    "rely": True,
                    "description": "Header-to-detail relational link.",
                }
            )

    # 2. GOLD LAYER (Kimball Dimensional Star Schema: Dimensions + Fact + Unity Catalog Metric Views)
    gold_source_silvers = silver_entities if silver_entities else (existing_silver_entities or [])
    if include_gold and gold_source_silvers:
        if not silver_entities and existing_silver_entities:
            # Promoting existing Silver tables directly into Gold without duplicating Silver
            cust_match = next(
                (e for e in gold_source_silvers if "cust" in e["physical_name"].lower()),
                None,
            )
            silver_cust_name = cust_match["physical_name"] if cust_match else None
            non_cust = [e for e in gold_source_silvers if not cust_match or e["physical_name"] != cust_match["physical_name"]]
            primary_existing = non_cust[0] if non_cust else gold_source_silvers[0]
            primary_silver_name = primary_existing["physical_name"]
            pk_col_obj = next((c for c in primary_existing.get("columns", []) if c.get("is_pk")), None)
            primary_silver_pk = pk_col_obj["physical_name"] if pk_col_obj else apply_global_case(f"{primary_silver_name}_id", gcase)

        dim_links: list[tuple[str, str]] = []
        # Dim Date (Conformed Kimball Dimension — controlled by Gold Modeling Rule)
        if auto_dim_date:
            dim_date = {
                "layer": "GOLD",
                "table_kind": "DIM",
                "logical_name": "Date Dimension",
                "physical_name": "dim_date",
                "catalog_name": gold_catalog,
                "schema_name": domain,
                "description": "Conformed enterprise calendar & fiscal date dimension (Kimball Star Schema).",
                "source_system": "CONFORMED",
                "source_format": "DELTA",
                "subject_area": "Conformed",
                "scd_type": "NONE",
                "liquid_clustering": ["date_key"],
                "tags": {"layer": "gold", "kimball_role": "dimension", "conformed": "true"},
                "columns": [
                    {"logical_name": "Date Surrogate Key", "physical_name": "date_key", "data_type": "INT", "nullable": False, "is_pk": True, "is_fk": False, "is_pii": False, "description": "YYYYMMDD integer surrogate key", "source_path": ""},
                    {"logical_name": "Calendar Date", "physical_name": "cal_dt", "data_type": "DATE", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Actual calendar date", "source_path": ""},
                    {"logical_name": "Fiscal Year Number", "physical_name": "fisc_yr_num", "data_type": "INT", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Corporate fiscal year", "source_path": ""},
                    {"logical_name": "Fiscal Quarter Code", "physical_name": "fisc_qtr_cd", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Fiscal quarter (Q1-Q4)", "source_path": ""},
                    {"logical_name": "Month Name", "physical_name": "mth_nm", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Calendar month name", "source_path": ""},
                ],
            }
            gold_entities.append(dim_date)
            dim_links.append(("dim_date", "date_key"))

        # Dim Customer if present in Silver
        if silver_cust_name:
            dim_cust_name = standardize_table_name("customer", "GOLD", "DIM", standards)
            silver_cust = next(e for e in gold_source_silvers if e["physical_name"] == silver_cust_name)
            dim_cust_cols = [
                {"logical_name": "Customer Surrogate Key", "physical_name": "cust_key", "data_type": "BIGINT", "nullable": False, "is_pk": True, "is_fk": False, "is_pii": False, "description": "Kimball SCD Type 2 surrogate key.", "source_path": ""},
            ]
            for c in silver_cust["columns"]:
                if c["physical_name"] in ("load_ts", "src_sys_cd"):
                    continue
                dim_cust_cols.append({**c, "is_pk": False})
                mappings.append(
                    {
                        "mapping_stage": "SILVER_TO_GOLD",
                        "source_table": silver_cust_name,
                        "source_column": c["physical_name"],
                        "target_table": dim_cust_name,
                        "target_column": c["physical_name"],
                        "transformation_rule": "SCD Type 2 MERGE on cust_id",
                        "dq_rule": "Active current_ind = true unique per cust_id",
                        "notes": "Kimball Customer Dimension",
                    }
                )
            dim_cust_cols.extend(
                [
                    {"logical_name": "Expiration Timestamp", "physical_name": "eff_end_ts", "data_type": "TIMESTAMP", "nullable": True, "is_pk": False, "is_fk": False, "is_pii": False, "description": "SCD Type 2 effective end timestamp.", "source_path": ""},
                    {"logical_name": "Current Record Indicator", "physical_name": "curr_rec_ind", "data_type": "BOOLEAN", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "True if active dimension version.", "source_path": ""},
                ]
            )
            gold_entities.append(
                {
                    "layer": "GOLD",
                    "table_kind": "DIM",
                    "logical_name": "Customer Dimension",
                    "physical_name": dim_cust_name,
                    "catalog_name": gold_catalog,
                    "schema_name": domain,
                    "description": "Kimball SCD Type 2 Customer Dimension for presentation & BI reporting.",
                    "source_system": silver_cust_name,
                    "source_format": "DELTA",
                    "subject_area": domain.title(),
                    "scd_type": "SCD2",
                    "liquid_clustering": ["cust_key", "curr_rec_ind"],
                    "tags": {"layer": "gold", "kimball_role": "dimension", "scd": "type2"},
                    "columns": dim_cust_cols,
                }
            )
            dim_links.append((dim_cust_name, "cust_key"))

        # Check if there's a product/SKU dimension opportunity in child Silver tables
        child_silvers = [e for e in gold_source_silvers if e["physical_name"] not in (primary_silver_name, silver_cust_name)]
        has_prod = any(
            any("sku" in c["physical_name"] or "prod" in c["physical_name"] for c in e["columns"])
            for e in child_silvers
        )
        if has_prod:
            dim_prod_name = standardize_table_name("product", "GOLD", "DIM", standards)
            gold_entities.append(
                {
                    "layer": "GOLD",
                    "table_kind": "DIM",
                    "logical_name": "Product Dimension",
                    "physical_name": dim_prod_name,
                    "catalog_name": gold_catalog,
                    "schema_name": domain,
                    "description": "Kimball Product Dimension conformed from Silver line items.",
                    "source_system": child_silvers[0]["physical_name"],
                    "source_format": "DELTA",
                    "subject_area": domain.title(),
                    "scd_type": "SCD1",
                    "liquid_clustering": ["prod_key"],
                    "tags": {"layer": "gold", "kimball_role": "dimension"},
                    "columns": [
                        {"logical_name": "Product Surrogate Key", "physical_name": "prod_key", "data_type": "BIGINT", "nullable": False, "is_pk": True, "is_fk": False, "is_pii": False, "description": "Kimball surrogate key for Product.", "source_path": ""},
                        {"logical_name": "SKU Code", "physical_name": "sku_cd", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Natural product SKU code.", "source_path": ""},
                        {"logical_name": "Product Name", "physical_name": "prod_nm", "data_type": "STRING", "nullable": False, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Product display name.", "source_path": ""},
                        {"logical_name": "Product Category", "physical_name": "prod_cat", "data_type": "STRING", "nullable": True, "is_pk": False, "is_fk": False, "is_pii": False, "description": "Product merchandise category.", "source_path": ""},
                    ],
                }
            )
            dim_links.append((dim_prod_name, "prod_key"))

        # Gold Fact Table
        fact_name = standardize_table_name(primary_silver_name, "GOLD", "FACT", standards)
        fact_pk = f"{fact_name}_key"
        fact_cols = [
            {"logical_name": f"{_humanize(fact_name)} Surrogate Key", "physical_name": fact_pk, "data_type": "BIGINT", "nullable": False, "is_pk": True, "is_fk": False, "is_pii": False, "description": "Fact table surrogate key.", "source_path": ""},
        ]
        for dim_t, dim_k in dim_links:
            fact_cols.append(
                {
                    "logical_name": _humanize(dim_k),
                    "physical_name": dim_k,
                    "data_type": "INT" if dim_k == "date_key" else "BIGINT",
                    "nullable": False,
                    "is_pk": False,
                    "is_fk": True,
                    "is_pii": False,
                    "description": f"Foreign key to Kimball {dim_t}.",
                    "source_path": "",
                }
            )
            relationships.append(
                {
                    "name": f"fk_{fact_name}_{dim_t}",
                    "parent_table": dim_t,
                    "parent_column": dim_k,
                    "child_table": fact_name,
                    "child_column": dim_k,
                    "cardinality": "1:N",
                    "rely": True,
                    "description": f"Star Schema dimension join ({dim_t} -> {fact_name}).",
                }
            )

        # Pull measures & degenerate dimensions from Silver primary + child
        primary_silver_ent = next(e for e in gold_source_silvers if e["physical_name"] == primary_silver_name)
        numeric_measures: list[dict[str, str]] = []
        dimension_attrs: list[dict[str, str]] = []

        for src_ent in [primary_silver_ent, *child_silvers]:
            for c in src_ent["columns"]:
                cname = c["physical_name"]
                if cname in ("eff_strt_ts", "load_ts", "src_sys_cd", "cust_id") or c.get("is_pk"):
                    continue
                if any(x["physical_name"] == cname for x in fact_cols):
                    continue
                is_measure = any(cname.endswith(s) for s in ("_amt", "_qty", "_wt", "_cnt")) or c["data_type"].upper().startswith(("DECIMAL", "DOUBLE", "INT", "BIGINT"))
                is_deg_dim = any(cname.endswith(s) for s in ("_num", "_cd", "_stat", "_chnl"))
                if is_measure or is_deg_dim:
                    fact_cols.append(
                        {
                            "logical_name": c["logical_name"],
                            "physical_name": cname,
                            "data_type": c["data_type"],
                            "nullable": c.get("nullable", True),
                            "is_pk": False,
                            "is_fk": False,
                            "is_pii": False,
                            "description": c["description"],
                            "source_path": "",
                        }
                    )
                    mappings.append(
                        {
                            "mapping_stage": "SILVER_TO_GOLD",
                            "source_table": src_ent["physical_name"],
                            "source_column": cname,
                            "target_table": fact_name,
                            "target_column": cname,
                            "transformation_rule": f"JOIN Silver {src_ent['physical_name']} & lookup Dim surrogate keys",
                            "dq_rule": "Non-negative measure validation" if is_measure else "Valid dimension lookup",
                            "notes": "Kimball Fact measure/degenerate dimension",
                        }
                    )
                    if is_measure:
                        numeric_measures.append({"name": cname, "label": c["logical_name"]})
                    elif is_deg_dim:
                        dimension_attrs.append({"name": cname, "label": c["logical_name"]})

        gold_entities.append(
            {
                "layer": "GOLD",
                "table_kind": "FACT",
                "logical_name": f"{_humanize(primary_silver_name)} Fact",
                "physical_name": fact_name,
                "catalog_name": gold_catalog,
                "schema_name": domain,
                "description": f"Kimball presentation-layer Fact table for {domain} analytics & AI/BI Genie.",
                "source_system": primary_silver_name,
                "source_format": "DELTA",
                "subject_area": domain.title(),
                "scd_type": "NONE",
                "liquid_clustering": ["date_key", fact_pk],
                "tags": {"layer": "gold", "kimball_role": "fact", "genie_ready": "true"},
                "columns": fact_cols,
            }
        )

        # 3. UNITY CATALOG METRIC VIEW
        if include_metric_views:
            mv_name = f"mv_{primary_silver_name}_kpis"
            mv_dims = [
                {"name": "calendar_date", "expr": "dim_date.cal_dt", "comment": "Calendar date"},
                {"name": "fiscal_quarter", "expr": "dim_date.fisc_qtr_cd", "comment": "Corporate fiscal quarter"},
            ]
            for d in dimension_attrs[:3]:
                mv_dims.append({"name": d["name"], "expr": f"source.{d['name']}", "comment": d["label"]})

            mv_measures = [
                {"name": "record_count", "expr": f"COUNT(DISTINCT source.{fact_pk})", "comment": f"Total distinct {fact_name} count"},
            ]
            for m in numeric_measures[:4]:
                mv_measures.append(
                    {
                        "name": f"total_{m['name']}",
                        "expr": f"SUM(source.{m['name']})",
                        "comment": f"Sum of {m['label']}",
                    }
                )
            mv_joins = [
                {
                    "name": dim_t,
                    "source": f"{gold_catalog}.{domain}.{dim_t}",
                    "on": f"source.{dim_k} = {dim_t}.{dim_k}",
                }
                for dim_t, dim_k in dim_links
            ]
            metric_views.append(
                {
                    "logical_name": f"{_humanize(primary_silver_name)} KPI Metric View",
                    "physical_name": mv_name,
                    "catalog_name": gold_catalog,
                    "schema_name": domain,
                    "source_table": fact_name,
                    "description": f"Databricks Unity Catalog Metric View exposing governed KPIs over {fact_name} for AI/BI Dashboards & Genie.",
                    "dimensions": mv_dims,
                    "measures": mv_measures,
                    "joins": mv_joins,
                    "filters": [],
                }
            )

    return {
        "silver_entities": silver_entities,
        "gold_entities": gold_entities,
        "relationships": relationships,
        "mappings": mappings,
        "metric_views": metric_views,
    }


async def generate_medallion_with_ai(
    settings_row: Any,
    bronze_hydrates: list[dict[str, Any]],
    scenario_description: str,
    domain: str,
    env: str,
    standards: dict[str, Any],
    include_silver: bool,
    include_gold: bool,
    include_metric_views: bool,
    existing_silver_entities: list[dict[str, Any]] | None = None,
    use_llm: bool = True,
) -> tuple[dict[str, Any], str, str | None]:
    """
    Uses configured BYO-LLM (with strict 45s wall-clock ceiling & compact prompt) if available,
    then enforces deterministic naming standards & requested layer flags.
    Falls back cleanly to the Smart Deterministic Lakehouse Architect engine with a clear warning
    if the LLM times out or errors.
    Returns (result_dict, engine_used_label, warning_or_none).
    """
    # If neither Silver nor Gold is requested, skip LLM entirely (instant Bronze-only)
    if not include_silver and not include_gold:
        return (
            {"silver_entities": [], "gold_entities": [], "relationships": [], "mappings": [], "metric_views": []},
            "Deterministic Bronze Parser (Silver/Gold unchecked)",
            None,
        )

    # Compact Bronze schema summary so giant JSON payloads don't blow LLM context/latency
    compact_bronze = [
        {
            "table": h["physical_name"],
            "logical_name": h.get("logical_name", ""),
            "columns": [
                {
                    "physical_name": c["physical_name"],
                    "logical_name": c.get("logical_name", ""),
                    "data_type": c["data_type"],
                    "is_pk": c.get("is_pk", False),
                    "is_pii": c.get("is_pii", False),
                }
                for c in h.get("columns", [])[:45]
            ],
        }
        for h in bronze_hydrates
    ]

    system_prompt = (
        "You are a Principal Databricks Lakehouse Data Architect. "
        "Return ONLY compact valid JSON with keys: silver_entities, gold_entities, relationships, mappings, metric_views. "
        "Each entity needs: physical_name, logical_name, table_kind ('TABLE'|'DIM'|'FACT'), catalog_name, schema_name, "
        "description, scd_type ('NONE'|'SCD1'|'SCD2'), liquid_clustering (list), columns (list of physical_name, logical_name, "
        "data_type, nullable, is_pk, is_fk, is_pii, description). "
        "STRICTLY obey include_silver, include_gold, and include_metric_views booleans: if include_gold is false, return gold_entities: []. "
        "Use Databricks Delta types (BIGINT, INT, STRING, DECIMAL(18,2), DATE, TIMESTAMP, BOOLEAN)."
    )
    active_guardrails = [
        {"layer": r.get("layer"), "rule": r.get("rule_text")}
        for r in ((standards.get("modeling_rules") or {}).get("custom_ai_rules") or [])
        if r.get("enabled", True)
    ]
    compact_existing_silver = [
        {
            "table": s["physical_name"],
            "logical_name": s.get("logical_name", ""),
            "columns": [
                {
                    "physical_name": c["physical_name"],
                    "logical_name": c.get("logical_name", ""),
                    "data_type": c["data_type"],
                    "is_pk": c.get("is_pk", False),
                    "is_fk": c.get("is_fk", False),
                    "is_pii": c.get("is_pii", False),
                }
                for c in s.get("columns", [])[:45]
            ],
        }
        for s in (existing_silver_entities or [])
    ]

    user_prompt = json.dumps(
        {
            "scenario_description": scenario_description,
            "domain": domain,
            "environment": env,
            "include_silver": include_silver,
            "include_gold": include_gold,
            "include_metric_views": include_metric_views and include_gold,
            "bronze_tables": compact_bronze,
            "existing_silver_tables": compact_existing_silver,
            "identifier_styling": (standards.get("modeling_rules") or {}).get("identifier_styling", {}),
            "table_prefixes": standards.get("table_prefixes", {}),
            "catalog_templates": standards.get("catalog_templates", {}),
            "mandatory_ai_guardrails": active_guardrails,
        }
    )

    llm_warning: str | None = None
    provider = (settings_row.llm_provider or "demo").lower()
    if use_llm and provider != "demo" and (settings_row.llm_api_key or "").strip():
        t0 = time.perf_counter()
        print(f"[LakeModel AI] Calling {provider}:{settings_row.llm_model} (prompt={len(user_prompt)} chars)...", flush=True)
        try:
            # Strict 90s wall-clock ceiling so reasoning models (e.g. deepseek-v4-pro) finish cleanly without hanging
            llm_result = await asyncio.wait_for(
                call_configured_llm(settings_row, system_prompt, user_prompt),
                timeout=90.0,
            )
            elapsed = round(time.perf_counter() - t0, 1)
            print(f"[LakeModel AI] LLM responded in {elapsed}s", flush=True)
            if llm_result and ("silver_entities" in llm_result or "gold_entities" in llm_result):
                if not include_silver:
                    llm_result["silver_entities"] = []
                if not include_gold:
                    llm_result["gold_entities"] = []
                    llm_result["metric_views"] = []
                if not include_metric_views:
                    llm_result["metric_views"] = []

                # Post-enforce company naming & styling standards deterministically on LLM output
                for layer_key, layer_name in (("silver_entities", "SILVER"), ("gold_entities", "GOLD")):
                    for ent in llm_result.get(layer_key, []):
                        ent["layer"] = layer_name
                        ent["physical_name"] = standardize_table_name(
                            ent.get("physical_name", ent.get("logical_name", "table")),
                            layer_name,
                            ent.get("table_kind", "TABLE"),
                            standards,
                        )
                        for col in ent.get("columns", []):
                            col["physical_name"], col["data_type"] = standardize_column_name(
                                col.get("logical_name") or col.get("physical_name", "col"),
                                layer_name,
                                standards,
                                col.get("data_type", "STRING"),
                                col.get("is_pk", False),
                                ent.get("table_kind", "TABLE"),
                            )
                return llm_result, f"{settings_row.llm_provider}:{settings_row.llm_model} ({elapsed}s)", None
            llm_warning = f"LLM ({provider}:{settings_row.llm_model}) returned incomplete JSON; used Smart Architect Engine instead."
        except asyncio.TimeoutError:
            llm_warning = (
                f"LLM ({provider}:{settings_row.llm_model}) exceeded the 90s timeout and was cancelled. "
                "Automatically completed via Smart Architect Engine (try a faster model like deepseek/deepseek-chat or google/gemini-2.5-flash)."
            )
            print(f"[LakeModel AI] TIMEOUT after 90s on {provider}:{settings_row.llm_model} — falling back.", flush=True)
        except Exception as exc:
            llm_warning = f"LLM ({provider}:{settings_row.llm_model}) error: {str(exc)[:180]}. Completed via Smart Architect Engine."
            print(f"[LakeModel AI] ERROR on {provider}:{settings_row.llm_model}: {exc}", flush=True)

    result = build_deterministic_silver_gold(
        bronze_hydrates=bronze_hydrates,
        scenario_description=scenario_description,
        domain=domain,
        env=env,
        standards=standards,
        include_silver=include_silver,
        include_gold=include_gold,
        include_metric_views=include_metric_views and include_gold,
        existing_silver_entities=existing_silver_entities,
    )
    if not use_llm:
        return result, "Deterministic Engine (IDE-First Mode — Zero Backend LLM Cost)", None
    return result, "LakeModel Smart Architect Engine (Deterministic Fallback)" if llm_warning else "LakeModel Smart Architect Engine (Demo Mode)", llm_warning
