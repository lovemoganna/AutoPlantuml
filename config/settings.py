from pathlib import Path

class Settings:
    def __init__(self):
        # 基础路径配置
        self.BASE_DIR = Path(__file__).parent.parent
        
        # PlantUML相关配置
        self.PLANTUML_JAR = self.BASE_DIR / "utils/src/plantuml.jar"
        self.ENCODING = "UTF-8"
        
        # 目录配置
        self.OUTPUT_DIR = self.BASE_DIR / "output"
        self.DATA_DIR = self.BASE_DIR / "data"
        self.TEMPLATES_DIR = self.BASE_DIR / "templates"
        self.TEMP_DIR = Path.home() / "AppData/Local/Temp"
        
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
            self.OUTPUT_DIR / "sequences_diagrams",
            self.OUTPUT_DIR / "activity_diagrams",
            self.OUTPUT_DIR / "wbs_diagrams"
        ]
        
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)