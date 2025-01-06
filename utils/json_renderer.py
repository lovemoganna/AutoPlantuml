import os
import logging
from pathlib import Path
import subprocess
from typing import Optional
from rich.console import Console
from rich.syntax import Syntax
from rich.panel import Panel

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)
console = Console()

def print_puml_content(content: str, title: str = "PlantUML Content"):
    """使用 rich 打印 PlantUML 内容，支持语法高亮"""
    syntax = Syntax(content, "plantuml", theme="monokai", line_numbers=True)
    panel = Panel(syntax, title=title, border_style="blue")
    console.print(panel)

class JsonRenderer:
    def __init__(self, plantuml_jar_path: str = "utils/src/plantuml.jar"):
        self.plantuml_jar_path = str(Path(plantuml_jar_path).absolute())
        if not os.path.exists(self.plantuml_jar_path):
            raise FileNotFoundError(f"PlantUML JAR not found at {self.plantuml_jar_path}")
        logger.info(f"Using PlantUML JAR at: {self.plantuml_jar_path}")

    def create_simple_json_diagram(self, json_file: Path, output_dir: Path) -> Optional[Path]:
        """
        创建简单的 JSON 图表
        """
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{json_file.stem}_simple.puml"
            
            # 读取 JSON 内容并确保它存在
            json_content = json_file.read_text(encoding='utf-8')
            if not json_content.strip():
                raise ValueError(f"JSON file is empty: {json_file}")
            
            puml_content = """@startjson
<style>
jsonDiagram {
  node {
    BackgroundColor "#f5f5f5";
    LineColor "#424242";
    FontName "Source Sans Pro";
    FontColor "#2c3e50";
    FontSize 16;
    FontStyle normal;
    RoundCorner 8;
    LineThickness 1;
    LineStyle solid;
    
    separator {
      LineThickness 1;
      LineColor "#bdbdbd";
      LineStyle dotted;
    }
  }
  
  arrow {
    BackgroundColor "#3498db->#2980b9";
    LineColor "#2980b9";
    LineThickness 1.5;
    LineStyle solid;
  }
  
  highlight {
    BackgroundColor "#e74c3c";
    FontColor white;
    FontStyle normal;
  }
}
</style>
#highlight "1" / "hr"
""" + json_content + "\n@endjson"
            
            output_file.write_text(puml_content, encoding='utf-8')
            logger.info(f"Created simple JSON diagram file: {output_file}")
            
            # 使用 rich 打印 PlantUML 内容
            print_puml_content(puml_content, "Simple JSON Diagram")
            
            return self._render_puml_to_svg(output_file)
        except Exception as e:
            logger.error(f"Error creating simple JSON diagram: {str(e)}")
            return None

    def create_complex_json_diagram(self, json_file: Path, output_dir: Path) -> Optional[Path]:
        """
        创建复杂的 JSON 图表
        """
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{json_file.stem}_complex.puml"
            
            # 读取 JSON 内容并移除外层花括号
            json_content = json_file.read_text(encoding='utf-8').strip()
            if not json_content:
                raise ValueError(f"JSON file is empty: {json_file}")
            
            # 移除外层花括号
            if json_content.startswith('{') and json_content.endswith('}'):
                json_content = json_content[1:-1].strip()
            
            puml_content = """@startuml
!pragma layout smetana
!theme plain

skinparam {
    backgroundColor transparent
    defaultFontName "Noto Sans SC"
    defaultFontSize 12
    roundCorner 12
    shadowing True
    ArrowColor #64748B
    ArrowThickness 1.5
}

json KW_ENUMERATE_TYPE {
""" + json_content + """
}
@enduml"""
            
            output_file.write_text(puml_content, encoding='utf-8')
            logger.info(f"Created complex JSON diagram file: {output_file}")
            
            print_puml_content(puml_content, "Complex JSON Diagram")
            
            return self._render_puml_to_svg(output_file)
        except Exception as e:
            logger.error(f"Error creating complex JSON diagram: {str(e)}")
            return None

    def _render_puml_to_svg(self, puml_file: Path) -> Optional[Path]:
        """
        将 PlantUML 文件渲染为 SVG
        """
        try:
            output_svg = puml_file.parent / f"{puml_file.stem}.svg"
            
            # 使用绝对路径
            puml_file = puml_file.absolute()
            output_svg = output_svg.absolute()
            
            # 检查 Java 是否可用
            java_check = subprocess.run(
                ["java", "-version"],
                capture_output=True,
                text=True
            )
            if java_check.returncode != 0:
                logger.error("Java is not available")
                logger.error(f"Java check output: {java_check.stdout}")
                logger.error(f"Java check error: {java_check.stderr}")
                return None
            
            # 检查 PlantUML jar 文件
            if not os.path.exists(self.plantuml_jar_path):
                logger.error(f"PlantUML JAR not found at: {self.plantuml_jar_path}")
                return None
            
            # 检查输入文件
            if not puml_file.exists():
                logger.error(f"Input PUML file not found at: {puml_file}")
                return None
            
            # 确保输出目录存在
            output_svg.parent.mkdir(parents=True, exist_ok=True)
            
            cmd = [
                "java",
                "-Djava.awt.headless=true",  # 添加无头模式
                "-jar", self.plantuml_jar_path,
                "-tsvg",
                "-charset", "UTF-8",
                "-v",  # 添加详细输出
                str(puml_file)
            ]
            
            logger.info(f"Running PlantUML command: {' '.join(cmd)}")
            logger.info(f"Working directory: {os.getcwd()}")
            
            process = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False  # 不自动抛出异常
            )
            
            # 输出详细的命令执行信息
            if process.stdout:
                logger.info(f"PlantUML output: {process.stdout}")
            if process.stderr:
                logger.warning(f"PlantUML warnings/errors: {process.stderr}")
            
            if process.returncode == 0 and output_svg.exists():
                logger.info(f"Successfully rendered SVG: {output_svg}")
                # 检查生成的 SVG 文件大小
                svg_size = output_svg.stat().st_size
                logger.info(f"Generated SVG file size: {svg_size} bytes")
                if svg_size == 0:
                    logger.error("Generated SVG file is empty")
                    return None
                return output_svg
            else:
                logger.error(f"PlantUML rendering failed with return code {process.returncode}")
                return None
                
        except Exception as e:
            logger.error(f"Error rendering SVG: {str(e)}")
            logger.exception("Detailed error information:")
            return None 