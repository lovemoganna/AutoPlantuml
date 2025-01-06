import json
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple
from .base_generator import BaseDiagramGenerator
import os

os.environ["NUMEXPR_MAX_THREADS"] = "16"  # 设置NumExpr使用16核

class SequenceDiagramGenerator(BaseDiagramGenerator):
    """序列图生成器"""
    
    def generate_puml_content(self, jsonl_data: Dict) -> str:
        """生成 PlantUML 内容
        
        Args:
            jsonl_data: 图表数据
            
        Returns:
            str: 生成的 PlantUML 代码
        """
        self.logger.info("Generating PlantUML content")
        lines = ["@startuml"]
        
        # 添加样式文件
        style_include = self.get_style_include()
        if style_include:
            lines.append(style_include)
            
        # 添加标题
        if jsonl_data.get("title"):
            lines.append(f'title {jsonl_data["title"]}')
            
        # 获取参与者和消息数据
        participants = jsonl_data.get("participants", [])
        messages = jsonl_data.get("messages", [])
        
        # 处理参与者
        for participant in participants:
            participant_type = participant.get("type", "participant")
            name = participant["name"]
            alias = participant.get("alias", "")
            
            # 构建参与者声明
            line_parts = [participant_type]
            
            # 添加名称和别名
            if alias:
                line_parts.append(f'"{name}" as {alias}')
            else:
                line_parts.append(f'"{name}"')
                
            lines.append(" ".join(line_parts))
            
        # 处理消息
        for message in messages:
            if message.get("type") == "alt":
                # 处理 alt 块
                condition = message.get("condition", "")
                lines.append(f'alt {condition}')
                
                # 处理 alt 分支的消息
                for alt_message in message.get("messages", []):
                    self._add_message_or_block(alt_message, lines)
                
                # 处理 else 分支
                if message.get("else_messages"):
                    else_condition = message.get("else_condition", "")
                    lines.append(f'else {else_condition}')
                    for else_message in message["else_messages"]:
                        self._add_message_or_block(else_message, lines)
                
                lines.append('end')
            else:
                # 处理其他类型的消息或块
                self._add_message_or_block(message, lines)
                
        lines.append("@enduml")
        
        # 生成最终内容
        puml_content = "\n".join(lines)
        
        # 记录生成的内容
        self.logger.info("Generated PlantUML content:")
        self.logger.info("-" * 40)
        self.logger.info(puml_content)
        self.logger.info("-" * 40)
        
        return puml_content
        
    def _add_message_or_block(self, message: Dict, lines: List[str]):
        """添加消息或块到行列表中
        
        Args:
            message: 消息或块数据
            lines: 行列表
        """
        if message.get("type") == "group":
            # 处理 group 块
            label = message.get("label", "")
            lines.append(f'group {label}')
            
            # 处理 group 中的消息
            for group_message in message.get("messages", []):
                self._add_message_or_block(group_message, lines)
            
            lines.append('end')
        elif message.get("type") == "loop":
            # 处理 loop 块
            count = message.get("count", "")
            lines.append(f'loop {count}')
            
            # 处理 loop 中的消息
            for loop_message in message.get("messages", []):
                self._add_message_or_block(loop_message, lines)
            
            lines.append('end')
        else:
            # 处理普通消息
            self._add_message(message, lines)
            
    def _add_message(self, message: Dict, lines: List[str]):
        """添加单个消息到行列表中
        
        Args:
            message: 消息数据
            lines: 行列表
        """
        from_participant = message["from"]
        to_participant = message["to"]
        content = message.get("content", "")
        arrow_style = message.get("arrow_style", "solid")
        
        # 生成箭头
        arrow = "-->" if arrow_style == "dashed" else "->"
        
        # 构建消息行
        if content:
            line = f'"{from_participant}" {arrow} "{to_participant}": {content}'
        else:
            line = f'"{from_participant}" {arrow} "{to_participant}"'
        lines.append(line)
        
        # 处理激活/停用状态
        if message.get("activate"):
            activate_target = message.get("activate_target", to_participant)
            lines.append(f'activate "{activate_target}"')
        if message.get("deactivate"):
            deactivate_target = message.get("deactivate_target", to_participant)
            lines.append(f'deactivate "{deactivate_target}"')
            
    def generate_diagram(self, data_file: str, output_file: str) -> bool:
        """生成序列图
        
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
            
    def process_sequence_diagrams(self, data_dir: Path, output_dir: Path) -> Tuple[int, List[str]]:
        """处理序列图生成的完整流程
        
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
                # 检查是否为序列图数据
                if self.detect_diagram_type(jsonl_file) != "sequence":
                    continue
                    
                # 构建输出文件路径
                rel_path = jsonl_file.relative_to(data_dir)
                output_file = output_dir / rel_path.with_suffix('.svg')
                
                # 生成图表
                if self.generate_diagram(str(jsonl_file), str(output_file)):
                    success_count += 1
                else:
                    failed_files.append(str(jsonl_file))
                    
            return success_count, failed_files
            
        except Exception as e:
            self.logger.error(f"Error processing sequence diagrams: {str(e)}")
            return 0, [] 

    def process_diagrams(self, data_dir: Path, output_dir: Path) -> Tuple[int, List[str]]:
        """处理图表生成
        
        Args:
            data_dir: 数据目录路径
            output_dir: 输出目录路径
            
        Returns:
            tuple: (成功数量, 失败文件列表)
        """
        return self.process_sequence_diagrams(data_dir, output_dir) 