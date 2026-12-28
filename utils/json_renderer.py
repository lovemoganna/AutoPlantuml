import os
import shutil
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

def print_puml_content(content: str, title: str = "PlantUML Content", verbose: bool = False):
    """使用 rich 打印 PlantUML 内容，支持语法高亮（仅在 verbose 模式下打印）"""
    if not verbose:
        return
    syntax = Syntax(content, "plantuml", theme="monokai", line_numbers=True)
    panel = Panel(syntax, title=title, border_style="blue")
    console.print(panel)

class JsonRenderer:
    def __init__(self, plantuml_jar_path: str = "utils/src/plantuml.jar"):
        self.plantuml_jar_path = str(Path(plantuml_jar_path).absolute())
        if not os.path.exists(self.plantuml_jar_path):
            raise FileNotFoundError(f"PlantUML JAR not found at {self.plantuml_jar_path}")
        logger.debug(f"Using PlantUML JAR at: {self.plantuml_jar_path}")

    def create_simple_json_diagram(
        self,
        json_file: Path,
        output_dir: Path,
        puml_dir: Optional[Path] = None,
        theme_override: Optional[str] = None,
    ) -> Optional[Path]:
        """
        创建简单的 JSON 图表（源码存入 puml_dir/data，矢量图存入 output_dir，支持统一主题覆盖）
        """
        try:
            target_puml_dir = (puml_dir or json_file.parent).resolve()
            target_puml_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)
            puml_file = target_puml_dir / f"{json_file.stem}_simple.puml"
            
            # 读取 JSON 内容并确保它存在
            json_content = json_file.read_text(encoding='utf-8')
            if not json_content.strip():
                raise ValueError(f"JSON file is empty: {json_file}")

            clean_override = (
                theme_override.strip().lower()
                if theme_override and theme_override.strip().lower() not in ("", "auto")
                else None
            )
            if clean_override:
                from utils.diagram_loop_engine import _atomic_write_text
                from utils.plantuml_pipe import get_plantuml_pipe_pool
                from utils.theme_registry import ThemeRegistry

                project_root = Path(__file__).resolve().parent.parent
                theme_inc = ThemeRegistry(project_root).get_theme(clean_override)["rel_path"]
                themed_puml = f'@startjson\n!include {theme_inc}\n#highlight "1" / "hr"\n{json_content}\n@endjson'
                pool = get_plantuml_pipe_pool(Path(self.plantuml_jar_path), project_root)
                ok_svg, svg_txt, _err = pool.render_svg(themed_puml, include_dir=project_root)
                if not ok_svg or not svg_txt:
                    return None
                out_svg = output_dir / f"{json_file.stem}_simple.svg"
                _atomic_write_text(out_svg, svg_txt)
                self._render_dark_json_variant(
                    '@startjson\n!include templates/themes/tech_slate.puml\n#highlight "1" / "hr"\n'
                    + json_content
                    + "\n@endjson",
                    output_dir / "themes" / f"{json_file.stem}_simple.tech_slate.svg",
                )
                return out_svg
            
            puml_content = """@startjson
<style>
document {
  BackGroundColor #FFFFFF
  Margin 12
}
jsonDiagram {
  node {
    BackgroundColor #FFFFFF
    LineColor #CBD5E1
    FontName "Noto Sans SC"
    FontColor #0F172A
    FontSize 13
    FontStyle normal
    RoundCorner 10
    Padding 8
    LineThickness 1.3
    LineStyle solid
    separator {
      LineThickness 1
      LineColor #E2E8F0
      LineStyle solid
    }
  }
  arrow {
    LineColor #3B82F6
    LineThickness 1.4
    LineStyle solid
  }
  highlight {
    BackgroundColor #DBEAFE
    FontColor #1E3A8A
    FontStyle bold
  }
}
</style>
#highlight "1" / "hr"
""" + json_content + "\n@endjson"
            
            puml_file.write_text(puml_content, encoding='utf-8')
            logger.info(f"Created simple JSON PUML source: {puml_file}")
            
            # 使用 rich 打印 PlantUML 内容
            print_puml_content(puml_content, "Simple JSON Diagram")
            
            out_svg = self._render_puml_to_svg(puml_file, output_dir=output_dir)
            self._render_dark_json_variant(
                "@startjson\n!include templates/themes/tech_slate.puml\n#highlight \"1\" / \"hr\"\n"
                + json_content
                + "\n@endjson",
                output_dir / "themes" / f"{json_file.stem}_simple.tech_slate.svg",
            )
            return out_svg
        except Exception as e:
            logger.error(f"Error creating simple JSON diagram: {str(e)}")
            return None

    def create_complex_json_diagram(
        self,
        json_file: Path,
        output_dir: Path,
        puml_dir: Optional[Path] = None,
        theme_override: Optional[str] = None,
    ) -> Optional[Path]:
        """
        创建复杂的 JSON 图表（源码存入 puml_dir/data，矢量图存入 output_dir，支持统一主题覆盖）
        """
        try:
            target_puml_dir = (puml_dir or json_file.parent).resolve()
            target_puml_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)
            puml_file = target_puml_dir / f"{json_file.stem}_complex.puml"
            
            # 读取 JSON 内容并移除外层花括号
            json_content = json_file.read_text(encoding='utf-8').strip()
            if not json_content:
                raise ValueError(f"JSON file is empty: {json_file}")
            
            # 移除外层花括号
            if json_content.startswith('{') and json_content.endswith('}'):
                json_content = json_content[1:-1].strip()

            clean_override = (
                theme_override.strip().lower()
                if theme_override and theme_override.strip().lower() not in ("", "auto")
                else None
            )
            if clean_override:
                from utils.diagram_loop_engine import _atomic_write_text
                from utils.plantuml_pipe import get_plantuml_pipe_pool
                from utils.theme_registry import ThemeRegistry

                project_root = Path(__file__).resolve().parent.parent
                theme_inc = ThemeRegistry(project_root).get_theme(clean_override)["rel_path"]
                themed_puml = (
                    f"@startuml\n!pragma layout smetana\n!include {theme_inc}\n"
                    f"json KW_ENUMERATE_TYPE {{\n{json_content}\n}}\n@enduml"
                )
                pool = get_plantuml_pipe_pool(Path(self.plantuml_jar_path), project_root)
                ok_svg, svg_txt, _err = pool.render_svg(themed_puml, include_dir=project_root)
                if not ok_svg or not svg_txt:
                    return None
                out_svg = output_dir / f"{json_file.stem}_complex.svg"
                _atomic_write_text(out_svg, svg_txt)
                self._render_dark_json_variant(
                    "@startuml\n!pragma layout smetana\n!include templates/themes/tech_slate.puml\n"
                    "json KW_ENUMERATE_TYPE {\n"
                    + json_content
                    + "\n}\n@enduml",
                    output_dir / "themes" / f"{json_file.stem}_complex.tech_slate.svg",
                )
                return out_svg
            
            puml_content = """@startuml
!pragma layout smetana

skinparam {
    backgroundColor #FFFFFF
    defaultFontName "Noto Sans SC"
    defaultFontSize 13
    defaultFontColor #0F172A
    roundCorner 10
    shadowing false
    ArrowColor #6366F1
    ArrowThickness 1.4
    nodesep 32
    ranksep 42
}

<style>
document {
  BackGroundColor #FFFFFF
  Margin 12
}
jsonDiagram {
  node {
    BackgroundColor #F8FAFF
    LineColor #A5B4FC
    LineThickness 1.3
    FontColor #0F172A
    RoundCorner 10
    Padding 8
    separator {
      LineColor #E0E7FF
      LineThickness 1
    }
  }
  arrow {
    LineColor #6366F1
    LineThickness 1.4
  }
}
</style>

json KW_ENUMERATE_TYPE {
""" + json_content + """
}
@enduml"""
            
            puml_file.write_text(puml_content, encoding='utf-8')
            logger.info(f"Created complex JSON PUML source: {puml_file}")
            
            print_puml_content(puml_content, "Complex JSON Diagram")
            
            out_svg = self._render_puml_to_svg(puml_file, output_dir=output_dir)
            self._render_dark_json_variant(
                "@startuml\n!pragma layout smetana\n!include templates/themes/tech_slate.puml\n"
                "json KW_ENUMERATE_TYPE {\n"
                + json_content
                + "\n}\n@enduml",
                output_dir / "themes" / f"{json_file.stem}_complex.tech_slate.svg",
            )
            return out_svg
        except Exception as e:
            logger.error(f"Error creating complex JSON diagram: {str(e)}")
            return None

    def _render_dark_json_variant(self, dark_puml: str, dark_svg_path: Path) -> None:
        try:
            from utils.diagram_loop_engine import _atomic_write_text
            from utils.plantuml_pipe import get_plantuml_pipe_pool

            project_root = Path(__file__).resolve().parent.parent
            pool = get_plantuml_pipe_pool(Path(self.plantuml_jar_path), project_root)
            ok_dark, svg_dark, _err = pool.render_svg(dark_puml, include_dir=project_root)
            if ok_dark and svg_dark:
                _atomic_write_text(dark_svg_path, svg_dark)
        except Exception as exc:
            logger.warning(f"Failed to render dark JSON variant {dark_svg_path.name}: {exc}")

    def _render_puml_to_svg(self, puml_file: Path, output_dir: Optional[Path] = None) -> Optional[Path]:
        """
        将 PlantUML 源码文件渲染为 SVG，输出至指定的图表存储目录 output_dir
        """
        try:
            puml_file = puml_file.resolve()
            target_output_dir = (output_dir or puml_file.parent).resolve()
            target_output_dir.mkdir(parents=True, exist_ok=True)
            output_svg = target_output_dir / f"{puml_file.stem}.svg"
            
            # 检查 Java 是否可用（避免每次渲染额外启动 java -version 子进程）
            if not shutil.which("java"):
                logger.error("Java is not available in PATH")
                return None
            
            # 检查 PlantUML jar 文件
            if not os.path.exists(self.plantuml_jar_path):
                logger.error(f"PlantUML JAR not found at: {self.plantuml_jar_path}")
                return None
            
            # 检查输入文件
            if not puml_file.exists():
                logger.error(f"Input PUML file not found at: {puml_file}")
                return None
            
            # 优先使用常驻热 JVM (-pipe) 进程池渲染，降低单图延迟至数十毫秒
            from utils.plantuml_pipe import get_plantuml_pipe_pool

            project_root = Path(__file__).resolve().parent.parent
            pool = get_plantuml_pipe_pool(Path(self.plantuml_jar_path), project_root)
            source_text = puml_file.read_text(encoding="utf-8")
            ok_pipe, svg_text, pipe_err = pool.render_svg(source_text, include_dir=puml_file.parent)
            if ok_pipe and svg_text:
                output_svg.write_text(svg_text, encoding="utf-8")
                return output_svg
            logger.warning(f"Warm pipe fallback triggered for {puml_file.name}: {pipe_err}")

            cmd = [
                "java",
                "-XX:TieredStopAtLevel=1",
                "-Djava.awt.headless=true",
                "-jar", self.plantuml_jar_path,
                "-tsvg",
                "-charset", "UTF-8",
                "-o", str(target_output_dir),
                str(puml_file)
            ]
            
            logger.debug(f"Running PlantUML command: {' '.join(cmd)}")
            
            process = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False
            )
            
            stray_svg = puml_file.with_suffix(".svg")
            if stray_svg.exists() and stray_svg != output_svg:
                shutil.move(str(stray_svg), str(output_svg))
            
            if process.returncode != 0:
                logger.error(f"PlantUML rendering failed (code {process.returncode}): {process.stderr}")
                return None
            
            if output_svg.exists():
                from utils.svg_beautifier import beautify_plantuml_svg
                output_svg.write_text(
                    beautify_plantuml_svg(output_svg.read_text(encoding="utf-8")),
                    encoding="utf-8",
                )
                logger.debug(f"Successfully rendered SVG: {output_svg}")
                return output_svg
            else:
                logger.error(f"SVG file was not generated: {output_svg}")
                return None
                
        except Exception as e:
            logger.error(f"Error rendering SVG: {str(e)}")
            logger.exception("Detailed error information:")
            return None 