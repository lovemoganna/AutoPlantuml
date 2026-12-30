import json
import os
import re
import threading
import yaml
import tempfile
import subprocess
import shutil
import hashlib
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime

from config.settings import Settings
from utils.layout_optimizer import (
    LayoutPlan,
    build_intra_package_grid_hints,
    detect_back_edges,
    emit_layout_preamble,
    resolve_layout_plan,
)
from utils.logger import LogManager
from utils.plantuml_pipe import get_plantuml_pipe_pool
from utils.security_validator import SecurityValidator, SecurityError
from utils.theme_registry import BUILTIN_THEMES, ThemeRegistry

_MANIFEST_LOCK = threading.RLock()


def _atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    try:
        tmp_path.write_text(content, encoding=encoding)
        os.replace(str(tmp_path), str(target))
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


class DiagramLoopEngine:
    """DiagramLoop: PlantUML 通用知识表达复利系统引擎
    
    职责:
    1. 结构化知识模型 (Knowledge Model) 编排与语义转换
    2. 多主题切换 (Nord Light / Tech Slate / Classic Ivory)
    3. 公共图形组件与宏注入 (数据源、单位、版本元数据)
    4. 安全校验 (防网络投毒、防路径遍历逃逸) 与语法预检 (-checkonly)
    5. 本地高保真 SVG 渲染
    6. 知识资产版本记录与变更持久化 (assets/manifest.json)
    """

    SUPPORTED_THEMES = {t["id"]: t["rel_path"] for t in BUILTIN_THEMES}

    DARK_THEMES = {t["id"] for t in BUILTIN_THEMES if t.get("is_dark")}

    THEME_LABELS = {t["id"]: t["label"] for t in BUILTIN_THEMES}

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or Settings()
        self.logger = LogManager()
        self.security_validator = SecurityValidator(self.settings.BASE_DIR)
        self.theme_registry = ThemeRegistry(self.settings.BASE_DIR)
        self.assets_dir = self.settings.BASE_DIR / "assets"
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_file = self.assets_dir / "manifest.json"

    def compile_model_to_puml(self, model: Dict[str, Any], theme_override: Optional[str] = None) -> str:
        """将结构化知识模型编译为符合规范的 PlantUML 源代码（默认采用 templates/style.puml）"""
        m_id = model.get("id", "km_unnamed")
        title = model.get("title", "未命名模型")
        version = model.get("version", "1.0.0")
        dtype = str(model.get("diagram_type") or model.get("type") or "activity").lower()
        theme_key = str(theme_override or model.get("theme", "classic_ivory")).strip().lower()
        metadata = model.get("metadata", {})
        source = metadata.get("source", "未知源")
        unit = metadata.get("unit", "指标")
        updated_at = metadata.get("updated_at", datetime.now().strftime("%Y-%m-%d"))

        # 选择项目内相对主题路径（默认 templates/style.puml，支持 8 套内置主题与自定义主题）
        theme_rec = self.theme_registry.get_theme(theme_key)
        theme_rel_path = theme_rec.get("rel_path", self.SUPPORTED_THEMES["classic_ivory"])
        theme_abs_path = Path(theme_rel_path).as_posix()
        components_abs_path = "templates/components/common_macros.puml"

        lines: List[str] = []

        # 特殊非 UML 语法类型处理
        if dtype == "gantt":
            lines.append("@startgantt")
            lines.append(f'!include {theme_abs_path}')
            lines.append(f'title {title}')
            lines.extend(self._render_gantt_model(model, theme_rec=theme_rec))
            lines.append("@endgantt")
            return "\n".join(lines)
        elif dtype == "wbs":
            lines.append("@startwbs")
            lines.append(f'!include {theme_abs_path}')
            lines.append(f'title {title}')
            lines.extend(self._render_wbs_model(model))
            lines.append("@endwbs")
            return "\n".join(lines)
        elif dtype == "mindmap":
            lines.append("@startmindmap")
            lines.append(f'!include {theme_abs_path}')
            lines.append(f'title {title}')
            lines.extend(self._render_mindmap_model(model))
            lines.append("@endmindmap")
            return "\n".join(lines)
        elif dtype == "ebnf":
            lines.append("@startebnf")
            pal = theme_rec.get("palette", {})
            doc_bg = pal.get("canvas_bg", "#FFFFFF")
            box_bg = pal.get("card_bg", "#F8FAFC")
            line_col = pal.get("accent", "#2563EB")
            font_col = pal.get("fg", "#0F172A")
            title_col = pal.get("title_fg", font_col)
            lines.extend([
                "<style>",
                f"document {{ BackGroundColor {doc_bg} }}",
                f"ebnf {{ BackGroundColor {box_bg}; LineColor {line_col}; FontColor {font_col}; LineThickness 1.4 }}",
                f"title {{ FontColor {title_col}; FontSize 17; FontStyle bold }}",
                "</style>",
            ])
            lines.append(f'title {title}')
            lines.extend(self._render_ebnf_model(model))
            lines.append("@endebnf")
            return "\n".join(lines)
        elif dtype == "nwdiag":
            lines.append("@startnwdiag")
            lines.append(f'!include {theme_abs_path}')
            lines.append(f'title {title}')
            lines.extend(self._render_nwdiag_model(model, theme_key=theme_key, theme_rec=theme_rec))
            lines.append("@endnwdiag")
            return "\n".join(lines)
        elif dtype == "chart":
            lines.append("@startsalt")
            lines.append(f'!include {theme_abs_path}')
            lines.append(f'title {title}')
            lines.extend(self._render_chart_model(model))
            lines.append("@endsalt")
            return "\n".join(lines)

        # 标准 UML/扩展图表处理
        layout_plan = resolve_layout_plan(model, dtype)
        lines.append("@startuml")
        lines.append(f'!include {theme_abs_path}')
        lines.append(f'!include {components_abs_path}')
        preamble = emit_layout_preamble(layout_plan, dtype)
        if preamble:
            lines.extend(preamble)
        
        if dtype not in ["chart", "timing", "gantt", "nwdiag", "ebnf", "wbs", "mindmap"]:
            lines.append(f'title {title}')
            lines.append(f'$model_meta("{m_id}", "{version}", "{updated_at}")')
            if source and source != "未知源":
                lines.append(f'$citation("{source}", "{unit}")')
        else:
            lines.append(f'title {title}')

        lines.append("")

        # 依照图表形式生成 PlantUML 表达
        if dtype == "activity":
            lines.extend(self._render_activity_model(model))
        elif dtype == "sequence":
            lines.extend(self._render_sequence_model(model))
        elif dtype == "state":
            lines.extend(self._render_state_model(model, layout_plan))
        elif dtype == "component":
            lines.extend(self._render_component_model(model, layout_plan))
        elif dtype == "timing":
            lines.extend(self._render_timing_model(model, theme_key=theme_key, theme_rec=theme_rec))
        elif dtype == "class":
            lines.extend(self._render_class_model(model, layout_plan))
        else:
            raise ValueError(f"暂不支持的模型类型: {dtype}")

        lines.append("@enduml")
        return "\n".join(lines)

    def _render_activity_model(self, model: Dict[str, Any]) -> List[str]:
        """渲染活动/流程图（支持分支、说明、不确定节点保留）"""
        lines = ["start", ""]
        steps = model.get("steps", [])
        uncertainties = model.get("uncertainties", [])

        for step in steps:
            stype = step.get("type", "action")
            text = step.get("text", "")
            note = step.get("note")

            if stype == "action":
                lines.append(f':{text};')
                if note:
                    lines.append(f'note right: {note}')
            elif stype in ("decision", "condition"):
                condition = step.get("condition") or step.get("question") or "是否满足判定"
                yes_action = step.get("yes") or step.get("yes_action") or "继续流转"
                no_action = step.get("no") or step.get("no_action") or "终止或回退"
                lines.append(f'if ({condition}) then (yes)')
                lines.append(f'  :{yes_action};')
                lines.append('else (no)')
                lines.append(f'  :{no_action};')
                lines.append('endif')

        # 保留不确定性和已知约束 (不得发明不存在的关系)
        if uncertainties:
            lines.append("")
            lines.append("floating note right")
            lines.append("  <b>[知识模型约束与未定事项]</b>")
            for u in uncertainties:
                lines.append(f"  • {u}")
            lines.append("end note")

        lines.append("")
        lines.append("stop")
        return lines

    def _render_sequence_model(self, model: Dict[str, Any]) -> List[str]:
        """渲染时序图（支持角色、交互分支、异步流）"""
        lines = []
        participants = model.get("participants", [])
        for p in participants:
            ptype = p.get("type", "participant")
            pname = p.get("name")
            alias = p.get("alias", pname)
            lines.append(f'{ptype} "{pname}" as {alias}')

        lines.append("")
        messages = model.get("messages", [])
        for msg in messages:
            mtype = msg.get("type", "call")
            mfrom = msg.get("from")
            mto = msg.get("to")
            content = msg.get("content", "")
            note = msg.get("note")

            if mtype == "call":
                lines.append(f'"{mfrom}" -> "{mto}": {content}')
            elif mtype == "response":
                lines.append(f'"{mfrom}" --> "{mto}": {content}')
            elif mtype == "alt":
                lines.append(f'alt {msg.get("condition", "分支场景")}')
                for sub in msg.get("cases", []):
                    lines.append(f'  "{sub.get("from")}" -> "{sub.get("to")}": {sub.get("content")}')
                if else_cases := msg.get("else_cases", []):
                    lines.append(f'else {msg.get("else_condition", "异常或其他")}')
                    for sub in else_cases:
                        lines.append(f'  "{sub.get("from")}" -> "{sub.get("to")}": {sub.get("content")}')
                lines.append('end')

            if note:
                lines.append(f'note right of "{mto}": {note}')

        return lines

    def _render_chart_model(self, model: Dict[str, Any]) -> List[str]:
        """渲染统计/度量图 (采用 Salt / Matrix 结构，严格保证数据源与单位真实性)"""
        m_id = model.get("id", "km_unnamed")
        version = model.get("version", "1.0.0")
        metadata = model.get("metadata", {})
        source = metadata.get("source", "未知源")
        unit = metadata.get("unit", "指标")

        lines = []
        metrics_table = model.get("metrics_table", {})
        headers = metrics_table.get("headers", ["指标维度", "旧方案", "DiagramLoop", "复利提升"])
        rows = metrics_table.get("rows", [])
        chart_note = model.get("chart_note", "")

        lines.append('{')
        lines.append(f'  "知识资产 ID: {m_id}  ·  版本: v{version}  ·  计量单位: {unit}"')
        lines.append('  .')
        lines.append('  {#')
        lines.append('    ' + ' | '.join([f'<b>{h}</b>' for h in headers]))

        for row in rows:
            lines.append('    ' + ' | '.join([str(c) for c in row]))

        lines.append('  }')
        lines.append('  .')
        if source:
            lines.append(f'  "数据基准来源: {source}"')
        if chart_note:
            lines.append(f'  "评估备注: {chart_note}"')
        lines.append('}')

        return lines

    def _render_state_model(
        self, model: Dict[str, Any], plan: Optional[LayoutPlan] = None
    ) -> List[str]:
        """渲染复合与并发高级状态机模型（含并发泳道自平衡、子流紧凑横排与回边解耦）"""
        plan = plan or resolve_layout_plan(model, "state")
        lines = []
        declared = model.get("declared_states", [])
        transitions = model.get("transitions", [])

        # Identify pure terminal outcome states (only outgoing transition is to [*])
        out_targets: Dict[str, List[str]] = {}
        for t in transitions:
            tf = str(t.get("from", ""))
            tt = str(t.get("to", ""))
            if tf:
                out_targets.setdefault(tf, []).append(tt)

        terminal_aliases: List[str] = []
        for ds in declared:
            alias = ds.get("alias")
            lines.append(f'state "{ds.get("name")}" as {alias}')
            outs = out_targets.get(str(alias), [])
            if outs and all(o == "[*]" for o in outs):
                terminal_aliases.append(str(alias))

        if plan.compact and plan.direction == "tb" and len(terminal_aliases) >= 2:
            for i in range(len(terminal_aliases) - 1):
                lines.append(f"{terminal_aliases[i]} -[hidden]right-> {terminal_aliases[i + 1]}")

        initial = model.get("initial", "初始待命")
        lines.append(f"[*] --> {initial}")
        lines.append("")

        composite_states = model.get("composite_states", [])
        composite_aliases: List[str] = []
        for cs in composite_states:
            s_name = cs.get("name")
            alias = cs.get("alias", s_name.replace(" ", "_"))
            composite_aliases.append(str(alias))
            lines.append(f'state "{s_name}" as {alias} {{')

            # 支持正交/并发子区域 (智能采用 || 横向并行泳道防止超长面条图)
            regions = cs.get("regions", [])
            if regions:
                sep_token = "  ||" if (plan.compact and plan.direction == "tb" and len(regions) <= 3) else "  --"
                for idx, reg in enumerate(regions):
                    if idx > 0:
                        lines.append(sep_token)
                    reg_init = reg.get("initial")
                    if reg_init:
                        lines.append(f"  [*] --> {reg_init}")
                    for st in reg.get("states", []):
                        lines.append(f"  {st}")
                    for tr in reg.get("transitions", []):
                        lines.append(f'  {tr.get("from")} --> {tr.get("to")}: {tr.get("event")}')
            else:
                sub_init = cs.get("initial")
                sub_trs = cs.get("transitions", [])
                # Check if sub-flow is a compact linear pipeline (2-4 steps, no branching)
                src_counts: Dict[str, int] = {}
                for str_item in sub_trs:
                    sf = str(str_item.get("from", ""))
                    src_counts[sf] = src_counts.get(sf, 0) + 1
                is_linear_subflow = (
                    plan.compact
                    and plan.direction == "tb"
                    and 1 <= len(sub_trs) <= 4
                    and all(c == 1 for c in src_counts.values())
                    and all(len(str(t.get("event") or "")) <= 4 for t in sub_trs)
                )
                sub_arrow = "-right->" if is_linear_subflow else "-->"
                if sub_init:
                    init_arrow = "-right->" if is_linear_subflow else "-->"
                    lines.append(f"  [*] {init_arrow} {sub_init}")
                for sub_tr in sub_trs:
                    lines.append(f'  {sub_tr.get("from")} {sub_arrow} {sub_tr.get("to")}: {sub_tr.get("event")}')

            lines.append("}")
            lines.append("")

        ordered_nodes = [str(initial)] + composite_aliases + [
            str(ds.get("alias")) for ds in declared if ds.get("alias") and str(ds.get("alias")) != str(initial)
        ]
        raw_edges = [(str(t.get("from", "")), str(t.get("to", ""))) for t in transitions]
        back_edges = detect_back_edges(ordered_nodes, raw_edges) if plan.norank_back_edges else set()

        for idx, t in enumerate(transitions):
            t_from = t.get("from")
            t_to = t.get("to")
            event = t.get("event", "")
            guard = t.get("guard")
            label = f"[{guard}] {event}" if guard else event
            arrow = "-[norank,dashed]->" if idx in back_edges else "-->"
            lines.append(f"{t_from} {arrow} {t_to}: {label}" if label else f"{t_from} {arrow} {t_to}")

        uncertainties = model.get("uncertainties", [])
        if uncertainties:
            lines.append("")
            lines.append(f"legend {plan.legend_position}")
            lines.append("  <b>[状态机未定边界与约束]</b>")
            for u in uncertainties:
                lines.append(f"  • {u}")
            lines.append("endlegend")

        return lines

    def _render_component_model(
        self, model: Dict[str, Any], plan: Optional[LayoutPlan] = None
    ) -> List[str]:
        """渲染零信任架构、组件与系统拓扑图（含拓扑分层、网格折行与返回边解耦）"""
        plan = plan or resolve_layout_plan(model, "component")
        lines = []
        packages = model.get("packages", [])
        connections = model.get("connections", [])
        raw_edges = [(str(c.get("from", "")), str(c.get("to", ""))) for c in connections]

        ordered_nodes: List[str] = []
        node_tier: Dict[str, int] = {}

        for tier_idx, pkg in enumerate(packages):
            pname = pkg.get("name")
            palias = pkg.get("alias", pname.replace(" ", "_"))
            stereo = f" <<{pkg.get('stereotype')}>>" if pkg.get("stereotype") else ""
            lines.append(f'package "{pname}" as {palias}{stereo} {{')
            pkg_members: List[str] = []
            for comp in pkg.get("components", []):
                cname = comp.get("name")
                calias = comp.get("alias", cname.replace(" ", "_"))
                pkg_members.append(str(calias))
                ordered_nodes.append(str(calias))
                node_tier[str(calias)] = tier_idx
                cstereo = f" <<{comp.get('stereotype')}>>" if comp.get("stereotype") else ""
                ctype = comp.get("type", "component")
                if ctype == "database":
                    lines.append(f'  database "{cname}" as {calias}{cstereo}')
                elif ctype == "queue":
                    lines.append(f'  queue "{cname}" as {calias}{cstereo}')
                elif ctype == "cloud":
                    lines.append(f'  cloud "{cname}" as {calias}{cstereo}')
                elif ctype == "node":
                    lines.append(f'  node "{cname}" as {calias}{cstereo}')
                else:
                    lines.append(f'  [{cname}] as {calias}{cstereo}')
            for db in pkg.get("databases", []):
                db_alias = db.get("alias", db.get("name").replace(" ", "_"))
                pkg_members.append(str(db_alias))
                ordered_nodes.append(str(db_alias))
                node_tier[str(db_alias)] = tier_idx
                lines.append(f'  database "{db.get("name")}" as {db_alias}')
            for iface in pkg.get("interfaces", []):
                if_alias = iface.get("alias", iface.get("name").replace(" ", "_"))
                pkg_members.append(str(if_alias))
                ordered_nodes.append(str(if_alias))
                node_tier[str(if_alias)] = tier_idx
                lines.append(f'  () "{iface.get("name")}" as {if_alias}')

            if plan.compact:
                grid_hints = build_intra_package_grid_hints(
                    pkg_members, raw_edges, plan.max_columns, plan.direction
                )
                lines.extend(grid_hints)

            lines.append("}")
            lines.append("")

        for comp in model.get("standalone_components", []):
            ctype = comp.get("type", "component")
            cstereo = f" <<{comp.get('stereotype')}>>" if comp.get("stereotype") else ""
            calias = comp.get("alias", comp.get("name").replace(" ", "_"))
            ordered_nodes.append(str(calias))
            if ctype == "cloud":
                lines.append(f'cloud "{comp.get("name")}" as {calias}{cstereo}')
            elif ctype == "node":
                lines.append(f'node "{comp.get("name")}" as {calias}{cstereo}')
            elif ctype == "actor":
                lines.append(f'actor "{comp.get("name")}" as {calias}')
            else:
                lines.append(f'[{comp.get("name")}] as {calias}{cstereo}')

        lines.append("")
        back_edges = (
            detect_back_edges(ordered_nodes, raw_edges, node_tier)
            if plan.norank_back_edges
            else set()
        )
        for idx, conn in enumerate(connections):
            cfrom = conn.get("from")
            cto = conn.get("to")
            desc = conn.get("desc", "")
            raw_proto = conn.get("protocol")
            if desc and raw_proto:
                label_expr = f"{desc}\\n<size:10><color:$META_INK>[{raw_proto}]</color></size>"
            elif raw_proto:
                label_expr = f"<size:10><color:$META_INK>[{raw_proto}]</color></size>"
            else:
                label_expr = desc
            arrow = "-[norank,dashed]->" if idx in back_edges else "-->"
            lines.append(f'{cfrom} {arrow} {cto} : {label_expr}' if label_expr else f'{cfrom} {arrow} {cto}')

        uncertainties = model.get("uncertainties", [])
        if uncertainties:
            lines.append("")
            lines.append(f"legend {plan.legend_position}")
            lines.append("  <b>[零信任架构约束与未定事项]</b>")
            for u in uncertainties:
                lines.append(f"  • {u}")
            lines.append("endlegend")

        return lines

    def _render_gantt_model(
        self, model: Dict[str, Any], theme_rec: Optional[Dict[str, Any]] = None
    ) -> List[str]:
        """渲染高保真项目路线图甘特图"""
        from utils.svg_beautifier import _mix_hex, _rel_lum

        is_dark = bool((theme_rec or {}).get("is_dark"))
        canvas_bg = str((theme_rec or {}).get("palette", {}).get("canvas_bg") or "#0D1117")
        lines = []
        scale = model.get("scale", "daily")
        lines.append(f"projectscale {scale}")

        start_date = model.get("start_date")
        if start_date:
            lines.append(f"Project starts {start_date}")

        lines.append("")
        tasks = model.get("tasks", [])
        for t in tasks:
            tname = t.get("name")
            duration = t.get("duration", "5 days")
            color = t.get("color")
            if is_dark and isinstance(color, str) and re.match(r"^#[0-9a-fA-F]{6}$", color.strip()):
                if _rel_lum(color.strip()) > 0.18:
                    color = _mix_hex(canvas_bg, color.strip(), 0.34)
            starts = t.get("starts")
            progress = t.get("progress")

            line = f'[{tname}] lasts {duration}'
            if color:
                line += f' and is colored in {color}'
            lines.append(line)

            if starts:
                lines.append(f'[{tname}] starts at [{starts}]\'s end')
            if progress is not None:
                lines.append(f'[{tname}] is {progress}% completed')

        milestones = model.get("milestones", [])
        for m in milestones:
            mname = m.get("name")
            after_task = m.get("after")
            lines.append(f'[{mname}] happens at [{after_task}]\'s end')

        uncertainties = model.get("uncertainties", [])
        if uncertainties:
            lines.append("")
            lines.append("note bottom")
            lines.append("  <b>[项目里程碑交付窗口与不确定项]</b>")
            for u in uncertainties:
                lines.append(f"  • {u}")
            lines.append("end note")

        return lines

    def _render_timing_model(
        self,
        model: Dict[str, Any],
        theme_key: Optional[str] = None,
        theme_rec: Optional[Dict[str, Any]] = None,
    ) -> List[str]:
        """渲染微秒级时序状态波形图"""
        lines = []
        signals = model.get("signals", [])
        for sig in signals:
            stype = sig.get("type", "robust")
            sname = sig.get("name")
            alias = sig.get("alias", sname.replace(" ", "_"))
            if stype == "clock":
                period = sig.get("period", 50)
                lines.append(f'clock "{sname}" as {alias} with period {period}')
            else:
                lines.append(f'{stype} "{sname}" as {alias}')

        lines.append("")
        timeline = model.get("timeline", [])
        for pt in timeline:
            t_val = pt.get("at")
            lines.append(f'@{t_val}')
            for event in pt.get("events", []):
                target = event.get("target")
                state = event.get("state")
                lines.append(f'{target} is {state}')

        # 高亮时间区间与说明
        highlights = model.get("highlights", [])
        theme_lower = str(theme_key or model.get("theme", "")).lower()
        is_dark = bool(theme_rec.get("is_dark")) if theme_rec else (theme_lower in self.DARK_THEMES)
        hl_color = "#2E2418" if theme_lower == "amethyst_dark" else ("#3B2F13" if is_dark else "#FEF3C7")
        for h in highlights:
            lines.append(f'highlight {h.get("from")} to {h.get("to")} {hl_color} : {h.get("label")}')

        caption = model.get("caption")
        if caption:
            lines.append(f'caption {caption}')

        return lines

    def _render_class_model(
        self, model: Dict[str, Any], plan: Optional[LayoutPlan] = None
    ) -> List[str]:
        """渲染 DDD 领域实体、值对象、聚合根与不变量模型（含包内网格折行、空成员折叠与层级对齐）"""
        plan = plan or resolve_layout_plan(model, "class")
        lines = []
        packages = model.get("packages", [])
        relations = model.get("relations", [])
        raw_edges = [(str(r.get("from", "")), str(r.get("to", ""))) for r in relations]
        ordered_nodes: List[str] = []

        for pkg in packages:
            pname = pkg.get("name")
            palias = pkg.get("alias", pname.replace(" ", "_"))
            lines.append(f'package "{pname}" as {palias} {{')
            pkg_members: List[str] = []

            for item in pkg.get("elements", []):
                kind = item.get("kind", "class")
                name = item.get("name")
                alias = item.get("alias", name.replace(" ", "_"))
                pkg_members.append(str(alias))
                ordered_nodes.append(str(alias))
                stereotype = f' <<{item.get("stereotype")}>>' if item.get("stereotype") else ""
                
                lines.append(f'  {kind} "{name}" as {alias}{stereotype} {{')
                for attr in item.get("attributes", []):
                    lines.append(f'    {attr}')
                for meth in item.get("methods", []):
                    lines.append(f'    {meth}')
                lines.append('  }')

            if plan.compact:
                grid_hints = build_intra_package_grid_hints(
                    pkg_members, raw_edges, plan.max_columns, plan.direction
                )
                lines.extend(grid_hints)

            lines.append('}')
            lines.append('')

        back_edges = detect_back_edges(ordered_nodes, raw_edges) if plan.norank_back_edges else set()
        out_degree: Dict[str, int] = {}
        for idx, rel in enumerate(relations):
            r_from = str(rel.get("from", ""))
            r_to = str(rel.get("to", ""))
            r_type = str(rel.get("type", "-->")).strip()
            out_degree[r_from] = out_degree.get(r_from, 0) + 1
            if idx in back_edges and r_type == "-->":
                r_type = "-[norank,dashed]->"
            elif idx in back_edges and r_type == "..>":
                r_type = ".[norank].>"
            label = rel.get("label", "")
            lbl_part = f' : {label}' if label else ''
            lines.append(f'{r_from} {r_type} {r_to}{lbl_part}')

        invariants = model.get("invariants", [])
        if invariants:
            target = model.get("invariants_target")
            if target:
                # If target has high downward fan-out (>=3 children), attach note to the right so it doesn't collide with child edges
                note_side = "right" if (plan.direction == "tb" and out_degree.get(str(target), 0) >= 3) else "bottom"
                target_str = f" {note_side} of {target}"
            else:
                target_str = " bottom"
            lines.append("")
            lines.append(f"note{target_str}")
            lines.append("  <b>[领域约束与不变量 (Invariants)]</b>")
            for inv in invariants:
                lines.append(f"  • {inv}")
            lines.append("end note")

        uncertainties = model.get("uncertainties", [])
        if uncertainties:
            lines.append("")
            lines.append(f"legend {plan.legend_position}")
            lines.append("  <b>[领域建模未决与演进边界]</b>")
            for u in uncertainties:
                lines.append(f"  • {u}")
            lines.append("endlegend")

        return lines

    def _render_nwdiag_model(
        self,
        model: Dict[str, Any],
        theme_key: Optional[str] = None,
        theme_rec: Optional[Dict[str, Any]] = None,
    ) -> List[str]:
        """渲染零信任网络拓扑与网段微隔离图"""
        lines = ["nwdiag {"]
        networks = model.get("networks", [])
        theme_lower = str(theme_key or model.get("theme", "")).lower()
        nw_bg_map = {
            "tech_slate": "#1A283B",
            "amethyst_dark": "#241F3D",
            "tokyo_night": "#24283B",
            "linear_indigo": "#EEF2FF",
            "emerald_mint": "#ECFDF5",
            "vermilion_paper": "#F3EFE6",
            "classic_ivory": "#F1EEE6",
        }
        pal_hl = (theme_rec or {}).get("palette", {}).get("highlight_bg")
        net_bg = nw_bg_map.get(theme_lower, pal_hl or "#EFF6FF")
        for net in networks:
            name = net.get("name")
            addr = net.get("address")
            lines.append(f'  network {name} {{')
            if addr:
                lines.append(f'    address = "{addr}"')
            lines.append(f'    color = "{net_bg}"')
            
            nodes = net.get("nodes", [])
            for node in nodes:
                n_name = node.get("name")
                n_addr = node.get("address")
                n_shape = node.get("shape")
                n_desc = node.get("description")
                attrs = []
                if n_addr:
                    attrs.append(f'address = "{n_addr}"')
                if n_shape:
                    attrs.append(f'shape = "{n_shape}"')
                if n_desc:
                    attrs.append(f'description = "{n_desc}"')
                attr_str = f' [{", ".join(attrs)}]' if attrs else ''
                lines.append(f'    {n_name}{attr_str}')
            lines.append('  }')
        lines.append("}")
        return lines

    def _render_ebnf_model(self, model: Dict[str, Any]) -> List[str]:
        """渲染形式化文法规约与铁路语法图"""
        lines = []
        rules = model.get("rules", [])
        for rule in rules:
            lines.append(rule)
        return lines

    def _render_wbs_model(self, model: Dict[str, Any]) -> List[str]:
        """渲染工作分解结构 (WBS) 与成本分解树"""
        lines = []
        root = model.get("root", "WBS 项目分解")
        lines.append(f'* {root}')
        nodes = model.get("nodes", [])
        for node in nodes:
            level = node.get("level", 2)
            prefix = "*" * level
            text = node.get("text", "")
            lines.append(f'{prefix} {text}')
        return lines

    def _render_mindmap_model(self, model: Dict[str, Any]) -> List[str]:
        """渲染自适应认知体系架构脑图"""
        lines = []
        root = model.get("root", "核心脑图")
        lines.append(f'* {root}')
        nodes = model.get("nodes", [])
        for node in nodes:
            level = node.get("level", 2)
            side = node.get("side", "+")
            text = node.get("text", "")
            prefix = side * level if side in ["+", "-"] else "*" * level
            lines.append(f'{prefix} {text}')
        return lines

    def _compute_model_fingerprint(
        self, raw_model_bytes: bytes, include_dual: bool, theme_override: Optional[str] = None
    ) -> str:
        h = hashlib.sha256()
        h.update(raw_model_bytes)
        h.update(f"|dual={int(include_dual)}|override={theme_override or ''}|v=beautify4_theme2|".encode("utf-8"))
        tracked_files = [
            *self.theme_registry.get_theme_map().values(),
            "templates/components/common_macros.puml",
            "utils/svg_beautifier.py",
            "utils/layout_optimizer.py",
        ]
        for rel_p in tracked_files:
            tp = self.settings.BASE_DIR / rel_p
            if tp.exists():
                st = tp.stat()
                h.update(f"{rel_p}:{st.st_mtime_ns}:{st.st_size}|".encode("utf-8"))
        return h.hexdigest()[:24]

    @staticmethod
    def extract_puml_meta(raw_puml: str, fallback_id: str) -> Dict[str, str]:
        """Extract theme, title, and diagram_type from a native PlantUML model source."""
        text = raw_puml or ""
        theme_id = "classic_ivory"
        m_inc = re.search(
            r"(?mi)^\s*!include\s+[^\r\n]*templates/(style\.puml|themes/(?:custom/)?([a-zA-Z0-9_-]+)\.puml)\b",
            text,
        )
        if m_inc:
            if m_inc.group(1).lower() == "style.puml":
                theme_id = "classic_ivory"
            elif m_inc.group(2):
                theme_id = m_inc.group(2).strip().lower()

        title = fallback_id
        m_title = re.search(r"(?mi)^\s*title\s+(.+?)\s*$", text)
        if m_title:
            cleaned = re.sub(r"<[^>]+>", "", m_title.group(1)).strip().strip("\"'")
            if cleaned:
                title = cleaned
        else:
            m_root = re.search(r"(?m)^\s*\*(?:\[[^\]]*\])?\s+(.+?)\s*$", text)
            if m_root:
                cleaned = re.sub(r"<[^>]+>", "", m_root.group(1)).strip().strip("\"'")
                if cleaned:
                    title = cleaned

        low = text.lower()
        if "@startwbs" in low:
            dtype = "wbs"
        elif "@startmindmap" in low:
            dtype = "mindmap"
        elif "@startgantt" in low:
            dtype = "gantt"
        elif "@startebnf" in low:
            dtype = "ebnf"
        elif "@startnwdiag" in low or re.search(r"(?m)^\s*nwdiag\s*\{", low):
            dtype = "nwdiag"
        elif "@startsalt" in low or re.search(r"(?m)^\s*salt\b", low):
            dtype = "chart"
        elif "@startjson" in low or re.search(r"(?m)^\s*json\s+\w+", low):
            dtype = "json"
        elif re.search(r"(?m)^\s*(?:clock|robust|concise)\s+", low):
            dtype = "timing"
        elif re.search(r"(?m)^\s*(?:class|interface|enum|abstract)\s+", low):
            dtype = "class"
        elif re.search(r"(?m)^\s*state\s+|^\s*\[\*\]\s*--?>", low):
            dtype = "state"
        elif re.search(r"(?m)^\s*start\s*$|^\s*:[^;\n]+;", text):
            dtype = "activity"
        elif re.search(r"(?m)^\s*(?:participant|actor|boundary|control|entity)\b|->|-->", text):
            dtype = "sequence"
        else:
            dtype = "component"

        return {"theme": theme_id, "title": title, "diagram_type": dtype}

    def process_puml_model_file(
        self,
        puml_file: Path,
        output_dir: Path,
        model_id: Optional[str] = None,
        include_dual: bool = False,
        use_cache: bool = False,
        theme_override: Optional[str] = None,
        puml_authoritative: bool = False,
        source_model_rel: Optional[str] = None,
    ) -> Dict[str, Any]:
        """直接编译与渲染纯 PlantUML 知识模型（无需 YAML 文件），或保存用户在 PlantUML 标签页的权威编辑"""
        from utils.plantuml_pipe import compile_native_puml_with_theme

        raw_bytes = puml_file.read_bytes()
        raw_puml = raw_bytes.decode("utf-8")
        m_id = model_id or puml_file.stem
        meta = self.extract_puml_meta(raw_puml, m_id)

        clean_override = (
            theme_override.strip().lower()
            if theme_override and theme_override.strip().lower() not in ("", "auto")
            else None
        )
        native_theme = meta["theme"]
        effective_theme = clean_override or native_theme
        title = meta["title"]
        dtype = meta["diagram_type"]
        fingerprint = self._compute_model_fingerprint(raw_bytes, include_dual, clean_override)

        target_output_dir = output_dir.resolve()
        target_output_dir.mkdir(parents=True, exist_ok=True)
        svg_target = target_output_dir / f"{m_id}.svg"

        if use_cache and svg_target.exists():
            with _MANIFEST_LOCK:
                existing_rec = self._read_manifest_unlocked().get(m_id, {})
            dual_ok = True
            if include_dual:
                themes_dir = (self.settings.OUTPUT_DIR / "models" / "themes").resolve()
                dual_ok = (themes_dir / f"{m_id}.nord_light.svg").exists() and (themes_dir / f"{m_id}.tech_slate.svg").exists()
            if existing_rec.get("content_hash") == fingerprint and dual_ok:
                cached_copy = dict(existing_rec)
                cached_copy["cached"] = True
                return cached_copy

        compiled_primary = compile_native_puml_with_theme(raw_puml, "models", effective_theme)
        is_safe, sec_msg = self.security_validator.validate_puml_security(compiled_primary, puml_file)
        if not is_safe:
            raise SecurityError(sec_msg)

        # Ensure data/models/puml/<id>.puml stays synced for standalone JVM builder parity
        canonical_puml_dir = (self.settings.DATA_DIR / "models" / "puml").resolve()
        canonical_puml_dir.mkdir(parents=True, exist_ok=True)
        canonical_puml = canonical_puml_dir / f"{m_id}.puml"
        if not clean_override and puml_file.resolve() != canonical_puml:
            _atomic_write_text(canonical_puml, compile_native_puml_with_theme(raw_puml, "models", native_theme))

        pool = get_plantuml_pipe_pool(Path(self.settings.PLANTUML_JAR), self.settings.BASE_DIR)
        ok_svg, svg_content, diag_msg = pool.render_svg(compiled_primary, include_dir=self.settings.BASE_DIR)
        if not ok_svg:
            return {
                "id": m_id,
                "title": title,
                "type": dtype,
                "theme": effective_theme,
                "syntax_valid": False,
                "render_valid": False,
                "error": diag_msg,
            }
        _atomic_write_text(svg_target, svg_content)

        dual_info: Optional[Dict[str, Any]] = None
        if include_dual:
            dual_info = self.render_dual_theme_puml_variants(raw_puml, m_id, ["nord_light", "tech_slate"])

        file_size_kb = f"{svg_target.stat().st_size / 1024:.1f} KB"
        base_dir_resolved = self.settings.BASE_DIR.resolve()
        rel_puml = puml_file.resolve().relative_to(base_dir_resolved).as_posix()
        asset_record: Dict[str, Any] = {
            "id": m_id,
            "title": title,
            "version": "1.0.0",
            "diagram_type": dtype,
            "theme": native_theme,
            "source_kind": "yaml_puml_override" if source_model_rel else "puml",
            "puml_authoritative": True if (puml_authoritative or not source_model_rel) else False,
            "source_model": source_model_rel or rel_puml,
            "puml_file": rel_puml,
            "svg_file": svg_target.resolve().relative_to(base_dir_resolved).as_posix(),
            "size": file_size_kb,
            "content_hash": fingerprint,
            "metadata": {"source": rel_puml, "unit": "PlantUML 模型"},
            "syntax_valid": True,
            "render_valid": True,
            "updated_at": datetime.now().isoformat(),
        }
        if dual_info and "variants" in dual_info:
            asset_record["dual_themes"] = {k: v["svg_file"] for k, v in dual_info["variants"].items()}
        self._record_asset(asset_record)
        if dual_info is not None:
            asset_record["_dual_info"] = dual_info
        return asset_record

    def render_dual_theme_puml_variants(
        self, raw_puml: str, m_id: str, themes: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """为纯 PlantUML 模型生成浅色/深色对比变体"""
        from utils.plantuml_pipe import compile_native_puml_with_theme

        target_themes = themes or ["nord_light", "tech_slate"]
        puml_themes_dir = (self.settings.DATA_DIR / "models" / "puml" / "themes").resolve()
        svg_themes_dir = (self.settings.OUTPUT_DIR / "models" / "themes").resolve()
        puml_themes_dir.mkdir(parents=True, exist_ok=True)
        svg_themes_dir.mkdir(parents=True, exist_ok=True)
        pool = get_plantuml_pipe_pool(Path(self.settings.PLANTUML_JAR), self.settings.BASE_DIR)
        base_dir_resolved = self.settings.BASE_DIR.resolve()
        variants: Dict[str, Dict[str, Any]] = {}

        for th in target_themes:
            puml_code = compile_native_puml_with_theme(raw_puml, "models", th)
            is_safe, sec_msg = self.security_validator.validate_puml_security(puml_code)
            if not is_safe:
                raise SecurityError(sec_msg)
            puml_path = puml_themes_dir / f"{m_id}.{th}.puml"
            _atomic_write_text(puml_path, puml_code)
            svg_path = svg_themes_dir / f"{m_id}.{th}.svg"
            ok_svg, svg_content, diag_msg = pool.render_svg(puml_code, include_dir=self.settings.BASE_DIR)
            if not ok_svg:
                raise ValueError(f"[{th}] 语法或渲染错误: {diag_msg}")
            _atomic_write_text(svg_path, svg_content)
            variants[th] = {
                "theme": th,
                "puml_file": puml_path.relative_to(base_dir_resolved).as_posix(),
                "svg_file": svg_path.relative_to(base_dir_resolved).as_posix(),
                "size": f"{svg_path.stat().st_size / 1024:.1f} KB",
            }

        with _MANIFEST_LOCK:
            manifest = self._read_manifest_unlocked()
            if m_id in manifest:
                manifest[m_id]["dual_themes"] = {k: v["svg_file"] for k, v in variants.items()}
                _atomic_write_text(self.manifest_file, json.dumps(manifest, ensure_ascii=False, indent=2))
        return {"id": m_id, "variants": variants}

    def process_model_file(
        self,
        model_file: Path,
        output_dir: Path,
        puml_dir: Optional[Path] = None,
        skip_syntax_check: bool = False,
        include_dual: bool = False,
        use_cache: bool = False,
        theme_override: Optional[str] = None,
        reset_puml_authoritative: bool = False,
    ) -> Dict[str, Any]:
        """完整执行：加载模型 -> 安全校验 -> 源码落盘(data) -> 语法检查 -> 渲染SVG(output) -> 资产持久化"""
        self.logger.info(f"[bold cyan]📦 正在处理知识资产模型: [white]{model_file.name}[/][/]")

        if model_file.suffix.lower() == ".puml":
            return self.process_puml_model_file(
                model_file,
                output_dir=output_dir,
                include_dual=include_dual,
                use_cache=use_cache,
                theme_override=theme_override,
                puml_authoritative=True,
            )

        raw_bytes = model_file.read_bytes()
        raw_text = raw_bytes.decode("utf-8")
        if model_file.suffix in [".yaml", ".yml"]:
            model_data = yaml.safe_load(raw_text)
        else:
            model_data = json.loads(raw_text)

        m_id = model_data.get("id", model_file.stem)
        clean_override = (
            theme_override.strip().lower()
            if theme_override and theme_override.strip().lower() not in ("", "auto")
            else None
        )
        theme = clean_override or model_data.get("theme", "classic_ivory")
        dtype = model_data.get("diagram_type", "activity")
        title = model_data.get("title", model_file.stem)
        fingerprint = self._compute_model_fingerprint(raw_bytes, include_dual, clean_override)

        target_puml_dir = (puml_dir or (model_file.parent / "puml")).resolve()
        target_puml_dir.mkdir(parents=True, exist_ok=True)
        puml_target = target_puml_dir / f"{m_id}.puml"

        # If the user saved direct PlantUML edits in Studio and didn't re-save YAML, preserve their PlantUML!
        if not reset_puml_authoritative and puml_target.exists():
            with _MANIFEST_LOCK:
                prev_rec = self._read_manifest_unlocked().get(m_id, {})
            if prev_rec.get("puml_authoritative"):
                base_rel = model_file.resolve().relative_to(self.settings.BASE_DIR.resolve()).as_posix()
                return self.process_puml_model_file(
                    puml_target,
                    output_dir=output_dir,
                    model_id=m_id,
                    include_dual=include_dual,
                    use_cache=use_cache,
                    theme_override=clean_override,
                    puml_authoritative=True,
                    source_model_rel=base_rel,
                )

        target_output_dir = output_dir.resolve()
        target_output_dir.mkdir(parents=True, exist_ok=True)
        svg_target = target_output_dir / f"{m_id}.svg"

        if use_cache and svg_target.exists() and puml_target.exists():
            with _MANIFEST_LOCK:
                existing_rec = self._read_manifest_unlocked().get(m_id, {})
            dual_ok = True
            if include_dual:
                themes_dir = (self.settings.OUTPUT_DIR / "models" / "themes").resolve()
                dual_ok = (themes_dir / f"{m_id}.nord_light.svg").exists() and (themes_dir / f"{m_id}.tech_slate.svg").exists()
            if existing_rec.get("content_hash") == fingerprint and dual_ok:
                cached_copy = dict(existing_rec)
                cached_copy["cached"] = True
                return cached_copy

        # 1. 生成 PlantUML 代码
        puml_code = self.compile_model_to_puml(model_data, theme_override=clean_override)

        # 2. 安全检查
        is_safe, sec_msg = self.security_validator.validate_puml_security(puml_code, model_file)
        if not is_safe:
            self.logger.error(f"❌ {sec_msg}")
            raise SecurityError(sec_msg)

        # 3. 写入默认 PUML 源码至专属源码目录（仅在未开启临时批量主题覆盖时覆写基线 .puml，保持源文件纯净）
        if not clean_override or not puml_target.exists():
            _atomic_write_text(puml_target, puml_code)

        # 4 & 5. 使用常驻热 JVM (-pipe) 一步完成精确语法校验与高保真 SVG 矢量渲染
        dual_info: Optional[Dict[str, Any]] = None
        reused_from_dual = False
        if include_dual:
            dual_info = self.render_dual_theme_variants(
                model_file,
                ["nord_light", "tech_slate"],
                skip_syntax_check=skip_syntax_check,
                preloaded_model=model_data,
            )
            svg_themes_dir = (self.settings.OUTPUT_DIR / "models" / "themes").resolve()
            matching_theme_svg = svg_themes_dir / f"{m_id}.{theme}.svg"
            if matching_theme_svg.exists():
                shutil.copy2(str(matching_theme_svg), str(svg_target))
                reused_from_dual = True

        if not reused_from_dual:
            pool = get_plantuml_pipe_pool(Path(self.settings.PLANTUML_JAR), self.settings.BASE_DIR)
            ok_svg, svg_content, diag_msg = pool.render_svg(puml_code, include_dir=target_puml_dir)
            if not ok_svg:
                self.logger.error(f"❌ [{m_id}] 编译失败: {diag_msg}")
                return {
                    "id": m_id,
                    "title": title,
                    "type": dtype,
                    "theme": theme,
                    "syntax_valid": False,
                    "render_valid": False,
                    "error": diag_msg,
                }
            _atomic_write_text(svg_target, svg_content)

        file_size_kb = f"{svg_target.stat().st_size / 1024:.1f} KB"
        self.logger.info(f"  [bold green]✓[/] 语法校验通过 & SVG 成功生成: [cyan]{svg_target.name}[/] ({file_size_kb}) [dim][主题: {theme}][/]")

        base_dir_resolved = self.settings.BASE_DIR.resolve()
        # 6. 更新资产清单 (Manifest)，使用规范化正斜杠相对路径
        asset_record: Dict[str, Any] = {
            "id": m_id,
            "title": title,
            "version": model_data.get("version", "1.0.0"),
            "diagram_type": dtype,
            "theme": theme,
            "source_model": model_file.resolve().relative_to(base_dir_resolved).as_posix(),
            "puml_file": puml_target.resolve().relative_to(base_dir_resolved).as_posix(),
            "svg_file": svg_target.resolve().relative_to(base_dir_resolved).as_posix(),
            "size": file_size_kb,
            "content_hash": fingerprint,
            "metadata": model_data.get("metadata", {}),
            "syntax_valid": True,
            "render_valid": True,
            "updated_at": datetime.now().isoformat()
        }
        if dual_info and "variants" in dual_info:
            asset_record["dual_themes"] = {
                k: v["svg_file"] for k, v in dual_info["variants"].items()
            }
        self._record_asset(asset_record)
        if dual_info is not None:
            asset_record["_dual_info"] = dual_info
        return asset_record

    def _read_manifest_unlocked(self) -> Dict[str, Any]:
        if self.manifest_file.exists():
            try:
                data = json.loads(self.manifest_file.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}
        return {}

    def _record_asset(self, record: Dict[str, Any]):
        """线程安全 + 原子替换持久化记录资产至 manifest.json"""
        with _MANIFEST_LOCK:
            manifest = self._read_manifest_unlocked()
            existing = manifest.get(record["id"], {})
            if "dual_themes" in existing and "dual_themes" not in record:
                record["dual_themes"] = existing["dual_themes"]
            manifest[record["id"]] = record
            _atomic_write_text(
                self.manifest_file,
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )

    def remove_asset_record(self, model_id: str) -> None:
        """从 manifest.json 中原子移除指定模型记录"""
        with _MANIFEST_LOCK:
            manifest = self._read_manifest_unlocked()
            if model_id in manifest:
                del manifest[model_id]
                _atomic_write_text(
                    self.manifest_file,
                    json.dumps(manifest, ensure_ascii=False, indent=2),
                )

    def render_dual_theme_variants(
        self,
        model_file: Path,
        themes: Optional[List[str]] = None,
        skip_syntax_check: bool = False,
        preloaded_model: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """单模型一键多主题同步对比生成（支持 YAML 模型与纯 PlantUML 模型）"""
        target_themes = themes or ["nord_light", "tech_slate"]
        if model_file.suffix.lower() == ".puml":
            return self.render_dual_theme_puml_variants(
                model_file.read_text(encoding="utf-8"), model_file.stem, target_themes
            )
        if preloaded_model is not None:
            base_model = preloaded_model
        else:
            with open(model_file, "r", encoding="utf-8") as f:
                if model_file.suffix in [".yaml", ".yml"]:
                    base_model = yaml.safe_load(f)
                else:
                    base_model = json.load(f)

        m_id = base_model.get("id", model_file.stem)
        puml_themes_dir = (self.settings.DATA_DIR / "models" / "puml" / "themes").resolve()
        svg_themes_dir = (self.settings.OUTPUT_DIR / "models" / "themes").resolve()
        puml_themes_dir.mkdir(parents=True, exist_ok=True)
        svg_themes_dir.mkdir(parents=True, exist_ok=True)

        pool = get_plantuml_pipe_pool(Path(self.settings.PLANTUML_JAR), self.settings.BASE_DIR)
        base_dir_resolved = self.settings.BASE_DIR.resolve()
        variants: Dict[str, Dict[str, Any]] = {}

        for th in target_themes:
            variant_data = dict(base_model)
            variant_data["theme"] = th
            puml_code = self.compile_model_to_puml(variant_data)

            is_safe, sec_msg = self.security_validator.validate_puml_security(puml_code, model_file)
            if not is_safe:
                raise SecurityError(sec_msg)

            puml_path = puml_themes_dir / f"{m_id}.{th}.puml"
            _atomic_write_text(puml_path, puml_code)
            svg_path = svg_themes_dir / f"{m_id}.{th}.svg"

            ok_svg, svg_content, diag_msg = pool.render_svg(puml_code, include_dir=puml_themes_dir)
            if not ok_svg:
                raise ValueError(f"[{th}] 语法或渲染错误: {diag_msg}")
            _atomic_write_text(svg_path, svg_content)

            variants[th] = {
                "theme": th,
                "puml_file": puml_path.relative_to(base_dir_resolved).as_posix(),
                "svg_file": svg_path.relative_to(base_dir_resolved).as_posix(),
                "size": f"{svg_path.stat().st_size / 1024:.1f} KB"
            }

        # 线程安全原子更新 manifest 中的 dual_themes 映射
        with _MANIFEST_LOCK:
            manifest = self._read_manifest_unlocked()
            if m_id in manifest:
                manifest[m_id]["dual_themes"] = {
                    k: v["svg_file"] for k, v in variants.items()
                }
                _atomic_write_text(
                    self.manifest_file,
                    json.dumps(manifest, ensure_ascii=False, indent=2),
                )

        return {"id": m_id, "variants": variants}

    @staticmethod
    def _extract_line_from_msg(msg: Optional[str]) -> Optional[int]:
        if not msg:
            return None
        m = re.search(r"\bline\s+(\d+)\b", msg, re.IGNORECASE)
        return int(m.group(1)) if m else None

    def validate_raw_content(
        self,
        content: str,
        kind: str = "yaml",
        category_hint: Optional[str] = None,
    ) -> Dict[str, Any]:
        """对在线编辑的 YAML 模型或 PUML 源码执行离线安全沙箱与 PlantUML 精确行号语法预检"""
        if not content or not content.strip():
            return {
                "valid": False,
                "security_ok": False,
                "syntax_ok": False,
                "compiled_puml": "",
                "error_line": 1,
                "error_col": 1,
                "error_target": "yaml" if kind in ("yaml", "yml", "json_yaml", "json") else "puml",
                "message": "内容不能为空"
            }

        supported_types = {
            "activity", "sequence", "chart", "state", "component",
            "gantt", "timing", "class", "nwdiag", "ebnf", "wbs", "mindmap",
        }
        try:
            if kind in ("yaml", "yml"):
                parsed = yaml.safe_load(content)
                if not isinstance(parsed, dict):
                    return {
                        "valid": False,
                        "security_ok": True,
                        "syntax_ok": False,
                        "compiled_puml": "",
                        "error_line": 1,
                        "error_col": 1,
                        "error_target": "yaml",
                        "message": "YAML 顶层结构必须为键值映射对象"
                    }
                m_type = str(parsed.get("diagram_type") or parsed.get("type") or "").strip().lower()
                if not m_type or m_type not in supported_types:
                    type_ln = 1
                    for idx, raw_ln in enumerate(content.splitlines(), start=1):
                        if re.match(r"^\s*(?:diagram_type|type)\s*:", raw_ln):
                            type_ln = idx
                            break
                    return {
                        "valid": False,
                        "security_ok": True,
                        "syntax_ok": False,
                        "compiled_puml": "",
                        "error_line": type_ln,
                        "error_col": 1,
                        "error_target": "yaml",
                        "message": (
                            f"知识模型缺少有效的 diagram_type 字段 (line {type_ln}，当前: {m_type or '未定义'}；"
                            f"支持: {', '.join(sorted(supported_types))}）"
                        ),
                    }
                puml_code = self.compile_model_to_puml(parsed)
            elif kind == "json_yaml":
                parsed = yaml.safe_load(content)
                if not isinstance(parsed, (dict, list)) or not parsed:
                    return {
                        "valid": False,
                        "security_ok": True,
                        "syntax_ok": False,
                        "compiled_puml": "",
                        "error_line": 1,
                        "error_col": 1,
                        "error_target": "yaml",
                        "message": "YAML 层级树必须为非空映射或列表结构"
                    }
                puml_code = "@startjson\n!include templates/themes/nord_light.puml\n" + json.dumps(parsed, ensure_ascii=False, indent=2) + "\n@endjson"
            elif kind == "json":
                parsed = json.loads(content)
                puml_code = "@startjson\n!include templates/themes/nord_light.puml\n" + json.dumps(parsed, ensure_ascii=False, indent=2) + "\n@endjson"
            else:
                puml_code = content
        except yaml.YAMLError as e:
            mark = getattr(e, "problem_mark", None) or getattr(e, "context_mark", None)
            err_ln = (mark.line + 1) if mark is not None else self._extract_line_from_msg(str(e))
            err_col = (mark.column + 1) if mark is not None else 1
            return {
                "valid": False,
                "security_ok": True,
                "syntax_ok": False,
                "compiled_puml": "",
                "error_line": err_ln,
                "error_col": err_col,
                "error_target": "yaml",
                "message": f"YAML 结构解析错误 (line {err_ln or 1}, col {err_col}): {str(e)}"
            }
        except json.JSONDecodeError as e:
            return {
                "valid": False,
                "security_ok": True,
                "syntax_ok": False,
                "compiled_puml": "",
                "error_line": e.lineno,
                "error_col": e.colno,
                "error_target": "yaml",
                "message": f"JSON 解析错误 (line {e.lineno}, col {e.colno}): {e.msg}"
            }
        except Exception as e:
            err_ln = self._extract_line_from_msg(str(e))
            return {
                "valid": False,
                "security_ok": True,
                "syntax_ok": False,
                "compiled_puml": "",
                "error_line": err_ln,
                "error_col": 1,
                "error_target": "yaml" if kind in ("yaml", "yml", "json_yaml", "json") else "puml",
                "message": f"结构解析错误: {str(e)}"
            }

        is_safe, sec_msg = self.security_validator.validate_puml_security(puml_code)
        if not is_safe:
            sec_ln = self._extract_line_from_msg(sec_msg)
            return {
                "valid": False,
                "security_ok": False,
                "syntax_ok": False,
                "compiled_puml": puml_code,
                "error_line": sec_ln,
                "error_col": 1,
                "error_target": "puml",
                "message": sec_msg or "安全沙箱拦截"
            }

        syntax_ok, syntax_msg = self.security_validator.check_syntax_text(
            source_text=puml_code,
            plantuml_jar=Path(self.settings.PLANTUML_JAR),
            include_dir=self.settings.BASE_DIR,
            category_hint=category_hint,
        )
        syn_ln = None if syntax_ok else self._extract_line_from_msg(syntax_msg)
        return {
            "valid": bool(syntax_ok),
            "security_ok": True,
            "syntax_ok": bool(syntax_ok),
            "compiled_puml": puml_code,
            "error_line": syn_ln,
            "error_col": 1 if syn_ln else None,
            "error_target": None if syntax_ok else "puml",
            "message": "安全沙箱与 PlantUML 语法预检全部通过" if syntax_ok else syntax_msg
        }
