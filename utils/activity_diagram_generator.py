import json
import subprocess
import logging
from pathlib import Path
from config.settings import Settings
import tempfile
import os
import shutil
from typing import Dict, List, Tuple
from .base_generator import BaseDiagramGenerator

os.environ["NUMEXPR_MAX_THREADS"] = "16"  # 设置NumExpr使用16核

class ActivityDiagramGenerator(BaseDiagramGenerator):
    """活动图生成器"""

    def generate_puml_content(self, diagram_data: Dict) -> str:
        """生成 PlantUML 内容"""
        self.logger.debug("Generating PlantUML content")
        lines = ["@startuml"]
    
        # 添加标题
        if diagram_data.get("title"):
            lines.append(f'title {diagram_data["title"]}')
    
        # 添加样式文件
        style_include = self.get_style_include()
        if style_include:
            lines.append(style_include)
        lines.append("skinparam linetype ortho")
        lines.append("skinparam nodesep 38")
        lines.append("skinparam ranksep 48")
    
        # 获取边数据
        edges = diagram_data.get("edges", [])
    
        # 处理连线
        for edge in edges:
            source = edge["source"]
            target = edge["target"]
            direction = edge.get("direction", "")
            label = edge.get("label", "")
            source_alias = edge.get("source_alias")
            target_alias = edge.get("target_alias")
    
            # 构建箭头方向
            direction_str = ""
            if direction == "right":
                direction_str = "-r->"
            elif direction == "up":
                direction_str = "-u->"
            elif direction == "down":
                direction_str = "-d->"
            else:
                direction_str = "-->"
    
            # 构建连线
            line_parts = []
    
            # 添加源节点
            if source_alias:
                line_parts.append(source_alias)
            else:
                line_parts.append(f'"{source}"')
    
            # 添加箭头和标签
            if label:
                line_parts.append(f"{direction_str}[{label}]")
            else:
                line_parts.append(direction_str)
    
            # 添加目标节点和别名
            if target_alias:
                line_parts.append(f'"{target}" as {target_alias}')
            else:
                line_parts.append(f'"{target}"')
    
            # 组合行
            lines.append(" ".join(line_parts))
    
            # 直接添加note（如果有）
            if edge.get("note"):
                lines.append("note right")
                lines.extend(edge["note"].split("\n"))
                lines.append("end note")
    
        lines.append("@enduml")
    
        # 生成最终内容
        puml_content = "\n".join(lines)
    
        # 记录生成的内容
        self.logger.debug("Generated PlantUML content:\n" + puml_content)
    
        return puml_content

    def generate_diagram(self, data_file: str, output_file: str) -> bool:
        """生成活动图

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

    def process_activity_diagrams(
        self, data_dir: Path, output_dir: Path
    ) -> Tuple[int, List[str]]:
        """处理活动图生成的完整流程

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
                # 检查是否为活动图数据
                if self.detect_diagram_type(jsonl_file) != "activity":
                    continue

                # 构建输出文件路径
                rel_path = jsonl_file.relative_to(data_dir)
                output_file = output_dir / rel_path.with_suffix(".svg")

                # 生成图表
                if self.generate_diagram(str(jsonl_file), str(output_file)):
                    success_count += 1
                else:
                    failed_files.append(str(jsonl_file))

            return success_count, failed_files

        except Exception as e:
            self.logger.error(f"Error processing activity diagrams: {str(e)}")
            return 0, []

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
        return self.process_activity_diagrams(data_dir, output_dir)
