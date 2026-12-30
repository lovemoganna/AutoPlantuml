import asyncio
import os
import sys
import time
import argparse
from pathlib import Path
from typing import List, Optional, Dict, Any

# Windows 终端 UTF-8 兼容支持
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box
from rich.text import Text

from utils.logger import LogManager
from utils.async_generator import AsyncDiagramGenerator
from utils.yaml_to_json import CivilizationData, TreeFormatter, Config
from utils.json_renderer import JsonRenderer
from config.settings import Settings

console = Console()


def display_banner(settings: Settings, diagram_type: str):
    """展示优雅的终端启动面板"""
    banner_text = Text()
    banner_text.append("🌱 AutoPlant Diagram Studio\n", style="bold green")
    banner_text.append("Intelligent PlantUML Generator & Feature Engineering", style="italic cyan")

    panel = Panel(
        banner_text,
        title="[bold yellow]✨ Visual Architecture Engine[/]",
        subtitle="[dim]Powered by AI Coding[/]",
        border_style="bright_blue",
        box=box.DOUBLE,
        padding=(1, 3)
    )
    console.print(panel)

    info_table = Table.grid(padding=(0, 2))
    info_table.add_column(style="bold cyan", justify="right")
    info_table.add_column(style="white")
    
    info_table.add_row("🎯 运行模式 :", f"[bold magenta]{diagram_type.upper()}[/]")
    info_table.add_row("📁 源码与模型目录 :", f"[yellow]{settings.DATA_DIR}[/]")
    info_table.add_row("🖼️  图表输出目录 :", f"[green]{settings.OUTPUT_DIR}[/]")
    info_table.add_row("⚙️  系统环境 :", f"Python {sys.version.split()[0]} • Java 24 • PlantUML v1.2024.7")
    
    console.print(Panel(info_table, border_style="dim blue", box=box.ROUNDED))
    console.print()


def process_puml_files(settings: Settings, diagram_type: Optional[str] = None, verbose: bool = False):
    """处理指定类型的PUML文件，转换为JSONL格式"""
    logger = LogManager()
    from utils.puml_to_jsonl import process_directory

    if diagram_type == 'json':
        return

    logger.info(f"[bold cyan]🔍 正在解析 {diagram_type.upper() if diagram_type else 'PUML'} 数据文件...[/]")
    
    if diagram_type and diagram_type != 'all':
        source_dir = settings.DATA_DIR / diagram_type
        if source_dir.exists():
            process_directory(
                str(source_dir), 
                str(source_dir), 
                should_convert_formats=(diagram_type == 'wbs'),
                verbose=verbose
            )
    else:
        for d_type in ['wbs', 'sequences', 'activity', 'mindmap']:
            source_dir = settings.DATA_DIR / d_type
            if source_dir.exists():
                process_directory(
                    str(source_dir), 
                    str(source_dir), 
                    should_convert_formats=(d_type == 'wbs'),
                    verbose=verbose
                )


def collect_diagrams(settings: Settings, source_dir: Optional[Path] = None):
    """将生成的矢量图表 (.svg) 汇总到 output/all 目录（严格仅同步图片，绝不混入源码）"""
    import os
    import shutil
    import threading
    import time

    all_dir = settings.OUTPUT_DIR / "all"
    all_dir.mkdir(parents=True, exist_ok=True)

    dirs_to_scan = [source_dir] if source_dir else [
        d for d in settings.OUTPUT_DIR.iterdir() if d.is_dir() and d != all_dir
    ]

    for d in dirs_to_scan:
        if d and d.exists() and d.is_dir():
            for file_path in d.glob("*.svg"):
                dst = all_dir / file_path.name
                tmp = dst.with_name(f".{dst.name}.tmp.{os.getpid()}.{threading.get_ident()}")
                try:
                    shutil.copy2(file_path, tmp)
                    for attempt in range(4):
                        try:
                            os.replace(str(tmp), str(dst))
                            break
                        except OSError:
                            if attempt == 3:
                                raise
                            time.sleep(0.05 * (attempt + 1))
                finally:
                    if tmp.exists():
                        try:
                            tmp.unlink()
                        except OSError:
                            pass


