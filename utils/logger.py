import sys
import logging
from pathlib import Path
from typing import Optional
from rich.logging import RichHandler
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn

if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

class LogManager:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance
    
    def _initialize(self):
        """初始化日志管理器"""
        log_dir = Path("logs")
        log_dir.mkdir(exist_ok=True)
        
        self.console = Console()
        
        # 根日志配置：文件记录详细 DEBUG，控制台呈现清爽 INFO
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.DEBUG)
        
        # 清理已有 handlers 避免重复
        root_logger.handlers.clear()
        
        console_handler = RichHandler(
            console=self.console,
            show_time=False,
            show_path=False,
            rich_tracebacks=True,
            markup=True
        )
        console_handler.setLevel(logging.INFO)
        
        file_handler = logging.FileHandler(log_dir / "plantuml.log", encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        file_handler.setFormatter(file_formatter)
        
        root_logger.addHandler(console_handler)
        root_logger.addHandler(file_handler)
        
        self.logger = logging.getLogger("plantuml")
        
    def get_progress(self) -> Progress:
        """获取美化进度条实例"""
        return Progress(
            SpinnerColumn("dots", style="cyan"),
            TextColumn("[bold cyan]{task.description}"),
            BarColumn(bar_width=25, style="grey37", complete_style="bold green", finished_style="green"),
            TextColumn("[bold green]{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            console=self.console,
            transient=True
        )
    
    def info(self, msg: str, *args, **kwargs):
        self.logger.info(msg, *args, **kwargs)
        
    def error(self, msg: str, *args, **kwargs):
        self.logger.error(msg, *args, **kwargs)
        
    def warning(self, msg: str, *args, **kwargs):
        self.logger.warning(msg, *args, **kwargs)
        
    def debug(self, msg: str, *args, **kwargs):
        self.logger.debug(msg, *args, **kwargs)
