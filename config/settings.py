import tempfile
from pathlib import Path

class Settings:
    def __init__(self):
        # 基础路径配置
        self.BASE_DIR = Path(__file__).parent.parent
        
        # PlantUML相关配置
        self.PLANTUML_JAR = self.BASE_DIR / "utils/src/plantuml.jar"
        self.ENCODING = "UTF-8"
        
        # 目录配置（严格分离：data 存模型与源码，output 仅存渲染图表）
        self.OUTPUT_DIR = self.BASE_DIR / "output"
        self.DATA_DIR = self.BASE_DIR / "data"
        self.TEMPLATES_DIR = self.BASE_DIR / "templates"
        self.TEMP_DIR = Path(tempfile.gettempdir())
        
        # 知识模型专属源码与图表分离路径
        self.MODELS_DATA_DIR = self.DATA_DIR / "models"
        self.MODELS_PUML_DIR = self.MODELS_DATA_DIR / "puml"
        self.MODELS_OUTPUT_DIR = self.OUTPUT_DIR / "models"
        
        # 文件配置
        self.STYLE_FILE = self.TEMPLATES_DIR / "style.puml"
        
        # 确保必要目录存在
        self._ensure_directories()
    
    def _ensure_directories(self):
        """确保所有必要的目录存在"""
        directories = [
            self.OUTPUT_DIR,
            self.DATA_DIR,
            self.TEMPLATES_DIR,
            self.MODELS_DATA_DIR,
            self.MODELS_PUML_DIR,
            self.OUTPUT_DIR / "all",
            self.OUTPUT_DIR / "sequences_diagrams",
            self.OUTPUT_DIR / "activity_diagrams",
            self.OUTPUT_DIR / "wbs_diagrams",
            self.OUTPUT_DIR / "mindmap_diagrams",
            self.OUTPUT_DIR / "json",
            self.MODELS_OUTPUT_DIR,
        ]
        
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)
