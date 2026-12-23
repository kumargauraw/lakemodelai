"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Edge,
  MarkerType,
  MiniMap,
  Node,
  ReactFlow,
  ReactFlowInstance,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import ELK from "elkjs/lib/elk.bundled.js";
import { LayoutGrid, Search, GitBranch, X, FolderTree, Share2 } from "lucide-react";
import { Entity, LintReport, MetricView, ProjectDetail } from "@/lib/types";
import { MetricViewNode, TableNode } from "./TableNode";

const elk = new ELK();

interface ErdCanvasProps {
  project: ProjectDetail;
  viewMode: "physical" | "logical";
  layerFilter: string;
  showLineageEdges: boolean;
  lintReport: LintReport | null;
  readOnly?: boolean;
  onSelectEntity?: (entity: Entity | null) => void;
  onSelectColumn?: (entity: Entity, columnName: string) => void;
  onSaveLayout?: (positions: Record<string, { x: number; y: number }>) => void;
}

const nodeTypes = {
  tableNode: TableNode,
  metricViewNode: MetricViewNode,
};

export function ErdCanvas({
  project,
  viewMode,
  layerFilter,
  showLineageEdges,
  lintReport,
  readOnly = false,
  onSelectEntity,
  onSelectColumn,
  onSaveLayout,
}: ErdCanvasProps) {
  const [notation, setNotation] = useState<"crowsfoot" | "arrow">("crowsfoot");
  const [subjectAreaFilter, setSubjectAreaFilter] = useState<string>("ALL");
  const [quickSearch, setQuickSearch] = useState<string>("");
  const [impactSeed, setImpactSeed] = useState<{ entityId: string; columnName: string } | null>(null);
  const rfRef = useRef<ReactFlowInstance | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  // Ctrl+K / Cmd+K quick jump to any table or column
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "Escape") {
        setImpactSeed(null);
        setQuickSearch("");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Reset subject area filter & impact trace when switching projects
  useEffect(() => {
    setSubjectAreaFilter("ALL");
    setImpactSeed(null);
    setQuickSearch("");
  }, [project.id]);

  const subjectAreas = useMemo(() => {
    const set = new Set<string>();
    project.entities.forEach((e) => {
      if (e.subject_area && e.subject_area.trim()) set.add(e.subject_area.trim());
    });
    return Array.from(set).sort();
  }, [project.entities]);

  const scoreMap = useMemo(() => {
    const map: Record<string, number> = {};
    lintReport?.entities.forEach((e) => {
      map[e.entity_id] = e.score;
    });
    return map;
  }, [lintReport]);

  // Transitive Column-Level Impact Analysis across Bronze -> Silver -> Gold -> UC Metric Views
  const impactTrace = useMemo(() => {
    if (!impactSeed) return null;
    const colsByEntity = new Map<string, Set<string>>();
    const edgeKeys = new Set<string>();
    const addHit = (eid: string, col: string) => {
      if (!colsByEntity.has(eid)) colsByEntity.set(eid, new Set());
      colsByEntity.get(eid)!.add(col.toLowerCase());
    };

    addHit(impactSeed.entityId, impactSeed.columnName);
    const queue: { entityId: string; col: string }[] = [
      { entityId: impactSeed.entityId, col: impactSeed.columnName.toLowerCase() },
    ];
    const visited = new Set<string>([`${impactSeed.entityId}::${impactSeed.columnName.toLowerCase()}`]);

    while (queue.length > 0) {
      const cur = queue.shift()!;
      for (const m of project.mappings) {
        if (m.source_entity_id === cur.entityId && m.source_column_name.toLowerCase() === cur.col) {
          edgeKeys.add(`lin:${m.source_entity_id}->${m.target_entity_id}`);
          const k = `${m.target_entity_id}::${m.target_column_name.toLowerCase()}`;
          if (!visited.has(k)) {
            visited.add(k);
            addHit(m.target_entity_id, m.target_column_name);
            queue.push({ entityId: m.target_entity_id, col: m.target_column_name.toLowerCase() });
          }
        }
        if (m.target_entity_id === cur.entityId && m.target_column_name.toLowerCase() === cur.col) {
          edgeKeys.add(`lin:${m.source_entity_id}->${m.target_entity_id}`);
          const k = `${m.source_entity_id}::${m.source_column_name.toLowerCase()}`;
          if (!visited.has(k)) {
            visited.add(k);
            addHit(m.source_entity_id, m.source_column_name);
            queue.push({ entityId: m.source_entity_id, col: m.source_column_name.toLowerCase() });
          }
        }
      }
      for (const r of project.relationships) {
        if (r.parent_entity_id === cur.entityId && r.parent_column.toLowerCase() === cur.col) {
          edgeKeys.add(`rel:${r.id}`);
          const k = `${r.child_entity_id}::${r.child_column.toLowerCase()}`;
          if (!visited.has(k)) {
            visited.add(k);
            addHit(r.child_entity_id, r.child_column);
            queue.push({ entityId: r.child_entity_id, col: r.child_column.toLowerCase() });
          }
        }
        if (r.child_entity_id === cur.entityId && r.child_column.toLowerCase() === cur.col) {
          edgeKeys.add(`rel:${r.id}`);
          const k = `${r.parent_entity_id}::${r.parent_column.toLowerCase()}`;
          if (!visited.has(k)) {
            visited.add(k);
            addHit(r.parent_entity_id, r.parent_column);
            queue.push({ entityId: r.parent_entity_id, col: r.parent_column.toLowerCase() });
          }
        }
      }
    }

    const impactedMvIds = new Set<string>();
    project.metric_views.forEach((mv) => {
      if (mv.source_entity_id && colsByEntity.has(mv.source_entity_id)) {
        impactedMvIds.add(mv.id);
        edgeKeys.add(`mv-edge:${mv.id}`);
      }
    });

    const seedEntity = project.entities.find((e) => e.id === impactSeed.entityId);
    return {
      seedLabel: `${seedEntity?.physical_name || "table"}.${impactSeed.columnName}`,
      colsByEntity,
      impactedMvIds,
      edgeKeys,
      totalTables: colsByEntity.size,
      totalColumns: Array.from(colsByEntity.values()).reduce((acc, s) => acc + s.size, 0),
    };
  }, [impactSeed, project.mappings, project.relationships, project.metric_views, project.entities]);

  const handleSelectColumnImpact = useCallback(
    (entityId: string, columnName: string) => {
      setImpactSeed((prev) =>
        prev && prev.entityId === entityId && prev.columnName.toLowerCase() === columnName.toLowerCase()
          ? null
          : { entityId, columnName }
      );
      const ent = project.entities.find((e) => e.id === entityId) || null;
      if (ent) {
        if (onSelectEntity) onSelectEntity(ent);
        if (onSelectColumn) onSelectColumn(ent, columnName);
      }
    },
    [project.entities, onSelectEntity, onSelectColumn]
  );

  const filteredEntities = useMemo(() => {
    let list = project.entities;
    if (layerFilter !== "ALL") {
      if (layerFilter === "BRONZE") {
        list = list.filter(
          (e) => e.layer === "BRONZE_RAW" || e.layer === "BRONZE" || e.layer === "BRONZE_HYDRATE"
        );
      } else {
        list = list.filter((e) => e.layer === layerFilter);
      }
    }
    if (subjectAreaFilter !== "ALL") {
      list = list.filter((e) => (e.subject_area || "General") === subjectAreaFilter);
    }
    return list;
  }, [project.entities, layerFilter, subjectAreaFilter]);

  const searchMatches = useMemo(() => {
    const q = quickSearch.trim().toLowerCase();
    if (!q) return new Set<string>();
    const hits = new Set<string>();
    filteredEntities.forEach((e) => {
      if (
        e.physical_name.toLowerCase().includes(q) ||
        e.logical_name.toLowerCase().includes(q) ||
        e.columns.some(
          (c) => c.physical_name.toLowerCase().includes(q) || c.logical_name.toLowerCase().includes(q)
        )
      ) {
        hits.add(e.id);
      }
    });
    return hits;
  }, [quickSearch, filteredEntities]);

  const handleJumpToFirstMatch = () => {
    const firstId = Array.from(searchMatches)[0];
    if (!firstId || !rfRef.current) return;
    const node = rfRef.current.getNode(firstId);
    if (node) {
      rfRef.current.setCenter(node.position.x + 160, node.position.y + 120, { zoom: 0.95, duration: 450 });
      const ent = project.entities.find((e) => e.id === firstId) || null;
      if (ent && onSelectEntity) onSelectEntity(ent);
    }
  };

  const visibleEntityIds = useMemo(
    () => new Set(filteredEntities.map((e) => e.id)),
    [filteredEntities]
  );

  const initialNodes: Node[] = useMemo(() => {
    const entityNodes: Node[] = filteredEntities.map((ent) => {
      const hitCols = impactTrace?.colsByEntity.get(ent.id);
      return {
        id: ent.id,
        type: "tableNode",
        position: { x: ent.pos_x, y: ent.pos_y },
        data: {
          entity: ent,
          viewMode,
          complianceScore: scoreMap[ent.id],
          impactActive: Boolean(impactTrace),
          isImpactedNode: Boolean(hitCols),
          impactedColumns: hitCols ? Array.from(hitCols) : [],
          focusedColumn: impactSeed?.entityId === ent.id ? impactSeed.columnName : null,
          searchHighlight: searchMatches.has(ent.id),
          onSelectColumnImpact: handleSelectColumnImpact,
        },
      };
    });

    const showMvs = (layerFilter === "ALL" || layerFilter === "GOLD") && subjectAreaFilter === "ALL";
    const mvNodes: Node[] = showMvs
      ? project.metric_views.map((mv: MetricView) => ({
          id: `mv:${mv.id}`,
          type: "metricViewNode",
          position: { x: mv.pos_x, y: mv.pos_y },
          data: {
            metricView: mv,
            viewMode,
            impactActive: Boolean(impactTrace),
            isImpactedNode: Boolean(impactTrace?.impactedMvIds.has(mv.id)),
          },
        }))
      : [];

    return [...entityNodes, ...mvNodes];
  }, [
    filteredEntities,
    project.metric_views,
    viewMode,
    layerFilter,
    subjectAreaFilter,
    scoreMap,
    impactTrace,
    impactSeed,
    searchMatches,
    handleSelectColumnImpact,
  ]);

  const initialEdges: Edge[] = useMemo(() => {
    const edges: Edge[] = [];

    // PK/FK Relational Edges with Erwin Crow's Foot IE Markers
    project.relationships.forEach((rel) => {
      if (visibleEntityIds.has(rel.parent_entity_id) && visibleEntityIds.has(rel.child_entity_id)) {
        const eid = `rel:${rel.id}`;
        const isHit = impactTrace ? impactTrace.edgeKeys.has(eid) : false;
        const dimmed = Boolean(impactTrace && !isHit);
        const strokeColor = isHit ? "#fbbf24" : "#38bdf8";

        const isCrowsFoot = notation === "crowsfoot";
        const markerStart = isCrowsFoot
          ? rel.cardinality === "N:M"
            ? "url(#crowsfoot-many)"
            : "url(#crowsfoot-one)"
          : undefined;
        const markerEnd = isCrowsFoot
          ? rel.cardinality === "1:1"
            ? "url(#crowsfoot-one)"
            : "url(#crowsfoot-many)"
          : { type: MarkerType.ArrowClosed, color: strokeColor };

        edges.push({
          id: eid,
          source: rel.parent_entity_id,
          target: rel.child_entity_id,
          label: `${rel.cardinality} (${rel.parent_column})`,
          type: "smoothstep",
          animated: isHit,
          style: {
            stroke: strokeColor,
            strokeWidth: isHit ? 3 : 2,
            opacity: dimmed ? 0.2 : 1,
          },
          labelStyle: { fill: isHit ? "#fde68a" : "#bae6fd", fontSize: 10, fontWeight: 600, opacity: dimmed ? 0.25 : 1 },
          labelBgStyle: { fill: "#0f172a", fillOpacity: 0.9 },
          markerStart,
          markerEnd,
        });
      }
    });

    // Cross-layer Medallion Lineage Edges
    if (showLineageEdges) {
      const pairCounts = new Map<string, { src: string; tgt: string; stage: string; count: number }>();
      project.mappings.forEach((m) => {
        if (visibleEntityIds.has(m.source_entity_id) && visibleEntityIds.has(m.target_entity_id)) {
          const key = `${m.source_entity_id}->${m.target_entity_id}`;
          const prev = pairCounts.get(key);
          if (prev) prev.count += 1;
          else
            pairCounts.set(key, {
              src: m.source_entity_id,
              tgt: m.target_entity_id,
              stage: m.mapping_stage,
              count: 1,
            });
        }
      });

      pairCounts.forEach((v, key) => {
        const eid = `lin:${key}`;
        const isHit = impactTrace ? impactTrace.edgeKeys.has(eid) : false;
        const dimmed = Boolean(impactTrace && !isHit);
        const color = isHit
          ? "#fbbf24"
          : v.stage === "RAW_TO_HYDRATE"
          ? "#f59e0b"
          : v.stage === "BRONZE_TO_SILVER"
          ? "#818cf8"
          : "#facc15";
        edges.push({
          id: eid,
          source: v.src,
          target: v.tgt,
          label: `${v.count} cols`,
          type: "bezier",
          animated: true,
          style: {
            stroke: color,
            strokeWidth: isHit ? 3 : 1.75,
            strokeDasharray: isHit ? undefined : "5 4",
            opacity: dimmed ? 0.15 : 1,
          },
          labelStyle: { fill: color, fontSize: 10, fontWeight: 600, opacity: dimmed ? 0.2 : 1 },
          labelBgStyle: { fill: "#090d16", fillOpacity: 0.85 },
          markerEnd: { type: MarkerType.ArrowClosed, color },
        });
      });
    }

    // Metric View links from Gold Fact table
    if ((layerFilter === "ALL" || layerFilter === "GOLD") && subjectAreaFilter === "ALL") {
      project.metric_views.forEach((mv) => {
        if (mv.source_entity_id && visibleEntityIds.has(mv.source_entity_id)) {
          const eid = `mv-edge:${mv.id}`;
          const isHit = impactTrace ? impactTrace.edgeKeys.has(eid) : false;
          const dimmed = Boolean(impactTrace && !isHit);
          edges.push({
            id: eid,
            source: mv.source_entity_id,
            target: `mv:${mv.id}`,
            label: "Metric View",
            type: "smoothstep",
            animated: true,
            style: { stroke: isHit ? "#fbbf24" : "#a78bfa", strokeWidth: isHit ? 3 : 2, opacity: dimmed ? 0.2 : 1 },
            labelStyle: { fill: isHit ? "#fde68a" : "#ddd6fe", fontSize: 10, fontWeight: 600 },
            labelBgStyle: { fill: "#140d26", fillOpacity: 0.9 },
            markerEnd: { type: MarkerType.ArrowClosed, color: isHit ? "#fbbf24" : "#a78bfa" },
          });
        }
      });
    }

    return edges;
  }, [
    project.relationships,
    project.mappings,
    project.metric_views,
    visibleEntityIds,
    showLineageEdges,
    layerFilter,
    subjectAreaFilter,
    notation,
    impactTrace,
  ]);

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges);

  useEffect(() => {
    setNodes(initialNodes);
  }, [initialNodes, setNodes]);

  useEffect(() => {
    setEdges(initialEdges);
  }, [initialEdges, setEdges]);

  const handleAutoLayout = useCallback(async () => {
    const graph = {
      id: "root",
      layoutOptions: {
        "elk.algorithm": "layered",
        "elk.direction": "RIGHT",
        "elk.spacing.nodeNode": "65",
        "elk.layered.spacing.nodeNodeBetweenLayers": "120",
      },
      children: nodes.map((n) => {
        const colCount =
          n.type === "tableNode" ? ((n.data as any)?.entity?.columns?.length ?? 8) : 8;
        return {
          id: n.id,
          width: 340,
          height: Math.max(160, 100 + colCount * 26),
        };
      }),
      edges: edges.map((e) => ({
        id: e.id,
        sources: [e.source],
        targets: [e.target],
      })),
    };

    const laidOut = await elk.layout(graph);
    const posMap: Record<string, { x: number; y: number }> = {};
    const updated = nodes.map((n) => {
      const c = laidOut.children?.find((x) => x.id === n.id);
      const pos = { x: Math.round(c?.x ?? n.position.x), y: Math.round(c?.y ?? n.position.y) };
      posMap[n.id] = pos;
      return { ...n, position: pos };
    });
    setNodes(updated);
    if (!readOnly && onSaveLayout) {
      onSaveLayout(posMap);
    }
  }, [nodes, edges, setNodes, readOnly, onSaveLayout]);

  const handleNodeDragStop = useCallback(
    (_evt: any, node: Node) => {
      if (!readOnly && onSaveLayout) {
        onSaveLayout({ [node.id]: { x: Math.round(node.position.x), y: Math.round(node.position.y) } });
      }
    },
    [readOnly, onSaveLayout]
  );

  return (
    <div className="relative h-full w-full">
      {/* Inline SVG Defs for Erwin IE Crow's Foot Cardinality Markers */}
      <svg className="absolute h-0 w-0 pointer-events-none" aria-hidden="true">
        <defs>
          <marker
            id="crowsfoot-many"
            viewBox="0 0 18 18"
            refX="14"
            refY="9"
            markerWidth="14"
            markerHeight="14"
            orient="auto-start-reverse"
          >
            <path d="M 16 2 L 4 9 L 16 16 M 16 9 L 2 9 M 4 4 L 4 14" stroke="#38bdf8" strokeWidth="1.8" fill="none" />
          </marker>
          <marker
            id="crowsfoot-one"
            viewBox="0 0 14 14"
            refX="7"
            refY="7"
            markerWidth="12"
            markerHeight="12"
            orient="auto-start-reverse"
          >
            <path d="M 5 2 L 5 12 M 9 2 L 9 12 M 1 7 L 13 7" stroke="#38bdf8" strokeWidth="1.8" fill="none" />
          </marker>
        </defs>
      </svg>

      <ReactFlow
        onInit={(inst) => {
          rfRef.current = inst;
        }}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeDragStop={handleNodeDragStop}
        onNodeClick={(_, node) => {
          if (node.type === "tableNode" && onSelectEntity) {
            const ent = project.entities.find((e) => e.id === node.id) || null;
            onSelectEntity(ent);
          }
        }}
        onPaneClick={() => {
          if (onSelectEntity) onSelectEntity(null);
        }}
        fitView
        minZoom={0.18}
        maxZoom={1.6}
      >
        <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#1e293b" />
        <Controls position="bottom-left" />
        <MiniMap
          position="bottom-right"
          nodeColor={(n) => {
            if (n.type === "metricViewNode") return "#8b5cf6";
            const layer = (n.data as any)?.entity?.layer;
            if (layer === "BRONZE_RAW") return "#d97706";
            if (layer === "BRONZE" || layer === "BRONZE_HYDRATE") return "#ea580c";
            if (layer === "SILVER") return "#38bdf8";
            if (layer === "GOLD") return "#facc15";
            return "#64748b";
          }}
        />
      </ReactFlow>

      {/* Canvas Floating Toolbar: ELK Layout, Crow's Foot Toggle, Subject Areas & Ctrl+K Search */}
      <div className="pointer-events-auto absolute left-4 top-4 z-10 flex flex-wrap items-center gap-2 max-w-[calc(100%-2rem)]">
        <button
          onClick={handleAutoLayout}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/90 px-3 py-1.5 text-xs font-medium text-slate-200 shadow-lg backdrop-blur hover:border-indigo-500 hover:text-white transition"
        >
          <LayoutGrid className="h-3.5 w-3.5 text-indigo-400" />
          Auto-Layout (ELK)
        </button>

        <button
          onClick={() => setNotation((n) => (n === "crowsfoot" ? "arrow" : "crowsfoot"))}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/90 px-2.5 py-1.5 text-xs font-medium text-sky-200 shadow-lg backdrop-blur hover:border-sky-400 transition"
          title="Switch between Erwin Information Engineering (Crow's Foot) and standard arrows"
        >
          <Share2 className="h-3.5 w-3.5 text-sky-400" />
          {notation === "crowsfoot" ? "Crow's Foot (IE)" : "Arrows"}
        </button>

        {subjectAreas.length > 1 && (
          <div className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900/90 px-2 py-1 text-[11px] backdrop-blur">
            <FolderTree className="h-3.5 w-3.5 text-amber-400 shrink-0" />
            <select
              value={subjectAreaFilter}
              onChange={(e) => setSubjectAreaFilter(e.target.value)}
              className="bg-transparent text-xs text-slate-200 focus:outline-none"
              title="Filter by Erwin Subject Area"
            >
              <option value="ALL" className="bg-slate-900">
                All Subject Areas ({subjectAreas.length})
              </option>
              {subjectAreas.map((sa) => (
                <option key={sa} value={sa} className="bg-slate-900">
                  {sa}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Quick Search (Ctrl+K) */}
        <div className="relative flex items-center">
          <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-slate-400" />
          <input
            ref={searchInputRef}
            value={quickSearch}
            onChange={(e) => setQuickSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleJumpToFirstMatch()}
            placeholder="Find table/col (Ctrl+K)..."
            className="w-44 rounded-lg border border-slate-700 bg-slate-900/90 pl-8 pr-6 py-1.5 text-xs text-white placeholder-slate-500 shadow-lg backdrop-blur focus:border-emerald-400 focus:outline-none"
          />
          {quickSearch && (
            <button
              onClick={() => setQuickSearch("")}
              className="absolute right-2 text-slate-400 hover:text-white"
              title="Clear search"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>
        {quickSearch && (
          <button
            onClick={handleJumpToFirstMatch}
            className="rounded-lg bg-emerald-600/20 border border-emerald-400/40 px-2 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-600/30"
          >
            {searchMatches.size} hit{searchMatches.size === 1 ? "" : "s"} ↵
          </button>
        )}

        <div className="hidden xl:flex items-center gap-2.5 rounded-lg border border-slate-800 bg-slate-900/85 px-3 py-1.5 text-[11px] text-slate-300 backdrop-blur">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-amber-500" /> Bronze Raw
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-orange-500" /> Bronze
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-sky-400" /> Silver
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-yellow-400" /> Gold
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-violet-400" /> Metric View
          </span>
        </div>
      </div>

      {/* Column-Level Impact Analysis Active Banner */}
      {impactTrace && (
        <div className="pointer-events-auto absolute left-1/2 top-16 -translate-x-1/2 z-20 flex items-center gap-3 rounded-xl border border-amber-400/50 bg-slate-950/95 px-4 py-2 text-xs text-amber-100 shadow-2xl backdrop-blur">
          <GitBranch className="h-4 w-4 text-amber-400 shrink-0" />
          <div>
            <span className="font-bold text-amber-300">Impact Analysis:</span>{" "}
            <code className="rounded bg-amber-500/20 px-1.5 py-0.5 font-mono text-amber-200">
              {impactTrace.seedLabel}
            </code>{" "}
            touches <strong>{impactTrace.totalTables}</strong> table(s),{" "}
            <strong>{impactTrace.totalColumns}</strong> column(s)
            {impactTrace.impactedMvIds.size > 0
              ? ` & ${impactTrace.impactedMvIds.size} Metric View(s)`
              : ""}
            .
          </div>
          <button
            onClick={() => setImpactSeed(null)}
            className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-2 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/30"
          >
            <X className="h-3 w-3" /> Clear
          </button>
        </div>
      )}
    </div>
  );
}
