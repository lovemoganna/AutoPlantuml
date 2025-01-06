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
            self.logger.info(f"Reading JSONL file: {file_path}")
            with open(file_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        data.append(json.loads(line))
            self.logger.info(f"Successfully read {len(data)} items from JSONL")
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

    def generate_wbs_diagram(self, data: List[Dict]) -> str:
        """生成WBS图的PlantUML代码"""
        try:
            # 如果存在进度显示，暂时停止它
            if self.progress:
                self.progress.stop()

            # 清空当前行，确保输出整洁
            print("\n" + "=" * 80)
            print("BEGIN WBS DIAGRAM CONTENT")
            print("=" * 80)

            # 添加必要的PlantUML头部和样式
            style_path = Path("templates/style.puml").resolve()
            puml = [
                "@startwbs",
                f"!include {style_path}",
            ]

            # 处理每一行数据
            for item in data:
                # 确保item包含必要的键
                if not isinstance(item, dict):
                    continue
                    
                # 获取level，如果不存在则跳过该项
                level = item.get("level")
                if level is None:
                    continue

                # 生成缩进和前缀
                indent = "*" * level
                prefix = ""

                # 添加箭头和线条样式
                if item.get("has_line"):
                    prefix += "_"
                if item.get("has_arrow"):
                    if item.get("arrow_direction") == "left":
                        prefix += "<"
                    elif item.get("arrow_direction") == "right":
                        prefix += ">"
                    elif item.get("arrow_direction") == "both":
                        prefix += "<>"

                # 构建完整的行
                line_parts = []

                # 1. 添加缩进和前缀
                line_parts.append(indent + prefix)

                # 2. 添加背景色（如果有）
                if "background_color" in item:
                    line_parts.append(f"[#{item['background_color']}]")

                # 3. 构建样式标签（保持原始顺序）
                style_parts = []

                # 大小标签
                if "size" in item:
                    style_parts.append(f"<size:{item['size']}>")

                # 颜色标签
                if "text_color" in item:
                    style_parts.append(f"<color:{item['text_color']}>")

                # 粗体标签
                if item.get("is_bold"):
                    style_parts.append("<b>")

                # 字体标签
                if "font" in item:
                    style_parts.append(f"<font:{item['font']}>")

                # 添加文本内容
                text = item.get("text", "").strip()

                # 构建完整的样式文本
                if style_parts:
                    # 添加开始标签
                    line_parts.append(" " + "".join(style_parts))
                    # 添加文本
                    line_parts.append(text)
                    # 添加结束标签（反序）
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
                    # 如果没有样式，直接添加文本
                    line_parts.append(" " + text)

                # 组合完整的行
                line = "".join(line_parts)
                puml.append(line)

            puml.append("@endwbs")

            # 生成最终内容
            puml_content = "\n".join(puml)
            
            print(puml_content)
            print("=" * 80)
            print("END WBS DIAGRAM CONTENT")
            print("=" * 80 + "\n")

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
        self.logger.info("Generating PlantUML content")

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
        self.logger.info("Generated PlantUML content:")
        self.logger.info("-" * 40)
        self.logger.info(puml_content)
        self.logger.info("-" * 40)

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

            # 创建临时文件
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".puml", delete=False, encoding="utf-8"
            ) as temp_file:
                temp_file.write(puml_content)
                temp_path = temp_file.name

            try:
                # 执行 PlantUML 命令
                cmd = [
                    "java",
                    "-DPLANTUML_LIMIT_SIZE=8192",
                    "-jar",
                    str(self.settings.BASE_DIR / "utils" / "src" / "plantuml.jar"),
                    "-charset",
                    "UTF-8",
                    "-tsvg",
                    temp_path,
                ]

                self.logger.info(f"Executing command: {' '.join(cmd)}")
                result = subprocess.run(cmd, capture_output=True, text=True)

                if result.returncode != 0:
                    self.logger.error(f"PlantUML command failed: {result.stderr}")
                    return False

                # 移动生成的 SVG 文件到目标位置
                generated_svg = Path(temp_path).with_suffix(".svg")
                if generated_svg.exists():
                    shutil.move(str(generated_svg), output_file)
                    self.logger.info(
                        f"Successfully generated SVG diagram: {output_file}"
                    )
                    return True
                else:
                    self.logger.error(f"SVG file not found: {generated_svg}")
                    return False

            finally:
                # 清理临时文件
                try:
                    os.unlink(temp_path)
                except Exception as e:
                    self.logger.warning(f"Failed to remove temporary file: {str(e)}")

        except Exception as e:
            self.logger.error(f"Error generating diagram: {str(e)}")
            return False

    def _generate_svg(self, puml_content: str, output_file: str) -> bool:
        """生成 SVG 文件

        Args:
            puml_content: PlantUML 内容
            output_file: 输出文件路径

        Returns:
            bool: 是否成功生成
        """
        try:
            # 创建临时文件
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".puml", delete=False
            ) as tmp:
                tmp.write(puml_content)
                tmp_path = tmp.name

            # 构建命令
            plantuml_jar = str(
                self.settings.BASE_DIR / "utils" / "src" / "plantuml.jar"
            )
            cmd = [
                "java",
                "-DPLANTUML_LIMIT_SIZE=8192",
                "-jar",
                plantuml_jar,
                "-charset",
                "UTF-8",
                "-tsvg",
                tmp_path,
            ]

            # 执行命令
            self.console.print(f"[bold blue]Executing command:[/] {' '.join(cmd)}")
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)

            # 移动生成的文件
            generated_svg = Path(tmp_path).with_suffix(".svg")
            if generated_svg.exists():
                shutil.move(str(generated_svg), output_file)
                self.console.print(
                    f"[bold green]Successfully generated SVG diagram: {output_file}[/]"
                )
                return True
            else:
                self.console.print("[bold red]SVG file was not generated[/]")
                return False
        except subprocess.CalledProcessError as e:
            self.console.print(f"[bold red]PlantUML Error: {e.stderr}[/]")
            return False
        except Exception as e:
            self.console.print(f"[bold red]Error generating SVG: {str(e)}[/]")
            return False
        finally:
            # 清理临时文件
            try:
                if "tmp_path" in locals():
                    os.unlink(tmp_path)
            except Exception:
                pass
