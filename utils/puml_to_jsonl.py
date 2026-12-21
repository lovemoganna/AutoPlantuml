import json
import os
import re
import textwrap
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from rich import print as rprint
from rich.console import Console
from rich.live import Live
from rich.padding import Padding
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.syntax import Syntax
from rich.table import Table

console = Console()


class PumlLogger:
    """PUML日志管理器 - 单例模式实现"""

    HEADER_SEPARATOR = "═"
    SECTION_SEPARATOR = "─"
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "initialized"):
            self.console = Console()
            self.indent_size = 2  # 默认缩进大小
            self._console_width = None  # 初始化宽度缓存
            self.initialized = True

    @property
    def console_width(self) -> int:
        """获取控制台宽度"""
        if self._console_width is None:
            self._console_width = self.console.width
        return self._console_width

    def refresh_console_width(self):
        """刷新控制台宽度（在需要时调用）"""
        self._console_width = self.console.width

    def _create_separator(self, char: str) -> str:
        """创建分隔线"""
        return char * (self.console_width - 4)  # 留出左右边距

    def print_code(
        self,
        code: str,
        language: str = "puml",
        line_numbers: bool = True,
        theme: str = "monokai",
        indent_guides: bool = True,
    ) -> None:
        """打印带语法高亮的代码"""
        try:
            # 清理和标准化代码
            code = textwrap.dedent(code).strip()

            # 创建语法高亮对象
            syntax = Syntax(
                code,
                language,
                theme=theme,
                line_numbers=line_numbers,
                word_wrap=True,
                indent_guides=indent_guides,
            )

            # 确保进度指示器完全停止
            if hasattr(self.console, "_live") and self.console._live:
                self.console._live.stop()

            # 添加空行和分隔线
            self.console.print()
            self.console.print("─" * self.console_width)
            self.console.print(syntax)
            self.console.print("─" * self.console_width)
            self.console.print()

            # 重新启动进度指示器
            if hasattr(self.console, "_live") and self.console._live:
                self.console._live.start()

        except Exception as e:
            self.print_error(f"代码渲染失败: {str(e)}")

    # class PumlLogger:
    #     """PUML日志管理器"""
    #

    #
    #     def __init__(self):
    #         self.console = console  # 使用模块级别的 console 实例
    #         self.indent_size = 0  # 设置基础缩进大小
    #
    def print_header(self, text: str):
        """打印带样式的标题"""
        width = self.console.width
        separator = self.HEADER_SEPARATOR * width
        self.console.print(f"\n[bold cyan]{separator}[/]")
        self.console.print(f"[bold cyan]{text.center(width)}[/]")
        self.console.print(f"[bold cyan]{separator}[/]")

    def print_section(self, text: str):
        """打印带样式的小节标题"""
        width = self.console.width
        separator = self.SECTION_SEPARATOR * width
        self.console.print(f"\n[yellow]{separator}[/]")
        self.console.print(
            f"[yellow]{text.ljust(width)}[/]"
        )  # 可以根据需要调整对齐方式
        self.console.print(f"[yellow]{separator}[/]")

    # def print_code(self, code: str, language: str = "plantuml"):
    #     """打印带语法高亮的代码"""
    #     max_line_width = max(len(line) for line in code.split("\n"))
    #     panel_width = min(max_line_width + 40, self.console.width + 4)

    #     syntax = Syntax(code, language, theme="monokai", line_numbers=True)
    #     self.console.print(
    #         Panel(
    #             syntax,
    #             title=f"[bold green]{language.upper()} Code[/]",
    #             border_style="cyan",
    #             width=panel_width,
    #             padding=(1, 1),  # 调整内边距以对齐上边框
    #         )
    #     )

    def _print_with_indent(self, style: str, icon: str, text: str, level: int):
        """打印带缩进的信息的通用方法"""
        indent = " " * (self.indent_size * level)
        self.console.print(f"[{style}]{indent}{icon} {text}[/]")

    def print_success(self, text: str, level: int = 0):
        """打印成功信息"""
        self._print_with_indent("bold green", "✅", text, level)

    def print_error(self, text: str, level: int = 0):
        """打印错误信息"""
        self._print_with_indent("bold red", "❌", text, level)

    def print_warning(self, text: str, level: int = 0):
        """打印警告信息"""
        self._print_with_indent("bold yellow", "⚠️", text, level)

    def print_info(self, text: str, level: int = 0):
        """打印普通信息"""
        self._print_with_indent("blue", "ℹ️", text, level)

    def print_tree(self, text: str, level: int = 0):
        """打印树形结构"""
        indent = " " * (self.indent_size * level)
        if level == 0:
            prefix = "📁"
            color = "cyan"
        elif level == 1:
            prefix = "├─"
            color = "blue"
        else:
            prefix = "│  " * (level - 1) + "├─"
            color = "white"

        level_indicator = f"[L{level}]" if level > 0 else ""
        formatted_text = f"{indent}{prefix} {text} {level_indicator}"
        self.console.print(f"[{color}]{formatted_text}[/]")

    def print_summary_table(
        self, total: int, success: int, failed: int, failed_files: list = None
    ):
        """打印汇总表格"""
        table = Table(
            title="处理结果汇总", show_header=True, header_style="bold magenta"
        )
        table.add_column("类别", style="cyan")
        table.add_column("数量", justify="right", style="green")

        table.add_row("总文件数", str(total))
        table.add_row("成功处理", str(success))
        table.add_row("处理失败", str(failed))

        self.console.print(table)

        if failed_files:
            self.console.print("\n[bold red]失败文件列表:[/]")
            for file, error in failed_files:
                self.console.print(f"[red]  • {file.name}[/]: {error}")


