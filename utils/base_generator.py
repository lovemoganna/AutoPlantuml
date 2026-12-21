import json
import subprocess
import logging
from pathlib import Path
from config.settings import Settings
import tempfile
import os
import shutil
from typing import List, Dict, Union, Tuple

class BaseDiagramGenerator:
    """基础图表生成器类，包含所有共享功能"""
    
    def __init__(self, plantuml_jar_path=None):
        """初始化基础生成器
        
        Args:
            plantuml_jar_path: PlantUML JAR 文件路径，如果为 None 则使用配置中的默认路径
        """
        self.settings = Settings()
        self._setup_logging()
        
        if plantuml_jar_path is None:
            plantuml_jar_path = Path(self.settings.PLANTUML_JAR)
        self.plantuml_jar_path = str(plantuml_jar_path)
        
        if not Path(self.plantuml_jar_path).exists():
            raise FileNotFoundError(f"PlantUML JAR file not found: {self.plantuml_jar_path}")
            
    def _setup_logging(self):
        """设置日志系统"""
        self.logger = logging.getLogger(self.__class__.__name__)
        
    def read_jsonl(self, file_path: Union[str, Path]) -> Union[Dict, List[Dict]]:
        """读取 JSONL 文件"""
        self.logger.debug(f"Reading JSONL file: {file_path}")
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                self.logger.debug(f"JSONL content: {content}")
                if not content:
                    self.logger.warning(f"Empty JSONL file: {file_path}")
                    return []
                # 尝试作为单个 JSON 对象解析
                try:
                    data = json.loads(content)
                    self.logger.debug(f"Parsed JSON data: {data}")
                    return data
                except json.JSONDecodeError:
                    # 如果失败，按行解析
                    data = [json.loads(line) for line in content.split("\n") if line.strip()]
                    self.logger.debug(f"Parsed JSONL data: {data}")
                    return data
        except Exception as e:
            self.logger.error(f"Error reading JSONL file: {str(e)}")
            return []
            
    def _generate_svg(self, puml_content: str, output_file: str) -> bool:
        """生成 SVG 文件
        
        Args:
            puml_content: PlantUML 内容
            output_file: 输出文件路径
            
        Returns:
            bool: 是否成功生成
        """
        try:
            # 确保输出文件使用.svg后缀
            output_path = Path(output_file)
            if output_path.suffix.lower() != '.svg':
                output_path = output_path.with_suffix('.svg')

            # 优先复用常驻热 JVM (-pipe) 进程池渲染，免除临时文件与 JVM 冷启动开销
            from utils.plantuml_pipe import get_plantuml_pipe_pool

            pool = get_plantuml_pipe_pool(Path(self.plantuml_jar_path), self.settings.BASE_DIR)
            ok_pipe, svg_text, _pipe_msg = pool.render_svg(puml_content, include_dir=self.settings.BASE_DIR)
            if ok_pipe and svg_text:
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(svg_text, encoding="utf-8")
                return True
                
            # 创建临时文件
            with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.puml', encoding='utf-8') as temp:
                temp.write(puml_content)
                temp_path = temp.name
                
            try:
                # 执行 PlantUML 命令
                cmd = [
                    "java",
                    "-jar",
                    self.plantuml_jar_path,
                    "-charset",
                    "UTF-8",
                    "-tsvg",
                    temp_path
                ]
                
                self.logger.debug(f"Executing command: {' '.join(cmd)}")
                result = subprocess.run(cmd, capture_output=True, text=True)
                
                if result.returncode != 0:
                    self.logger.error(f"PlantUML Error: {result.stderr}")
                    return False
                    
                # 移动生成的文件到目标位置
                generated_file = Path(temp_path).with_suffix('.svg')
                if generated_file.exists():
                    from utils.svg_beautifier import beautify_plantuml_svg
                    raw_svg = generated_file.read_text(encoding="utf-8")
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    output_path.write_text(beautify_plantuml_svg(raw_svg), encoding="utf-8")
                    generated_file.unlink(missing_ok=True)
                    self.logger.debug(f"Successfully generated SVG diagram: {output_path}")
                    return True
                    
                self.logger.error("SVG file was not generated")
                return False
                
            finally:
                # 清理临时文件
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
                    
        except Exception as e:
            self.logger.error(f"Error generating SVG: {str(e)}")
            return False
            
    def get_style_include(self) -> str:
        """获取样式文件包含语句
        
        Returns:
            str: 样式文件包含语句
        """
        style_path = Path('templates/style.puml').resolve()
        if style_path.exists():
            return f'!include {style_path.as_posix()}'
        self.logger.warning(f"Style file not found: {style_path}")
        return ""
        
    def generate_arrow(self, direction: str = "", label: str = "", color: str = "", style: str = "") -> str:
        """生成箭头样式
        
        Args:
            direction: 箭头方向 (left/right/up/down)
            label: 箭头标签
            color: 箭头颜色
            style: 线条样式
            
        Returns:
            str: 箭头样式字符串
        """
        # 基础箭头
        if direction == "right":
            arrow = "-r->"
        elif direction == "down":
            arrow = "-d->"
        elif direction == "left":
            arrow = "-l->"
        elif direction == "up":
            arrow = "-u->"
        else:
            arrow = "-->"
            
        # 添加颜色
        if color:
            arrow = f"{arrow}[#{color}]"
            
        # 添加样式
        if style:
            arrow = f"{arrow}{style}"
            
        # 添加标签
        if label:
            arrow = f"{arrow}[{label}]"
            
        return arrow
        
    def detect_diagram_type(self, jsonl_file: Path) -> str:
        """检测 JSONL 文件的图表类型
        
        Args:
            jsonl_file: JSONL 文件路径
            
        Returns:
            str: 图表类型 (activity/sequence/mindmap/wbs)
        """
        try:
            with open(jsonl_file, "r", encoding="utf-8") as f:
                first_line = f.readline().strip()
                if not first_line:
                    return ""
                data = json.loads(first_line)
                return data.get("type", "")
        except:
            return "" 