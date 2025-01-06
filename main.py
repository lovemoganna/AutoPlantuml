import asyncio
import os
import sys
import argparse
from pathlib import Path
from typing import List, Optional
from utils.logger import LogManager
from utils.async_generator import AsyncDiagramGenerator
from utils.plantuml_generator import PlantUMLGenerator
from utils.yaml_to_json import CivilizationData, TreeFormatter, Config
from utils.json_renderer import JsonRenderer
from config.settings import Settings


def check_file_exists(file_path: Path, description: str) -> None:
    """检查文件是否存在并可访问"""
    if not file_path.exists():
        raise FileNotFoundError(f"{description} not found at {file_path}")
    if not os.access(file_path, os.R_OK):
        raise PermissionError(f"Cannot read {description} at {file_path}")


def process_puml_files(settings: Settings, diagram_type: Optional[str] = None):
    """处理指定类型的PUML文件，转换为JSONL格式
    
    Args:
        settings: 配置对象
        diagram_type: 图表类型，可选值：wbs, sequences, activity, mindmap。如果为None则处理所有类型
    """
    logger = LogManager()
    from utils.puml_to_jsonl import process_directory

    logger.info("\n=== Converting PUML Files to JSONL ===")
    
    # 如果指定了图表类型，只处理该类型
    if diagram_type and diagram_type != 'all':
        source_dir = settings.DATA_DIR / diagram_type
        if source_dir.exists():
            logger.info(f"\n📁 Processing {diagram_type.upper()} directory...")
            logger.info(f"Source directory: {source_dir}")
            result = process_directory(str(source_dir), str(source_dir), should_convert_formats=(diagram_type == 'wbs'))
            if not result:
                logger.error(f"Failed to process {diagram_type} files")
            logger.info(f"✓ Completed {diagram_type.upper()} conversion")
    else:
        # 处理所有类型
        for d_type in ['wbs', 'sequences', 'activity', 'mindmap']:
            source_dir = settings.DATA_DIR / d_type
            if source_dir.exists():
                logger.info(f"\n📁 Processing {d_type.upper()} directory...")
                process_directory(str(source_dir), str(source_dir), should_convert_formats=(d_type == 'wbs'))
                logger.info(f"✓ Completed {d_type.upper()} conversion")


async def generate_diagrams(settings: Settings, diagram_type: str):
    """生成指定类型的图表
    
    Args:
        settings: 配置对象
        diagram_type: 图表类型 (wbs, sequences, activity, mindmap, json)
    """
    logger = LogManager()
    generator = AsyncDiagramGenerator()

    try:
        # 首先处理PUML文件
        process_puml_files(settings, diagram_type)

        if diagram_type == 'json':
            process_json_files(settings)
            return

        # 创建输出目录
        if diagram_type == 'all':
            # 如果是生成所有类型，则为每种类型创建子目录
            output_dir = settings.OUTPUT_DIR
            for d_type in ['wbs', 'sequences', 'activity', 'mindmap']:
                (settings.OUTPUT_DIR / f"{d_type}_diagrams").mkdir(parents=True, exist_ok=True)
        else:
            # 只为当前类型创建输出目录
            output_dir = settings.OUTPUT_DIR / f"{diagram_type}_diagrams"
            # 确保其他目录不存在
            for d_type in ['wbs', 'sequences', 'activity', 'mindmap']:
                if d_type != diagram_type:
                    other_dir = settings.OUTPUT_DIR / f"{d_type}_diagrams"
                    if other_dir.exists():
                        import shutil
                        shutil.rmtree(other_dir)
            # 创建当前类型的目录
            output_dir.mkdir(parents=True, exist_ok=True)

        # 查找对应类型的JSONL文件
        data_files = list(settings.DATA_DIR.glob(f"{diagram_type}/*.jsonl"))
        if not data_files:
            logger.warning(f"No JSONL files found in {diagram_type} directory")
            return

        # 生成图表
        logger.info(f"\n🎨 Generating {diagram_type} diagrams...")
        results = await generator.generate_diagrams(
            data_files=data_files,
            output_dir=output_dir,
            diagram_type=diagram_type,
        )

        # 打印结果报告
        success_count = sum(1 for success in results.values() if success)
        total_count = len(results)
        success_rate = (success_count / total_count * 100) if total_count > 0 else 0

        status_icon = "✅" if success_count == total_count else "⚠️"
        logger.info(
            f"\n=== Generation Report for {diagram_type.upper()} ===\n"
            f"{status_icon} Success: {success_count}/{total_count} "
            f"({success_rate:.1f}%)"
        )

        if failed_files := [f for f, s in results.items() if not s]:
            logger.warning(f"\n❌ Failed files:")
            for file in failed_files:
                logger.error(f"  • {file}")

    except Exception as e:
        logger.error(f"\n❌ Error generating {diagram_type} diagrams: {str(e)}", exc_info=True)
        raise


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(description='Generate PlantUML diagrams')
    parser.add_argument('--type', '-t', choices=['wbs', 'sequences', 'activity', 'mindmap', 'json', 'all'],
                      help='Type of diagram to generate', required=True)
    parser.add_argument('--data-dir', '-d', default='data',
                      help='Directory containing source data files (default: data)')
    parser.add_argument('--output-dir', '-o', default='output',
                      help='Directory for output files (default: output)')
    return parser.parse_args()