async def process_diagram_loop_models(settings: Settings, artifacts_list: List[Dict[str, Any]]):
    """处理 DiagramLoop 知识资产模型（源码存入 data/models/puml，图表存入 output/models）"""
    from utils.diagram_loop_engine import DiagramLoopEngine
    engine = DiagramLoopEngine(settings)
    models_dir = settings.DATA_DIR / "models"
    puml_dir = models_dir / "puml"
    output_dir = settings.OUTPUT_DIR / "models"
    puml_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    if not models_dir.exists():
        return
        
    model_files = sorted(
        list(models_dir.glob("*.yaml"))
        + list(models_dir.glob("*.yml"))
        + list(models_dir.glob("*.json"))
        + list(models_dir.glob("*.puml"))
    )
    for mf in model_files:
        try:
            res = engine.process_model_file(mf, output_dir=output_dir, puml_dir=puml_dir, include_dual=True)
            svg_file = output_dir / f"{res['id']}.svg"
            artifacts_list.append({
                "type": f"KM/{res.get('diagram_type', 'KM').upper()}",
                "name": svg_file.name,
                "path": str(svg_file),
                "size": res.get("size", "-"),
                "status": f"[bold green]✅ 成功 ({res.get('theme')})[/]"
            })
        except Exception as e:
            artifacts_list.append({
                "type": "KM",
                "name": mf.stem,
                "path": "-",
                "size": "-",
                "status": f"[bold red]❌ 失败[/]"
            })
            
    collect_diagrams(settings, output_dir)


async def generate_diagrams(settings: Settings, diagram_type: str, artifacts_list: List[Dict[str, Any]], verbose: bool = False):
    """生成指定类型的图表"""
    logger = LogManager()
    generator = AsyncDiagramGenerator()

    try:
        if diagram_type in ['diagramloop', 'models']:
            await process_diagram_loop_models(settings, artifacts_list)
            return

        if diagram_type == 'json':
            process_json_files(settings, artifacts_list)
            collect_diagrams(settings, settings.OUTPUT_DIR / "json")
            return

        # 首先尝试预处理PUML数据文件（供 JSONL / Excel 派生索引使用，不阻断直接矢量渲染）
        try:
            process_puml_files(settings, diagram_type, verbose=verbose)
        except Exception as parse_exc:
            logger.warning(f"⚠️ JSONL 派生索引跳过部分非标语法 ({diagram_type}): {parse_exc}")

        # 确保输出目录存在
        output_dir = settings.OUTPUT_DIR / f"{diagram_type}_diagrams"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 优先以原生 .puml 源文件为权威输入（无 .puml 时回退 .jsonl）
        data_files = sorted(settings.DATA_DIR.glob(f"{diagram_type}/*.puml"))
        if not data_files:
            data_files = sorted(settings.DATA_DIR.glob(f"{diagram_type}/*.jsonl"))
        if not data_files:
            logger.warning(f"⚠️ 在 {diagram_type} 目录中未找到数据文件")
            return

        # 渲染图表
        results = await generator.generate_diagrams(
            data_files=data_files,
            output_dir=output_dir,
            diagram_type=diagram_type,
        )

        # 同步生成的文件到 all 汇总目录
        collect_diagrams(settings, output_dir)

        # 记录生成统计
        for data_file in data_files:
            svg_name = f"{data_file.stem}_{diagram_type}.svg"
            svg_path = output_dir / svg_name
            is_success = results.get(data_file.name, False)
            size_str = f"{svg_path.stat().st_size / 1024:.1f} KB" if is_success and svg_path.exists() else "-"
            
            artifacts_list.append({
                "type": diagram_type.upper(),
                "name": svg_name,
                "path": str(svg_path),
                "size": size_str,
                "status": "[bold green]✅ 成功[/]" if is_success else "[bold red]❌ 失败[/]"
            })

    except Exception as e:
        logger.error(f"❌ 生成 {diagram_type} 图表时出现异常: {str(e)}", exc_info=verbose)
        raise


