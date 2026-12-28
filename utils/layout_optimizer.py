"""
AutoPlant Intelligent Graph Topology & Layout Optimizer
=======================================================

Solves PlantUML / Graphviz's three core layout failures on large diagrams:
1. Feedback / return edges inverting topological ranks and scattering packages across the canvas.
2. Tall "vertical noodle" state machines and unbranched sub-flows with poor aspect ratios.
3. Unconstrained wide fan-outs, empty class/state compartments, and right-hand legends stretching width.

100% pure PlantUML (.puml) compatible — emits standard skinparam, direction, together {},
parallel region (||), and [norank] directives understood natively by PlantUML + Graphviz.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class LayoutPlan:
    routing: str = "ortho"          # "ortho" | "polyline" | "spline"
    direction: str = "tb"           # "tb" | "lr"
    nodesep: int = 42
    ranksep: int = 56
    compact: bool = True
    max_columns: int = 3
    norank_back_edges: bool = True
    legend_position: str = "bottom"


def detect_back_edges(
    nodes: List[str],
    edges: List[Tuple[str, str]],
    node_tier: Optional[Dict[str, int]] = None,
) -> Set[int]:
    """Identify edge indices that act as feedback cycles or upward cross-tier return links.

    Args:
        nodes: Ordered list of declared node aliases.
        edges: List of (source_alias, target_alias) pairs.
        node_tier: Optional mapping from node alias -> architectural tier index (0, 1, 2...).

    Returns:
        Set of indices into `edges` that should carry `[norank]` so they don't distort forward ranks.
    """
    adj: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
    in_deg: Dict[str, int] = {n: 0 for n in nodes}
    known: Set[str] = set(nodes)

    for idx, (u, v) in enumerate(edges):
        if not u or not v or u == v or u in ("[*]",) or v in ("[*]",):
            continue
        known.add(u)
        known.add(v)
        in_deg.setdefault(u, 0)
        in_deg.setdefault(v, 0)
        adj[u].append((v, idx))
        in_deg[v] = in_deg.get(v, 0) + 1

    # Order roots: tier-0 / in-degree-0 nodes first, then declaration order
    ordered_all = list(nodes) + [n for n in known if n not in set(nodes)]
    roots = sorted(
        ordered_all,
        key=lambda n: (
            0 if in_deg.get(n, 0) == 0 else 1,
            (node_tier or {}).get(n, 999),
            ordered_all.index(n),
        ),
    )

    back_edge_indices: Set[int] = set()
    state: Dict[str, int] = {}  # 0=unvisited, 1=visiting (on stack), 2=visited

    # Pre-check forward tier reachability if architectural package tiers exist
    tier_forward_pairs: Set[Tuple[int, int]] = set()
    if node_tier:
        for u, v in edges:
            tu = node_tier.get(u)
            tv = node_tier.get(v)
            if tu is not None and tv is not None and tu < tv:
                tier_forward_pairs.add((tu, tv))

    def _dfs(u: str) -> None:
        state[u] = 1
        for v, e_idx in adj.get(u, []):
            v_state = state.get(v, 0)
            if v_state == 1:
                # True cycle back to an active ancestor on the DFS stack
                back_edge_indices.add(e_idx)
            elif v_state == 0:
                # Check if this jumps strictly backwards across architectural package tiers
                if node_tier and u in node_tier and v in node_tier:
                    tu, tv = node_tier[u], node_tier[v]
                    if tu > tv and (tv, tu) in tier_forward_pairs:
                        back_edge_indices.add(e_idx)
                        continue
                _dfs(v)
            else:
                if node_tier and u in node_tier and v in node_tier:
                    tu, tv = node_tier[u], node_tier[v]
                    if tu > tv and (tv, tu) in tier_forward_pairs:
                        back_edge_indices.add(e_idx)
        state[u] = 2

    for r in roots:
        if state.get(r, 0) == 0:
            _dfs(r)

    return back_edge_indices


def compute_dag_depth_and_fanout(
    nodes: List[str],
    edges: List[Tuple[str, str]],
    ignored_indices: Set[int],
) -> Tuple[int, int]:
    """Return (longest_path_depth, max_out_degree) on the forward DAG."""
    adj: Dict[str, List[str]] = defaultdict(list)
    in_deg: Dict[str, int] = {n: 0 for n in nodes}
    for idx, (u, v) in enumerate(edges):
        if idx in ignored_indices or not u or not v or u == v or u == "[*]" or v == "[*]":
            continue
        adj[u].append(v)
        in_deg[v] = in_deg.get(v, 0) + 1
        in_deg.setdefault(u, 0)

    max_fanout = max((len(v_list) for v_list in adj.values()), default=0)

    q = deque([n for n, d in in_deg.items() if d == 0])
    dist: Dict[str, int] = {n: 1 for n in q}
    if not q and nodes:
        q.append(nodes[0])
        dist[nodes[0]] = 1

    max_depth = 1
    visited_guard = 0
    limit = max(len(in_deg) * 4, 32)
    while q and visited_guard < limit:
        visited_guard += 1
        u = q.popleft()
        du = dist.get(u, 1)
        if du > max_depth:
            max_depth = du
        for v in adj.get(u, []):
            nd = du + 1
            if nd > dist.get(v, 0):
                dist[v] = nd
                q.append(v)

    return max_depth, max_fanout


def resolve_layout_plan(model: Dict[str, Any], dtype: str) -> LayoutPlan:
    """Compute an optimal PlantUML layout plan for a structured knowledge model."""
    raw_cfg = model.get("layout")
    cfg = raw_cfg if isinstance(raw_cfg, dict) else {}

    req_routing = str(cfg.get("routing", "auto")).strip().lower()
    req_dir = str(cfg.get("direction", "auto")).strip().lower()
    compact = bool(cfg.get("compact", True))
    norank_back = bool(cfg.get("norank_back_edges", True))
    legend_pos = str(cfg.get("legend", "bottom")).strip().lower()
    if legend_pos not in ("bottom", "right", "left", "top"):
        legend_pos = "bottom"

    # Resolve routing mode
    if req_routing in ("ortho", "polyline", "spline"):
        routing = req_routing
    else:
        if dtype in ("component", "class", "state"):
            routing = "ortho"
        else:
            routing = "spline"

    # Resolve direction & spacing per diagram archetype
    if dtype == "component":
        packages = model.get("packages", [])
        standalone = model.get("standalone_components", [])
        conns = model.get("connections", [])
        nodes: List[str] = []
        node_tier: Dict[str, int] = {}
        for t_idx, pkg in enumerate(packages):
            for c in pkg.get("components", []):
                alias = c.get("alias") or c.get("name", "").replace(" ", "_")
                nodes.append(alias)
                node_tier[alias] = t_idx
            for db in pkg.get("databases", []):
                alias = db.get("alias") or db.get("name", "").replace(" ", "_")
                nodes.append(alias)
                node_tier[alias] = t_idx
            for iface in pkg.get("interfaces", []):
                alias = iface.get("alias") or iface.get("name", "").replace(" ", "_")
                nodes.append(alias)
                node_tier[alias] = t_idx
        for c in standalone:
            alias = c.get("alias") or c.get("name", "").replace(" ", "_")
            nodes.append(alias)

        edges = [(str(c.get("from", "")), str(c.get("to", ""))) for c in conns]
        back_idx = detect_back_edges(nodes, edges, node_tier) if norank_back else set()
        depth, fanout = compute_dag_depth_and_fanout(nodes, edges, back_idx)

        if req_dir in ("lr", "left_to_right", "horizontal"):
            direction = "lr"
        elif req_dir in ("tb", "top_to_bottom", "vertical"):
            direction = "tb"
        else:
            # Auto orientation: high fan-out hub topologies (e.g. RAG orchestrators) or
            # multi-stage pipelines read best left-to-right in a ~1.45:1 widescreen ratio.
            if (len(nodes) >= 6 and fanout >= 3) or (2 <= len(packages) <= 4 and depth >= 3):
                direction = "lr"
            else:
                direction = "tb"

        rich_edge_labels = sum(
            1 for c in conns if c.get("desc") and c.get("protocol")
        )
        if req_routing == "auto" and direction == "lr" and rich_edge_labels >= 3:
            routing = "polyline"

        default_nodesep = 46 if (direction == "lr" and rich_edge_labels >= 3) else (36 if direction == "lr" else 44)
        default_ranksep = 88 if (direction == "lr" and rich_edge_labels >= 3) else (64 if direction == "lr" else 56)
        nodesep = int(cfg.get("nodesep", default_nodesep))
        ranksep = int(cfg.get("ranksep", default_ranksep))
        max_cols = int(cfg.get("max_columns", 3))
        return LayoutPlan(
            routing=routing,
            direction=direction,
            nodesep=nodesep,
            ranksep=ranksep,
            compact=compact,
            max_columns=max(2, max_cols),
            norank_back_edges=norank_back,
            legend_position=legend_pos,
        )

    if dtype == "state":
        direction = "lr" if req_dir in ("lr", "left_to_right", "horizontal") else "tb"
        nodesep = int(cfg.get("nodesep", 38))
        ranksep = int(cfg.get("ranksep", 46))
        return LayoutPlan(
            routing=routing,
            direction=direction,
            nodesep=nodesep,
            ranksep=ranksep,
            compact=compact,
            max_columns=int(cfg.get("max_columns", 3)),
            norank_back_edges=norank_back,
            legend_position=legend_pos,
        )

    if dtype == "class":
        direction = "lr" if req_dir in ("lr", "left_to_right", "horizontal") else "tb"
        nodesep = int(cfg.get("nodesep", 38))
        ranksep = int(cfg.get("ranksep", 50))
        return LayoutPlan(
            routing=routing,
            direction=direction,
            nodesep=nodesep,
            ranksep=ranksep,
            compact=compact,
            max_columns=int(cfg.get("max_columns", 4)),
            norank_back_edges=norank_back,
            legend_position=legend_pos,
        )

    direction = "lr" if req_dir in ("lr", "left_to_right", "horizontal") else "tb"
    return LayoutPlan(
        routing=routing,
        direction=direction,
        nodesep=int(cfg.get("nodesep", 36)),
        ranksep=int(cfg.get("ranksep", 44)),
        compact=compact,
        max_columns=int(cfg.get("max_columns", 3)),
        norank_back_edges=norank_back,
        legend_position=legend_pos,
    )


def emit_layout_preamble(plan: LayoutPlan, dtype: str) -> List[str]:
    """Emit PlantUML layout directives corresponding to `plan`."""
    lines: List[str] = []
    if plan.direction == "lr" and dtype in ("component", "class", "state", "activity"):
        lines.append("left to right direction")

    if plan.routing == "ortho" and dtype in ("component", "class", "state", "activity"):
        lines.append("skinparam linetype ortho")
    elif plan.routing == "polyline" and dtype in ("component", "class", "state", "activity"):
        lines.append("skinparam linetype polyline")

    if dtype in ("component", "class", "state"):
        lines.append(f"skinparam nodesep {plan.nodesep}")
        lines.append(f"skinparam ranksep {plan.ranksep}")

    if plan.compact:
        if dtype == "state":
            lines.append("hide empty description")
        elif dtype == "class":
            lines.append("hide empty members")

    return lines


def build_intra_package_grid_hints(
    member_aliases: List[str],
    all_edges: List[Tuple[str, str]],
    max_columns: int,
    direction: str = "tb",
) -> List[str]:
    """Wrap large unlinked sibling node pools inside a package into a neat multi-row matrix."""
    if len(member_aliases) <= max_columns or max_columns < 2:
        return []

    member_set = set(member_aliases)
    # Only force a grid matrix if nodes inside this package don't already have their own internal flow graph
    internal_edges = [
        (u, v) for (u, v) in all_edges if u in member_set and v in member_set and u != v
    ]
    if len(internal_edges) >= max(2, len(member_aliases) // 3):
        return []

    hints: List[str] = []
    # In TB mode: rows run left->right (-right->), columns stack top->bottom (-down->).
    # In LR mode: Graphviz swaps rank/node axes, so together {} chunks keep subgroups tightly clustered.
    for start in range(0, len(member_aliases), max_columns):
        chunk = member_aliases[start : start + max_columns]
        if len(chunk) >= 2:
            if direction == "tb":
                for i in range(len(chunk) - 1):
                    hints.append(f"  {chunk[i]} -[hidden]right-> {chunk[i + 1]}")
            if start > 0:
                prev_anchor = member_aliases[start - max_columns]
                link_dir = "down" if direction == "tb" else "right"
                hints.append(f"  {prev_anchor} -[hidden]{link_dir}-> {chunk[0]}")
    return hints


_LEGACY_INLINE_BG_RE = re.compile(
    r"\[#(?:Crimson|LightGoldenRodYellow|Azure|Yellow|Red|FF0000|DC143C|FAFAD2)\]",
    re.IGNORECASE,
)
_LEGACY_INLINE_COLOR_RE = re.compile(
    r"<color[:\s]+(?:red|crimson|#ff0000|#dc143c)>",
    re.IGNORECASE,
)


def optimize_raw_puml_layout(
    puml_code: str,
    routing: str = "ortho",
    direction: str = "auto",
    category_hint: Optional[str] = None,
) -> str:
    """Non-destructively upgrade raw/handwritten PlantUML source (framed or frameless)
    with clean architectural layout directives.
    """
    if not puml_code or not puml_code.strip():
        return puml_code

    head = puml_code[:500].lower()
    cat = (category_hint or "").strip().lower()
    is_frameless = not bool(re.search(r"(?m)^\s*@start[a-zA-Z0-9_]+\b", puml_code))
    is_tree = (
        "@startwbs" in head
        or "@startmindmap" in head
        or cat in ("wbs", "mindmap")
        or (is_frameless and bool(re.search(r"(?m)^\s*\*+[_<>]?(?:\[#[^\]]+\])?\s+\S", puml_code)))
    )

    # Tree diagrams (@startwbs / @startmindmap or bare * trees): scrub harsh legacy inline styles
    if is_tree:
        cleaned = _LEGACY_INLINE_BG_RE.sub("", puml_code)
        cleaned = _LEGACY_INLINE_COLOR_RE.sub("<color:#1E40AF>", cleaned)
        cleaned = re.sub(
            r"<color[:\s]+(?:black|#000000|indigo|#4b0082)>(.*?)</color>",
            r"\1",
            cleaned,
            flags=re.IGNORECASE | re.DOTALL,
        )
        cleaned = re.sub(r"<size:2[2-9]>", "<size:15>", cleaned, flags=re.IGNORECASE)
        if cleaned == puml_code and cat == "mindmap" and direction == "lr" and "left to right direction" not in head:
            cleaned = "left to right direction\n" + cleaned
        return cleaned

    if not is_frameless and "@startuml" not in head:
        return puml_code

    # Detect sequence / timing / nwdiag where Graphviz linetype ortho does not apply
    is_seq = cat in ("sequences", "sequence") or any(
        re.search(rf"(?m)^\s*{kw}\b", puml_code)
        for kw in ("participant", "actor", "boundary", "control", "entity", "database")
    )
    if is_seq and "-->" in puml_code or (is_seq and "->" in puml_code):
        seq_lines = puml_code.splitlines()
        seq_inject: List[str] = []
        if not any("responseMessageBelowArrow" in ln for ln in seq_lines):
            seq_inject.append("skinparam responseMessageBelowArrow true")
        if not any("sequenceMessageAlign" in ln for ln in seq_lines):
            seq_inject.append("skinparam sequenceMessageAlign direction")
        if not seq_inject:
            return puml_code
        if is_frameless:
            return "\n".join([*seq_inject, "", *seq_lines])
        ins = 1
        for idx, ln in enumerate(seq_lines):
            st = ln.strip()
            if st.startswith("@startuml") or st.startswith("!include") or st.startswith("!pragma"):
                ins = idx + 1
        return "\n".join(seq_lines[:ins] + seq_inject + seq_lines[ins:])

    if any(tok in puml_code for tok in ("nwdiag {", "concise ", "robust ", "salt\n", "salt {")):
        return puml_code

    lines = puml_code.splitlines()
    has_linetype = any("skinparam linetype" in ln.lower() for ln in lines)
    has_direction = any(
        "left to right direction" in ln.lower() or "top to bottom direction" in ln.lower()
        for ln in lines
    )

    is_class = any(
        re.match(r"^\s*(?:abstract\s+)?(?:class|interface|enum)\s+", ln) for ln in lines
    )
    is_state = any(re.match(r"^\s*state\s+", ln) for ln in lines) or "[*] -->" in puml_code

    inject_lines: List[str] = []
    if direction == "lr" and not has_direction:
        inject_lines.append("left to right direction")
    elif direction == "tb" and has_direction:
        lines = [
            ln
            for ln in lines
            if "left to right direction" not in ln.lower()
            and "top to bottom direction" not in ln.lower()
        ]

    eff_routing = routing if routing in ("ortho", "polyline") else "ortho"
    if not has_linetype:
        inject_lines.append(f"skinparam linetype {eff_routing}")
        if not any("skinparam nodesep" in ln.lower() for ln in lines):
            inject_lines.append("skinparam nodesep 40")
        if not any("skinparam ranksep" in ln.lower() for ln in lines):
            inject_lines.append("skinparam ranksep 54")
    elif routing in ("ortho", "polyline"):
        lines = [
            re.sub(r"(?i)skinparam\s+linetype\s+\w+", f"skinparam linetype {routing}", ln)
            for ln in lines
        ]

    if is_class and not any("hide empty members" in ln.lower() for ln in lines):
        inject_lines.append("hide empty members")
    if is_state and not any("hide empty description" in ln.lower() for ln in lines):
        inject_lines.append("hide empty description")

    if is_frameless:
        if not inject_lines:
            return "\n".join(lines)
        # Insert after leading TITLE line if present, otherwise at top
        insert_at = 1 if (lines and lines[0].strip().lower().startswith("title ")) else 0
        lines = lines[:insert_at] + inject_lines + lines[insert_at:]
    else:
        insert_at = 1
        for idx, ln in enumerate(lines):
            stripped = ln.strip()
            if stripped.startswith("@startuml") or stripped.startswith("!include") or stripped.startswith("!pragma"):
                insert_at = idx + 1
        if inject_lines:
            lines = lines[:insert_at] + inject_lines + lines[insert_at:]

    result = "\n".join(lines)
    result = re.sub(r"(?m)^(\s*)legend\s+right\s*$", r"\1legend bottom", result)
    return result
