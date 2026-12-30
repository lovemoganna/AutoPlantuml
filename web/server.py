import asyncio
import io
import json
import re
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config.settings import Settings
from main import collect_diagrams, process_puml_files
from utils.async_generator import AsyncDiagramGenerator
from utils.diagram_loop_engine import DiagramLoopEngine, _MANIFEST_LOCK, _atomic_write_text
from utils.json_renderer import JsonRenderer
from utils.layout_optimizer import optimize_raw_puml_layout
from utils.plantuml_pipe import get_plantuml_pipe_pool
from utils.security_validator import SecurityError, SecurityValidator
from utils.svg_beautifier import beautify_plantuml_svg
from utils.theme_registry import ThemeRegistry
from utils.yaml_to_json import CivilizationData, Config, TreeFormatter

_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")
_PUML_TITLE_LINE_RE = re.compile(r"(?im)^\s*title\s+(.+?)\s*$")
_PUML_ROOT_NODE_RE = re.compile(r"(?m)^\s*\*(?:\[[^\]]*\])?\s+(.+?)\s*$")
_PUML_MARKUP_RE = re.compile(r"<[^>]+>|\[#[^\]]+\]")

_NATIVE_FALLBACK_TITLES: Dict[str, str] = {
    "mindmap2": "树形多级分支导图示例",
    "sequence": "客户端与系统基础请求交互",
}


def _extract_native_puml_title(puml_file: Path, cat: str, stem: str) -> str:
    """Extract clean human title from native PlantUML source (`title` or WBS/MindMap root)."""
    try:
        head = puml_file.read_text(encoding="utf-8")[:2000]
    except OSError:
        head = ""

    m_title = _PUML_TITLE_LINE_RE.search(head)
    if m_title:
        cleaned = _PUML_MARKUP_RE.sub("", m_title.group(1)).strip().strip("\"'")
        if cleaned and not cleaned.isdigit():
            return cleaned

    if cat in ("wbs", "mindmap"):
        m_root = _PUML_ROOT_NODE_RE.search(head)
        if m_root:
            raw_root = _PUML_MARKUP_RE.sub("", m_root.group(1))
            cleaned = raw_root.lstrip(":_ ").strip().strip(";\"'")
            if cleaned and not cleaned.isdigit():
                return cleaned

    if stem in _NATIVE_FALLBACK_TITLES:
        return _NATIVE_FALLBACK_TITLES[stem]
    return f"{CATEGORY_LABELS.get(cat, cat)} · {stem}"


def _validate_safe_id(raw_id: str) -> str:
    val = (raw_id or "").strip()
    if not val or ".." in val or "/" in val or "\\" in val or not _SAFE_ID_RE.match(val):
        raise HTTPException(status_code=400, detail=f"非法资源标识: {raw_id}")
    return val


def _assert_under(target: Path, allowed_root: Path) -> Path:
    resolved = target.resolve()
    try:
        resolved.relative_to(allowed_root.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="禁止越界路径访问")
    return resolved

WEB_DIR = Path(__file__).parent.resolve()
STATIC_DIR = WEB_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

CATEGORY_LABELS = {
    "models": "知识模型",
    "wbs": "WBS 分解",
    "sequences": "时序图",
    "activity": "活动图",
    "mindmap": "思维导图",
    "json": "JSON 图表",
}

STARTER_TEMPLATES: Dict[str, Dict[str, str]] = {
    "component": {
        "label": "组件拓扑图 (Component)",
        "yaml": """id: km_custom_component
title: DiagramLoop｜云原生微服务安全网关拓扑
version: 1.0.0
diagram_type: component
theme: classic_ivory
metadata:
  source: Enterprise Architecture Spec 2026
  unit: 服务节点与数据链路
  updated_at: "2026-12-05"

packages:
  - name: 边缘接入层 (Edge Zone)
    alias: EdgeZone
    components:
      - name: 统一 API 网关
        alias: APIGateway
        stereotype: OIDC/mTLS
  - name: 核心业务域 (Core Domain)
    alias: CoreZone
    components:
      - name: 领域编排引擎
        alias: Orchestrator
        stereotype: Service
      - name: 知识资产主库
        alias: AssetDB
        type: database

connections:
  - from: APIGateway
    to: Orchestrator
    desc: 鉴权路由转发
    protocol: gRPC / TLS 1.3
  - from: Orchestrator
    to: AssetDB
    desc: 读写版本快照
    protocol: TCP Pool

uncertainties:
  - "跨机房主从故障切换的 RPO 窗口待压测验证"
""",
    },
    "sequence": {
        "label": "交互时序图 (Sequence)",
        "yaml": """id: km_custom_sequence
title: DiagramLoop｜跨服务异步事务确认时序
version: 1.0.0
diagram_type: sequence
theme: classic_ivory
metadata:
  source: Distributed Saga Protocol Spec
  unit: RPC 消息交互
  updated_at: "2026-12-05"

participants:
  - name: 客户端应用
    type: actor
  - name: 调度协调器
    type: participant
  - name: 知识存储库
    type: database

messages:
  - type: call
    from: 客户端应用
    to: 调度协调器
    content: 提交批量构建指令 (BatchId)
  - type: call
    from: 调度协调器
    to: 知识存储库
    content: 锁定模型快照并执行离线校验
    note: 严格沙箱隔离
  - type: response
    from: 知识存储库
    to: 调度协调器
    content: 返回校验凭证与 SVG 摘要
  - type: response
    from: 调度协调器
    to: 客户端应用
    content: 推送流式完成事件 (200 OK)
""",
    },
    "activity": {
        "label": "流程活动图 (Activity)",
        "yaml": """id: km_custom_activity
title: DiagramLoop｜自动化质量门禁流水线
version: 1.0.0
diagram_type: activity
theme: classic_ivory
metadata:
  source: DevSecOps Pipeline Standard
  unit: 流水线阶段
  updated_at: "2026-12-05"

steps:
  - type: action
    text: 解析输入 YAML 知识模型
  - type: decision
    condition: 离线安全沙箱检测通过?
    yes: 执行 PlantUML 语法预检与矢量编译
    no: 阻断构建并记录告警日志
  - type: action
    text: 渲染高保真 SVG 矢量图至 output/models
    note: 源码与图表物理隔离

uncertainties:
  - "超大并发队列下的 JVM 进程池复用热启动参数待调优"
""",
    },
    "class": {
        "label": "领域类与聚合图 (Class / DDD)",
        "yaml": """id: km_custom_class
title: DiagramLoop｜领域聚合根与值对象契约模型
version: 1.0.0
diagram_type: class
theme: classic_ivory
metadata:
  source: Domain-Driven Tactical Design Spec
  unit: 类/接口与不变量约束
  updated_at: "2026-12-05"

packages:
  - name: Core.Domain.Order
    alias: OrderDomain
    elements:
      - kind: class
        name: OrderAggregate
        alias: OrderAggregate
        stereotype: Aggregate Root
        attributes:
          - "+ OrderId Id"
          - "+ OrderStatus Status"
        methods:
          - "+ void ConfirmPayment(ReceiptVo receipt)"
      - kind: class
        name: ReceiptVo
        alias: ReceiptVo
        stereotype: Value Object
        attributes:
          - "+ string TxHash"
          - "+ decimal Amount"
      - kind: enum
        name: OrderStatus
        alias: OrderStatus
        attributes:
          - "CREATED"
          - "PAID"
          - "ARCHIVED"

relations:
  - from: OrderAggregate
    to: ReceiptVo
    type: "*--"
    label: voucher
  - from: OrderAggregate
    to: OrderStatus
    type: "-->"
    label: state

invariants_target: OrderAggregate
invariants:
  - "invariant: Status == PAID => ReceiptVo.Amount > 0"
""",
    },
    "state": {
        "label": "复合并发状态机 (State)",
        "yaml": """id: km_custom_state
title: DiagramLoop｜分布式任务调度生命周期状态机
version: 1.0.0
diagram_type: state
theme: classic_ivory
metadata:
  source: Distributed Scheduler State Spec
  unit: 状态迁移与守卫条件
  updated_at: "2026-12-05"

initial: Queued

declared_states:
  - name: 待调度队列 (Queued)
    alias: Queued
  - name: 执行成功归档 (Succeeded)
    alias: Succeeded
  - name: 死信隔离队列 (DeadLetter)
    alias: DeadLetter

composite_states:
  - name: 沙箱受控执行态 (RunningSandbox)
    alias: Running
    initial: Allocating
    transitions:
      - from: Allocating
        to: Executing
        event: 挂载只读工作区
      - from: Executing
        to: Verifying
        event: 进程退出码 0

transitions:
  - from: Queued
    to: Running
    event: 抢占 Worker 槽位
    guard: Quota > 0
  - from: Running
    to: Succeeded
    event: 产物校验通过
  - from: Running
    to: DeadLetter
    event: 重试超限 (Retry >= 3)
  - from: Succeeded
    to: "[*]"
    event: 释放句柄
""",
    },
    "wbs": {
        "label": "工作分解结构树 (WBS)",
        "yaml": """id: km_custom_wbs
title: DiagramLoop｜平台架构升级工程分解树 (WBS)
version: 1.0.0
diagram_type: wbs
theme: classic_ivory
metadata:
  source: Engineering Delivery Breakdown 2026
  unit: 交付模块与工时占比
  updated_at: "2026-12-05"

root: "[100%] 平台架构升级总工程"
nodes:
  - level: 2
    text: "[40%] 核心编译与沙箱层"
  - level: 3
    text: "离线安全协议拦截器"
  - level: 3
    text: "批量单 JVM 矢量渲染管线"
  - level: 2
    text: "[35%] 视觉工作台交互层"
  - level: 3
    text: "双色光学帘幕对比器"
  - level: 3
    text: "源码实时预检与 LCS Diff"
  - level: 2
    text: "[25%] 自动化质量门禁"
  - level: 3
    text: "Playwright E2E 与 WCAG AA 回归"
""",
    },
    "mindmap": {
        "label": "双向认知脑图 (MindMap)",
        "yaml": """id: km_custom_mindmap
title: DiagramLoop｜产品知识体系全景脑图
version: 1.0.0
diagram_type: mindmap
theme: classic_ivory
metadata:
  source: Product Architecture Taxonomy
  unit: 知识分支节点
  updated_at: "2026-12-05"

root: 核心产品知识体系
nodes:
  - level: 2
    side: "+"
    text: 领域建模层
  - level: 3
    side: "+"
    text: 实体与聚合根规约
  - level: 3
    side: "+"
    text: 状态迁移约束
  - level: 2
    side: "-"
    text: 自动化交付层
  - level: 3
    side: "-"
    text: 双主题对比渲染
  - level: 3
    side: "-"
    text: 纯净 SVG 资产归档
""",
    },
    "ebnf": {
        "label": "铁路语法图 (EBNF)",
        "yaml": """id: km_custom_ebnf
title: DiagramLoop｜查询过滤指令 DSL 语法规约
version: 1.0.0
diagram_type: ebnf
theme: classic_ivory
metadata:
  source: Query DSL Specification v1
  unit: EBNF 语法规则
  updated_at: "2026-12-05"

rules:
  - "query = filter_expr, { ('AND' | 'OR'), filter_expr }, [ sort_clause ] ;"
  - "filter_expr = field_name, operator, literal_value ;"
  - "operator = '=' | '!=' | 'CONTAINS' | 'IN' ;"
  - "sort_clause = 'ORDER BY', field_name, [ 'ASC' | 'DESC' ] ;"
""",
    },
    "gantt": {
        "label": "项目甘特路线图 (Gantt)",
        "yaml": """id: km_custom_gantt
title: DiagramLoop｜季度研发里程碑演进计划
version: 1.0.0
diagram_type: gantt
theme: classic_ivory
metadata:
  source: Engineering Roadmap Q1
  unit: 工程日与完成度
  updated_at: "2026-12-05"

scale: daily
start_date: "2026-12-01"
tasks:
  - name: 核心领域本体建模
    duration: 6 days
    progress: 100
  - name: 安全沙箱与双主题引擎联调
    duration: 8 days
    starts: 核心领域本体建模
    progress: 85
  - name: 批量生产线全量验收
    duration: 5 days
    starts: 安全沙箱与双主题引擎联调
    progress: 40
milestones:
  - name: 正式版 v2.0 发布
    after: 批量生产线全量验收
""",
    },
    "nwdiag": {
        "label": "网络微隔离拓扑 (NWDiag)",
        "yaml": """id: km_custom_nwdiag
title: DiagramLoop｜零信任多网段微隔离物理拓扑
version: 1.0.0
diagram_type: nwdiag
theme: classic_ivory
metadata:
  source: Zero-Trust Network Segmentation Spec
  unit: CIDR 网段与节点接口
  updated_at: "2026-12-05"

networks:
  - name: Edge_DMZ
    address: "198.51.100.0/24"
    nodes:
      - name: WAF_Gateway
        address: "198.51.100.1"
        shape: node
        description: "L7 流量清洗"
      - name: Envoy_Ingress
        address: "198.51.100.2"
        description: "mTLS 入口网关"
  - name: App_Mesh_VPC
    address: "10.240.0.0/16"
    nodes:
      - name: Envoy_Ingress
        address: "10.240.0.1"
      - name: Core_Engine_Pod
        address: "10.240.1.12"
        description: "核心编排服务"
      - name: Primary_Postgres
        address: "10.240.2.50"
        shape: database
        description: "知识资产主库"
""",
    },
    "timing": {
        "label": "微秒级数字波形图 (Timing)",
        "yaml": """id: km_custom_timing
title: DiagramLoop｜主从心跳探测与快速故障切换时序波形
version: 1.0.0
diagram_type: timing
theme: classic_ivory
metadata:
  source: High-Availability Failover Telemetry
  unit: 毫秒时间刻度 (ms)
  updated_at: "2026-12-05"

signals:
  - type: clock
    name: 采样时钟 (Clock)
    alias: CLK
    period: 50
  - type: robust
    name: 主节点 (Primary)
    alias: PRI
  - type: robust
    name: 备节点 (Standby)
    alias: STB
  - type: concise
    name: VIP 路由指向
    alias: VIP

timeline:
  - at: 0
    events:
      - target: PRI
        state: Active
      - target: STB
        state: HotStandby
      - target: VIP
        state: Primary_Node
  - at: 150
    events:
      - target: PRI
        state: Unreachable
  - at: 250
    events:
      - target: STB
        state: Promoted
      - target: VIP
        state: Standby_Node

highlights:
  - from: 150
    to: 250
    label: "租约超时与 VIP 漂移窗口 (100ms)"
""",
    },
    "chart": {
        "label": "架构评估度量矩阵 (Chart)",
        "yaml": """id: km_custom_chart
title: DiagramLoop｜架构演进前后核心效能对比矩阵
version: 1.0.0
diagram_type: chart
theme: classic_ivory
metadata:
  source: Engineering Quarterly Benchmark
  unit: 延迟 / 吞吐 / 维护人时
  updated_at: "2026-12-05"

metrics_table:
  headers:
    - "评估指标"
    - "计量单位"
    - "改造前基线"
    - "当前架构实测"
    - "净收益幅度"
  rows:
    - ["单次双色编译耗时", "秒 (Seconds)", "9.8 s", "2.1 s", "↓ 78.6% 编译提速"]
    - ["图表资产缓存命中率", "百分比 (%)", "0.0 %", "94.2 %", "↑ 零冗余静态传输"]
    - ["版本语义一致性", "抽检通过率", "76.0 %", "100.0 %", "↑ 确定性沙箱保障"]

chart_note: "统计口径：基于本地离线沙箱连续 50 轮回归构建实测均值。"
""",
    },
}


