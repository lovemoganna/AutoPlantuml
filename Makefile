# 基础变量定义
PYTHON := python
DATA_DIR := data
OUTPUT_DIR := output
LOGS_DIR := logs
ALL_DIR := $(OUTPUT_DIR)/all

# 定义所有图表类型
DIAGRAM_TYPES := wbs activity sequences mindmap json models
DIAGRAM_DIRS := $(addprefix $(DATA_DIR)/,$(DIAGRAM_TYPES))
OUTPUT_DIRS := $(addprefix $(OUTPUT_DIR)/,$(addsuffix _diagrams,$(DIAGRAM_TYPES)))

# 确保目录存在
$(shell mkdir -p $(DATA_DIR) $(OUTPUT_DIR) $(LOGS_DIR) $(ALL_DIR) $(DIAGRAM_DIRS))

# 通用函数定义 - 用于生成和复制图表
define generate_diagram
	@echo "Generating $(1) diagrams..."
	$(PYTHON) main.py --data-dir $(DATA_DIR) --output-dir $(OUTPUT_DIR) --type $(1)
	@if [ -d "$(OUTPUT_DIR)/$(1)_diagrams" ]; then \
		echo "Copying $(1) SVG diagrams to ALL directory..."; \
		cp $(OUTPUT_DIR)/$(1)_diagrams/*.svg $(ALL_DIR)/ 2>/dev/null || true; \
	elif [ -d "$(OUTPUT_DIR)/$(1)" ]; then \
		echo "Copying $(1) SVG diagrams to ALL directory..."; \
		cp $(OUTPUT_DIR)/$(1)/*.svg $(ALL_DIR)/ 2>/dev/null || true; \
	fi
endef

# 默认目标（自动检测 Python 环境，缺失时无缝回退至零 Python 单 JVM 批量构建引擎）
.PHONY: all
all: setup
	@if command -v $(PYTHON) >/dev/null 2>&1; then \
		$(MAKE) $(DIAGRAM_TYPES); \
	else \
		echo "⚡ Python not detected — running Zero-Python Standalone JVM Batch Builder..."; \
		sh ./build.sh --dual; \
	fi
	@echo "✨ All diagrams have been generated and collected in $(ALL_DIR)"

# 零 Python 独立 JVM 极速批量构建（支持 THEME=vermilion_paper 或自定义 .puml 路径）
.PHONY: build-standalone themes
build-standalone:
	@sh ./build.sh $(if $(THEME),--theme "$(THEME)",) --dual

themes:
	@sh ./build.sh --list-themes

# 启动精密工程前端可视化与批量生产工作台
.PHONY: serve
serve:
	@echo "Starting AutoPlant Studio Web Server..."
	$(PYTHON) app.py --port 8000

# 运行 Playwright + WCAG 2.1 AA 端到端回归测试套件
.PHONY: test-ui
test-ui:
	@echo "Running Playwright E2E & WCAG AA Regression Suite..."
	$(PYTHON) -m pytest tests/test_studio_e2e.py -v

# 设置环境
.PHONY: setup
setup:
	@echo "🔧 Setting up environment..."
	@mkdir -p $(DATA_DIR) $(OUTPUT_DIR) $(LOGS_DIR) $(ALL_DIR) $(DIAGRAM_DIRS)

# 清理生成的文件
.PHONY: clean
clean:
	@echo "🧹 Cleaning up output and logs..."
	@rm -rf $(OUTPUT_DIR)/*
	@rm -f $(LOGS_DIR)/*
	@mkdir -p $(OUTPUT_DIR) $(LOGS_DIR) $(ALL_DIR)

# 清理临时文件的通用规则
define clean_temp_files
.PHONY: clean-$(1)
clean-$(1):
	@echo "🧹 Cleaning $(1) temporary files..."
	@rm -f $(DATA_DIR)/$(1)/*.xlsx 2>/dev/null || true
	@rm -f $(DATA_DIR)/$(1)/*.jsonl 2>/dev/null || true
	@rm -f $(DATA_DIR)/$(1)/*.tree.json 2>/dev/null || true
	@rm -f $(DATA_DIR)/$(1)/*.tmp 2>/dev/null || true
endef

# 为每种图表类型生成清理规则
$(foreach type,$(DIAGRAM_TYPES),$(eval $(call clean_temp_files,$(type))))

# 生成各类图表的规则
define diagram_rule
.PHONY: $(1)
$(1): clean clean-$(1)
	$(call generate_diagram,$(1))
endef

# 为每种图表类型生成规则
$(foreach type,$(DIAGRAM_TYPES),$(eval $(call diagram_rule,$(type))))

# 检查生成状态
.PHONY: status
status:
	@echo "📊 Diagram Generation Status:"
	@for dir in $(DIAGRAM_TYPES); do \
		echo "$$dir:"; \
		if [ -d "$(ALL_DIR)/$$dir" ]; then \
			ls -l "$(ALL_DIR)/$$dir" | grep -v ^total || echo "   No files generated"; \
		else \
			echo "   No files generated"; \
		fi; \
	done

# 帮助信息
.PHONY: help
help:
	@echo "🎯 Available targets:"
	@echo "  make all      - Generate all diagrams and collect them in $(ALL_DIR)"
	@echo "  make setup    - Create necessary directories"
	@echo "  make status   - Check generation status for all diagram types"
	@echo ""
	@echo "🎨 Individual diagram generation:"
	@for type in $(DIAGRAM_TYPES); do \
		echo "  make $$type - Generate only $$type diagrams"; \
	done
	@echo ""
	@echo "🧹 Cleaning commands:"
	@echo "  make clean    - Remove all generated files"
	@for type in $(DIAGRAM_TYPES); do \
		echo "  make clean-$$type - Clean $$type temporary files"; \
	done