# 创建日志管理器实例
logger = PumlLogger()


class ActivityDiagramParser:
    """活动图解析器"""

    def __init__(self):
        self.reset()
        self.logger = PumlLogger()

    def reset(self):
        """重置解析器状态"""
        self.title = ""
        self.edges = []
        self.notes = {}
        self.aliases = {}
        self.current_note = None
        self.last_target = None
        self.current_note_target = None

    def _parse_direction(self, direction):
        """解析方向"""
        if not direction:
            return None
        directions = {"r": "right", "l": "left", "u": "up", "d": "down"}
        return directions.get(direction)

    def _process_note(self, line):
        """处理注释块"""
        if line.startswith("note"):
            # 处理 'note left/right of target' 格式
            note_pattern1 = r"note\s+(left|right)\s+of\s+([^\s]+)"
            # 处理 'note left/right' 格式
            note_pattern2 = r"note\s+(right|left)\s*$"

            match1 = re.match(note_pattern1, line)
            match2 = re.match(note_pattern2, line)

            if match1:
                position, target = match1.groups()
                self.current_note = []
                self.current_note_target = self.aliases.get(target, target)
                return True
            elif match2:
                position = match2.group(1)
                self.current_note = []
                self.current_note_target = self.last_target
                return True

        elif line == "end note" and self.current_note is not None:
            if self.current_note_target:
                # 找到最后一条与当前note目标相关的边
                for edge in reversed(self.edges):
                    if (
                        edge.get("target_alias", edge["target"])
                        == self.current_note_target
                        or edge.get("source_alias", edge["source"])
                        == self.current_note_target
                    ):
                        edge["note"] = "\n".join(self.current_note)
                        break
            self.current_note = None
            self.current_note_target = None
            return True
        elif self.current_note is not None:
            self.current_note.append(line)
            return True
        return False

    def _parse_line(self, line):
        """解析单行内容"""
        # 跳过空行和PlantUML指令
        if not line or line.startswith("@") or line.startswith("!"):
            return None

        # 处理连续箭头的情况
        if line.startswith("-"):
            if not self.last_target:
                return None
            # 使用上一个目标作为源节点的别名
            line = f"{self.last_target} {line}"

        # 基本箭头模式，添加对别名的支持
        arrow_pattern = (
            r'(?:"([^"]+)"|(\w+))'  # source (quoted or alias)
            r"\s*-([rdlu])?"  # direction
            r"(?:\[([^,\]]+(?:,\s*[^,\]]+)*)\])?"  # properties (color, style)
            r"->"
            r"(?:\[([^]]+)\])?"  # label
            r'\s*"([^"]+)"'  # target
            r'(?:\s+as\s+([^"\s]+))?'  # alias
        )

        match = re.match(arrow_pattern, line)
        if match:
            source_quoted, source_alias, direction, props, label, target, alias = (
                match.groups()
            )
            source = source_quoted if source_quoted else source_alias

            # 处理属性（颜色和样式）
            color = None
            line_style = None
            if props:
                prop_list = [p.strip() for p in props.split(",")]
                for prop in prop_list:
                    if prop.startswith("#"):
                        color = prop
                    elif prop == "dotted":
                        line_style = prop

            edge = {
                "source": source,
                "target": target,
                "direction": self._parse_direction(direction),
                "color": color,
                "line_style": line_style,
                "label": label,
            }

            if alias:
                self.aliases[alias] = target
                edge["target_alias"] = alias

            # 处理源节点的别名引用
            if source in self.aliases:
                edge["source"] = self.aliases[source]
                edge["source_alias"] = source

            self.last_target = alias if alias else target
            return edge

        return None

    def parse_file(self, file_path):
        """解析PUML文件"""
        self.reset()

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f.readlines()]

            for line in lines:
                # 跳过空行和PlantUML指令
                if not line or line.startswith("@") or line.startswith("!"):
                    continue

                # 解析标题
                if line.startswith("TITLE"):
                    self.title = line[6:].strip()
                    continue

                # 处理注释
                if self._process_note(line):
                    continue

                # 解析边
                edge = self._parse_line(line)
                if edge:
                    # 处理源节点的注释
                    source_id = edge.get("source_alias", edge["source"])
                    if source_id in self.notes:
                        edge["source"] = "\n".join(self.notes[source_id])

                    # 处理目标节点的注释
                    target_id = edge.get("target_alias", edge["target"])
                    if target_id in self.notes:
                        edge["target"] = "\n".join(self.notes[target_id])

                    # 处理当前节点的注释（针对 note right/left 格式）
                    if target_id == self.current_note_target and self.current_note:
                        edge["note"] = "\n".join(self.current_note)

                    self.edges.append(edge)

            return {"type": "activity", "title": self.title, "edges": self.edges}

        except Exception as e:
            self.logger.print_error(f"解析文件失败: {str(e)}")
            return None


