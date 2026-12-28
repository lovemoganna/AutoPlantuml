import asyncio
from pathlib import Path
from typing import List, Dict, Optional
import aiofiles
from concurrent.futures import ThreadPoolExecutor
from rich.progress import Progress
from .logger import LogManager
from utils.plantuml_generator import PlantUMLGenerator
from utils.activity_diagram_generator import ActivityDiagramGenerator
from .sequence_diagram_generator import SequenceDiagramGenerator
from .mindmap_generator import MindmapGenerator


class AsyncDiagramGenerator:
    def __init__(self):
        self.logger = LogManager()
        self.executor = ThreadPoolExecutor(max_workers=4)
        self.wbs_generator = PlantUMLGenerator()
        self.activity_generator = ActivityDiagramGenerator()
        self.sequence_generator = SequenceDiagramGenerator()
        self.mindmap_generator = MindmapGenerator()

    async def generate_diagrams(
        self, data_files: List[Path], output_dir: Path, diagram_type: str
    ) -> Dict[str, bool]:
        """异步生成多个图表

        Args:
            data_files: 数据文件列表
            output_dir: 输出目录
            diagram_type: 图表类型 (wbs/sequence/activity/mindmap)

        Returns:
            Dict[str, bool]: 文件处理结果字典
        """
        results = {}
        output_dir.mkdir(parents=True, exist_ok=True)

        with self.logger.get_progress() as progress:
            task = progress.add_task(
                f"[cyan]Generating {diagram_type} diagrams...", total=len(data_files)
            )

            async with asyncio.TaskGroup() as tg:
                for data_file in data_files:
                    tg.create_task(
                        self._generate_single_diagram(
                            data_file, output_dir, diagram_type, progress, task, results
                        )
                    )

        return results

    async def _generate_single_diagram(
        self,
        data_file: Path,
        output_dir: Path,
        diagram_type: str,
        progress: Progress,
        task_id: int,
        results: Dict[str, bool],
    ):
        """异步生成单个图表"""
        try:
            # 直接调用 _run_plantuml，因为它现在是同步的
            success = self._run_plantuml(data_file, output_dir, diagram_type)

            results[data_file.name] = success
            if success:
                self.logger.info(f"  [bold green]✓[/] SVG 渲染完成: [cyan]{data_file.stem}_{diagram_type}.svg[/]")
            else:
                self.logger.error(f"  [bold red]✗[/] SVG 渲染失败: [red]{data_file.name}[/]")

        except Exception as e:
            self.logger.error(f"Error processing {data_file.name}: {str(e)}")
            results[data_file.name] = False

        finally:
            progress.update(task_id, advance=1)

    def _run_plantuml(
        self,
        data_file: Path,
        output_dir: Path,
        diagram_type: str,
        theme_override: Optional[str] = None,
    ) -> bool:
        """运行 PlantUML 生成单个图表（支持统一主题覆盖或默认浅色 + 岩板黑双外观矢量图）"""
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            output_name = f"{data_file.stem}_{diagram_type}.svg"
            output_path = output_dir / output_name
            puml_src = data_file if data_file.suffix.lower() == ".puml" else data_file.with_suffix(".puml")

            if puml_src.exists():
                from config.settings import Settings
                from utils.diagram_loop_engine import _atomic_write_text
                from utils.plantuml_pipe import compile_native_puml_with_theme, get_plantuml_pipe_pool

                settings = Settings()
                pool = get_plantuml_pipe_pool(Path(settings.PLANTUML_JAR), settings.BASE_DIR)
                raw_puml = puml_src.read_text(encoding="utf-8")

                primary_theme = (
                    theme_override.strip().lower()
                    if theme_override and theme_override.strip().lower() not in ("", "auto")
                    else "classic_ivory"
                )
                light_puml = compile_native_puml_with_theme(raw_puml, diagram_type, primary_theme)
                ok_light, svg_light, err_light = pool.render_svg(
                    light_puml, include_dir=settings.BASE_DIR, category_hint=diagram_type
                )
                if not ok_light or not svg_light:
                    self.logger.error(f"Native PUML render failed ({puml_src.name}): {err_light}")
                    return False
                _atomic_write_text(output_path, svg_light)

                dark_puml = compile_native_puml_with_theme(raw_puml, diagram_type, "tech_slate")
                ok_dark, svg_dark, _err_dark = pool.render_svg(
                    dark_puml, include_dir=settings.BASE_DIR, category_hint=diagram_type
                )
                if ok_dark and svg_dark:
                    dark_path = output_dir / "themes" / f"{data_file.stem}_{diagram_type}.tech_slate.svg"
                    _atomic_write_text(dark_path, svg_dark)
                return True

            # 兜底：无 .puml 原文件时退回 JSONL 生成器
            if diagram_type == "wbs":
                return bool(
                    self.wbs_generator.generate_diagram(
                        data_file=str(data_file),
                        output_file=str(output_path),
                        diagram_type=diagram_type,
                    )
                )
            elif diagram_type == "sequences":
                return bool(
                    self.sequence_generator.generate_diagram(
                        data_file=str(data_file), output_file=str(output_path)
                    )
                )
            elif diagram_type == "activity":
                return bool(
                    self.activity_generator.generate_diagram(
                        data_file=str(data_file), output_file=str(output_path)
                    )
                )
            elif diagram_type == "mindmap":
                return bool(
                    self.mindmap_generator.generate_diagram(
                        data_file=str(data_file), output_file=str(output_path)
                    )
                )
            else:
                self.logger.error(f"Unsupported diagram type: {diagram_type}")
                return False

        except Exception as e:
            self.logger.error(f"Error in _run_plantuml: {str(e)}")
            return False