def process_json_files(settings: Settings, artifacts_list: List[Dict[str, Any]]):
    """处理 JSON 文件的转换并生成 SVG 图"""
    logger = LogManager()
    
    source_dir = settings.DATA_DIR / "json"
    output_dir = settings.OUTPUT_DIR / "json"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    if not source_dir.exists():
        logger.warning(f"⚠️ 未找到 JSON 数据目录: {source_dir}")
        return
        
    yaml_files = list(source_dir.glob("*.yaml"))
    if not yaml_files:
        logger.warning(f"⚠️ 在 {source_dir} 中未找到 .yaml 数据文件")
        return
        
    try:
        renderer = JsonRenderer()
        logger.info("[bold cyan]🎨 正在解析并渲染 JSON 结构图表...[/]")
        
        for yaml_file in yaml_files:
            json_file = source_dir / f"{yaml_file.stem}.json"
            json_no_braces_file = source_dir / f"{yaml_file.stem}_no_braces.json"
            
            config = Config()
            civ_data = CivilizationData(str(yaml_file))
            formatter = TreeFormatter(config)
            
            formatter.save_to_file(civ_data.civilization_tree, json_file)
            logger.info(f"  [green]✓[/] YAML ➔ JSON : [dim]{yaml_file.name}[/] ➔ [cyan]{json_file.name}[/]")
            
            # 生成简单样式 SVG（PUML 源码存入 source_dir，SVG 图表存入 output_dir）
            simple_svg = renderer.create_simple_json_diagram(json_file, output_dir, puml_dir=source_dir)
            if simple_svg and simple_svg.exists():
                artifacts_list.append({
                    "type": "JSON",
                    "name": simple_svg.name,
                    "path": str(simple_svg),
                    "size": f"{simple_svg.stat().st_size / 1024:.1f} KB",
                    "status": "[bold green]✅ 成功 (简单)[/]"
                })
            
            # 生成复杂样式 SVG（PUML 源码存入 source_dir，SVG 图表存入 output_dir）
            complex_svg = renderer.create_complex_json_diagram(json_file, output_dir, puml_dir=source_dir)
            if complex_svg and complex_svg.exists():
                artifacts_list.append({
                    "type": "JSON",
                    "name": complex_svg.name,
                    "path": str(complex_svg),
                    "size": f"{complex_svg.stat().st_size / 1024:.1f} KB",
                    "status": "[bold green]✅ 成功 (高级)[/]"
                })
            
    except Exception as e:
        logger.error(f"❌ 处理 JSON 文件转换失败: {str(e)}")
        raise


def print_summary_table(
    artifacts_list: List[Dict[str, Any]],
    elapsed_time: float,
    output_dir: Path,
    data_dir: Optional[Path] = None,
):
    """打印优雅的图表生成汇总报表"""
    table = Table(
        title="[bold yellow]📊 AutoPlant 图表生成报告[/]",
        box=box.ROUNDED,
        header_style="bold cyan",
        show_lines=True
    )
    
    table.add_column("#", style="dim", justify="center", width=4)
    table.add_column("图表分类", style="bold magenta", width=12)
    table.add_column("产物文件 (SVG)", style="bold white")
    table.add_column("文件大小", style="green", justify="right", width=12)
    table.add_column("执行状态", justify="center", width=14)
    
    for idx, item in enumerate(artifacts_list, start=1):
        table.add_row(
            str(idx),
            item["type"],
            item["name"],
            item["size"],
            item["status"]
        )
        
    console.print()
    console.print(table)
    
    success_count = sum(1 for item in artifacts_list if "成功" in item["status"])
    total_count = len(artifacts_list)
    
    source_root = (data_dir or Path("data")).resolve()
    summary_panel = Panel(
        Text.from_markup(
            f"🎉 [bold green]全流程执行完毕[/]！成功生成 [bold cyan]{success_count}/{total_count}[/] 个图表产物，总耗时 [bold yellow]{elapsed_time:.2f}s[/]\n"
            f"📝 源码存储位置: [bold underline yellow]{source_root}[/]\n"
            f"🖼️  图表汇总画板: [bold underline blue]{(output_dir / 'all').resolve()}[/]"
        ),
        box=box.ROUNDED,
        border_style="green"
    )
    console.print(summary_panel)


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description='🌱 AutoPlant - Intelligent PlantUML Diagram Engine',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--type', '-t', choices=['wbs', 'sequences', 'activity', 'mindmap', 'json', 'models', 'diagramloop', 'all'],
                      help='生成指定图表类型 (wbs, sequences, activity, mindmap, json, models, diagramloop, all)', required=True)
    parser.add_argument('--data-dir', '-d', default='data',
                      help='源数据所在目录 (默认: data)')
    parser.add_argument('--output-dir', '-o', default='output',
                      help='图表输出目标目录 (默认: output)')
    parser.add_argument('--verbose', '-v', action='store_true',
                      help='显示详细调试日志与中间语法')
    return parser.parse_args()


async def main():
    start_time = time.time()
    args = parse_args()
    
    settings = Settings()
    settings.DATA_DIR = Path(args.data_dir)
    settings.OUTPUT_DIR = Path(args.output_dir)
    
    LogManager()
    display_banner(settings, args.type)
    
    artifacts_list: List[Dict[str, Any]] = []
    
    try:
        settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        
        if args.type == 'all':
            diagram_types = ['wbs', 'sequences', 'activity', 'mindmap', 'json', 'models']
            for d_type in diagram_types:
                await generate_diagrams(settings, d_type, artifacts_list, verbose=args.verbose)
        else:
            await generate_diagrams(settings, args.type, artifacts_list, verbose=args.verbose)
            
        elapsed_time = time.time() - start_time
        print_summary_table(artifacts_list, elapsed_time, settings.OUTPUT_DIR, settings.DATA_DIR)

    except Exception as e:
        console.print(f"\n[bold red]❌ 运行出现严重错误:[/] {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
