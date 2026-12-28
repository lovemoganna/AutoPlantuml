# AutoPlant Studio — 产品设计与前端工程规范 (v8.1)

本文档固化 **AutoPlant Studio**（架构图库与精密制图工作台）的视觉体系、信息架构、编译性能架构、安全契约与自动化验收标准。三层设计令牌规范与响应式验收门禁详见 [`DESIGN.md`](../DESIGN.md) 与 [`design-tokens.json`](../design-tokens.json)。

---

## 1. 视觉与排版体系（简洁、低噪、内容优先）

### 1.1 核心原则：图表与完整标题是唯一主角
- **低噪单栏工具条与宽幅展厅**：顶部采用 `56px` 轻量报头与单行筛选栏（左侧分类标签，右侧搜索、类型下拉、双色开关与画廊/清单切换），消除多行堆叠胶囊与冗余边框。
- **双视图自由切换（无挤压分栏）**：
  - **画廊视图（默认）**：`1560px` 统一版心高密度 **四列紧凑排布**（`--comp-card-canvas-h: 200px` 桌面预览窗 / `232px` 触控流式预览窗 + 响应式 `4 → 3 → 2 → 1` 列阶梯），一屏可同时扫视 8–12 幅架构图；卡片底栏专注呈现最多两行完整标题、序号与类型元数据，快捷操作（深浅切换、双色对比、复制 PNG）桌面收纳至画布右上角轻量悬浮条、窄屏转为顶部静态流式条（零遮挡）。
  - **清单视图**：`1560px` 同版心无跳动通栏目录，完整呈现全部图表标题、标识、中文类型与来源格式，点击即开全屏阅读器。
- **编辑台专注阅读**：默认采用 **单画布** 大尺寸预览（支持一键切换双色并排、上下对比与分屏帘幕对比）；顶部标题集成图表快速切换下拉面板，底部不设常驻胶片条，最大化画布阅读面积。
- **零接缝双色光学标定与护眼深色模式**：
  - **极地浅色（`nord_light`）**：暖纸底色 `#F1EEE6`、卡片 `#FCFBF8`、纯白画布 `#FFFFFF`、朱砂强调色 `#A9331A`、交互边界 `#847B6D`（全表面 ≥ 3.20:1）。
  - **岩板深色（`tech_slate`）**：深底 `#0F0F0E`、卡片 `#181816`、曜石画布 `#0D1117`、赤陶主按钮 `#B8472A`（杜绝深色界面中刺眼的纯白按钮块）、交互边界 `#766F64`（全表面 ≥ 3.28:1），全部文本满足 WCAG 2.1 AA（≥ 4.5:1）对比度。

---

## 2. 信息架构、深链接路由与资产全生命周期

1. **URL Hash 深链接路由（`#studio/<uid>` / `#library/<cat>/<layout>`）**：
   - 支持单图直达分享、编辑台 `F5` 刷新原地恢复及浏览器前进/后退历史导航。
2. **12 谱系结构化建模与完整生命周期**：
   - `新建模型` 覆盖引擎支持的全部 **12 类模型模板**（`component, sequence, activity, class, state, wbs, mindmap, ebnf, gantt, nwdiag, timing, chart`），头部表单原地同步不覆盖用户自定义正文。
   - 编辑台支持知识模型 **一键克隆副本**（`POST /api/models/{id}/clone`）与 **两步防误删全链路清理**（`DELETE /api/models/{id}`，同步移除 YAML、派生 PUML、双色 SVG 与 `manifest.json` 记录）。
3. **多格式交付（SVG + 高清 PNG + 剪贴板直拷）**：
   - 支持单图 `.svg` 下载、批量 `.zip` 纯矢量包导出，以及前端离屏 Canvas 高倍率光栅化 **PNG 下载** 与 **一键复制高清 PNG / SVG 矢量代码 / 源码到系统剪贴板**。

---

## 3. 常驻热 JVM 编译架构、安全边界与回归套件

1. **常驻热 JVM (`-pipe`) 进程池与 SHA-256 增量构建缓存**：
   - `utils/plantuml_pipe.py` 维护双 Worker 热 JVM 标准流进程池，将温态语法预检与单图 SVG 编译延迟降至 **15~80ms**，支持编辑台按需开启输入实时语法预检。
   - `/api/batch/stream` 基于源文件与主题模板的 SHA-256 指纹自动跳过未变更图版（支持在构建面板切换增量缓存），并在批次末尾一次性汇总同步 `output/all/`。
2. **严格路径边界与并发原子写入契约**：
   - 所有 API 资源 `id` 均经过正则白名单与 `Path.resolve().relative_to(DATA_DIR)` 越界拦截；安全沙箱严格拦截一切跨出项目根目录的 `!include` 与外部网络协议。
   - 源码与 `assets/manifest.json` 全部采用线程锁 + 临时文件 `os.replace` 原子替换写入，`data/` 与 `output/` 保持 100% 物理隔离。
3. **脱离 Python 的独立构建引擎与全谱系主题中心**：
   - `scripts/AutoPlantStandalone.java`（配套 `build.cmd` / `build.ps1` / `build.sh`）仅依赖 Java 11+ 与 `utils/src/plantuml.jar` 即可并发编译全部 23 幅图表并支持外部自定义 `.puml` 主题与 `.zip` 导出；纯静态网页端内置离线 SVG 批量换肤与客户端 `.zip` 打包器。
   - `utils/theme_registry.py` 统一管理 8 套内置建筑级预设主题与用户上传的自定义 `.puml` 主题（自动补全 `mindmapDiagram / wbsDiagram / jsonDiagram / ganttDiagram / nwdiagDiagram / timingDiagram` `<style>` 块，实现全 12 种图表谱系风格统一）。
4. **自动化回归套件（28 项 Playwright E2E + 无 Python 独立 JVM 回归 + 主题沙箱 + WCAG 2.1 AA）**：
   - 运行 `python -m pytest tests/test_studio_e2e.py -v`（或 `make test-ui`），开发调试支持 `python app.py --reload`。
