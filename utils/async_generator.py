import asyncio
from pathlib import Path
from typing import List, Dict, Optional
import aiofiles
import aiohttp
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
                self.logger.info(f"Successfully generated: {data_file.name}")
            else:
                self.logger.error(f"Failed to generate: {data_file.name}")

        except Exception as e:
            self.logger.error(f"Error processing {data_file.name}: {str(e)}")
            results[data_file.name] = False

        finally:
            progress.update(task_id, advance=1)

    def _run_plantuml(
        self, data_file: Path, output_dir: Path, diagram_type: str
    ) -> bool:
        """运行PlantUML生成单个图表（同步方法）"""
        try:
            # 确定输出文件名
            output_name = f"{data_file.stem}_{diagram_type}.svg"  # 使用.svg后缀
            output_path = output_dir / output_name

            # 根据图表类型选择生成器和调用方式
            if diagram_type == "wbs":
                # WBS生成器需要diagram_type参数
                generator = self.wbs_generator
                success = generator.generate_diagram(
                    data_file=str(data_file),
                    output_file=str(output_path),
                    diagram_type=diagram_type,
                )
            elif diagram_type == "sequences":
                # 序列图生成器不需要diagram_type参数
                generator = self.sequence_generator
                success = generator.generate_diagram(
                    data_file=str(data_file), output_file=str(output_path)
                )
            elif diagram_type == "activity":
                # 活动图生成器不需要diagram_type参数
                generator = self.activity_generator
                success = generator.generate_diagram(
                    data_file=str(data_file), output_file=str(output_path)
                )
            elif diagram_type == "mindmap":
                # 思维导图生成器不需要diagram_type参数
                generator = self.mindmap_generator
                success = generator.generate_diagram(
                    data_file=str(data_file), output_file=str(output_path)
                )
            else:
                self.logger.error(f"Unsupported diagram type: {diagram_type}")
                return False

            if success:
                self.logger.info(f"Successfully generated: {data_file.name}")
                return True
            else:
                self.logger.error(f"Failed to generate: {data_file.name}")
                return False

        except Exception as e:
            self.logger.error(f"Error in _run_plantuml: {str(e)}")
            return False
