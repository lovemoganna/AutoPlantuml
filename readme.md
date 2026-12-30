# AutoPlant — 架构图库与精密制图工作台

结构化知识建模与 PlantUML 矢量图表工作台。支持 **原生 PlantUML 语法直建与双模编辑（PlantUML / YAML）**、**全库默认 `templates/style.puml` 暖纸象牙统一主题**、**常驻热 JVM 亚秒级增量编译**、**浅色 / 岩板深色双主题光学对比** 与无损 SVG / 高清 PNG 资产交付。

- **在线预览（GitHub Pages 静态图库）**：https://lovemoganna.github.io/AutoPlantuml/
- **本地完整工作台**：`python app.py --open`（默认监听 `http://127.0.0.1:8000`）

---

## 核心能力

- **脱离 Python 环境的双轨批量构建（本地零 Python CLI + GitHub Pages 纯网页批量构建）**：
  - **GitHub Pages 网页端完整批量构建与在线创作**：静态部署站点内置前端自包含编译器（`web/static/web_compiler.js`），无需任何 Python 后端即可在网页端**一次多选批量导入 `.puml` / `.yaml` / `.json` 源码**、新建/克隆/编辑保存 12 类知识模型、内联任意预设或上传的自定义 `.puml` 主题与公共宏，支持 **Kroki 云端矢量编译**、**私有自定义编译端点**（含 `POST /api/plantuml/svg` 跨源支持）与 **离线极速矢量换肤** 三档引擎自由切换，并在浏览器内存直接生成 `.zip` 矢量包。
  - **零 Python 跨平台单 JVM 批量构建器**（`build.cmd` / `build.ps1` / `build.sh`）：仅需 Java 11+ 与仓库内置 `plantuml.jar`，无需安装 Python / pip 即可多线程并发编译全部 6 大分类 23 幅图表、注入任意预设或自定义 `.puml` 主题并打包 `.zip`。
- **全库默认 `templates/style.puml` + 8 套预设主题 + 自定义 `.puml` 主题上传**：全库 23 幅图表与 12 类新建模板默认统一采用 `templates/style.puml`（`classic_ivory` 暖纸象牙），同时内置 `nord_light`（极地白）、`tech_slate`（岩板黑）、`vermilion_paper`（朱砂图志）、`linear_indigo`（星云靛蓝）、`emerald_mint`（翡翠森林）、`amethyst_dark`（暗夜紫晶）、`tokyo_night`（东京夜幕）共 8 套主题；支持一键下载 `.puml` 主题模板、上传自定义 `.puml` 主题并对全部分类统一渲染。
- **原生 PlantUML 直建与无强制 YAML 编辑台**：「新建知识模型」默认支持直接编写或粘贴 **PlantUML 语法**（生成零 `.yaml` 依赖的纯 `.puml` 模型，亦可切换至 `YAML 模型`）；编辑台对纯 `.puml` 与双源模型均开放完整的主题切换、排版优化、克隆与保存能力，在 `PlantUML` 标签页保存后自动作为权威源码保留，不会被批量构建覆盖。
- **高密度展厅与目录双视图**：`1560px` 版心 4 列紧凑图志画廊与通栏简洁清单自由切换，支持多关键词分词高亮检索、图表谱系筛选、双色过滤与 URL Hash 深链接直达。
- **专注制图编辑台**：左码右图可调分栏，内置单遍无冲突语法高亮、常驻热 JVM (`-pipe`) 实时语法预检、行号报错双向跳转、跨标签页 `localStorage` 草稿冲突检测以及 LCS 逐块还原（Per-Hunk Revert）变更对比。
- **SVG 矢量后处理与智能防遮挡布线**：自动注入圆角正交折线、柔和阴影滤镜与连线标签几何避让算法，确保节点文字与构造型零遮挡。

---

## 图表谱系预览

### 组件拓扑与领域类图

| 企业私有大模型 RAG 零信任数据流拓扑 | 领域驱动设计 (DDD) 知识网格聚合根模型 |
| --- | --- |
| ![RAG 零信任拓扑](./output/all/km_zerotrust_rag.svg) | ![DDD 领域类图](./output/all/km_ddd_knowledge_mesh.svg) |

### 并发状态机、铁路语法图与数字时序波形

| 自治智能体认知求解状态机 | 神经符号指令集 EBNF 语法规约 |
| --- | --- |
| ![智能体状态机](./output/all/km_agent_cognitive_loop.svg) | ![EBNF 语法图](./output/all/km_agent_dsl_grammar.svg) |

| Raft 分布式共识微秒波形图 | 跨服务变更传播与自动化验证时序 |
| --- | --- |
| ![Raft 时序波形](./output/all/km_raft_consensus_timing.svg) | ![变更传播时序](./output/all/km_sequence_propagation.svg) |

---

## 快速开始

### 环境依赖

- Python 3.10+
- Java Runtime Environment (JRE 11+)
- Graphviz（用于组件图、类图与状态机拓扑布局）

### 零 Python 独立批量构建（仅需 Java 11+，无需安装 Python）

```bash
# Windows (CMD / PowerShell)
.\build.cmd --dual
.\build.ps1 --theme vermilion_paper --zip .\AutoPlant_Vermilion.zip
.\build.ps1 --import-theme .\my_brand.puml --dual
.\build.ps1 --list-themes

# Linux / macOS / WSL / Docker
./build.sh --dual
./build.sh --theme tokyo_night --zip ./AutoPlant_TokyoNight.zip
```

### Python 交互式工作台与自动化回归验证

```bash
pip install -r requirements-deploy.txt
python app.py --open

# 运行 30 项 Playwright E2E、纯 PlantUML 直建与权威编辑、GitHub Pages 网页批量构建、无 Python 独立构建与 WCAG 2.1 AA 回归测试
pytest tests/test_studio_e2e.py -v
```

---

## 目录结构

```text
AutoPlant/
├── app.py                   # Web 工作台启动入口 (FastAPI + Uvicorn)
├── main.py                  # 原生 PlantUML 批量编译入口
├── run_diagram_loop.py      # 12 类结构化 YAML 知识模型编译入口
├── data/                    # 源码与模型数据区（与产物严格物理隔离）
│   ├── models/              # 结构化 YAML 知识模型与派生 PUML
│   ├── activity/            # 活动图源码
│   ├── mindmap/             # 思维导图源码
│   ├── sequences/           # 时序图源码
│   ├── wbs/                 # WBS 工作分解结构源码
│   └── json/                # 层级 JSON 图表数据
├── templates/               # 6 套视觉主题与通用宏模板
├── output/                  # 纯净 SVG 矢量图输出区（含双色主题变体）
├── utils/                   # 热 JVM 进程池、拓扑排版优化、SVG 美化与安全沙箱
├── web/                     # FastAPI 服务端与无框架轻量前端静态资源
├── scripts/build_pages.py   # GitHub Pages 静态站点导出构建器
└── tests/test_studio_e2e.py # Playwright E2E 与无障碍对比度回归套件
```

## 许可证

MIT License
