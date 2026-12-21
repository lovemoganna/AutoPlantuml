import argparse
import sys
import webbrowser
from threading import Timer

if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

import uvicorn
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from web.server import create_app

console = Console()
app = create_app()


def main():
    parser = argparse.ArgumentParser(description="AutoPlant Studio — Architectural Archive & Precision Workbench")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址 (默认: 127.0.0.1)")
    parser.add_argument("--port", "-p", type=int, default=8000, help="监听端口 (默认: 8000)")
    parser.add_argument("--open", action="store_true", help="启动后自动打开默认浏览器")
    parser.add_argument("--reload", action="store_true", help="开启源码变更自动热重载 (开发模式)")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    mode_tag = "热重载开发模式 (--reload)" if args.reload else "常驻热 JVM (-pipe) 生产模式"
    banner = Panel(
        Text.from_markup(
            "[bold white]AutoPlant Studio · Folio V (v5.2)[/]  [dim]•  Architectural Diagram Archive & Precision Workbench[/]\n\n"
            f"🌐 本地访问地址 : [bold underline cyan]{url}[/]\n"
            "📁 源码存储区域 : [yellow]data/[/]   [dim](12 类 YAML 知识模型与 PUML 源码独立归档)[/]\n"
            "🖼️  图表输出区域 : [green]output/[/] [dim](100% 纯净双色校准 SVG 矢量图产物)[/]\n"
            f"⚡ 编译与运行态 : [dim]{mode_tag} · SHA-256 增量构建缓存 · 高清 PNG/SVG 交付[/]"
        ),
        box=box.ROUNDED,
        border_style="bright_black",
        padding=(1, 3),
    )
    console.print(banner)

    if args.open:
        Timer(1.0, lambda: webbrowser.open(url)).start()

    if args.reload:
        uvicorn.run("app:app", host=args.host, port=args.port, reload=True, log_level="info")
    else:
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
