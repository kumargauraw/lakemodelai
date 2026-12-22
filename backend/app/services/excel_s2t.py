import io
import json
from datetime import datetime, timezone
from typing import Any
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


HEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
ALT_ROW_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=15, bold=True, color="0F172A")
BODY_FONT = Font(name="Calibri", size=10, color="1E293B")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="0F172A")
THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _style_table_sheet(ws, headers: list[str], rows: list[list[Any]]):
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[1].height = 28

    for r_idx, row_vals in enumerate(rows, start=2):
        ws.append(row_vals)
        ws.row_dimensions[r_idx].height = 22
        for c_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = BODY_FONT
            cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            cell.border = THIN_BORDER
            if r_idx % 2 == 1:
                cell.fill = ALT_ROW_FILL

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"

    for col_idx in range(1, len(headers) + 1):
        max_len = len(str(headers[col_idx - 1]))
        for r_idx in range(2, len(rows) + 2):
            val = ws.cell(row=r_idx, column=col_idx).value
            if val:
                max_len = max(max_len, min(55, len(str(val))))
        ws.column_dimensions[get_column_letter(col_idx)].width = max(14, max_len + 4)


def generate_s2t_excel(project: Any) -> bytes:
    """
    Generates a polished enterprise Source-to-Target (S2T) ETL Specification Excel workbook (.xlsx):
      - Tab 1: 01_Overview (Project metadata, layer counts, entity inventory)
      - Tab 2: 02_Bronze_Raw_to_Hydrate (Source-faithful payload extraction specs)
      - Tab 3: 03_Bronze_to_Silver (Standardization, PK/FK, cleansing, naming transformations)
      - Tab 4: 04_Silver_to_Gold (Kimball Fact/Dim mappings, SCD Type 1/2, aggregations)
      - Tab 5: 05_Metric_Views_&_Keys (Unity Catalog Metric Views + Relational Constraints)
    """
    wb = Workbook()
    entity_by_id = {e.id: e for e in project.entities}

    # --- TAB 1: Overview ---
    ws_ov = wb.active
    ws_ov.title = "01_Overview"
    ws_ov["A1"] = f"ETL Source-to-Target Specification — {project.name}"
    ws_ov["A1"].font = TITLE_FONT

    meta_rows = [
        ("Project Name", project.name),
        ("Business Domain", project.domain),
        ("Version", project.version_tag),
        ("Status", project.status),
        ("Author", project.created_by),
        ("Generated UTC", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
        ("Description", project.description),
        ("Source Scenario", project.source_summary),
        ("Total Entities", len(project.entities)),
        ("Total S2T Column Mappings", len(project.mappings)),
        ("Total Metric Views", len(project.metric_views)),
    ]
    for idx, (k, v) in enumerate(meta_rows, start=3):
        ws_ov.cell(row=idx, column=1, value=k).font = BOLD_FONT
        ws_ov.cell(row=idx, column=2, value=v).font = BODY_FONT
        ws_ov.cell(row=idx, column=1).border = THIN_BORDER
        ws_ov.cell(row=idx, column=2).border = THIN_BORDER

    start_tbl = len(meta_rows) + 5
    inv_headers = ["Layer", "Kind", "Catalog.Schema.Table", "Logical Name", "SCD Type", "Liquid Clustering", "Columns", "Description"]
    for c_i, h in enumerate(inv_headers, start=1):
        c = ws_ov.cell(row=start_tbl, column=c_i, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.border = THIN_BORDER

    for r_offset, e in enumerate(project.entities, start=1):
        vals = [
            e.layer,
            e.table_kind,
            f"{e.catalog_name}.{e.schema_name}.{e.physical_name}",
            e.logical_name,
            e.scd_type,
            ", ".join(json.loads(e.liquid_clustering_json or "[]")),
            len(e.columns),
            e.description,
        ]
        for c_i, v in enumerate(vals, start=1):
            cell = ws_ov.cell(row=start_tbl + r_offset, column=c_i, value=v)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    ws_ov.column_dimensions["A"].width = 24
    ws_ov.column_dimensions["B"].width = 18
    ws_ov.column_dimensions["C"].width = 40
    ws_ov.column_dimensions["D"].width = 26
    ws_ov.column_dimensions["E"].width = 14
    ws_ov.column_dimensions["F"].width = 24
    ws_ov.column_dimensions["G"].width = 12
    ws_ov.column_dimensions["H"].width = 48

    # Helper to format stage mapping rows
    def _build_mapping_rows(stage: str) -> list[list[Any]]:
        rows: list[list[Any]] = []
        for idx, m in enumerate([x for x in project.mappings if x.mapping_stage == stage], start=1):
            src_e = entity_by_id.get(m.source_entity_id)
            tgt_e = entity_by_id.get(m.target_entity_id)
            src_col = next((c for c in (src_e.columns if src_e else []) if c.physical_name == m.source_column_name), None)
            tgt_col = next((c for c in (tgt_e.columns if tgt_e else []) if c.physical_name == m.target_column_name), None)
            rows.append(
                [
                    idx,
                    f"{src_e.catalog_name}.{src_e.schema_name}.{src_e.physical_name}" if src_e else "",
                    m.source_column_name,
                    src_col.data_type if src_col else "VARIANT",
                    f"{tgt_e.catalog_name}.{tgt_e.schema_name}.{tgt_e.physical_name}" if tgt_e else "",
                    m.target_column_name,
                    tgt_col.logical_name if tgt_col else "",
                    tgt_col.data_type if tgt_col else "",
                    "Y" if (tgt_col and tgt_col.is_pk) else "",
                    "Y" if (tgt_col and tgt_col.is_fk) else "",
                    "Y" if (tgt_col and tgt_col.is_pii) else "",
                    "Y" if (tgt_col and tgt_col.nullable) else "N",
                    m.transformation_rule,
                    m.dq_rule,
                    m.notes,
                ]
            )
        return rows

    s2t_headers = [
        "#",
        "Source Table (Unity Catalog)",
        "Source Column",
        "Source Type",
        "Target Table (Unity Catalog)",
        "Target Column (Physical)",
        "Target Logical Name",
        "Target Type",
        "PK",
        "FK",
        "PII",
        "Nullable",
        "Transformation / Derivation Rule",
        "Data Quality Rule",
        "Architecture Notes",
    ]

    for tab_name, stage_key in (
        ("02_Bronze_Raw_to_Hydrate", "RAW_TO_HYDRATE"),
        ("03_Bronze_to_Silver", "BRONZE_TO_SILVER"),
        ("04_Silver_to_Gold", "SILVER_TO_GOLD"),
    ):
        ws = wb.create_sheet(title=tab_name)
        _style_table_sheet(ws, s2t_headers, _build_mapping_rows(stage_key))

    # --- TAB 5: Metric Views & Relationships ---
    ws_mv = wb.create_sheet(title="05_Metric_Views_&_Keys")
    mv_headers = ["Object Type", "Name", "Catalog.Schema", "Source / Parent", "Target / Child", "Definition / Expressions"]
    mv_rows: list[list[Any]] = []

    for mv in project.metric_views:
        dims = [d.get("name") for d in json.loads(mv.dimensions_json or "[]")]
        measures = [f"{m.get('name')} = {m.get('expr')}" for m in json.loads(mv.measures_json or "[]")]
        src_e = entity_by_id.get(mv.source_entity_id)
        mv_rows.append(
            [
                "Unity Catalog Metric View",
                mv.physical_name,
                f"{mv.catalog_name}.{mv.schema_name}",
                src_e.physical_name if src_e else "",
                "AI/BI & Genie",
                f"Dimensions: {', '.join(dims)} | Measures: {'; '.join(measures)}",
            ]
        )

    for rel in project.relationships:
        p = entity_by_id.get(rel.parent_entity_id)
        c = entity_by_id.get(rel.child_entity_id)
        if p and c:
            mv_rows.append(
                [
                    f"FK Relationship ({rel.cardinality})",
                    rel.name or f"fk_{c.physical_name}_{p.physical_name}",
                    f"{c.catalog_name}.{c.schema_name}",
                    f"{p.physical_name}.{rel.parent_column}",
                    f"{c.physical_name}.{rel.child_column}",
                    rel.description or "Informational Unity Catalog FK (NOT ENFORCED RELY)",
                ]
            )

    _style_table_sheet(ws_mv, mv_headers, mv_rows)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