class WBSParser:
    def __init__(self):
        # 修改正则表达式模式以更好地处理箭头方向
        self.level_pattern = re.compile(r"^(\*+)(_?[<>]?|_[<>]?|_>[<>]?)?(?:\[#([^\]]+)\])?")
        self.size_pattern = re.compile(r"<size:(\d+)>(.*?)</size>|<size:(\d+)>")
        self.color_pattern = re.compile(
            r"<color:?(\w+)>(.*?)</color>|<color (\w+)>(.*?)</color>"
        )
        self.bold_pattern = re.compile(r"<b>(.*?)</b>")
        self.font_pattern = re.compile(r"<font:([^>]+)>(.*?)</font>")

    def parse_line(self, line):
        """解析单行文本，返回解析后的字典"""
        if not line.strip():
            return None

        # 创建基本数据结构
        data = {}

        # 1. 解析层级、标记和背景颜色
        level_match = self.level_pattern.match(line)
        if level_match:
            # 解析层级
            data["level"] = len(level_match.group(1))

            # 解析标记和箭头方向
            marker = level_match.group(2) or ""
            if marker:
                if "_" in marker:
                    data["has_line"] = True
                if "<" in marker or ">" in marker:
                    data["has_arrow"] = True
                    # 改进箭头方向的判断逻辑
                    if marker.startswith(">") or marker.endswith(">"):
                        data["arrow_direction"] = "right"
                    elif marker.startswith("<") or marker.endswith("<"):
                        data["arrow_direction"] = "left"
                    elif "<>" in marker:
                        data["arrow_direction"] = "both"

            # 解析背景颜色
            if level_match.group(3):
                data["background_color"] = level_match.group(3)

        # 2. 提取剩余文本内容
        content = line[level_match.end() :].strip() if level_match else line.strip()

        # 3. 解析标签 - 从外到内的顺序处理
        # 存储原始内容用于标签清理
        original_content = content

        # 解析大小
        size_match = self.size_pattern.search(content)
        if size_match:
            data["size"] = size_match.group(1) or size_match.group(3)
            if size_match.group(2):
                content = size_match.group(2)

        # 解析颜色
        color_match = self.color_pattern.search(content)
        if color_match:
            data["text_color"] = color_match.group(1) or color_match.group(3)
            if color_match.group(2) or color_match.group(4):
                content = color_match.group(2) or color_match.group(4)

        # 解析字体
        font_match = self.font_pattern.search(content)
        if font_match:
            data["font"] = font_match.group(1)
            if font_match.group(2):
                content = font_match.group(2)

        # 解析粗体
        bold_match = self.bold_pattern.search(content)
        if bold_match:
            data["is_bold"] = True
            content = bold_match.group(1)

        # 4. 清理所有剩余标签
        content = re.sub(r"<size:\d+>|</size>", "", content)
        content = re.sub(r"<color:?\w+>|<color \w+>|</color>", "", content)
        content = re.sub(r"<font:[^>]+>|</font>", "", content)
        content = re.sub(r"<b>|</b>", "", content)
        content = re.sub(r"<[^>]+>", "", content)  # 清理任何剩余标签

        data["text"] = content.strip()

        return data

    def parse_text_to_jsonl(self, text):
        """将多行文本解析为JSONL格式"""
        lines = text.strip().split("\n")
        result = []

        for line in lines:
            if line.strip():
                parsed_data = self.parse_line(line)
                if parsed_data:
                    result.append(json.dumps(parsed_data, ensure_ascii=False))

        return "\n".join(result)

    def parse_file(self, input_file, output_file):
        """解析输入文件并将结果写入输出文件"""
        try:
            with open(input_file, "r", encoding="utf-8") as f:
                text = f.read()

            jsonl_content = self.parse_text_to_jsonl(text)

            with open(output_file, "w", encoding="utf-8") as f:
                f.write(jsonl_content)

            return True
        except Exception as e:
            logger.print_error(f"解析 {input_file} 失败: {str(e)}")
            return False


