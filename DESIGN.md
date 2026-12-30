# AutoPlant Studio — 设计系统契约 (DESIGN.md)

本文档定义 AutoPlant Studio 的前端设计规范、三层令牌契约、组件状态规则、响应式断点与可访问性验收门禁。机器可读令牌定义见 [`design-tokens.json`](./design-tokens.json)，运行时 CSS 实现见 [`web/static/styles.css`](./web/static/styles.css)，历史产品基准与否决偏好见 [`docs/DESIGN_BASELINE.md`](./docs/DESIGN_BASELINE.md)。

---

## 1. 产品定位与设计体系路由

- **产品定位**：面向系统架构师与研发工程师的结构化知识建模、架构图检视与多格式矢量交付工作台（同时服务本地常驻热 JVM 编译环境与 GitHub Pages 静态只读环境）。
- **设计体系路由策略**：
  1. **保留既有成熟视觉基线**：优先继承项目既定的「暖纸墨色衬底（Polar Paper `#F1EEE6`/`#FCFBF8`）+ 曜石深色（Obsidian Slate `#0F0F0E`/`#181816`）+ 朱砂单一强调色（Vermilion `#A9331A`/`#E88B6E`）」工程图志视觉体系，不进行破坏性迁移。
  2. **生产力工作台交互补充（Microsoft Fluent 2）**：在密集工具栏响应式降级、键盘焦点环可见性、WAI-ARIA `tablist` 方向键导航及浮层视口边界钳制上遵循 Fluent 2 生产力工具交互规则。
  3. **三层令牌与高密度索引纪律（IBM Carbon）**：采用 `Reference → Semantic → Component` 三层令牌映射与等宽数字（`tabular-nums`）高密度目录排式。
- **冲突裁决优先级**：
  `安全与可访问性 (WCAG 2.1 AA) → 明确业务与用户约束 (DESIGN_BASELINE.md) → 现有组件与测试契约 → Fluent 2 / Carbon 补充规则 → 可选视觉偏好`。

---

## 2. 三层 Design Tokens 架构

所有可量化样式决策统一通过 `design-tokens.json` 与 `web/static/styles.css` `:root` 表达，禁止另建竞争配置或散落魔法数字：

1. **Reference Tokens (`--ref-*`)**：定义与业务无关的原始纸墨色阶、朱砂/状态色值、字体栈、字号标尺、4px 模数间距、圆角与缓动曲线。
2. **Semantic Tokens (`--bg-*`, `--fg-*`, `--border-*`, `--accent*`, `--status-*`, `--ring`)**：按 `light` 与 `dark` 双外观模式映射语义角色：
   - 文本语义对比度：正文与辅助文案（`--fg-primary` / `--fg-secondary` / `--fg-muted` / `--fg-subtle` / 占位符）在浅色与深色表面均满足 **≥ 4.5:1**。
   - 交互边界对比度：`--border-control`（浅色 `#847B6D` 在 `--bg-subtle` 至 `--bg-elevated` 全四层表面 ≥ 3.20:1，深色 `#766F64` 全四层表面 ≥ 3.28:1）统一用于输入框、下拉筛选（`.quiet-select` / `.ui-select`）、开关胶囊（`.quiet-toggle` / `.ui-switch`）、分段器（`.seg-group` / `.mob-seg-track`）、步进器与缩放簇（`.studio-stepper` / `.zoom-cluster`）、复选框与描边按钮，满足 WCAG 1.4.11 **≥ 3.0:1**；装饰性分隔线继续使用低噪 `--border` / `--border-hairline`。
   - 画布标本色与提示层统一收敛至 `:root` 令牌（`--canvas-*`、`--specimen-*`、`--swatch-*`），样式表组件规则层保持 **零硬编码十六进制色值**。
   - 深色主按钮：`--btn-primary-bg: #B8472A` 配 `#FDFCF9`（对比度 5.16:1），严禁在深色界面使用刺眼纯白按钮块或低对比半透明白字浮层。