def _populate_starter_puml_templates() -> None:
    """Derive canonical PlantUML starter templates (defaulting to templates/style.puml) for all 12 archetypes."""
    boot_engine = DiagramLoopEngine(Settings())
    for _dtype, entry in STARTER_TEMPLATES.items():
        if "puml" not in entry and entry.get("yaml"):
            parsed_tpl = yaml.safe_load(entry["yaml"])
            entry["puml"] = boot_engine.compile_model_to_puml(parsed_tpl, theme_override="classic_ivory")


_populate_starter_puml_templates()


class ValidateRequest(BaseModel):
    content: str
    kind: str = "yaml"
    category: Optional[str] = None


class SaveAssetRequest(BaseModel):
    category: str
    id: str
    content: str
    edit_target: str = "yaml"  # "yaml" | "puml"
    dual_theme: bool = False


class CreateModelRequest(BaseModel):
    slug: str
    title: str
    diagram_type: str = "component"
    theme: str = "classic_ivory"
    source_format: str = "yaml"  # "puml" | "yaml"
    yaml_content: Optional[str] = None
    puml_content: Optional[str] = None
    dual_theme: bool = True


class CloneModelRequest(BaseModel):
    slug: Optional[str] = None
    title: Optional[str] = None
    dual_theme: bool = True


class OptimizeLayoutRequest(BaseModel):
    content: str
    kind: str = "puml"
    preset: str = "auto"
    category: Optional[str] = None


class UploadThemeRequest(BaseModel):
    name: str
    content: str
    slug: Optional[str] = None


class ImportSourceFileItem(BaseModel):
    filename: str
    content: str


class ImportSourcesRequest(BaseModel):
    files: List[ImportSourceFileItem]
    dual_theme: bool = True
    theme: str = "auto"