class SequenceDiagramParser:
    """序列图解析器"""

    def __init__(self):
        self.logger = PumlLogger()
        self.reset()

    def reset(self):
        """重置解析器状态"""
        self.title = ""
        self.participants = []
        self.messages = []
        self.current_note = None
        self.current_note_target = None
        self.current_alt = None
        self.in_alt = False
        self.in_else = False

    def _process_sequence_diagram(self, lines: List[str]) -> Dict:
        """处理序列图

        Args:
            lines: PUML 文件内容

        Returns:
            Dict: 处理后的数据
        """
        data = {"type": "sequence", "title": "", "participants": [], "messages": []}

        # 跟踪当前处理的 alt/else 块
        current_alt = None

        for line in lines:
            line = line.strip()

            # 跳过空行和注释
            if (
                not line
                or line.startswith("'")
                or line.startswith("@startuml")
                or line.startswith("@enduml")
            ):
                continue

            # 处理标题
            if line.startswith("title "):
                data["title"] = line[6:].strip()
                continue

            # 处理参与者
            participant_match = re.match(
                r'^(actor|participant|database)\s+"([^"]+)"(?:\s+as\s+(\w+))?', line
            )
            if participant_match:
                participant_type, name, alias = participant_match.groups()
                data["participants"].append(
                    {"type": participant_type, "name": name, "alias": alias or ""}
                )
                continue

            # 处理 alt 块
            if line.startswith("alt "):
                condition = line[4:].strip()
                current_alt = {
                    "type": "alt",
                    "condition": condition,
                    "messages": [],
                    "else_messages": [],
                    "else_condition": "",
                }
                data["messages"].append(current_alt)
                continue

            # 处理 else 块
            if line.startswith("else"):
                if current_alt:
                    current_alt["else_condition"] = line[5:].strip()
                continue

            # 处理 end
            if line == "end":
                current_alt = None
                continue

            # 处理消息
            message_match = re.match(
                r'^"([^"]+)"\s*(->|-->)\s*"([^"]+)"(?:\s*:\s*(.+))?', line
            )
            if message_match:
                from_participant, arrow, to_participant, content = (
                    message_match.groups()
                )
                message = {
                    "type": "message",
                    "from": from_participant,
                    "to": to_participant,
                    "content": content or "",
                    "arrow_style": "dashed" if arrow == "-->" else "solid",
                }

                # 将消息添加到适当的位置
                if current_alt:
                    if current_alt.get("else_condition"):
                        current_alt["else_messages"].append(message)
                    else:
                        current_alt["messages"].append(message)
                else:
                    data["messages"].append(message)
                continue

            # 处理激活/停用状态
            activate_match = re.match(r'^activate\s+"([^"]+)"', line)
            if activate_match:
                target = activate_match.group(1)
                # 查找最后一条消息
                last_message = None
                if current_alt:
                    if (
                        current_alt.get("else_condition")
                        and current_alt["else_messages"]
                    ):
                        last_message = current_alt["else_messages"][-1]
                    elif current_alt["messages"]:
                        last_message = current_alt["messages"][-1]
                elif data["messages"]:
                    last_message = data["messages"][-1]

                if last_message and last_message.get("type") == "message":
                    last_message["activate"] = True
                    last_message["activate_target"] = target
                continue

            deactivate_match = re.match(r'^deactivate\s+"([^"]+)"', line)
            if deactivate_match:
                target = deactivate_match.group(1)
                # 查找最后一条消息
                last_message = None
                if current_alt:
                    if (
                        current_alt.get("else_condition")
                        and current_alt["else_messages"]
                    ):
                        last_message = current_alt["else_messages"][-1]
                    elif current_alt["messages"]:
                        last_message = current_alt["messages"][-1]
                elif data["messages"]:
                    last_message = data["messages"][-1]

                if last_message and last_message.get("type") == "message":
                    last_message["deactivate"] = True
                    last_message["deactivate_target"] = target
                continue

        return data

    def parse_file(self, file_path):
        """解析PUML文件"""
        self.reset()
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f.readlines()]

            current_group = None
            current_loop = None
            current_alt = None
            in_else = False

            for i, line in enumerate(lines):
                # 跳过空行和PlantUML指令
                if not line or line.startswith("@"):
                    continue

                # 解析标题
                if line.startswith("title"):
                    self.title = line[6:].strip()
                    continue

                # 解析参与者
                if any(
                    line.lower().startswith(p)
                    for p in [
                        "participant",
                        "actor",
                        "boundary",
                        "control",
                        "entity",
                        "database",
                    ]
                ):
                    parts = line.split()
                    participant_type = parts[0].lower()

                    # 处理带引号的名称和别名
                    if '"' in line:
                        name = line[line.find('"') + 1 : line.rfind('"')]
                        alias = line[line.rfind('"') + 1 :].strip()
                        if alias.startswith("as"):
                            alias = alias[2:].strip()
                    else:
                        name = parts[1]
                        alias = parts[3] if len(parts) > 3 and parts[2] == "as" else ""

                    self.participants.append(
                        {"type": participant_type, "name": name, "alias": alias}
                    )
                    continue

                # 处理 group 块
                if line.startswith("group"):
                    current_group = {
                        "type": "group",
                        "label": line[6:].strip(),
                        "messages": [],
                    }
                    continue

                # 处理 loop 块
                if line.startswith("loop"):
                    current_loop = {
                        "type": "loop",
                        "count": line[5:].strip(),
                        "messages": [],
                    }
                    continue

                # 处理 alt 块
                if line.startswith("alt"):
                    current_alt = {
                        "type": "alt",
                        "condition": line[4:].strip(),
                        "messages": [],
                        "else_messages": [],
                        "else_condition": "",
                    }
                    continue

                # 处理 else 块
                if line.startswith("else"):
                    if current_alt:
                        current_alt["else_condition"] = line[5:].strip()
                        in_else = True
                    continue

                # 处理 end
                if line == "end":
                    if current_loop:
                        if current_group:
                            current_group["messages"].append(current_loop)
                        elif current_alt:
                            if in_else:
                                current_alt["else_messages"].append(current_loop)
                            else:
                                current_alt["messages"].append(current_loop)
                        else:
                            self.messages.append(current_loop)
                        current_loop = None
                    elif current_group:
                        if current_alt:
                            if in_else:
                                current_alt["else_messages"].append(current_group)
                            else:
                                current_alt["messages"].append(current_group)
                        else:
                            self.messages.append(current_group)
                        current_group = None
                    elif current_alt:
                        self.messages.append(current_alt)
                        current_alt = None
                        in_else = False
                    continue

                # 处理消息
                if "->" in line or "-->" in line:
                    # 确定箭头样式
                    arrow_style = "dashed" if "-->" in line else "solid"
                    arrow = "-->" if "-->" in line else "->"
                    parts = line.split(arrow)

                    # 解析发送方和接收方
                    from_part = parts[0].strip()
                    to_and_content = parts[1].strip()

                    # 处理消息内容
                    if ":" in to_and_content:
                        to_part, content = to_and_content.split(":", 1)
                    else:
                        to_part, content = to_and_content, ""

                    # 清理引号和多余的字符
                    from_part = from_part.strip('"').strip()
                    to_part = to_part.strip('"').strip()
                    content = content.strip()

                    message = {
                        "type": "message",
                        "from": from_part,
                        "to": to_part,
                        "content": content,
                        "arrow_style": arrow_style,
                    }

                    # 检查下一行是否是activate或deactivate
                    if i + 1 < len(lines):
                        next_line = lines[i + 1].strip()
                        if next_line.startswith("activate"):
                            # 提取要激活的对象
                            activate_target = next_line.split()[-1].strip('"')
                            message["activate"] = True
                            message["activate_target"] = activate_target
                        elif next_line.startswith("deactivate"):
                            # 提取要停用的对象
                            deactivate_target = next_line.split()[-1].strip('"')
                            message["deactivate"] = True
                            message["deactivate_target"] = deactivate_target

                    # 将消息添加到适当的位置
                    if current_loop:
                        current_loop["messages"].append(message)
                    elif current_group:
                        current_group["messages"].append(message)
                    elif current_alt:
                        if in_else:
                            current_alt["else_messages"].append(message)
                        else:
                            current_alt["messages"].append(message)
                    else:
                        self.messages.append(message)
                    continue

            return {
                "type": "sequence",
                "title": self.title,
                "participants": self.participants,
                "messages": self.messages,
            }

        except Exception as e:
            self.logger.print_error(f"解析文件失败: {str(e)}")
            return None