3. **Component Tokens (`--comp-*`)**：收敛工作台结构尺寸（版心 `--comp-container-max: 1560px`、报头 `--comp-masthead-h: 56px`、桌面常规控件 `32px` / 紧凑工具条控件 `28px`、触控视口控件 `--comp-ctrl-h-touch: 36px`、代码行高 `--comp-editor-line-h: 20px`）。

---

## 3. 排版、栅格、间距与层级

- **字体族与标尺**：
  - 品牌标识：`--font-display`（衬线展示体 + 中文无衬线回退）。
  - 界面与标题：`--font-sans`，正文字号 `13.5px`（行高 `1.55`），六档整数标尺 `--text-xs (11px)`、`--text-sm (12px)`、`--text-base (13px)`、`--text-md (14px)`、`--text-lg (15px)`、`--text-xl (18px)`。
  - 源码、行号、标识符与计数：`--font-mono` + `font-variant-numeric: tabular-nums`，编辑器与行号槽严格锁定 `12px / 20px` 整数行高以保证光标、报错行高亮与文本层零像素漂移。
- **版心与信息密度**：
  - 画廊视图与清单视图共享 `1560px` 最大版心，切换视图零水平跳动。
  - 桌面宽屏（`> 1180px`）画廊默认采用 **4 列高密度图志栅格**（`gap: 14px`，画布窗高 `200px`），底栏专注呈现最多两行完整中文标题、序号与图表谱系。
- **圆角与阴影**：
  - 四档圆角：`--r-xs: 3px`、`--r-sm: 5px`、`--r-md: 8px`、`--r-lg: 10px`。
  - 仅卡片悬浮与模态/下拉弹层使用单层克制阴影（`--shadow-card` / `--shadow-popover`），禁止装饰性渐变与多层发光套盒。

---

## 4. 组件状态与键盘交互契约

- **按钮、分段器、输入框与开关**：
  - 必须完整覆盖 `default`、`hover`、`active/aria-pressed`、`focus-visible`、`disabled` 五态。
  - 任何控件不得在隐藏默认 `outline` 后缺失替代焦点指示：普通按钮、卡片（`.asset-card:focus-visible`）、分栏手柄（`.split-sash:focus-visible`）、对比滑块（`.cw-stage:focus-visible`）与输入框/下拉框均呈现 ≥ 3.0:1 实色 `--ring` 焦点指示，源码编辑区与复选框标签使用 `:focus-within` 实色 `--ring` 焦点环。
  - 静态托管环境（`html[data-static-host="true"]`，如 GitHub Pages）通过前端自包含编译器（`web_compiler.js`：YAML 子集解析、12 类模型转 PlantUML、主题与公共宏内联及客户端 SVG 矢量美化）启用完整的网页端「批量导入 `.puml/.yaml/.json` → 统一主题批量编译 → 新建/克隆/编辑保存并渲染 → `.zip` 归档导出」闭环，并提供 `云端 Kroki HTTPS` / `自定义编译端点 (CORS + Private Network Access)` / `离线极速换肤` 三档引擎与外发边界提示；同时仅隐藏严格依赖服务端磁盘 mtime 缓存或 Graphviz 后端重排的专属控件（`#rowBuildCache`、`#btnOptimizeLayout`、`#studioLayoutSelect` 及未修改内置示例上的删除按钮），确保所有可见按钮 100% 真实可执行。
  - **PlantUML 原生一等公民与默认 `templates/style.puml` 主题契约**：全库 6 大分类 23 幅图表、12 类启动模板、构建面板与新建弹窗默认统一采用 `templates/style.puml`（`classic_ivory` 暖纸象牙 `#FAF8F3`）。「新建知识模型」默认处于 `PlantUML 语法` 模式（可直接创建零 `.yaml` 依赖的纯 `.puml` 模型，亦支持按需切换至 `YAML 模型`）；编辑台严禁弹出强制切回 YAML 的警告横幅，在 `PlantUML` 标签页执行保存、主题切换或排版优化时直接作用于 PlantUML 源码并持久化为权威源，批量构建不得用旧 YAML 覆盖用户已保存的 PlantUML 修改。