def create_app() -> FastAPI:
    app = FastAPI(
        title="AutoPlant Studio",
        description="Apple-Inspired Visual Studio & Batch Production Console for PlantUML & DiagramLoop",
        version="2.0.0",
    )
    settings = Settings()

    # Mount static frontend assets and read-only output SVG directory
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.mount("/diagrams", StaticFiles(directory=str(settings.OUTPUT_DIR)), name="diagrams")

    @app.middleware("http")
    async def cache_policy_middleware(request, call_next):
        response = await call_next(request)
        p = request.url.path
        if p == "/" or p.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        elif p.startswith("/diagrams/") or p.startswith("/static/"):
            if "t" in request.query_params or "v" in request.query_params:
                response.headers["Cache-Control"] = "public, max-age=3600"
            else:
                response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
        return response

    _model_yaml_cache: Dict[str, Any] = {}

    def _load_parsed_model(mf: Path) -> Dict[str, Any]:
        key = str(mf.resolve())
        try:
            st = mf.stat()
        except OSError:
            return {}
        cached = _model_yaml_cache.get(key)
        if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[2]
        try:
            raw_text = mf.read_text(encoding="utf-8")
            parsed = yaml.safe_load(raw_text) if mf.suffix != ".json" else json.loads(raw_text)
        except Exception:
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        _model_yaml_cache[key] = (st.st_mtime_ns, st.st_size, parsed)
        return parsed

    def _build_catalog() -> Dict[str, Any]:
        base = settings.BASE_DIR.resolve()
        theme_reg = ThemeRegistry(base)
        themes_list = theme_reg.list_themes()
        theme_labels = theme_reg.get_theme_labels()
        manifest_path = base / "assets" / "manifest.json"
        manifest: Dict[str, Any] = {}
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest = {}

        raw_batch_theme = manifest.get("_batch_theme")
        active_batch_theme = (
            str(raw_batch_theme).strip().lower()
            if isinstance(raw_batch_theme, str) and str(raw_batch_theme).strip().lower() in theme_labels
            else None
        )
        batch_cats = set(manifest.get("_batch_categories") or CATEGORY_LABELS.keys())

        items: List[Dict[str, Any]] = []
        modalities_set = set()
        dual_ready_count = 0

        # 1. Knowledge Models (data/models/*.yaml | data/models/*.puml -> output/models/*.svg)
        models_dir = settings.DATA_DIR / "models"
        models_out_dir = settings.OUTPUT_DIR / "models"
        models_themes_dir = models_out_dir / "themes"
        seen_model_ids: set[str] = set()
        if models_dir.exists():
            for mf in sorted(list(models_dir.glob("*.yaml")) + list(models_dir.glob("*.yml")) + list(models_dir.glob("*.json"))):
                raw = _load_parsed_model(mf)

                m_id = raw.get("id", mf.stem)
                seen_model_ids.add(str(m_id))
                rec = manifest.get(m_id, {})
                puml_file = models_dir / "puml" / f"{m_id}.puml"
                puml_auth = bool(rec.get("puml_authoritative")) and puml_file.exists()
                puml_meta = (
                    DiagramLoopEngine.extract_puml_meta(puml_file.read_text(encoding="utf-8"), str(m_id))
                    if puml_auth
                    else {}
                )
                dtype = str(
                    puml_meta.get("diagram_type")
                    if puml_auth
                    else raw.get("diagram_type", rec.get("diagram_type", "model"))
                ).upper()
                modalities_set.add(dtype)
                theme = (
                    puml_meta.get("theme", "classic_ivory")
                    if puml_auth
                    else raw.get("theme", rec.get("theme", "classic_ivory"))
                )
                title = (
                    puml_meta.get("title") or raw.get("title", rec.get("title", m_id))
                    if puml_auth
                    else raw.get("title", rec.get("title", m_id))
                )
                svg_file = models_out_dir / f"{m_id}.svg"

                mtime = int(svg_file.stat().st_mtime * 1000) if svg_file.exists() else int(time.time() * 1000)
                size_bytes = svg_file.stat().st_size if svg_file.exists() else 0
                size_str = f"{size_bytes / 1024:.1f} KB" if size_bytes else "未渲染"

                nord_svg = models_themes_dir / f"{m_id}.nord_light.svg"
                slate_svg = models_themes_dir / f"{m_id}.tech_slate.svg"
                dual_urls: Dict[str, Optional[str]] = {
                    "nord_light": f"/diagrams/models/themes/{nord_svg.name}?t={int(nord_svg.stat().st_mtime * 1000)}" if nord_svg.exists() else (
                        f"/diagrams/models/{svg_file.name}?t={mtime}" if theme == "nord_light" and svg_file.exists() else None
                    ),
                    "tech_slate": f"/diagrams/models/themes/{slate_svg.name}?t={int(slate_svg.stat().st_mtime * 1000)}" if slate_svg.exists() else (
                        f"/diagrams/models/{svg_file.name}?t={mtime}" if theme == "tech_slate" and svg_file.exists() else None
                    ),
                }
                has_both_dual = bool(dual_urls["nord_light"] and dual_urls["tech_slate"])
                if has_both_dual:
                    dual_ready_count += 1

                raw_layout = raw.get("layout") if isinstance(raw.get("layout"), dict) else {}
                l_dir = str(raw_layout.get("direction", "auto")).lower()
                l_rt = str(raw_layout.get("routing", "auto")).lower()
                if l_dir == "auto" and l_rt == "auto":
                    layout_preset = "auto"
                elif l_dir == "lr" and l_rt == "polyline":
                    layout_preset = "lr_polyline"
                elif l_dir == "lr":
                    layout_preset = "lr_ortho"
                elif l_rt == "polyline":
                    layout_preset = "tb_polyline"
                elif l_rt == "spline":
                    layout_preset = "tb_spline"
                else:
                    layout_preset = "tb_ortho"

                items.append({
                    "uid": f"models:{m_id}",
                    "id": m_id,
                    "file_stem": mf.stem,
                    "title": title,
                    "category": "models",
                    "category_label": CATEGORY_LABELS["models"],
                    "modality": dtype,
                    "theme": theme,
                    "primary_kind": "puml" if puml_auth else "yaml",
                    "has_yaml": True,
                    "effective_theme": active_batch_theme if (active_batch_theme and "models" in batch_cats) else None,
                    "layout_preset": layout_preset,
                    "rendered": svg_file.exists(),
                    "size": size_str,
                    "size_bytes": size_bytes,
                    "svg_url": f"/diagrams/models/{svg_file.name}?t={mtime}" if svg_file.exists() else None,
                    "supports_dual_theme": True,
                    "has_dual_themes": has_both_dual,
                    "dual_svg_urls": dual_urls,
                    "source_rel_path": (puml_file if puml_auth else mf).resolve().relative_to(base).as_posix(),
                    "puml_rel_path": puml_file.resolve().relative_to(base).as_posix(),
                    "svg_rel_path": svg_file.resolve().relative_to(base).as_posix(),
                    "metadata": raw.get("metadata", rec.get("metadata", {})),
                    "uncertainties": raw.get("uncertainties", []),
                })

            for pf in sorted(models_dir.glob("*.puml")):
                m_id = pf.stem
                if m_id in seen_model_ids:
                    continue
                seen_model_ids.add(m_id)
                rec = manifest.get(m_id, {})
                try:
                    raw_puml_txt = pf.read_text(encoding="utf-8")
                except OSError:
                    raw_puml_txt = ""
                puml_meta = DiagramLoopEngine.extract_puml_meta(raw_puml_txt, m_id)
                dtype = str(puml_meta.get("diagram_type") or rec.get("diagram_type", "component")).upper()
                modalities_set.add(dtype)
                theme = puml_meta.get("theme") or rec.get("theme", "classic_ivory")
                title = puml_meta.get("title") or rec.get("title", m_id)
                svg_file = models_out_dir / f"{m_id}.svg"
                mtime = int(svg_file.stat().st_mtime * 1000) if svg_file.exists() else int(time.time() * 1000)
                size_bytes = svg_file.stat().st_size if svg_file.exists() else 0
                size_str = f"{size_bytes / 1024:.1f} KB" if size_bytes else "未渲染"

                nord_svg = models_themes_dir / f"{m_id}.nord_light.svg"
                slate_svg = models_themes_dir / f"{m_id}.tech_slate.svg"
                dual_urls = {
                    "nord_light": f"/diagrams/models/themes/{nord_svg.name}?t={int(nord_svg.stat().st_mtime * 1000)}" if nord_svg.exists() else (
                        f"/diagrams/models/{svg_file.name}?t={mtime}" if theme == "nord_light" and svg_file.exists() else None
                    ),
                    "tech_slate": f"/diagrams/models/themes/{slate_svg.name}?t={int(slate_svg.stat().st_mtime * 1000)}" if slate_svg.exists() else (
                        f"/diagrams/models/{svg_file.name}?t={mtime}" if theme == "tech_slate" and svg_file.exists() else None
                    ),
                }
                has_both_dual = bool(dual_urls["nord_light"] and dual_urls["tech_slate"])
                if has_both_dual:
                    dual_ready_count += 1

                items.append({
                    "uid": f"models:{m_id}",
                    "id": m_id,
                    "file_stem": pf.stem,
                    "title": title,
                    "category": "models",
                    "category_label": CATEGORY_LABELS["models"],
                    "modality": dtype,
                    "theme": theme,
                    "primary_kind": "puml",
                    "has_yaml": False,
                    "effective_theme": active_batch_theme if (active_batch_theme and "models" in batch_cats) else None,
                    "layout_preset": "auto",
                    "rendered": svg_file.exists(),
                    "size": size_str,
                    "size_bytes": size_bytes,
                    "svg_url": f"/diagrams/models/{svg_file.name}?t={mtime}" if svg_file.exists() else None,
                    "supports_dual_theme": True,
                    "has_dual_themes": has_both_dual,
                    "dual_svg_urls": dual_urls,
                    "source_rel_path": pf.resolve().relative_to(base).as_posix(),
                    "puml_rel_path": pf.resolve().relative_to(base).as_posix(),
                    "svg_rel_path": svg_file.resolve().relative_to(base).as_posix(),
                    "metadata": rec.get("metadata", {"source": f"data/models/{pf.name}", "unit": "PlantUML 模型"}),
                    "uncertainties": [],
                })

        # 2. Native PUML Categories (wbs, sequences, activity, mindmap)
        modality_map = {
            "wbs": "WBS",
            "sequences": "SEQUENCE",
            "activity": "ACTIVITY",
            "mindmap": "MINDMAP",
        }
        for cat in ["wbs", "sequences", "activity", "mindmap"]:
            src_dir = settings.DATA_DIR / cat
            out_dir = settings.OUTPUT_DIR / f"{cat}_diagrams"
            if not src_dir.exists():
                continue
            for pf in sorted(src_dir.glob("*.puml")):
                stem = pf.stem
                svg_file = out_dir / f"{stem}_{cat}.svg"
                dark_svg_file = out_dir / "themes" / f"{stem}_{cat}.tech_slate.svg"
                mod = modality_map[cat]
                modalities_set.add(mod)
                mtime = int(svg_file.stat().st_mtime * 1000) if svg_file.exists() else int(time.time() * 1000)
                dark_mtime = int(dark_svg_file.stat().st_mtime * 1000) if dark_svg_file.exists() else mtime
                size_bytes = svg_file.stat().st_size if svg_file.exists() else 0
                native_title = _extract_native_puml_title(pf, cat, stem)
                items.append({
                    "uid": f"{cat}:{stem}",
                    "id": stem,
                    "file_stem": stem,
                    "title": native_title,
                    "category": cat,
                    "category_label": CATEGORY_LABELS[cat],
                    "modality": mod,
                    "theme": "classic_ivory",
                    "effective_theme": active_batch_theme if (active_batch_theme and cat in batch_cats) else None,
                    "rendered": svg_file.exists(),
                    "size": f"{size_bytes / 1024:.1f} KB" if size_bytes else "未渲染",
                    "size_bytes": size_bytes,
                    "svg_url": f"/diagrams/{cat}_diagrams/{svg_file.name}?t={mtime}" if svg_file.exists() else None,
                    "dark_svg_url": (
                        f"/diagrams/{cat}_diagrams/themes/{dark_svg_file.name}?t={dark_mtime}"
                        if dark_svg_file.exists()
                        else None
                    ),
                    "supports_dual_theme": False,
                    "has_dual_themes": False,
                    "dual_svg_urls": {},
                    "source_rel_path": pf.resolve().relative_to(base).as_posix(),
                    "puml_rel_path": pf.resolve().relative_to(base).as_posix(),
                    "svg_rel_path": svg_file.resolve().relative_to(base).as_posix(),
                    "metadata": {"source": f"data/{cat}/{pf.name}", "unit": "原生 PlantUML 图表"},
                    "uncertainties": [],
                })

        # 3. JSON Diagrams (data/json/json.yaml -> data/json/json_simple.puml & json_complex.puml -> output/json/*.svg)
        json_src_dir = settings.DATA_DIR / "json"
        json_out_dir = settings.OUTPUT_DIR / "json"
        if json_src_dir.exists():
            modalities_set.add("JSON")
            for variant_id, variant_title in [
                ("json_simple", "JSON 结构树 · 标准高对比视图"),
                ("json_complex", "JSON 知识枚举树 · Smetana 视图"),
            ]:
                puml_f = json_src_dir / f"{variant_id}.puml"
                svg_f = json_out_dir / f"{variant_id}.svg"
                dark_svg_f = json_out_dir / "themes" / f"{variant_id}.tech_slate.svg"
                yaml_f = json_src_dir / "json.yaml"
                if puml_f.exists() or svg_f.exists():
                    mtime = int(svg_f.stat().st_mtime * 1000) if svg_f.exists() else int(time.time() * 1000)
                    dark_mtime = int(dark_svg_f.stat().st_mtime * 1000) if dark_svg_f.exists() else mtime
                    size_bytes = svg_f.stat().st_size if svg_f.exists() else 0
                    items.append({
                        "uid": f"json:{variant_id}",
                        "id": variant_id,
                        "file_stem": variant_id,
                        "title": variant_title,
                        "category": "json",
                        "category_label": CATEGORY_LABELS["json"],
                        "modality": "JSON",
                        "theme": "classic_ivory",
                        "effective_theme": active_batch_theme if (active_batch_theme and "json" in batch_cats) else None,
                        "rendered": svg_f.exists(),
                        "size": f"{size_bytes / 1024:.1f} KB" if size_bytes else "未渲染",
                        "size_bytes": size_bytes,
                        "svg_url": f"/diagrams/json/{svg_f.name}?t={mtime}" if svg_f.exists() else None,
                        "dark_svg_url": (
                            f"/diagrams/json/themes/{dark_svg_f.name}?t={dark_mtime}"
                            if dark_svg_f.exists()
                            else None
                        ),
                        "supports_dual_theme": False,
                        "has_dual_themes": False,
                        "dual_svg_urls": {},
                        "source_rel_path": yaml_f.resolve().relative_to(base).as_posix() if yaml_f.exists() else puml_f.resolve().relative_to(base).as_posix(),
                        "puml_rel_path": puml_f.resolve().relative_to(base).as_posix(),
                        "svg_rel_path": svg_f.resolve().relative_to(base).as_posix(),
                        "metadata": {"source": "data/json/json.yaml", "unit": "层级 JSON 节点"},
                        "uncertainties": [],
                    })

        rendered_count = sum(1 for x in items if x["rendered"])
        cat_counts: Dict[str, int] = {}
        for x in items:
            cat_counts[x["category"]] = cat_counts.get(x["category"], 0) + 1

        return {
            "items": items,
            "stats": {
                "total_count": len(items),
                "rendered_count": rendered_count,
                "categories_count": len(cat_counts),
                "category_counts": cat_counts,
                "modalities": sorted(modalities_set),
                "dual_ready_count": dual_ready_count,
                "data_dir": "data/",
                "output_dir": "output/",
            },
            "starter_templates": STARTER_TEMPLATES,
            "themes": themes_list,
            "supported_themes": theme_labels,
            "active_batch_theme": active_batch_theme or "auto",
        }

    def _find_model_file(item_id: str) -> Optional[Path]:
        models_dir = settings.DATA_DIR / "models"
        direct_puml = models_dir / f"{item_id}.puml"
        if direct_puml.is_file():
            return direct_puml
        for mf in list(models_dir.glob("*.yaml")) + list(models_dir.glob("*.yml")) + list(models_dir.glob("*.json")):
            if mf.stem == item_id:
                return mf
            data = _load_parsed_model(mf)
            if data.get("id") == item_id:
                return mf
        for pf in models_dir.glob("*.puml"):
            if pf.stem == item_id:
                return pf
        return None

    @app.get("/", response_class=HTMLResponse)
    async def index_page():
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            return HTMLResponse("<h1>AutoPlant Studio Initializing...</h1>")
        return FileResponse(index_file)

    @app.get("/favicon.ico")
    async def favicon_ico():
        svg_icon = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none">'
            '<rect x="1.5" y="1.5" width="5" height="5" stroke="#A9331A" stroke-width="1.5"/>'
            '<rect x="9.5" y="9.5" width="5" height="5" stroke="#181613" stroke-width="1.5"/>'
            '<path d="M6.5 4H12V9.5" stroke="#A9331A" stroke-width="1.5"/></svg>'
        )
        return HTMLResponse(content=svg_icon, media_type="image/svg+xml")

    @app.get("/design-tokens.json")
    async def design_tokens_file():
        tokens_file = settings.BASE_DIR.resolve() / "design-tokens.json"
        if not tokens_file.exists():
            raise HTTPException(status_code=404, detail="未找到 design-tokens.json")
        return FileResponse(tokens_file, media_type="application/json")

    @app.get("/api/catalog")
    async def api_catalog():
        return await asyncio.to_thread(_build_catalog)

    @app.get("/api/themes")
    async def api_list_themes():
        def _sync_list():
            reg = ThemeRegistry(settings.BASE_DIR)
            return {"themes": reg.list_themes(), "supported_themes": reg.get_theme_labels()}

        return await asyncio.to_thread(_sync_list)

    @app.get("/api/macros")
    async def api_get_macros():
        macros_path = _assert_under(
            settings.BASE_DIR / "templates" / "components" / "common_macros.puml",
            settings.BASE_DIR.resolve(),
        )
        content = macros_path.read_text(encoding="utf-8") if macros_path.is_file() else ""
        return {"rel_path": "templates/components/common_macros.puml", "content": content}

    @app.options("/api/plantuml/svg")
    async def api_plantuml_svg_options():
        return Response(
            status_code=204,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, Accept",
                "Access-Control-Allow-Private-Network": "true",
                "Access-Control-Max-Age": "86400",
            },
        )

    @app.post("/api/plantuml/svg")
    async def api_plantuml_svg_compile(request: Request):
        cors_headers = {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, Accept",
            "Access-Control-Allow-Private-Network": "true",
        }
        raw_bytes = await request.body()
        if not raw_bytes or len(raw_bytes) > 512 * 1024:
            return Response(
                content="PlantUML payload empty or exceeds 512 KB limit",
                status_code=400,
                media_type="text/plain; charset=utf-8",
                headers=cors_headers,
            )
        puml_source = raw_bytes.decode("utf-8", errors="replace").strip()

        def _sync_compile() -> tuple[int, str, str]:
            sec = SecurityValidator(settings.BASE_DIR)
            sec_ok, sec_err = sec.validate_puml_security(puml_source)
            if not sec_ok:
                return 400, str(sec_err or "安全拦截"), "text/plain; charset=utf-8"

            pool = get_plantuml_pipe_pool(Path(settings.PLANTUML_JAR), settings.BASE_DIR)
            ok, raw_svg, err_msg = pool.render_svg(puml_source, include_dir=settings.BASE_DIR)
            if not ok or not raw_svg:
                return 400, f"PlantUML 编译失败: {err_msg or '未知语法错误'}", "text/plain; charset=utf-8"
            if ">Syntax Error" in raw_svg or "Cannot include " in raw_svg:
                return 400, f"PlantUML 语法错误: {err_msg or 'Syntax Error'}", "text/plain; charset=utf-8"
            return 200, beautify_plantuml_svg(raw_svg), "image/svg+xml; charset=utf-8"

        status_code, payload_text, media_type = await asyncio.to_thread(_sync_compile)
        return Response(
            content=payload_text,
            status_code=status_code,
            media_type=media_type,
            headers=cors_headers,
        )

    @app.post("/api/sources/import")
    async def api_import_sources(req: ImportSourcesRequest):
        if not req.files:
            raise HTTPException(status_code=400, detail="未提供待导入的源码文件")
        if len(req.files) > 64:
            raise HTTPException(status_code=400, detail="单次最多导入 64 个源码文件")

        def _classify_puml_dir(text: str) -> str:
            low = text.lower()
            if "@startwbs" in low:
                return "wbs"
            if "@startmindmap" in low:
                return "mindmap"
            if re.search(r"(?m)^\s*(?:participant|actor|boundary|control|entity)\b|->|-->", text):
                return "sequences"
            return "activity"

        def _sync_import() -> Dict[str, Any]:
            engine = DiagramLoopEngine(settings)
            native_gen = AsyncDiagramGenerator()
            sec = SecurityValidator(settings.BASE_DIR)
            theme_reg = ThemeRegistry(settings.BASE_DIR)
            known_themes = theme_reg.get_theme_map()
            raw_th = (req.theme or "auto").strip().lower()
            clean_theme = raw_th if (raw_th not in ("", "auto") and raw_th in known_themes) else None
            data_root = settings.DATA_DIR.resolve()

            imported: List[Dict[str, Any]] = []
            errors: List[str] = []

            for f_item in req.files:
                fname = Path(f_item.filename or "untitled.puml").name
                ext = Path(fname).suffix.lower()
                raw_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(fname).stem).strip("_") or "imported"
                safe_stem = _validate_safe_id(raw_stem[:80])
                text = (f_item.content or "").replace("\r\n", "\n").strip()
                if not text:
                    errors.append(f"{fname}: 文件内容为空")
                    continue

                try:
                    if ext in (".yaml", ".yml"):
                        val = engine.validate_raw_content(text, "yaml")
                        if not val.get("valid"):
                            errors.append(f"{fname}: {val.get('message', 'YAML 校验未通过')}")
                            continue
                        parsed = yaml.safe_load(text) or {}
                        m_id = _validate_safe_id(
                            re.sub(r"[^a-zA-Z0-9_-]+", "_", str(parsed.get("id") or f"km_{safe_stem}")).strip("_")
                        )
                        parsed["id"] = m_id
                        normalized_yaml = yaml.safe_dump(parsed, allow_unicode=True, sort_keys=False)
                        target_f = _assert_under(settings.DATA_DIR / "models" / f"{m_id}.yaml", data_root)
                        _atomic_write_text(target_f, normalized_yaml)
                        rec = engine.process_model_file(
                            target_f,
                            output_dir=settings.OUTPUT_DIR / "models",
                            puml_dir=settings.DATA_DIR / "models" / "puml",
                            include_dual=bool(req.dual_theme),
                            use_cache=False,
                            theme_override=clean_theme,
                        )
                        if rec.get("render_valid"):
                            imported.append({"uid": f"models:{m_id}", "id": m_id, "category": "models"})
                        else:
                            errors.append(f"{fname}: {rec.get('error', '渲染失败')}")
                    elif ext in (".puml", ".iuml", ".plantuml", ".json"):
                        puml_body = text
                        if ext == ".json":
                            json.loads(text)
                            puml_body = f"@startjson\n{text}\n@endjson"
                        sec_ok, sec_err = sec.validate_puml_security(puml_body)
                        if not sec_ok:
                            errors.append(f"{fname}: {sec_err}")
                            continue
                        cat = _classify_puml_dir(puml_body) if ext != ".json" else "activity"
                        if ext == ".json":
                            # Wrap JSON as a structured model or native puml
                            cat = "sequences" if "->" in puml_body else "activity"
                        cat_dir = _assert_under(settings.DATA_DIR / cat, data_root)
                        cat_dir.mkdir(parents=True, exist_ok=True)
                        puml_f = _assert_under(cat_dir / f"{safe_stem}.puml", data_root)
                        _atomic_write_text(puml_f, puml_body + "\n")
                        out_d = settings.OUTPUT_DIR / f"{cat}_diagrams"
                        out_d.mkdir(parents=True, exist_ok=True)
                        ok = native_gen._run_plantuml(puml_f, out_d, cat, theme_override=clean_theme)
                        if ok:
                            imported.append({"uid": f"{cat}:{safe_stem}", "id": safe_stem, "category": cat})
                        else:
                            errors.append(f"{fname}: PlantUML 编译失败")
                    else:
                        errors.append(f"{fname}: 不支持的文件扩展名 {ext}")
                except Exception as exc:
                    errors.append(f"{fname}: {exc}")

            collect_diagrams(settings)
            return {
                "ok": len(imported) > 0,
                "imported": imported,
                "errors": errors,
                "catalog": _build_catalog(),
            }

        res = await asyncio.to_thread(_sync_import)
        if not res["ok"] and res["errors"]:
            raise HTTPException(status_code=400, detail="；".join(res["errors"][:5]))
        return res

    @app.get("/api/themes/{theme_id}/source")
    async def api_get_theme_source(theme_id: str):
        safe_id = _validate_safe_id(theme_id)
        reg = ThemeRegistry(settings.BASE_DIR)
        theme_map = reg.get_theme_map()
        if safe_id not in theme_map:
            raise HTTPException(status_code=404, detail=f"未找到主题: {safe_id}")
        puml_path = _assert_under(settings.BASE_DIR / theme_map[safe_id], settings.BASE_DIR.resolve())
        if not puml_path.is_file():
            raise HTTPException(status_code=404, detail=f"主题文件不存在: {safe_id}")
        return {"id": safe_id, "rel_path": theme_map[safe_id], "content": puml_path.read_text(encoding="utf-8")}

    @app.post("/api/themes/upload")
    async def api_upload_theme(req: UploadThemeRequest):
        def _sync_upload():
            reg = ThemeRegistry(settings.BASE_DIR)
            return reg.register_custom_theme(
                name=req.name,
                content=req.content,
                slug=req.slug,
                plantuml_jar=Path(settings.PLANTUML_JAR),
            )

        try:
            rec = await asyncio.to_thread(_sync_upload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {
            "ok": True,
            "theme": rec,
            "catalog": await asyncio.to_thread(_build_catalog),
        }

    @app.delete("/api/themes/{theme_id}")
    async def api_delete_theme(theme_id: str):
        safe_id = _validate_safe_id(theme_id)

        def _sync_del():
            reg = ThemeRegistry(settings.BASE_DIR)
            deleted = reg.delete_custom_theme(safe_id)
            manifest_path = settings.BASE_DIR / "assets" / "manifest.json"
            with _MANIFEST_LOCK:
                if manifest_path.is_file():
                    try:
                        mf_data = json.loads(manifest_path.read_text(encoding="utf-8"))
                        if isinstance(mf_data, dict) and mf_data.get("_batch_theme") == safe_id:
                            # Mark deleted sentinel so next auto batch build knows to invalidate non-model themed SVGs,
                            # while catalog loader ignores unknown/deleted _batch_theme IDs.
                            mf_data["_batch_theme"] = "__deleted_custom_theme__"
                            _atomic_write_text(manifest_path, json.dumps(mf_data, ensure_ascii=False, indent=2))
                    except Exception:
                        pass
            return deleted

        try:
            deleted = await asyncio.to_thread(_sync_del)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if not deleted:
            raise HTTPException(status_code=404, detail=f"未找到自定义主题: {safe_id}")
        return {
            "ok": True,
            "deleted_id": safe_id,
            "catalog": await asyncio.to_thread(_build_catalog),
        }

    @app.get("/api/source")
    async def api_get_source(category: str = Query(...), id: str = Query(...)):
        safe_id = _validate_safe_id(id)
        data_root = settings.DATA_DIR.resolve()
        engine = DiagramLoopEngine(settings)
        if category == "models":
            mf = _find_model_file(safe_id)
            if not mf or not mf.exists():
                raise HTTPException(status_code=404, detail=f"未找到知识模型: {safe_id}")
            _assert_under(mf, data_root)
            base_resolved = settings.BASE_DIR.resolve()
            if mf.suffix.lower() == ".puml":
                puml_text = mf.read_text(encoding="utf-8")
                rel_p = mf.resolve().relative_to(base_resolved).as_posix()
                return {
                    "category": category,
                    "id": safe_id,
                    "primary_kind": "puml",
                    "yaml_label": "YAML 模型",
                    "yaml_readonly": True,
                    "has_yaml_tab": False,
                    "yaml_content": "",
                    "puml_content": puml_text,
                    "source_path": rel_p,
                    "puml_path": rel_p,
                }
            yaml_text = mf.read_text(encoding="utf-8")
            puml_path = _assert_under(settings.DATA_DIR / "models" / "puml" / f"{safe_id}.puml", data_root)
            if puml_path.exists():
                puml_text = puml_path.read_text(encoding="utf-8")
            else:
                parsed = yaml.safe_load(yaml_text)
                puml_text = engine.compile_model_to_puml(parsed)
            puml_auth = False
            manifest_path = base_resolved / "assets" / "manifest.json"
            if manifest_path.is_file():
                try:
                    puml_auth = bool(
                        json.loads(manifest_path.read_text(encoding="utf-8")).get(safe_id, {}).get("puml_authoritative")
                    )
                except Exception:
                    puml_auth = False
            return {
                "category": category,
                "id": safe_id,
                "primary_kind": "puml" if puml_auth else "yaml",
                "yaml_label": "YAML 模型",
                "yaml_readonly": False,
                "has_yaml_tab": True,
                "yaml_content": yaml_text,
                "puml_content": puml_text,
                "source_path": mf.resolve().relative_to(base_resolved).as_posix(),
                "puml_path": puml_path.resolve().relative_to(base_resolved).as_posix(),
            }
        elif category == "json":
            yaml_f = _assert_under(settings.DATA_DIR / "json" / "json.yaml", data_root)
            puml_f = _assert_under(settings.DATA_DIR / "json" / f"{safe_id}.puml", data_root)
            yaml_text = yaml_f.read_text(encoding="utf-8") if yaml_f.exists() else ""
            puml_text = puml_f.read_text(encoding="utf-8") if puml_f.exists() else ""
            return {
                "category": category,
                "id": safe_id,
                "primary_kind": "json_yaml",
                "yaml_label": "YAML 树数据",
                "yaml_readonly": False,
                "has_yaml_tab": True,
                "yaml_content": yaml_text,
                "puml_content": puml_text,
                "source_path": "data/json/json.yaml",
                "puml_path": f"data/json/{safe_id}.puml",
            }
        elif category in ("wbs", "sequences", "activity", "mindmap"):
            puml_f = _assert_under(settings.DATA_DIR / category / f"{safe_id}.puml", data_root)
            jsonl_f = _assert_under(settings.DATA_DIR / category / f"{safe_id}.jsonl", data_root)
            if not puml_f.exists():
                raise HTTPException(status_code=404, detail=f"未找到 PUML 源文件: {safe_id}")
            puml_text = puml_f.read_text(encoding="utf-8")
            jsonl_text = jsonl_f.read_text(encoding="utf-8") if jsonl_f.exists() else ""
            return {
                "category": category,
                "id": safe_id,
                "primary_kind": "puml",
                "yaml_label": "JSONL 索引 (只读)",
                "yaml_readonly": True,
                "has_yaml_tab": bool(jsonl_text.strip()),
                "yaml_content": jsonl_text,
                "puml_content": puml_text,
                "source_path": f"data/{category}/{safe_id}.jsonl",
                "puml_path": f"data/{category}/{safe_id}.puml",
            }
        else:
            raise HTTPException(status_code=400, detail=f"不支持的分类: {category}")

    @app.post("/api/validate")
    async def api_validate(req: ValidateRequest):
        t0 = time.perf_counter()
        engine = DiagramLoopEngine(settings)
        result = await asyncio.to_thread(
            engine.validate_raw_content, req.content, req.kind, req.category
        )
        result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return result

    @app.post("/api/optimize-layout")
    async def api_optimize_layout(req: OptimizeLayoutRequest):
        preset_map = {
            "auto": ("auto", "auto"),
            "lr_polyline": ("lr", "polyline"),
            "lr_ortho": ("lr", "ortho"),
            "tb_ortho": ("tb", "ortho"),
            "tb_polyline": ("tb", "polyline"),
            "tb_spline": ("tb", "spline"),
        }
        direction, routing = preset_map.get(req.preset, ("auto", "ortho"))
        if req.kind in ("yaml", "yml"):
            layout_block = (
                "layout:\n"
                f"  direction: {direction}\n"
                f"  routing: {routing}\n"
                "  compact: true"
            )
            text = req.content
            if re.search(r"(?m)^layout:\s*$", text):
                updated = re.sub(
                    r"(?ms)^layout:\s*\n(?:[ \t]+[^\n]*\n?)*",
                    layout_block + "\n",
                    text,
                    count=1,
                )
            elif re.search(r"(?m)^theme:\s*.+$", text):
                updated = re.sub(
                    r"(?m)^(theme:\s*.+)$",
                    rf"\1\n\n{layout_block}",
                    text,
                    count=1,
                )
            else:
                updated = text.rstrip() + f"\n\n{layout_block}\n"
            return {"ok": True, "optimized": updated, "changed": updated != text}

        optimized = optimize_raw_puml_layout(
            req.content, routing=routing, direction=direction, category_hint=req.category
        )
        return {"ok": True, "optimized": optimized, "changed": optimized != req.content}

    @app.post("/api/save")
    async def api_save_and_render(req: SaveAssetRequest):
        safe_id = _validate_safe_id(req.id)
        data_root = settings.DATA_DIR.resolve()
        t0 = time.perf_counter()
        engine = DiagramLoopEngine(settings)

        def _sync_save() -> Dict[str, Any]:
            if req.category == "models":
                mf = _find_model_file(safe_id)
                if not mf:
                    raise ValueError(f"模型不存在: {safe_id}")
                _assert_under(mf, data_root)

                if mf.suffix.lower() == ".puml":
                    val = engine.validate_raw_content(req.content, "puml")
                    if not val["valid"]:
                        return {"ok": False, "validation": val, "error": val["message"]}
                    _atomic_write_text(mf, req.content)
                    rec = engine.process_puml_model_file(
                        mf,
                        output_dir=settings.OUTPUT_DIR / "models",
                        model_id=safe_id,
                        include_dual=bool(req.dual_theme),
                        puml_authoritative=True,
                    )
                    if not rec.get("render_valid", False):
                        return {"ok": False, "validation": val, "error": rec.get("error", "SVG 渲染失败")}
                    dual_info = rec.pop("_dual_info", None)
                    collect_diagrams(settings, settings.OUTPUT_DIR / "models")
                    return {"ok": True, "record": rec, "dual": dual_info, "validation": val}

                if req.edit_target == "yaml":
                    val = engine.validate_raw_content(req.content, "yaml")
                    if not val["valid"]:
                        return {"ok": False, "validation": val, "error": val["message"]}
                    _atomic_write_text(mf, req.content)
                    rec = engine.process_model_file(
                        mf,
                        output_dir=settings.OUTPUT_DIR / "models",
                        puml_dir=settings.DATA_DIR / "models" / "puml",
                        skip_syntax_check=True,
                        include_dual=bool(req.dual_theme),
                        reset_puml_authoritative=True,
                    )
                    dual_info = rec.pop("_dual_info", None)
                    collect_diagrams(settings, settings.OUTPUT_DIR / "models")
                    return {"ok": True, "record": rec, "dual": dual_info, "validation": val}
                else:
                    val = engine.validate_raw_content(req.content, "puml")
                    if not val["valid"]:
                        return {"ok": False, "validation": val, "error": val["message"]}
                    puml_dir = (settings.DATA_DIR / "models" / "puml").resolve()
                    out_dir = (settings.OUTPUT_DIR / "models").resolve()
                    puml_dir.mkdir(parents=True, exist_ok=True)
                    out_dir.mkdir(parents=True, exist_ok=True)
                    puml_path = _assert_under(puml_dir / f"{safe_id}.puml", data_root)
                    _atomic_write_text(puml_path, req.content)
                    src_rel = mf.resolve().relative_to(settings.BASE_DIR.resolve()).as_posix()
                    rec = engine.process_puml_model_file(
                        puml_path,
                        output_dir=out_dir,
                        model_id=safe_id,
                        include_dual=bool(req.dual_theme),
                        puml_authoritative=True,
                        source_model_rel=src_rel,
                    )
                    if not rec.get("render_valid", False):
                        return {"ok": False, "validation": val, "error": rec.get("error", "SVG 渲染失败")}
                    dual_info = rec.pop("_dual_info", None)
                    collect_diagrams(settings, out_dir)
                    return {"ok": True, "record": rec, "dual": dual_info, "validation": val}

            elif req.category in ("wbs", "sequences", "activity", "mindmap"):
                val = engine.validate_raw_content(req.content, "puml", category_hint=req.category)
                if not val["valid"]:
                    return {"ok": False, "validation": val, "error": val["message"]}
                puml_f = _assert_under(settings.DATA_DIR / req.category / f"{safe_id}.puml", data_root)
                _atomic_write_text(puml_f, req.content)
                try:
                    process_puml_files(settings, req.category, verbose=False)
                except Exception:
                    pass
                out_dir = settings.OUTPUT_DIR / f"{req.category}_diagrams"
                gen = AsyncDiagramGenerator()
                ok = gen._run_plantuml(puml_f, out_dir, req.category)
                if not ok:
                    return {"ok": False, "validation": val, "error": "原生模块图表渲染失败"}
                collect_diagrams(settings, out_dir)
                return {"ok": True, "validation": val}

            elif req.category == "json":
                src_dir = settings.DATA_DIR / "json"
                out_dir = settings.OUTPUT_DIR / "json"
                renderer = JsonRenderer()
                if req.edit_target == "yaml":
                    val = engine.validate_raw_content(req.content, "json_yaml")
                    if not val["valid"]:
                        return {"ok": False, "validation": val, "error": val["message"]}
                    yaml_f = _assert_under(src_dir / "json.yaml", data_root)
                    _atomic_write_text(yaml_f, req.content)
                    json_file = src_dir / "json.json"
                    civ_data = CivilizationData(str(yaml_f))
                    formatter = TreeFormatter(Config())
                    formatter.save_to_file(civ_data.civilization_tree, json_file)
                    renderer.create_simple_json_diagram(json_file, out_dir, puml_dir=src_dir)
                    renderer.create_complex_json_diagram(json_file, out_dir, puml_dir=src_dir)
                    collect_diagrams(settings, out_dir)
                    return {"ok": True, "validation": val}
                else:
                    val = engine.validate_raw_content(req.content, "puml", category_hint="json")
                    if not val["valid"]:
                        return {"ok": False, "validation": val, "error": val["message"]}
                    puml_f = _assert_under(src_dir / f"{safe_id}.puml", data_root)
                    _atomic_write_text(puml_f, req.content)
                    svg_out = renderer._render_puml_to_svg(puml_f, output_dir=out_dir)
                    if not svg_out or not svg_out.exists():
                        return {"ok": False, "validation": val, "error": "JSON PUML 矢量渲染失败"}
                    # 同步更新深色变体，避免编辑 PUML 后深色视图滞后
                    dark_src = re.sub(
                        r"(?mi)^\s*!include\s+templates/(?:themes/[\w./-]+\.puml|style\.puml)\s*$",
                        "!include templates/themes/tech_slate.puml",
                        req.content,
                        count=1,
                    )
                    dark_src = re.sub(
                        r"(?ms)<style>.*?</style>",
                        "!include templates/themes/tech_slate.puml",
                        dark_src,
                        count=1,
                    )
                    dark_src = re.sub(
                        r"(?mi)^\s*backgroundColor\s+#[0-9a-fA-F]{6}\s*$",
                        "    backgroundColor #0D1117",
                        dark_src,
                    )
                    if "!include templates/themes/tech_slate.puml" not in dark_src:
                        dark_src = re.sub(
                            r"(?m)^(\s*@start\w+\b[^\n]*)$",
                            r"\1\n!include templates/themes/tech_slate.puml",
                            dark_src,
                            count=1,
                        )
                    renderer._render_dark_json_variant(
                        dark_src, out_dir / "themes" / f"{safe_id}.tech_slate.svg"
                    )
                    collect_diagrams(settings, out_dir)
                    return {"ok": True, "validation": val}

            raise ValueError(f"未知分类: {req.category}")

        res = await asyncio.to_thread(_sync_save)
        res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        res["catalog"] = await asyncio.to_thread(_build_catalog)
        return res

    @app.post("/api/models/create")
    async def api_create_model(req: CreateModelRequest):
        explicit_slug = req.slug.strip()
        explicit_title = req.title.strip()
        clean_slug = re.sub(r"[^a-zA-Z0-9_-]", "_", explicit_slug).strip("_") or f"model_{int(time.time())}"
        dtype = req.diagram_type.lower().strip()
        m_id = clean_slug if clean_slug.startswith("km_") else f"km_{clean_slug}"
        use_puml_mode = (
            req.source_format.strip().lower() == "puml"
            or bool(req.puml_content and req.puml_content.strip() and not (req.yaml_content and req.yaml_content.strip()))
        )

        def _cleanup_partial_model(mid: str, src_path: Path) -> None:
            _model_yaml_cache.pop(str(src_path.resolve()), None)
            theme_files = [
                p
                for th in ThemeRegistry(settings.BASE_DIR).get_theme_map()
                for p in (
                    settings.DATA_DIR / "models" / "puml" / "themes" / f"{mid}.{th}.puml",
                    settings.OUTPUT_DIR / "models" / "themes" / f"{mid}.{th}.svg",
                )
            ]
            for p in [
                src_path,
                settings.DATA_DIR / "models" / "puml" / f"{mid}.puml",
                settings.OUTPUT_DIR / "models" / f"{mid}.svg",
                settings.OUTPUT_DIR / "all" / f"{mid}.svg",
                *theme_files,
            ]:
                if p.exists() and p.is_file():
                    try:
                        p.unlink()
                    except OSError:
                        pass

        if use_puml_mode:
            from utils.plantuml_pipe import compile_native_puml_with_theme

            raw_puml = (req.puml_content or "").strip()
            if not raw_puml:
                raw_puml = STARTER_TEMPLATES.get(dtype, STARTER_TEMPLATES["component"]).get("puml", "")
            chosen_theme = (req.theme or "classic_ivory").strip().lower()
            raw_puml = compile_native_puml_with_theme(raw_puml, "models", chosen_theme)
            if explicit_title:
                if re.search(r"(?mi)^\s*title\s+.+$", raw_puml):
                    raw_puml = re.sub(
                        r"(?mi)^\s*title\s+.+$",
                        lambda _: f"title {explicit_title}",
                        raw_puml,
                        count=1,
                    )
                else:
                    raw_puml = re.sub(
                        r"(?m)^(\s*@start\w+\b[^\n]*)$",
                        lambda m0: f"{m0.group(1)}\ntitle {explicit_title}",
                        raw_puml,
                        count=1,
                    )
            raw_puml = re.sub(
                r'(\$model_meta\()"[^"]*"',
                rf'\1"{m_id}"',
                raw_puml,
                count=1,
            )
            target_puml = settings.DATA_DIR / "models" / f"{m_id}.puml"
            if target_puml.exists() or _find_model_file(m_id) is not None:
                raise HTTPException(status_code=409, detail=f"模型已存在: {m_id}")

            def _sync_create_puml() -> Dict[str, Any]:
                engine = DiagramLoopEngine(settings)
                val = engine.validate_raw_content(raw_puml, "puml")
                if not val["valid"]:
                    return {"ok": False, "error": val["message"], "validation": val}
                target_puml.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write_text(target_puml, raw_puml + "\n")
                try:
                    rec = engine.process_puml_model_file(
                        target_puml,
                        output_dir=settings.OUTPUT_DIR / "models",
                        model_id=m_id,
                        include_dual=bool(req.dual_theme),
                        puml_authoritative=True,
                    )
                    if not rec.get("render_valid", True):
                        _cleanup_partial_model(m_id, target_puml)
                        return {"ok": False, "error": rec.get("error", "SVG 渲染失败")}
                    rec.pop("_dual_info", None)
                    collect_diagrams(settings, settings.OUTPUT_DIR / "models")
                    return {"ok": True, "id": rec["id"], "record": rec}
                except Exception:
                    _cleanup_partial_model(m_id, target_puml)
                    raise

            res = await asyncio.to_thread(_sync_create_puml)
            if not res.get("ok"):
                raise HTTPException(status_code=400, detail=res.get("error", "创建 PlantUML 模型失败"))
            res["catalog"] = await asyncio.to_thread(_build_catalog)
            return res

        if req.yaml_content and req.yaml_content.strip():
            raw_yaml = req.yaml_content
            try:
                parsed_custom = yaml.safe_load(raw_yaml)
            except Exception:
                parsed_custom = None
            if isinstance(parsed_custom, dict):
                cur_id = str(parsed_custom.get("id") or "").strip()
                if explicit_slug or not cur_id or cur_id.startswith("km_custom_"):
                    raw_yaml = re.sub(r"(?m)^id:\s*.*$", f"id: {m_id}", raw_yaml, count=1) if re.search(r"(?m)^id:\s*", raw_yaml) else f"id: {m_id}\n{raw_yaml}"
                else:
                    m_id = cur_id
                    clean_slug = re.sub(r"[^a-zA-Z0-9_-]", "_", cur_id).strip("_") or clean_slug
                if explicit_title:
                    if re.search(r"(?m)^title:\s*", raw_yaml):
                        raw_yaml = re.sub(r"(?m)^title:\s*.*$", lambda _: f"title: {explicit_title}", raw_yaml, count=1)
                    else:
                        raw_yaml = f"title: {explicit_title}\n{raw_yaml}"
                if req.theme and re.search(r"(?m)^theme:\s*", raw_yaml):
                    raw_yaml = re.sub(r"(?m)^theme:\s*.*$", f"theme: {req.theme}", raw_yaml, count=1)
                if parsed_custom.get("diagram_type"):
                    dtype = str(parsed_custom["diagram_type"]).lower().strip()
        else:
            tpl = STARTER_TEMPLATES.get(dtype, STARTER_TEMPLATES["component"])["yaml"]
            parsed_tpl = yaml.safe_load(tpl)
            parsed_tpl["id"] = m_id
            parsed_tpl["title"] = explicit_title or f"DiagramLoop｜{m_id}"
            parsed_tpl["theme"] = req.theme
            parsed_tpl.setdefault("metadata", {})["updated_at"] = datetime.now().strftime("%Y-%m-%d")
            raw_yaml = yaml.safe_dump(parsed_tpl, allow_unicode=True, sort_keys=False)

        file_name = f"{dtype}_{clean_slug.replace('km_', '')}.yaml"
        target_yaml = settings.DATA_DIR / "models" / file_name
        if target_yaml.exists() or _find_model_file(m_id) is not None:
            raise HTTPException(status_code=409, detail=f"模型文件已存在: {file_name}")

        def _sync_create() -> Dict[str, Any]:
            engine = DiagramLoopEngine(settings)
            val = engine.validate_raw_content(raw_yaml, "yaml")
            if not val["valid"]:
                return {"ok": False, "error": val["message"], "validation": val}

            target_yaml.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_text(target_yaml, raw_yaml)
            try:
                rec = engine.process_model_file(
                    target_yaml,
                    output_dir=settings.OUTPUT_DIR / "models",
                    puml_dir=settings.DATA_DIR / "models" / "puml",
                    skip_syntax_check=True,
                    include_dual=bool(req.dual_theme),
                )
                if not rec.get("render_valid", True):
                    _cleanup_partial_model(m_id, target_yaml)
                    return {"ok": False, "error": rec.get("error", "SVG 渲染失败")}
                rec.pop("_dual_info", None)
                collect_diagrams(settings, settings.OUTPUT_DIR / "models")
                return {"ok": True, "id": rec["id"], "record": rec}
            except Exception:
                _cleanup_partial_model(m_id, target_yaml)
                raise

        res = await asyncio.to_thread(_sync_create)
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=res.get("error", "创建模型失败"))
        res["catalog"] = await asyncio.to_thread(_build_catalog)
        return res

    @app.post("/api/models/{item_id}/dual-render")
    async def api_dual_render(item_id: str):
        safe_id = _validate_safe_id(item_id)
        t0 = time.perf_counter()
        mf = _find_model_file(safe_id)
        if not mf:
            raise HTTPException(status_code=404, detail=f"未找到知识模型: {safe_id}")
        _assert_under(mf, settings.DATA_DIR.resolve())

        def _run_dual():
            engine = DiagramLoopEngine(settings)
            puml_override = settings.DATA_DIR / "models" / "puml" / f"{safe_id}.puml"
            manifest_path = settings.BASE_DIR / "assets" / "manifest.json"
            puml_auth = False
            if manifest_path.is_file():
                try:
                    puml_auth = bool(
                        json.loads(manifest_path.read_text(encoding="utf-8")).get(safe_id, {}).get("puml_authoritative")
                    )
                except Exception:
                    puml_auth = False
            if mf.suffix.lower() == ".puml":
                return engine.render_dual_theme_puml_variants(mf.read_text(encoding="utf-8"), safe_id, ["nord_light", "tech_slate"])
            if puml_auth and puml_override.is_file():
                return engine.render_dual_theme_puml_variants(puml_override.read_text(encoding="utf-8"), safe_id, ["nord_light", "tech_slate"])
            return engine.render_dual_theme_variants(mf, ["nord_light", "tech_slate"])

        try:
            dual_res = await asyncio.to_thread(_run_dual)
        except (SecurityError, Exception) as e:
            raise HTTPException(status_code=400, detail=str(e))

        return {
            "ok": True,
            "id": safe_id,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "dual": dual_res,
            "catalog": await asyncio.to_thread(_build_catalog),
        }

    @app.post("/api/models/{item_id}/clone")
    async def api_clone_model(item_id: str, req: Optional[CloneModelRequest] = None):
        safe_id = _validate_safe_id(item_id)
        req_obj = req or CloneModelRequest()
        mf = _find_model_file(safe_id)
        if not mf or not mf.exists():
            raise HTTPException(status_code=404, detail=f"未找到源知识模型: {safe_id}")
        _assert_under(mf, settings.DATA_DIR.resolve())

        raw_text = mf.read_text(encoding="utf-8")
        is_pure_puml = mf.suffix.lower() == ".puml"
        puml_override = settings.DATA_DIR / "models" / "puml" / f"{safe_id}.puml"
        manifest_path = settings.BASE_DIR / "assets" / "manifest.json"
        puml_auth = False
        if not is_pure_puml and manifest_path.is_file():
            try:
                puml_auth = bool(
                    json.loads(manifest_path.read_text(encoding="utf-8")).get(safe_id, {}).get("puml_authoritative")
                )
            except Exception:
                puml_auth = False

        if is_pure_puml or (puml_auth and puml_override.is_file()):
            src_puml_text = raw_text if is_pure_puml else puml_override.read_text(encoding="utf-8")
            pmeta = DiagramLoopEngine.extract_puml_meta(src_puml_text, safe_id)
            base_title = pmeta.get("title") or safe_id
            raw_slug = (req_obj.slug or "").strip()
            clean_base = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_slug).strip("_") if raw_slug else f"{safe_id.replace('km_', '')}_copy"
            candidate_slug = clean_base
            seq_n = 2
            while True:
                cand_id = candidate_slug if candidate_slug.startswith("km_") else f"km_{candidate_slug}"
                cand_puml = settings.DATA_DIR / "models" / f"{cand_id}.puml"
                if not cand_puml.exists() and _find_model_file(cand_id) is None:
                    new_id = cand_id
                    target_puml = cand_puml
                    break
                candidate_slug = f"{clean_base}_{seq_n}"
                seq_n += 1

            new_title = (req_obj.title or "").strip() or f"{base_title} (副本)"
            cloned_puml = src_puml_text
            if re.search(r"(?mi)^\s*title\s+.+$", cloned_puml):
                cloned_puml = re.sub(r"(?mi)^\s*title\s+.+$", lambda _: f"title {new_title}", cloned_puml, count=1)
            cloned_puml = re.sub(r'(\$model_meta\()"[^"]*"', rf'\1"{new_id}"', cloned_puml, count=1)

            def _sync_clone_puml() -> Dict[str, Any]:
                engine = DiagramLoopEngine(settings)
                _atomic_write_text(target_puml, cloned_puml)
                rec = engine.process_puml_model_file(
                    target_puml,
                    output_dir=settings.OUTPUT_DIR / "models",
                    model_id=new_id,
                    include_dual=bool(req_obj.dual_theme),
                    puml_authoritative=True,
                )
                rec.pop("_dual_info", None)
                collect_diagrams(settings, settings.OUTPUT_DIR / "models")
                return {"ok": True, "id": rec["id"], "record": rec}

            res = await asyncio.to_thread(_sync_clone_puml)
            res["catalog"] = await asyncio.to_thread(_build_catalog)
            return res

        parsed = _load_parsed_model(mf)
        dtype = str(parsed.get("diagram_type", "component")).lower().strip()
        base_title = str(parsed.get("title") or safe_id)

        raw_slug = (req_obj.slug or "").strip()
        if raw_slug:
            clean_base = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_slug).strip("_")
        else:
            clean_base = f"{safe_id.replace('km_', '')}_copy"

        candidate_slug = clean_base
        seq_n = 2
        while True:
            cand_id = candidate_slug if candidate_slug.startswith("km_") else f"km_{candidate_slug}"
            cand_file = settings.DATA_DIR / "models" / f"{dtype}_{candidate_slug.replace('km_', '')}.yaml"
            if not cand_file.exists() and _find_model_file(cand_id) is None:
                new_id = cand_id
                target_yaml = cand_file
                break
            candidate_slug = f"{clean_base}_{seq_n}"
            seq_n += 1

        new_title = (req_obj.title or "").strip() or f"{base_title} (副本)"
        cloned_yaml = (
            re.sub(r"(?m)^id:\s*.*$", f"id: {new_id}", raw_text, count=1)
            if re.search(r"(?m)^id:\s*", raw_text)
            else f"id: {new_id}\n{raw_text}"
        )
        if re.search(r"(?m)^title:\s*", cloned_yaml):
            cloned_yaml = re.sub(r"(?m)^title:\s*.*$", lambda _: f'title: "{new_title}"', cloned_yaml, count=1)
        else:
            cloned_yaml = f'title: "{new_title}"\n{cloned_yaml}'

        def _sync_clone() -> Dict[str, Any]:
            engine = DiagramLoopEngine(settings)
            _atomic_write_text(target_yaml, cloned_yaml)
            try:
                rec = engine.process_model_file(
                    target_yaml,
                    output_dir=settings.OUTPUT_DIR / "models",
                    puml_dir=settings.DATA_DIR / "models" / "puml",
                    skip_syntax_check=True,
                    include_dual=bool(req_obj.dual_theme),
                )
                rec.pop("_dual_info", None)
                collect_diagrams(settings, settings.OUTPUT_DIR / "models")
                return {"ok": True, "id": rec["id"], "record": rec}
            except Exception:
                _model_yaml_cache.pop(str(target_yaml.resolve()), None)
                for p in [
                    target_yaml,
                    settings.DATA_DIR / "models" / "puml" / f"{new_id}.puml",
                    settings.DATA_DIR / "models" / "puml" / "themes" / f"{new_id}.nord_light.puml",
                    settings.DATA_DIR / "models" / "puml" / "themes" / f"{new_id}.tech_slate.puml",
                    settings.OUTPUT_DIR / "models" / f"{new_id}.svg",
                    settings.OUTPUT_DIR / "models" / "themes" / f"{new_id}.nord_light.svg",
                    settings.OUTPUT_DIR / "models" / "themes" / f"{new_id}.tech_slate.svg",
                    settings.OUTPUT_DIR / "all" / f"{new_id}.svg",
                ]:
                    if p.exists() and p.is_file():
                        try:
                            p.unlink()
                        except OSError:
                            pass
                raise

        res = await asyncio.to_thread(_sync_clone)
        res["catalog"] = await asyncio.to_thread(_build_catalog)
        return res

    @app.delete("/api/models/{item_id}")
    async def api_delete_model(item_id: str):
        safe_id = _validate_safe_id(item_id)
        mf = _find_model_file(safe_id)
        if not mf or not mf.exists():
            raise HTTPException(status_code=404, detail=f"未找到知识模型: {safe_id}")
        _assert_under(mf, settings.DATA_DIR.resolve())

        parsed = _load_parsed_model(mf)
        m_id = str(parsed.get("id") or safe_id)

        def _sync_delete() -> None:
            _model_yaml_cache.pop(str(mf.resolve()), None)
            theme_files = [
                p
                for th in ThemeRegistry(settings.BASE_DIR).get_theme_map()
                for p in (
                    settings.DATA_DIR / "models" / "puml" / "themes" / f"{m_id}.{th}.puml",
                    settings.OUTPUT_DIR / "models" / "themes" / f"{m_id}.{th}.svg",
                )
            ]
            candidates = [
                mf,
                settings.DATA_DIR / "models" / "puml" / f"{m_id}.puml",
                settings.OUTPUT_DIR / "models" / f"{m_id}.svg",
                settings.OUTPUT_DIR / "all" / f"{m_id}.svg",
                *theme_files,
            ]
            for p in candidates:
                if p.exists() and p.is_file():
                    try:
                        p.unlink()
                    except OSError:
                        pass
            DiagramLoopEngine(settings).remove_asset_record(m_id)

        await asyncio.to_thread(_sync_delete)
        return {
            "ok": True,
            "deleted_id": m_id,
            "catalog": await asyncio.to_thread(_build_catalog),
        }

    @app.get("/api/batch/stream")
    async def api_batch_stream(
        categories: str = Query("models,wbs,sequences,activity,mindmap,json"),
        dual_theme: bool = Query(False),
        force: bool = Query(False),
        theme: str = Query("auto"),
    ):
        selected_cats = [c.strip() for c in categories.split(",") if c.strip() in CATEGORY_LABELS]
        if not selected_cats:
            selected_cats = list(CATEGORY_LABELS.keys())

        theme_reg = ThemeRegistry(settings.BASE_DIR)
        known_themes = theme_reg.get_theme_map()
        raw_th = (theme or "auto").strip().lower()
        clean_theme = raw_th if (raw_th not in ("", "auto") and raw_th in known_themes) else None

        manifest_path = settings.BASE_DIR / "assets" / "manifest.json"
        prev_batch_theme: Optional[str] = None
        prev_cat_themes: Dict[str, str] = {}
        if manifest_path.is_file():
            try:
                mf_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(mf_raw, dict):
                    prev_batch_theme = mf_raw.get("_batch_theme")
                    if isinstance(mf_raw.get("_cat_themes"), dict):
                        prev_cat_themes = {str(k): str(v) for k, v in mf_raw["_cat_themes"].items()}
            except Exception:
                prev_batch_theme = None
        target_theme_token = clean_theme or "auto"
        theme_switched = clean_theme != prev_batch_theme

        async def event_generator():
            t_start = time.perf_counter()
            tasks_queue: List[Dict[str, Any]] = []

            for cat in selected_cats:
                if cat == "models":
                    models_dir = settings.DATA_DIR / "models"
                    if models_dir.exists():
                        for mf in sorted(
                            list(models_dir.glob("*.yaml"))
                            + list(models_dir.glob("*.yml"))
                            + list(models_dir.glob("*.json"))
                            + list(models_dir.glob("*.puml"))
                        ):
                            tasks_queue.append({"cat": "models", "file": mf, "label": mf.name})
                elif cat in ("wbs", "sequences", "activity", "mindmap"):
                    src_dir = settings.DATA_DIR / cat
                    if src_dir.exists():
                        try:
                            await asyncio.to_thread(process_puml_files, settings, cat, False)
                        except Exception:
                            pass
                        for pf in sorted(src_dir.glob("*.puml")):
                            tasks_queue.append({"cat": cat, "file": pf, "label": pf.name})
                elif cat == "json":
                    src_dir = settings.DATA_DIR / "json"
                    if src_dir.exists():
                        for yf in sorted(src_dir.glob("*.yaml")):
                            tasks_queue.append({"cat": "json", "file": yf, "variant": "simple", "label": f"{yf.stem}_simple.svg"})
                            tasks_queue.append({"cat": "json", "file": yf, "variant": "complex", "label": f"{yf.stem}_complex.svg"})

            total = len(tasks_queue)
            yield f"data: {json.dumps({'type': 'start', 'total': total, 'categories': selected_cats, 'dual_theme': dual_theme, 'theme': clean_theme or 'auto'}, ensure_ascii=False)}\n\n"

            engine = DiagramLoopEngine(settings)
            native_gen = AsyncDiagramGenerator()
            json_renderer = JsonRenderer()
            success_count = 0
            cached_count = 0
            force_non_models = force or theme_switched or (clean_theme is not None)

            for idx, task in enumerate(tasks_queue, start=1):
                cat = task["cat"]
                fpath: Path = task["file"]
                t_item = time.perf_counter()

                def _exec_single(c=cat, fp=fpath):
                    if c == "models":
                        rec = engine.process_model_file(
                            fp,
                            output_dir=settings.OUTPUT_DIR / "models",
                            puml_dir=settings.DATA_DIR / "models" / "puml",
                            include_dual=bool(dual_theme),
                            use_cache=not force,
                            theme_override=clean_theme,
                        )
                        rec.pop("_dual_info", None)
                        was_cached = bool(rec.get("cached", False))
                        ok = bool(rec.get("render_valid", False))
                        return ok, f"{rec.get('id', fp.stem)}.svg", rec.get("size", "-"), rec.get("error"), was_cached
                    elif c in ("wbs", "sequences", "activity", "mindmap"):
                        cat_switched = prev_cat_themes.get(c, "auto") != target_theme_token
                        out_d = settings.OUTPUT_DIR / f"{c}_diagrams"
                        out_d.mkdir(parents=True, exist_ok=True)
                        svg_p = out_d / f"{fp.stem}_{c}.svg"
                        dark_svg_p = out_d / "themes" / f"{fp.stem}_{c}.tech_slate.svg"
                        puml_src = fp if fp.suffix.lower() == ".puml" else fp.with_suffix(".puml")
                        if (
                            not (force_non_models or cat_switched)
                            and svg_p.exists()
                            and dark_svg_p.exists()
                            and puml_src.exists()
                            and svg_p.stat().st_mtime_ns >= puml_src.stat().st_mtime_ns
                            and dark_svg_p.stat().st_mtime_ns >= puml_src.stat().st_mtime_ns
                        ):
                            sz = f"{svg_p.stat().st_size / 1024:.1f} KB"
                            return True, svg_p.name, sz, None, True
                        ok = native_gen._run_plantuml(puml_src, out_d, c, theme_override=clean_theme)
                        sz = f"{svg_p.stat().st_size / 1024:.1f} KB" if ok and svg_p.exists() else "-"
                        return ok, svg_p.name, sz, None if ok else "渲染失败", False
                    elif c == "json":
                        cat_switched = prev_cat_themes.get("json", "auto") != target_theme_token
                        src_d = settings.DATA_DIR / "json"
                        out_d = settings.OUTPUT_DIR / "json"
                        json_f = src_d / f"{fp.stem}.json"
                        variant = task.get("variant", "simple")
                        expected_svg = out_d / f"{fp.stem}_{variant}.svg"
                        expected_dark_svg = out_d / "themes" / f"{fp.stem}_{variant}.tech_slate.svg"
                        if (
                            not (force_non_models or cat_switched)
                            and expected_svg.exists()
                            and expected_dark_svg.exists()
                            and fp.exists()
                            and expected_svg.stat().st_mtime_ns >= fp.stat().st_mtime_ns
                            and expected_dark_svg.stat().st_mtime_ns >= fp.stat().st_mtime_ns
                        ):
                            sz = f"{expected_svg.stat().st_size / 1024:.1f} KB"
                            return True, expected_svg.name, sz, None, True
                        if variant == "simple":
                            civ = CivilizationData(str(fp))
                            TreeFormatter(Config()).save_to_file(civ.civilization_tree, json_f)
                            svg_out = json_renderer.create_simple_json_diagram(
                                json_f, out_d, puml_dir=src_d, theme_override=clean_theme
                            )
                        else:
                            if not json_f.exists():
                                civ = CivilizationData(str(fp))
                                TreeFormatter(Config()).save_to_file(civ.civilization_tree, json_f)
                            svg_out = json_renderer.create_complex_json_diagram(
                                json_f, out_d, puml_dir=src_d, theme_override=clean_theme
                            )
                        ok = bool(svg_out and svg_out.exists())
                        sz = f"{svg_out.stat().st_size / 1024:.1f} KB" if ok and svg_out else "-"
                        return ok, f"{fp.stem}_{variant}.svg", sz, None if ok else "JSON 图表渲染失败", False
                    return False, fp.name, "-", "未知类型", False

                try:
                    ok, out_name, sz, err, was_cached = await asyncio.to_thread(_exec_single)
                except Exception as exc:
                    ok, out_name, sz, err, was_cached = False, fpath.name, "-", str(exc), False

                if ok:
                    success_count += 1
                if was_cached:
                    cached_count += 1

                dt_item = round(time.perf_counter() - t_item, 3)
                pct = int(round(idx / max(total, 1) * 100))
                dual_tag = " + 双主题对比" if (cat == "models" and dual_theme and ok) else ""
                cache_tag = " · 增量缓存命中" if was_cached else f" · {dt_item}s"
                log_line = (
                    f"✓ [{CATEGORY_LABELS[cat]}] {out_name} ({sz}{dual_tag}){cache_tag}"
                    if ok
                    else f"✗ [{CATEGORY_LABELS[cat]}] {out_name} 失败: {err}"
                )

                payload = {
                    "type": "progress",
                    "current": idx,
                    "total": total,
                    "percent": pct,
                    "ok": ok,
                    "cached": was_cached,
                    "item": out_name,
                    "category": cat,
                    "size": sz,
                    "item_elapsed": dt_item,
                    "log": log_line,
                }
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

            # 批次末尾持久化全局批量主题状态并汇总同步至 output/all
            def _persist_batch_theme_meta() -> None:
                with _MANIFEST_LOCK:
                    mf_data: Dict[str, Any] = {}
                    if manifest_path.is_file():
                        try:
                            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                            if isinstance(loaded, dict):
                                mf_data = loaded
                        except Exception:
                            mf_data = {}
                    cat_map = dict(mf_data.get("_cat_themes")) if isinstance(mf_data.get("_cat_themes"), dict) else {}
                    for sc in selected_cats:
                        cat_map[sc] = target_theme_token
                    mf_data["_cat_themes"] = cat_map
                    if clean_theme:
                        mf_data["_batch_theme"] = clean_theme
                        mf_data["_batch_categories"] = selected_cats
                    else:
                        mf_data.pop("_batch_theme", None)
                        mf_data.pop("_batch_categories", None)
                    _atomic_write_text(manifest_path, json.dumps(mf_data, ensure_ascii=False, indent=2))

            await asyncio.to_thread(_persist_batch_theme_meta)
            await asyncio.to_thread(collect_diagrams, settings)

            total_elapsed = round(time.perf_counter() - t_start, 2)
            theme_note = f"，统一主题: {theme_reg.get_theme(clean_theme)['name']}" if clean_theme else ""
            done_payload = {
                "type": "complete",
                "success_count": success_count,
                "cached_count": cached_count,
                "total": total,
                "elapsed": total_elapsed,
                "theme": clean_theme or "auto",
                "log": f"✦ 批量生产全部完成：{success_count}/{total} 项成功（缓存命中 {cached_count} 项{theme_note}），总耗时 {total_elapsed}s",
            }
            yield f"data: {json.dumps(done_payload, ensure_ascii=False)}\n\n"

        return StreamingResponse(event_generator(), media_type="text/event-stream")

    @app.get("/api/export/zip")
    async def api_export_zip(
        categories: str = Query("models,wbs,sequences,activity,mindmap,json"),
        include_dual: bool = Query(True),
    ):
        selected_cats = {c.strip() for c in categories.split(",") if c.strip()}

        def _build_zip_bytes() -> bytes:
            buf = io.BytesIO()
            cat_dir_map = {
                "models": settings.OUTPUT_DIR / "models",
                "wbs": settings.OUTPUT_DIR / "wbs_diagrams",
                "sequences": settings.OUTPUT_DIR / "sequences_diagrams",
                "activity": settings.OUTPUT_DIR / "activity_diagrams",
                "mindmap": settings.OUTPUT_DIR / "mindmap_diagrams",
                "json": settings.OUTPUT_DIR / "json",
            }
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for cat, folder in cat_dir_map.items():
                    if selected_cats and cat not in selected_cats:
                        continue
                    if folder.exists():
                        for svg_f in sorted(folder.glob("*.svg")):
                            zf.write(svg_f, arcname=f"{cat}/{svg_f.name}")
                        if include_dual:
                            sub_themes = folder / "themes"
                            if sub_themes.exists():
                                arc_sub = "dual_themes" if cat == "models" else "dark_themes"
                                for svg_f in sorted(sub_themes.glob("*.svg")):
                                    zf.write(svg_f, arcname=f"{cat}/{arc_sub}/{svg_f.name}")
            buf.seek(0)
            return buf.getvalue()

        raw_bytes = await asyncio.to_thread(_build_zip_bytes)
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        headers = {
            "Content-Disposition": f'attachment; filename="AutoPlant_SVG_Pack_{stamp}.zip"'
        }
        return StreamingResponse(io.BytesIO(raw_bytes), media_type="application/zip", headers=headers)

    return app