def detect_diagram_type(file_path: Path) -> str:
    """检测PUML文件的图表类型

    Args:
        file_path: PUML文件路径

    Returns:
        str: 'activity', 'sequence', 'wbs', 或 'unknown'
    """
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read().lower()

        # 检查序列图特征
        if any(
            keyword in content
            for keyword in [
                "participant",
                "actor",
                "boundary",
                "control",
                "entity",
                "database",
            ]
        ):
            return "sequence"
        # 检查活动图特征
        elif "->" in content and "title" in content:
            return "activity"
        # 检查WBS特征
        elif "*" in content:
            return "wbs"
        else:
            return "unknown"
    except:
        return "unknown"


def process_directory(input_dir="data", output_dir="output", should_convert_formats=True, verbose=False):
    """处理指定目录下的所有PUML文件"""
    if not os.path.exists(input_dir):
        logger.print_error(f"输入目录 '{input_dir}' 不存在!")
        return False

    os.makedirs(output_dir, exist_ok=True)
    puml_files = list(Path(input_dir).glob("**/*.puml"))

    if not puml_files:
        logger.print_warning(f"在 {input_dir} 中未找到.puml文件")
        return False

    wbs_parser = WBSParser()
    activity_parser = ActivityDiagramParser()
    sequence_parser = SequenceDiagramParser()
    success_count = 0
    failed_files = []

    if verbose:
        logger.print_header(f"开始处理目录: {input_dir}")

    # 创建进度显示但不立即启动
    progress = Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
        console=logger.console
    )
    
    task = progress.add_task("解析 PUML 文件...", total=len(puml_files))

    for puml_file in puml_files:
        try:
            # 读取PUML内容
            with open(puml_file, "r", encoding="utf-8") as f:
                puml_content = f.read()

            if verbose:
                logger.print_section(f"处理文件: {puml_file.name}")
                logger.print_code(puml_content, "plantuml")

            # 启动进度指示器显示处理状态
            with progress:
                diagram_type = detect_diagram_type(puml_file)
                rel_path = puml_file.relative_to(input_dir)
                jsonl_file = Path(output_dir) / rel_path.with_suffix(".jsonl")
                jsonl_file.parent.mkdir(parents=True, exist_ok=True)

                if diagram_type == "activity":
                    diagram_data = activity_parser.parse_file(puml_file)
                    with open(jsonl_file, "w", encoding="utf-8") as f:
                        json.dump(diagram_data, f, ensure_ascii=False)
                    logger.print_success(f"{puml_file.name} ➔ {jsonl_file.name}")
                    success_count += 1

                elif diagram_type == "sequence":
                    diagram_data = sequence_parser.parse_file(puml_file)
                    with open(jsonl_file, "w", encoding="utf-8") as f:
                        json.dump(diagram_data, f, ensure_ascii=False)
                    logger.print_success(f"{puml_file.name} ➔ {jsonl_file.name}")
                    success_count += 1

                elif diagram_type == "wbs":
                    if wbs_parser.parse_file(str(puml_file), str(jsonl_file)):
                        logger.print_success(f"{puml_file.name} ➔ {jsonl_file.name}")
                        if should_convert_formats:
                            try:
                                result = convert_formats(jsonl_file)
                                if verbose:
                                    logger.print_info("格式转换:")
                                    logger.print_tree(f"JSONL: {jsonl_file.name}", 1)
                                    logger.print_tree(
                                        f"JSON:  {Path(result['json']).name}", 1
                                    )
                                    logger.print_tree(
                                        f"Excel: {Path(result['excel']).name}", 1
                                    )
                                else:
                                    logger.print_info(f"  └─ 格式导出: {Path(result['excel']).name} + {Path(result['json']).name}")
                            except Exception as e:
                                logger.print_error(f"格式转换失败: {str(e)}")
                        success_count += 1
                else:
                    raise Exception(f"未知的图表类型: {diagram_type}")

                progress.advance(task)

        except Exception as e:
            logger.print_error(f"处理失败: {str(e)}")
            failed_files.append((puml_file, str(e)))
            continue

    if verbose:
        # 打印汇总报告
        logger.print_header("处理完成汇总")
        logger.print_summary_table(
            total=len(puml_files),
            success=success_count,
            failed=len(failed_files),
            failed_files=failed_files
        )

    return success_count > 0