- **键盘导航与 ARIA 语义**：
  - 所有 `role="tablist"` 组件（图库分类栏、编辑器源码标签、移动端画布/源码切换栏）支持 `ArrowLeft` / `ArrowRight` / `Home` / `End` 循环切换焦点并激活对应标签；阅读器导出菜单（`#qlMoreMenu[role="menu"]`）打开时自动聚焦首项并支持 `ArrowUp` / `ArrowDown` / `Home` / `End` 键盘巡航。
  - 画廊卡片（`.asset-card`）与目录清单行（`.asset-row`）均具备 `tabindex="0"` 键盘可达性，支持 `Enter` / `Space` 打开全屏阅读器、`Ctrl/Cmd + Enter` 直达编辑台；卡片默认静止态不强制渲染刺眼红框，仅在键盘导航激活或 `:focus-visible` 时高亮选中环。
  - 模态框（`#cmdModal`、`#qlModal`、`#compareModal`、`#createModal`）关闭时 `visibility: hidden` 杜绝焦点泄露，打开时实施 `Tab` 焦点陷阱并在 `Escape` 关闭后精确归还触发元素焦点。

---

## 5. 响应式断点与移动端零能力丢失规则

| 断点区间 | 布局与组件变化规则 |
| --- | --- |
| `> 1280px`（桌面标准，`1440px` 基准） | 画廊 4 列；编辑台左码右图可调分栏（默认编辑器宽 `480px`）；顶栏单行完整展示。 |
| `1181px – 1280px` | 隐藏次要体积元数据（`.hide-lg`），编辑器默认宽收敛至 `440px`。 |
| `1025px – 1180px` | 画廊切换为 **3 列**；搜索框保持 ≥ `204px` 确保完整显示占位符；筛选与排序控件自适应换行不裁切。 |
| `861px – 1024px` | 编辑台由左右分栏切换为顶部 `预览画布 / 源码编辑` 双标签单栏工作区；保留模型主题与排版选择器。 |
| `769px – 860px` | 画廊切换为 **2 列**；图库分类栏与筛选工具栏分两行整齐排布（`≤ 920px`）。 |
| `≤ 768px`（平板与移动触控区，含 `560px` 单列与 `390px` 基准） | **全量可见交互控件（含筛选重置 `#btnQuickResetFacets`、图表切换项 `.strip-thumb`、指令输入框 `#cmdInput` 与链接动作 `.link-action`）高度均 ≥ `36px`**；`≤ 560px` 目录清单自动折叠与行点击重复的次要「查看」按钮以释放 `> 220px` 标题列宽；画廊卡片快捷条转为画布内顶部静态流式条（`--comp-card-canvas-h: 232px`，零缩略图遮挡）；阅读器与对比弹窗关闭按钮锚定右上角 `36×36px`，阅读器保留完整「导出 ▾」菜单；编辑台图表切换弹层相对顶栏左右内缩钳制（零视口溢出），模型操作栏自动换行保留主题/排版/克隆/删除能力。 |

---

## 6. 视觉与功能验收门禁

每次前端修改交付前必须通过确定性验证：

1. **自动化回归**：`pytest tests/test_studio_e2e.py -v` 全量通过（含 `design-tokens.json` 与运行时 CSS 变量一致性校验、安全沙箱反例与 WCAG 对比度断言）。
2. **多视口几何零溢出**：在 `1440×900`、`768×1024`、`390×844`（及断点边界）下，`documentElement.scrollWidth <= innerWidth`，弹层/下拉菜单/工具栏按钮零视口外裁切。
3. **触控热区合规**：`≤ 768px` 视口下所有可见可交互控件满足 `height >= 36px`（图标按钮与开关同时满足 `width >= 36px`）。
4. **对比度与无障碍**：浅色与深色模式下正文/占位符/浮层提示对比度 `>= 4.5:1`，表单与开关边界对比度 `>= 3.0:1`，键盘纯无鼠操作可完整覆盖「筛选 → 浏览 → 阅读器缩放/导出 → 对比 → 编辑预检」。
