"use client";

import React, { useMemo, useState } from "react";
import { X, Plus, Link2, Trash2, Table2 } from "lucide-react";
import { Entity, MedallionLayer, ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";

interface AddTableModalProps {
  project: ProjectDetail;
  onClose: () => void;
  onCreated: (createdEntity: Entity) => Promise<void>;
}

const LAYER_CATALOG_DEFAULTS: Record<MedallionLayer, { catalog: string; x: number }> = {
  SOURCE: { catalog: "source_sys", x: 40 },
  BRONZE_RAW: { catalog: "dev_bronze", x: 60 },
  BRONZE: { catalog: "dev_bronze", x: 360 },
  BRONZE_HYDRATE: { catalog: "dev_bronze", x: 440 },
  SILVER: { catalog: "dev_silver", x: 860 },
  GOLD: { catalog: "dev_gold", x: 1300 },
};

export function AddTableModal({ project, onClose, onCreated }: AddTableModalProps) {
  const [layer, setLayer] = useState<MedallionLayer>("SILVER");
  const [tableKind, setTableKind] = useState("TABLE");
  const [logicalName, setLogicalName] = useState("");
  const [physicalName, setPhysicalName] = useState("");
  const [catalogName, setCatalogName] = useState("dev_silver");
  const [schemaName, setSchemaName] = useState(project.domain || "core");
  const [scdType, setScdType] = useState("NONE");
  const [description, setDescription] = useState("");
  const [pkName, setPkName] = useState("id");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLayerChange = (next: MedallionLayer) => {
    setLayer(next);
    setCatalogName(LAYER_CATALOG_DEFAULTS[next].catalog);
    if (next === "GOLD" && tableKind === "TABLE") {
      setTableKind("DIM");
    } else if (next !== "GOLD" && (tableKind === "DIM" || tableKind === "FACT")) {
      setTableKind("TABLE");
    }
  };

  const handleLogicalChange = (val: string) => {
    setLogicalName(val);
    const snake = val
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
    if (snake) {
      const prefix =
        layer === "BRONZE_RAW"
          ? "raw_"
          : layer === "GOLD" && tableKind === "DIM"
          ? "dim_"
          : layer === "GOLD" && tableKind === "FACT"
          ? "fact_"
          : "";
      const suggested = prefix && !snake.startsWith(prefix) ? `${prefix}${snake}` : snake;
      setPhysicalName(suggested);
      setPkName(layer === "GOLD" && tableKind === "DIM" ? `${snake}_key` : `${snake}_id`);
    }
  };

  const handleCreate = async () => {
    if (!physicalName.trim() && !logicalName.trim()) {
      setError("Please enter a table name.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const sameLayer = project.entities.filter((e) => e.layer === layer);
      const nextY =
        sameLayer.length > 0
          ? Math.max(...sameLayer.map((e) => e.pos_y)) + 360
          : 70;
      const phys = (physicalName.trim() || logicalName.trim().toLowerCase().replace(/\s+/g, "_"));
      const log = logicalName.trim() || phys.replace(/_/g, " ");
      const pkCol = pkName.trim() || `${phys}_id`;

      const created = await api.createEntity(project.id, {
        layer,
        table_kind: tableKind,
        logical_name: log,
        physical_name: phys,
        catalog_name: catalogName.trim() || LAYER_CATALOG_DEFAULTS[layer].catalog,
        schema_name: schemaName.trim() || project.domain || "core",
        description: description.trim() || `Manually modeled ${layer} table ${phys}.`,
        subject_area: project.domain || "General",
        scd_type: scdType,
        liquid_clustering: [pkCol],
        tags: { layer: layer.toLowerCase(), authored: "manual" },
        pos_x: LAYER_CATALOG_DEFAULTS[layer].x,
        pos_y: nextY,
        columns: [
          {
            ordinal: 0,
            logical_name: pkCol.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
            physical_name: pkCol,
            data_type: "BIGINT",
            nullable: false,
            is_pk: true,
            is_fk: false,
            is_pii: false,
            description: `Primary key for ${log}.`,
            source_path: "",
          },
        ],
      });
      await onCreated(created);
      onClose();
    } catch (e: any) {
      setError(e.message || "Failed to create table");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div className="flex items-center gap-2">
            <Table2 className="h-4 w-4 text-indigo-400" />
            <h2 className="text-sm font-bold text-white">Add New Table Manually</h2>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-6 space-y-3.5 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Medallion Layer</label>
              <select
                value={layer}
                onChange={(e) => handleLayerChange(e.target.value as MedallionLayer)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
              >
                <option value="BRONZE_RAW">Bronze Raw</option>
                <option value="BRONZE">Bronze (Direct Structured)</option>
                <option value="BRONZE_HYDRATE">Bronze Hydrate</option>
                <option value="SILVER">Silver (Relational)</option>
                <option value="GOLD">Gold (Kimball / Presentation)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Table Kind</label>
              <select
                value={tableKind}
                onChange={(e) => setTableKind(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
              >
                <option value="TABLE">TABLE</option>
                <option value="DIM">DIM (Kimball Dimension)</option>
                <option value="FACT">FACT (Kimball Fact)</option>
                <option value="BRIDGE">BRIDGE</option>
                <option value="VIEW">VIEW</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Logical Entity Name</label>
              <input
                value={logicalName}
                onChange={(e) => handleLogicalChange(e.target.value)}
                placeholder="e.g., Store Location"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Physical Table Name</label>
              <input
                value={physicalName}
                onChange={(e) => setPhysicalName(e.target.value)}
                placeholder="e.g., store_location"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-white"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Unity Catalog</label>
              <input
                value={catalogName}
                onChange={(e) => setCatalogName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Schema</label>
              <input
                value={schemaName}
                onChange={(e) => setSchemaName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Primary Key Column</label>
              <input
                value={pkName}
                onChange={(e) => setPkName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-amber-200"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">SCD Strategy</label>
              <select
                value={scdType}
                onChange={(e) => setScdType(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
              >
                <option value="NONE">NONE</option>
                <option value="SCD1">SCD Type 1 (Overwrite)</option>
                <option value="SCD2">SCD Type 2 (Historical)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Description</label>
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Business purpose of this table..."
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
              />
            </div>
          </div>

          <p className="text-[11px] text-slate-400">
            Once created, the table opens immediately in the right-hand Inspector so you can add columns, types, PK/FK/PII flags, and descriptions.
          </p>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-2.5 text-rose-200">
              {error}
            </div>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-slate-800 px-6 py-3.5 bg-slate-950/60">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300 hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleCreate}
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" /> {saving ? "Creating..." : "Create Table"}
          </button>
        </div>
      </div>
    </div>
  );
}

interface RelationshipsModalProps {
  project: ProjectDetail;
  onClose: () => void;
  onUpdated: () => Promise<void>;
}

export function RelationshipsModal({ project, onClose, onUpdated }: RelationshipsModalProps) {
  const [parentId, setParentId] = useState(project.entities[0]?.id || "");
  const [childId, setChildId] = useState(project.entities[1]?.id || project.entities[0]?.id || "");
  const [parentCol, setParentCol] = useState("");
  const [childCol, setChildCol] = useState("");
  const [cardinality, setCardinality] = useState("1:N");
  const [rely, setRely] = useState(true);
  const [relName, setRelName] = useState("");
  const [saving, setSaving] = useState(false);

  const entityMap = useMemo(() => {
    const m: Record<string, Entity> = {};
    project.entities.forEach((e) => (m[e.id] = e));
    return m;
  }, [project.entities]);

  const parentEntity = entityMap[parentId];
  const childEntity = entityMap[childId];

  const handleAdd = async () => {
    if (!parentId || !childId) return;
    const pCol = parentCol || parentEntity?.columns.find((c) => c.is_pk)?.physical_name || parentEntity?.columns[0]?.physical_name || "id";
    const cCol = childCol || childEntity?.columns.find((c) => c.physical_name === pCol)?.physical_name || childEntity?.columns[0]?.physical_name || pCol;
    setSaving(true);
    try {
      await api.createRelationship(project.id, {
        name: relName.trim() || `fk_${childEntity?.physical_name}_${parentEntity?.physical_name}`,
        parent_entity_id: parentId,
        parent_column: pCol,
        child_entity_id: childId,
        child_column: cCol,
        cardinality,
        rely,
        description: `Manual PK/FK relationship (${cardinality})`,
      });
      setRelName("");
      await onUpdated();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (relId: string) => {
    await api.deleteRelationship(project.id, relId);
    await onUpdated();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[88vh]">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div className="flex items-center gap-2">
            <Link2 className="h-4 w-4 text-sky-400" />
            <h2 className="text-sm font-bold text-white">Manage PK/FK Relationships</h2>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-xs">
          {/* Add Relationship Form */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
            <div className="font-semibold text-slate-200">Create New PK/FK Link</div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Parent Table (PK)</label>
                <select
                  value={parentId}
                  onChange={(e) => {
                    setParentId(e.target.value);
                    setParentCol("");
                  }}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-white"
                >
                  {project.entities.map((e) => (
                    <option key={e.id} value={e.id}>
                      [{e.layer}] {e.physical_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Parent Column</label>
                <select
                  value={parentCol}
                  onChange={(e) => setParentCol(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-amber-200"
                >
                  <option value="">(Auto PK column)</option>
                  {parentEntity?.columns.map((c) => (
                    <option key={c.id} value={c.physical_name}>
                      {c.physical_name} ({c.data_type})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Child Table (FK)</label>
                <select
                  value={childId}
                  onChange={(e) => {
                    setChildId(e.target.value);
                    setChildCol("");
                  }}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-white"
                >
                  {project.entities.map((e) => (
                    <option key={e.id} value={e.id}>
                      [{e.layer}] {e.physical_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Child Column</label>
                <select
                  value={childCol}
                  onChange={(e) => setChildCol(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-sky-200"
                >
                  <option value="">(Auto match column)</option>
                  {childEntity?.columns.map((c) => (
                    <option key={c.id} value={c.physical_name}>
                      {c.physical_name} ({c.data_type})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3 items-end">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Cardinality</label>
                <select
                  value={cardinality}
                  onChange={(e) => setCardinality(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                >
                  <option value="1:N">1:N (One-to-Many)</option>
                  <option value="1:1">1:1 (One-to-One)</option>
                  <option value="N:M">N:M (Many-to-Many)</option>
                </select>
              </div>
              <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={rely}
                  onChange={(e) => setRely(e.target.checked)}
                  className="accent-sky-500"
                />
                <span className="text-[11px] text-slate-300">UC RELY Hint</span>
              </label>
              <button
                type="button"
                onClick={handleAdd}
                disabled={saving || project.entities.length < 2}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500 disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" /> Add Link
              </button>
            </div>
          </div>

          {/* Existing Relationships List */}
          <div>
            <div className="font-semibold text-slate-300 mb-2">
              Existing Relationships ({project.relationships.length})
            </div>
            {project.relationships.length === 0 ? (
              <div className="rounded-lg border border-slate-800 p-4 text-center text-slate-500">
                No PK/FK relationships defined yet.
              </div>
            ) : (
              <div className="space-y-1.5">
                {project.relationships.map((r) => {
                  const p = entityMap[r.parent_entity_id];
                  const c = entityMap[r.child_entity_id];
                  return (
                    <div
                      key={r.id}
                      className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2"
                    >
                      <div className="font-mono text-[11px]">
                        <span className="text-amber-200">
                          {p?.physical_name}.{r.parent_column}
                        </span>
                        <span className="mx-2 text-sky-400 font-bold">{r.cardinality}</span>
                        <span className="text-sky-200">
                          {c?.physical_name}.{r.child_column}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDelete(r.id)}
                        className="rounded p-1 text-slate-500 hover:text-rose-400"
                        title="Remove relationship"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        <div className="flex justify-end border-t border-slate-800 px-6 py-3 bg-slate-950/60">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-4 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