def convert_formats(jsonl_file: Path) -> dict:
    """将JSONL文件转换为JSON树形结构和Excel格式

    Args:
        jsonl_file: JSONL文件路径

    Returns:
        dict: 包含生成的JSON和Excel文件路径
    """
    # 确保输入文件存在
    if not jsonl_file.exists():
        raise FileNotFoundError(f"找不到文件: {jsonl_file}")

    # 读取JSONL数据
    data = []
    with open(jsonl_file, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():  # 跳过空行
                data.append(json.loads(line))

    # 1. 转换为JSON树形结构
    def build_tree(items, level=1, start_idx=0):
        result = []
        i = start_idx
        while i < len(items):
            item = items[i]
            if item["level"] < level:
                break
            if item["level"] == level:
                node = item.copy()
                i += 1
                children = build_tree(items, level + 1, i)
                if children:
                    node["children"] = children
                    i += len(children)
                result.append(node)
            else:
                i += 1
        return result

    # 生成树形JSON
    tree = build_tree(data)
    json_output_path = jsonl_file.with_suffix(".tree.json")
    with open(json_output_path, "w", encoding="utf-8") as f:
        json.dump(tree, f, ensure_ascii=False, indent=2)

    # 2. 转换为Excel格式（按需延迟导入重型表格依赖，减轻 Web 服务冷启动内存占用）
    import pandas as pd
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    rows = []

    def process_node(node, level=1):
        # 使用缩进表示层级
        indent = "    " * (level - 1)  # 每层缩进4个空格

        # 创建行数据
        row = {
            "内容": f"{indent}{node['text']}",
            "层级": level,  # 添加层级信息用于样式设置
            "大小": node.get("size", ""),
            "文字颜色": node.get("text_color", ""),
            "背景颜色": node.get("background_color", ""),
            "字体": node.get("font", ""),
            "是否粗体": "是" if node.get("is_bold") else "否",
            "箭头方向": node.get("arrow_direction", ""),
            "连接线": "是" if node.get("has_line") else "否",
        }
        rows.append(row)

        # 处理子节点
        if "children" in node:
            for child in node["children"]:
                process_node(child, level + 1)

    # 处理所有顶级节点
    for node in tree:
        process_node(node)

    # 创建DataFrame并保存为Excel
    df = pd.DataFrame(rows)
    excel_output_path = jsonl_file.with_suffix(".xlsx")

    # 设置Excel列的顺序（不包括层级列，它只用于样式设置）
    columns = [
        "内容",
        "大小",
        "文字颜色",
        "背景颜色",
        "字体",
        "是否粗体",
        "箭头方向",
        "连接线",
    ]
    visible_df = df[columns]  # 创建一个只包含可见列的DataFrame

    # 设置Excel样式
    with pd.ExcelWriter(excel_output_path, engine="openpyxl") as writer:
        visible_df.to_excel(writer, index=False, sheet_name="WBS")
        worksheet = writer.sheets["WBS"]

        # 定义样式
        header_fill = PatternFill(
            start_color="E0E0E0", end_color="E0E0E0", fill_type="solid"
        )
        header_font = Font(bold=True, size=11)
        header_alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )

        # 设置表头样式
        for cell in worksheet[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment
            cell.border = thin_border

        # 调整列宽
        worksheet.column_dimensions["A"].width = 60  # 内容列
        worksheet.column_dimensions["B"].width = 8  # 大小列
        worksheet.column_dimensions["C"].width = 12  # 文字颜色列
        worksheet.column_dimensions["D"].width = 12  # 背景颜色列
        worksheet.column_dimensions["E"].width = 12  # 字体列
        worksheet.column_dimensions["F"].width = 10  # 是否粗体列
        worksheet.column_dimensions["G"].width = 12  # 箭头方向列
        worksheet.column_dimensions["H"].width = 10  # 连接线列

        # 设置数据行样式
        for i, row in enumerate(worksheet.iter_rows(min_row=2), 1):
            level = df.iloc[i - 1]["层级"]  # 获取当前行的层级

            # 设置单元格样式
            for cell in row:
                cell.border = thin_border
                cell.alignment = Alignment(
                    wrap_text=True, vertical="center", horizontal="left"
                )

            # 根据层级设置字体大小和粗细
            font_size = max(12 - (level - 1), 9)  # 字体大小随层级递减，但不小于9
            is_bold = level == 1  # 第一层级使用粗体
            row[0].font = Font(bold=is_bold, size=font_size)

            # 设置背景色（可选：为不同层级设置不同的背景色）
            if level == 1:
                for cell in row:
                    cell.fill = PatternFill(
                        start_color="F5F5F5", end_color="F5F5F5", fill_type="solid"
                    )

        # 冻结首行
        worksheet.freeze_panes = "A2"

        # 添加自动筛选
        worksheet.auto_filter.ref = worksheet.dimensions

        # 设置行高
        worksheet.row_dimensions[1].height = 30  # 表头行高
        for i in range(2, worksheet.max_row + 1):
            worksheet.row_dimensions[i].height = 25  # 数据行高

    return {"json": str(json_output_path), "excel": str(excel_output_path)}


class MindmapParser:
    def parse_line(self, line):
        """解析单行文本，返回解析后的字典"""
        # 处理方向配置
        if "direction" in line.lower():
            return {"text": line.strip()}

        # ... (其余解析逻辑保持不变)


# 测试代码
if __name__ == "__main__":
    process_directory(
        input_dir="data/wbs/", output_dir="data/wbs/", should_convert_formats=True
    )