async def main():
    args = parse_args()
    
    # 更新设置
    settings = Settings()
    settings.DATA_DIR = Path(args.data_dir)
    settings.OUTPUT_DIR = Path(args.output_dir)
    
    logger = LogManager()
    
    try:
        logger.info(f"\n=== Starting {args.type.upper()} Generation Process ===")
        
        # 确保输出目录存在
        settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        
        if args.type == 'all':
            # 生成所有类型的图表
            for d_type in ['wbs', 'sequences', 'activity', 'mindmap', 'json']:
                await generate_diagrams(settings, d_type)
        else:
            # 只生成指定类型的图表
            await generate_diagrams(settings, args.type)
            
        logger.info("\n=== Process Complete ===")

    except Exception as e:
        logger.error(f"\n❌ Critical error in main process: {str(e)}", exc_info=True)
        raise


def process_json_files(settings: Settings):
    """处理 JSON 文件的转换并生成 SVG 图
    
    Args:
        settings: 配置对象
    """
    logger = LogManager()
    
    logger.info("\n📁 Processing JSON directory...")
    source_dir = settings.DATA_DIR / "json"
    output_dir = settings.OUTPUT_DIR / "json"
    logger.info(f"Source directory: {source_dir}")
    logger.info(f"Output directory: {output_dir}")
    
    # 确保输出目录存在
    output_dir.mkdir(parents=True, exist_ok=True)
    
    if not source_dir.exists():
        logger.warning(f"JSON directory not found at {source_dir}")
        return
        
    # 查找 yaml 文件
    yaml_files = list(source_dir.glob("*.yaml"))
    if not yaml_files:
        logger.warning(f"⚠️ 在 {source_dir} 中未找到.yaml文件")
        return
        
    try:
        # 初始化 JSON 渲染器
        renderer = JsonRenderer()
        
        for yaml_file in yaml_files:
            # 创建对应的 JSON 文件名
            json_file = source_dir / f"{yaml_file.stem}.json"
            json_no_braces_file = source_dir / f"{yaml_file.stem}_no_braces.json"
            
            # 加载并转换数据
            config = Config()
            civ_data = CivilizationData(str(yaml_file))
            formatter = TreeFormatter(config)
            
            # 保存 JSON 文件
            formatter.save_to_file(civ_data.civilization_tree, json_file)
            logger.info(f"✓ 已生成 JSON 文件: {json_file}")
            logger.info(f"✓ 已生成无花括号版本: {json_no_braces_file}")
            
            # 生成两种不同样式的 SVG 图
            simple_svg = renderer.create_simple_json_diagram(json_file, output_dir)
            if simple_svg:
                logger.info(f"✓ 已生成简单样式 SVG 图: {simple_svg}")
            
            complex_svg = renderer.create_complex_json_diagram(json_file, output_dir)
            if complex_svg:
                logger.info(f"✓ 已生成复杂样式 SVG 图: {complex_svg}")
            
    except Exception as e:
        logger.error(f"Failed to process json files", exc_info=True)
        raise
    
    logger.info("✓ Completed JSON conversion and SVG generation")


if __name__ == "__main__":
    asyncio.run(main())
