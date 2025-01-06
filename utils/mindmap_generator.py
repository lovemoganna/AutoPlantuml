import json
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple, Any
from .base_generator import BaseDiagramGenerator
import os

os.environ["NUMEXPR_MAX_THREADS"] = "16"  # 设置NumExpr使用16核


class MindmapGenerator(BaseDiagramGenerator):
    """思维导图生成器"""
    def generate_puml_content(self, jsonl_data: List[Dict]) -> str:
        """生成 PlantUML 内容"""
        self.logger.info("Generating PlantUML content")
        lines = ["@startmindmap", ""]  # 添加空行
        
        # 添加样式文件
        style_include = self.get_style_include()
        if style_include:
            lines.extend([style_include, ""])  # 添加空行
        
        # 查找方向配置
        direction = None
        for item in jsonl_data:
            text = item.get("text", "")
            if "direction" in text.lower():
                direction = text
                break
        
        # 添加方向配置
        if direction:
            lines.extend([direction, ""])
        
        # 查找 header 内容
        in_header = False
        header_content = None
        
        # 先处理 header
        for item in jsonl_data:
            text = item.get("text", "")
            if text == "header":
                in_header = True
                continue
            elif text == "endheader":
                in_header = False
                continue
            elif in_header:
                header_content = text
        
        # 如果找到 header，添加到开头
        if header_content:
            lines.extend([
                "header",
                header_content,
                "endheader",
                ""  # 添加空行
            ])
        
        current_definition = []
        in_definition = False
        root_node = None

        # First pass: find root node
        for item in jsonl_data:
            if "level" in item and item["level"] == 1:
                root_node = item
                break

        if root_node:
            # Add root node
            line = "*"  # Root node always has one asterisk
            if "background_color" in root_node:
                line += f"[#{root_node['background_color']}]"
            
            text_parts = []
            if "size" in root_node:
                text_parts.append(f"<size:{root_node['size']}>")
            if root_node.get("is_bold"):
                text_parts.append("<b>")
            
            text_parts.append(root_node["text"])
            
            if root_node.get("is_bold"):
                text_parts.append("</b>")
            if "size" in root_node:
                text_parts.append("</size>")
            
            line += f" {''.join(text_parts)}"
            lines.extend([line, ""])  # 添加空行

        # Second pass: process other nodes
        for item in jsonl_data:
            text = item.get("text", "")
            
            # Skip root node, start/end markers, header and direction related items
            if (("level" in item and item["level"] == 1) or 
                text in ["@startmindmap", "@endmindmap", "header", "endheader"] or
                "direction" in text.lower()):
                continue
            
            # Skip header content
            if in_header:
                continue
            
            # Handle left side marker
            if text == "left side":
                lines.extend(["", text, ""])  # 添加空行
                continue
                
            # Handle regular nodes
            if "level" in item:
                # 检查下一个节点是否是定义块开始
                next_idx = jsonl_data.index(item) + 1
                has_definition = (next_idx < len(jsonl_data) and 
                                jsonl_data[next_idx].get("text") == "==定义==")
                
                line = "*" * item["level"]  # 使用原始层级
                
                # Underline
                if item.get("has_line"):
                    line += "_"
                
                # Background color
                if "background_color" in item:
                    line += f"[#{item['background_color']}]"
                
                # Add colon if node has definition
                if has_definition:
                    line += ":"
                
                # Add text content with style
                text_parts = []
                
                # Handle size
                if "size" in item:
                    text_parts.append(f"<size:{item['size']}>")
                
                # Handle bold
                if item.get("is_bold"):
                    text_parts.append("<b>")
                
                # Add text content
                text_parts.append(text)
                
                # Close bold
                if item.get("is_bold"):
                    text_parts.append("</b>")
                
                # Close size
                if "size" in item:
                    text_parts.append("</size>")
                
                # Combine all parts
                line += f" {''.join(text_parts)}"
                
                lines.append(line)
                
                # Add empty line after each main section
                if item["level"] <= 3 and not has_definition:
                    lines.append("")
                
            # Handle definition block
            elif text == "==定义==":
                in_definition = True
                current_definition = []
                lines.append(text)
                continue
                
            elif in_definition:
                if text == ";":
                    in_definition = False
                    lines.append(text)
                    lines.append("")  # 添加空行
                else:
                    lines.append(text)
                continue

        lines.extend(["", "@endmindmap"])
        result = "\n".join(lines)
        self.logger.info("Generated PlantUML content:\n" + result)
        return result

    def _format_node(self, node: Dict) -> str:
        """格式化单个节点

        Args:
            node: 节点数据

        Returns:
            str: 格式化后的节点文本
        """
        # 生成缩进级别标记
        prefix = "*" * node["level"]

        # 添加下划线(如果需要)
        if node.get("has_line"):
            prefix += "_"

        # 处理节点样式
        style_parts = []

        # 背景颜色
        if "background_color" in node:
            style_parts.append(f"[#{node['background_color']}]")

        # 文本样式开始标记
        text_parts = []

        # 大小
        if "size" in node:
            text_parts.append(f"<size:{node['size']}>")

        # 粗体
        if node.get("is_bold"):
            text_parts.append("<b>")

        # 添加文本内容
        text_parts.append(node["text"])

        # 文本样式结束标记
        if node.get("is_bold"):
            text_parts.append("</b>")
        if "size" in node:
            text_parts.append("</size>")

        # 组合所有部分
        parts = [prefix] + style_parts + [" ".join(text_parts)]

        return " ".join(parts)

    def generate_diagram(self, data_file: str, output_file: str) -> bool:
        """生成思维导图

        Args:
            data_file: 数据文件路径
            output_file: 输出文件路径

        Returns:
            bool: 是否成功生成
        """
        try:
            # 读取数据
            data = self.read_jsonl(data_file)
            if not data:
                return False

            # 生成 PlantUML 内容
            puml_content = self.generate_puml_content(data)

            # 生成 SVG
            return self._generate_svg(puml_content, output_file)

        except Exception as e:
            self.logger.error(f"Error generating diagram: {str(e)}")
            return False

    def process_mindmap_diagrams(
        self, data_dir: Path, output_dir: Path
    ) -> Tuple[int, List[str]]:
        """处理思维导图生成的完整流程

        Args:
            data_dir: 数据目录路径
            output_dir: 输出目录路径

        Returns:
            tuple: (成功数量, 失败文件列表)
        """
        try:
            # 确保输出目录存在
            output_dir.mkdir(parents=True, exist_ok=True)

            # 查找所有jsonl文件
            jsonl_files = list(data_dir.rglob("*.jsonl"))

            if not jsonl_files:
                self.logger.warning(f"在 {data_dir} 目录下未找到任何.jsonl文件")
                return 0, []

            # 记录处理结果
            success_count = 0
            failed_files = []

            # 处理每个文件
            for jsonl_file in jsonl_files:
                try:
                    # 添加更详细的日志
                    self.logger.info(f"Processing mindmap file: {jsonl_file}")

                    # 验证 JSONL 文件格式
                    if not self._validate_jsonl_format(jsonl_file):
                        self.logger.error(f"Invalid JSONL format in file: {jsonl_file}")
                        failed_files.append(str(jsonl_file))
                        continue

                    # 检查是否为思维导图数据
                    if self.detect_diagram_type(jsonl_file) != "mindmap":
                        continue

                    # 构建输出文件路径
                    rel_path = jsonl_file.relative_to(data_dir)
                    output_file = output_dir / rel_path.with_suffix(".svg")

                    # 生成图表
                    if self.generate_diagram(str(jsonl_file), str(output_file)):
                        success_count += 1
                    else:
                        failed_files.append(str(jsonl_file))

                except Exception as e:
                    self.logger.error(f"Error processing file {jsonl_file}: {str(e)}")
                    failed_files.append(str(jsonl_file))

            return success_count, failed_files

        except Exception as e:
            self.logger.error(f"Error in process_mindmap_diagrams: {str(e)}")
            return 0, []

    def _validate_jsonl_format(self, jsonl_file: Path) -> bool:
        """验证 JSONL 文件格式

        Args:
            jsonl_file: JSONL 文件路径

        Returns:
            bool: 格式是否有效
        """
        try:
            with open(jsonl_file) as f:
                for line in f:
                    json.loads(line)
            return True
        except json.JSONDecodeError:
            return False

    def process_diagrams(
        self, data_dir: Path, output_dir: Path
    ) -> Tuple[int, List[str]]:
        """处理图表生成

        Args:
            data_dir: 数据目录路径
            output_dir: 输出目录路径

        Returns:
            tuple: (成功数量, 失败文件列表)
        """
        return self.process_mindmap_diagrams(data_dir, output_dir)
