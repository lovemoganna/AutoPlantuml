import json
import tempfile
import subprocess
import os
import logging
from pathlib import Path
from config.settings import Settings
import shutil
from typing import List, Dict
from tempfile import NamedTemporaryFile
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.live import Live


class PlantUMLGenerator:
    def __init__(self):
        self.settings = Settings()
        self.console = Console()
        self._setup_logging()
        self.progress = None

    def _setup_logging(self):
        """设置日志系统"""
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
        )
        self.logger = logging.getLogger(__name__)

    def read_jsonl(self, file_path):
        """读取 JSONL 格式的数据文件"""
        data = []
        try:
            self.logger.debug(f"Reading JSONL file: {file_path}")
            with open(file_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        data.append(json.loads(line))
            self.logger.debug(f"Successfully read {len(data)} items from JSONL")
            return data
        except Exception as e:
            self.logger.error(f"Error reading JSONL file: {str(e)}")
            return []

    def _generate_node(self, item):
        """生成单个节点的 PlantUML 表示"""
        try:
            # 1. 生成基本前缀
            prefix = "*" * item.get("level", 1)

            # 2. 添加下划线和箭头标记
            if item.get("has_line"):
                prefix += "_"

            if item.get("has_arrow"):
                direction = item.get("arrow_direction", "")
                if direction == "left":
                    prefix += "<"
                elif direction == "right":
                    prefix += ">"
                elif direction == "both":
                    prefix += "<>"

            # 3. 添加背景颜色
            if item.get("background_color"):
                prefix += f'[#{item["background_color"]}]'

            # 4. 添加文本内容，处理各种样式标签
            content = []

            # 大小
            if item.get("size"):
                content.append(f'<size:{item["size"]}>')

            # 字体
            if item.get("font"):
                content.append(f'<font:{item["font"]}>')

            # 颜色
            if item.get("text_color"):
                content.append(f'<color {item["text_color"]}>')

            # 粗体
            if item.get("is_bold"):
                content.append("<b>")

            # 添加文本
            content.append(item.get("text", ""))

            # 关闭标签（反序）
            if item.get("is_bold"):
                content.append("</b>")

            if item.get("text_color"):
                content.append("</color>")

            if item.get("font"):
                content.append("</font>")

            if item.get("size"):
                content.append("</size>")

            # 组合所有内容
            return f"{prefix} {''.join(content)}"

        except Exception as e:
            self.logger.error(f"Error generating node: {str(e)}")
            return ""

    _LEGACY_BG_STRIP = {"crimson", "lightgoldenrodyellow", "azure", "ivory", "yellow", "red"}
    _LEGACY_TEXT_REMAP = {
        "red": "#1E40AF",
        "black": "",
        "indigo": "#1E3A8A",
        "blue": "#2563EB",
    }

    def generate_wbs_diagram(self, data: List[Dict]) -> str:
        """生成WBS图的PlantUML代码"""
        try:
            if self.progress:
                self.progress.stop()

            self.logger.debug("BEGIN WBS DIAGRAM CONTENT")

            style_path = Path("templates/style.puml").resolve().as_posix()
            puml = [
                "@startwbs",
                f"!include {style_path}",
            ]

            for item in data:
                if not isinstance(item, dict):
                    continue

                level = item.get("level")
                if level is None:
                    continue

                indent = "*" * level
                prefix = ""

                if item.get("has_line"):
                    prefix += "_"
                if item.get("has_arrow"):
                    if item.get("arrow_direction") == "left":
                        prefix += "<"
                    elif item.get("arrow_direction") == "right":
                        prefix += ">"
                    elif item.get("arrow_direction") == "both":
                        prefix += "<>"

                line_parts = [indent + prefix]

                bg_raw = str(item.get("background_color", "")).strip()
                if bg_raw and bg_raw.lower() not in self._LEGACY_BG_STRIP:
                    line_parts.append(f"[#{bg_raw}]")

                style_parts = []

                if "size" in item:
                    raw_sz = int(item["size"]) if str(item["size"]).isdigit() else 13
                    capped_sz = 15 if raw_sz >= 22 else (14 if raw_sz >= 17 else (13 if raw_sz >= 15 else raw_sz))
                    if level > 2:
                        style_parts.append(f"<size:{capped_sz}>")

                if "text_color" in item:
                    tc_raw = str(item["text_color"]).strip()
                    mapped_tc = self._LEGACY_TEXT_REMAP.get(tc_raw.lower(), tc_raw)
                    if mapped_tc and level > 2:
                        style_parts.append(f"<color:{mapped_tc}>")

                if item.get("is_bold") and level > 2:
                    style_parts.append("<b>")

                if "font" in item:
                    style_parts.append(f"<font:{item['font']}>")

                text = item.get("text", "").strip()

                if style_parts:
                    line_parts.append(" " + "".join(style_parts))
                    line_parts.append(text)
                    for tag in reversed(style_parts):
                        if tag.startswith("<size"):
                            line_parts.append("</size>")
                        elif tag.startswith("<color"):
                            line_parts.append("</color>")
                        elif tag.startswith("<b"):
                            line_parts.append("</b>")
                        elif tag.startswith("<font"):
                            line_parts.append("</font>")
                else:
                    line_parts.append(" " + text)

                puml.append("".join(line_parts))

            puml.append("@endwbs")

            # 生成最终内容
            puml_content = "\n".join(puml)
            
            self.logger.debug(f"WBS Content:\n{puml_content}")
            self.logger.debug("END WBS DIAGRAM CONTENT")

            # 如果存在进度显示，恢复它
            if self.progress:
                self.progress.start()

            return puml_content

        except Exception as e:
            self.logger.error(f"Error generating WBS diagram: {str(e)}")
            # 确保进度显示被恢复
            if self.progress:
                self.progress.start()
            return ""

    def generate_sequence_diagram(self, data: List[Dict]) -> str:
        """生成序列图的PlantUML代码"""
        self.logger.debug("Generating PlantUML content")

        # 读取模板文件
        template_path = Path("templates/sequence_template.txt")
        if not template_path.exists():
            self.logger.error(f"Template file not found: {template_path}")
            raise FileNotFoundError(f"Template file not found: {template_path}")

        with open(template_path, "r", encoding="utf-8") as f:
            template = f.read()

        # 准备变量
        style_path = Path("templates/style.puml").resolve()
        title = f'title "{data[0]["title"]}"' if data and "title" in data[0] else ""

        # 构建内容
        content_lines = []
        for item in data:
            if "from_node" in item and "to_node" in item:
                line_parts = []

                # 添加起始节点
                line_parts.append(f'"{item["from_node"]}"')

                # 构建箭头样式
                arrow_style = []
                if direction := item.get("direction"):
                    arrow_style.append(f"-{direction}-")
                else:
                    arrow_style.append("-->")

                if color := item.get("color"):
                    arrow_style.append(f"[#{color}]")

                if style := item.get("line_style"):
                    arrow_style.append(style)

                # 组合箭头和标签
                arrow = "".join(arrow_style)
                if "label" in item:
                    line_parts.append(f'{arrow}[{item["label"]}]')
                else:
                    line_parts.append(arrow)

                # 添加目标节点
                line_parts.append(f'"{item["to_node"]}"')

                # 组合行
                content_lines.append(" ".join(line_parts))

        # 替换模板变量
        puml_content = (
            template.replace("${style_file}", str(style_path))
            .replace("${title}", title)
            .replace("${content}", "\n".join(content_lines))
        )

        # 记录生成的内容
        self.logger.debug(f"Generated PlantUML content:\n{puml_content}")

        return puml_content

    def generate_activity_diagram(self, data: List[Dict]) -> str:
        """生成活动图的PlantUML代码"""
        self.console.print("[bold cyan]\nGenerating activity diagram...[/]")

        # 读取模板文件
        template_path = Path("templates/activity_template.txt")
        if not template_path.exists():
            self.console.print(f"[bold red]Template file not found:[/] {template_path}")
            raise FileNotFoundError(f"Template file not found: {template_path}")

        with open(template_path, "r", encoding="utf-8") as f:
            template = f.read()

        # 准备变量
        style_path = Path("templates/style.puml").resolve()
        title = f'title "{data[0]["title"]}"' if data and "title" in data[0] else ""

        # 构建内容
        content_lines = []
        for item in data:
            if "from_node" in item and "to_node" in item:
                line_parts = []

                # 添加起始节点
                line_parts.append(f'"{item["from_node"]}"')

                # 构建箭头样式
                arrow_style = []
                if direction := item.get("direction"):
                    arrow_style.append(f"-{direction}-")
                else:
                    arrow_style.append("-->")

                if color := item.get("color"):
                    arrow_style.append(f"[#{color}]")

                if style := item.get("line_style"):
                    arrow_style.append(style)

                # 组合箭头和标签
                arrow = "".join(arrow_style)
                if "label" in item:
                    line_parts.append(f'{arrow}[{item["label"]}]')
                else:
                    line_parts.append(arrow)

                # 添加目标节点
                line_parts.append(f'"{item["to_node"]}"')

                # 组合行
                content_lines.append(" ".join(line_parts))

        # 替换模板变量
        puml_content = (
            template.replace("${style_file}", str(style_path))
            .replace("${title}", title)
            .replace("${content}", "\n".join(content_lines))
        )

        # 使用 rich 进行高亮显示
        syntax = Syntax(puml_content, "puml", theme="monokai", line_numbers=True)
        self.console.print(
            Panel(
                syntax,
                title="[bold green]Activity PlantUML Content[/]",
                border_style="green",
            )
        )

        return puml_content

    def process_wbs_files(self, input_files: List[str], output_dir: str) -> int:
        """处理所有 WBS 文件并生成图表"""
        success_count = 0

        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok=True)

        # 创建进度显示
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            transient=True,
            console=self.console,
        ) as progress:
            # 保存进度显示器的引用
            self.progress = progress
            task = progress.add_task(
                "Generating wbs diagrams...", total=len(input_files)
            )

            # 处理每个输入文件
            for input_file in input_files:
                try:
                    # 更新进度描述
                    progress.update(
                        task, description=f"Processing: {Path(input_file).name}"
                    )

                    # 读取 JSONL 数据
                    data = self.read_jsonl(input_file)
                    if not data:
                        continue

                    # 生成输出文件名
                    base_name = Path(input_file).stem
                    output_file = os.path.join(output_dir, f"{base_name}_wbs.svg")

                    # 生成 PlantUML 内容
                    puml_content = self.generate_wbs_diagram(data)

                    # 生成 SVG 文件
                    if self._generate_svg(puml_content, output_file):
                        success_count += 1

                    # 更新进度
                    progress.advance(task)

                except Exception as e:
                    self.logger.error(f"Error processing {input_file}: {str(e)}")
                    continue

            # 清除进度显示器的引用
            self.progress = None

        return success_count

    def process_activity_files(self, input_files: List[str], output_dir: str) -> int:
        """处理所有 Activity 文件并生成图表

        Args:
            input_files: 输入文件列表
            output_dir: 输出目录路径

        Returns:
            int: 成功生成的图表数量
        """
        success_count = 0

        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok=True)

        # 处理每个输入文件
        for input_file in input_files:
            try:
                # 读取 JSONL 数据
                self.console.print(
                    f"[bold cyan]Processing activity file:[/] {input_file}"
                )
                data = self.read_jsonl(input_file)
                if not data:
                    continue

                # 生成输出文件名
                base_name = Path(input_file).stem
                output_file = os.path.join(output_dir, f"{base_name}_activity.svg")

                # 生成 PlantUML 内容
                puml_content = self.generate_activity_diagram(data)

                # 生成 SVG 文件
                if self._generate_svg(puml_content, output_file):
                    self.console.print(
                        f"[bold green]Successfully generated:[/] {base_name}"
                    )
                    success_count += 1
                else:
                    self.console.print(f"[bold red]Failed to generate:[/] {base_name}")

            except Exception as e:
                self.console.print(
                    f"[bold red]Error processing {input_file}:[/] {str(e)}"
                )

        return success_count

    def generate_diagram(
        self, data_file: str, output_file: str, diagram_type: str = None
    ) -> bool:
        """生成图表

        Args:
            data_file: 输入数据文件路径
            output_file: 输出文件路径
            diagram_type: 图表类型（可选）

        Returns:
            bool: 是否成功生成图表
        """
        try:
            # 读取数据
            data = self.read_jsonl(data_file)
            if not data:
                self.logger.error(f"No data found in {data_file}")
                return False

            # 生成 PlantUML 内容
            puml_content = self.generate_wbs_diagram(data)
            if not puml_content:
                self.logger.error("Failed to generate PlantUML content")
                return False

            return self._generate_svg(puml_content, output_file)

        except Exception as e:
            self.logger.error(f"Error generating diagram: {str(e)}")
            return False

    def _generate_svg(self, puml_content: str, output_file: str) -> bool:
        """生成 SVG 文件（复用常驻热 JVM 管道 + SVG 矢量后处理美化）"""
        try:
            output_path = Path(output_file)
            if output_path.suffix.lower() != ".svg":
                output_path = output_path.with_suffix(".svg")

            plantuml_jar_path = self.settings.BASE_DIR / "utils" / "src" / "plantuml.jar"
            from utils.plantuml_pipe import get_plantuml_pipe_pool
            from utils.svg_beautifier import beautify_plantuml_svg

            pool = get_plantuml_pipe_pool(plantuml_jar_path, self.settings.BASE_DIR)
            ok_pipe, svg_text, _pipe_msg = pool.render_svg(
                puml_content, include_dir=self.settings.BASE_DIR
            )
            if ok_pipe and svg_text:
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(svg_text, encoding="utf-8")
                return True

            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".puml", delete=False, encoding="utf-8"
            ) as tmp:
                tmp.write(puml_content)
                tmp_path = tmp.name

            cmd = [
                "java",
                "-DPLANTUML_LIMIT_SIZE=8192",
                "-jar",
                str(plantuml_jar_path),
                "-charset",
                "UTF-8",
                "-tsvg",
                tmp_path,
            ]
            subprocess.run(cmd, capture_output=True, text=True, check=True)

            generated_svg = Path(tmp_path).with_suffix(".svg")
            if generated_svg.exists():
                raw_svg = generated_svg.read_text(encoding="utf-8")
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(beautify_plantuml_svg(raw_svg), encoding="utf-8")
                generated_svg.unlink(missing_ok=True)
                return True
            return False
        except subprocess.CalledProcessError as e:
            self.console.print(f"[bold red]PlantUML Error: {e.stderr}[/]")
            return False
        except Exception as e:
            self.console.print(f"[bold red]Error generating SVG: {str(e)}[/]")
            return False
        finally:
            try:
                if "tmp_path" in locals() and os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except Exception:
                pass
