# AutoPlant — 架构图库与精密制图工作台

结构化知识建模与 PlantUML 矢量图表工作台。采用「数据模型与视觉主题物理分离」架构，支持 **12 类架构谱系 YAML 建模**、**常驻热 JVM 亚秒级增量编译**、**极地浅色 / 岩板深色双主题光学对比** 与无损 SVG / 高清 PNG 资产交付。

- **在线预览（GitHub Pages 静态图库）**：https://lovemoganna.github.io/AutoPlantuml/
- **本地完整工作台**：`python app.py --open`（默认监听 `http://127.0.0.1:8000`）

---

## 核心能力

- **静谧展厅与目录双视图**：宽幅双列可读画廊与通栏简洁清单自由切换，支持多关键词分词高亮检索、图表谱系筛选、双色过滤与 URL Hash 深链接直达。
- **双色光学标定与分屏帘幕对比**：内置 `nord_light`（极地白）、`tech_slate`（岩板黑）、`linear_indigo`、`emerald_mint`、`amethyst_dark`、`classic_ivory` 六套精密主题，支持 50:50 光学帘幕滑块对比与无损矢量缩放阅读。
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

### 本地启动交互式工作台

```bash
pip install -r requirements-deploy.txt
python app.py --open
```

### 命令行批量构建与自动化回归验证

```bash
# 编译全部 YAML 知识模型并输出双色主题 SVG
python run_diagram_loop.py

# 编译原生 PlantUML / JSON 图表模块
python main.py

# 运行 18 项 Playwright E2E 与 WCAG 2.1 AA 对比度回归测试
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
