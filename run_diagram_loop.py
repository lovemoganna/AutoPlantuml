import os
import sys
import time
import argparse
from pathlib import Path
from typing import Optional
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box
from rich.text import Text

# Windows 编码自适应
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

from config.settings import Settings
from utils.logger import LogManager
from utils.diagram_loop_engine import DiagramLoopEngine
from utils.security_validator import SecurityValidator

console = Console()


def print_banner():
    banner = Panel(
        Text.from_markup(
            "[bold green]🔄 DiagramLoop System[/] • [bold cyan]PlantUML 通用知识表达复利系统[/]\n"
            "[dim italic]从一次性画图走向结构化知识资产持续复利[/]"
        ),
        box=box.DOUBLE,
        border_style="cyan",
        padding=(1, 2)
    )
    console.print(banner)


def run_diagram_loop_suite(models_dir: Path, output_dir: Path, puml_dir: Optional[Path] = None, verbose: bool = False):
    """运行 DiagramLoop 完整流水线（源码与图表严格分离）"""
    print_banner()
    
    settings = Settings()
    engine = DiagramLoopEngine(settings)
    target_puml_dir = puml_dir or (models_dir / "puml")
    
    model_files = sorted(list(models_dir.glob("*.yaml")) + list(models_dir.glob("*.json")))
    if not model_files:
        console.print(f"[bold red]❌ 未在 {models_dir} 中发现任何知识模型文件！[/]")
        return
        
    console.print(f"🔍 扫描到 [bold cyan]{len(model_files)}[/] 个结构化知识模型，开始执行建模验证与安全沙箱渲染...\n")

    start_time = time.time()
    results = []

    for model_file in model_files:
        try:
            res = engine.process_model_file(model_file, output_dir=output_dir, puml_dir=target_puml_dir, include_dual=True)
            results.append(res)
        except Exception as e:
            results.append({
                "id": model_file.stem,
                "title": model_file.stem,
                "type": "UNKNOWN",
                "theme": "-",
                "syntax_valid": False,
                "render_valid": False,
                "error": str(e)
            })

    elapsed = time.time() - start_time

    # 汇总报表
    table = Table(
        title="[bold yellow]📋 DiagramLoop 知识资产生成与验证审计清单[/]",
        box=box.ROUNDED,
        header_style="bold cyan",
        show_lines=True
    )
    table.add_column("#", justify="center", style="dim", width=4)
    table.add_column("模型编号 (ID)", style="bold white", width=26)
    table.add_column("图表形式", style="magenta", justify="center", width=10)
    table.add_column("选用主题", style="yellow", justify="center", width=12)
    table.add_column("安全/语法预检", justify="center", width=14)
    table.add_column("矢量渲染 (SVG)", justify="center", width=14)
    table.add_column("产物体积", justify="right", style="green", width=10)

    for idx, r in enumerate(results, 1):
        syntax_badge = "[bold green]PASS[/]" if r.get("syntax_valid") else "[bold red]FAIL[/]"
        render_badge = "[bold green]SUCCESS[/]" if r.get("render_valid", True) and not r.get("error") else "[bold red]FAIL[/]"
        table.add_row(
            str(idx),
            r.get("id", "-"),
            str(r.get("diagram_type", r.get("type", "-"))).upper(),
            str(r.get("theme", "-")),
            syntax_badge,
            render_badge,
            r.get("size", "-")
        )

    console.print()
    console.print(table)

    # 仅将渲染出的矢量图 (.svg) 同步至 output/all 汇总画板
    all_dir = settings.OUTPUT_DIR / "all"
    all_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    for svg_file in output_dir.glob("*.svg"):
        shutil.copy2(svg_file, all_dir / svg_file.name)

    success_count = sum(1 for r in results if r.get("render_valid") and not r.get("error"))
    total_count = len(results)

    console.print(
        Panel(
            Text.from_markup(
                f"✨ [bold green]DiagramLoop 交付验证达成[/]！通过率: [bold cyan]{success_count}/{total_count}[/] (耗时: [bold yellow]{elapsed:.2f}s[/])\n"
                f"📜 知识模型清单: [dim]{engine.manifest_file}[/]\n"
                f"💻 PUML源码目录: [underline yellow]{target_puml_dir.resolve()}[/]\n"
                f"🎨 SVG图表目录: [underline blue]{output_dir.resolve()}[/]\n"
                f"🖼️  汇总画板位置: [underline blue]{all_dir.resolve()}[/]"
            ),
            box=box.ROUNDED,
            border_style="green"
        )
    )


def test_security_interception():
    """测试安全限制拦截能力 (防网络 include、防路径穿越)"""
    console.print("\n[bold yellow]🛡️  正在运行安全沙箱边界与防逃逸测试...[/]")
    validator = SecurityValidator()

    # 测试用例 1: 外部网络 include 拦截
    bad_code_1 = """@startuml
!include http://malicious.site/evil.puml
start
:step;
stop
@enduml"""
    safe1, msg1 = validator.validate_puml_security(bad_code_1)
    assert not safe1, "未能拦截外部网络 include"
    console.print(f"  [green]✓[/] 外部网络协议注入测试: 成功拦截 -> [dim]{msg1}[/]")

    # 测试用例 2: 危险环境变量探测拦截
    bad_code_2 = """@startuml
!$secret = %getenv("DATABASE_PASSWORD")
title Secret is $secret
@enduml"""
    safe2, msg2 = validator.validate_puml_security(bad_code_2)
    assert not safe2, "未能拦截敏感环境变量探测"
    console.print(f"  [green]✓[/] 敏感环境指令拦截测试: 成功拦截 -> [dim]{msg2}[/]")

    console.print("  [bold green]✅ 安全沙箱测试用例全部通过！[/]\n")


def main():
    parser = argparse.ArgumentParser(description="DiagramLoop Knowledge Engine")
    parser.add_argument("--models-dir", "-m", default="data/models", help="结构化知识模型目录")
    parser.add_argument("--puml-dir", "-p", default="data/models/puml", help="编译生成的 PlantUML 源码存储目录")
    parser.add_argument("--output-dir", "-o", default="output/models", help="渲染生成的 SVG 图表存储目录")
    parser.add_argument("--test-security", action="store_true", help="运行安全沙箱防御测试")
    args = parser.parse_args()

    if args.test_security:
        test_security_interception()

    models_dir = Path(args.models_dir)
    puml_dir = Path(args.puml_dir)
    output_dir = Path(args.output_dir)
    run_diagram_loop_suite(models_dir, output_dir, puml_dir=puml_dir)


if __name__ == "__main__":
    main()
