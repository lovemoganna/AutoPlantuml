import yaml
import json
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime
import os
from pathlib import Path
from dataclasses import dataclass
from functools import wraps
from collections import OrderedDict

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def error_handler(func):
    """错误处理装饰器"""

    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            logger.error(f"执行 {func.__name__} 时发生错误: {str(e)}")
            raise

    return wrapper


@dataclass
class Config:
    """配置类"""

    indent_size: int = 4
    backup_dir: str = "backups"
    encoding: str = "utf-8"
    max_backups: int = 5


class ConfigLoader:
    @staticmethod
    @error_handler
    def load_yaml(file_path: str) -> Dict[str, Any]:
        """加载YAML配置文件"""
        if not Path(file_path).exists():
            raise FileNotFoundError(f"配置文 {file_path} 不存在")

        with open(file_path, "r", encoding=Config.encoding) as f:
            data = yaml.safe_load(f)
            if not isinstance(data, dict):
                raise ValueError("YAML文件必须包含字典结构")
            return data


class CivilizationData:
    def __init__(self, config_path: str):
        self.config_path = Path(config_path)
        self.civilization_tree = self._load_data()

    @error_handler
    def _load_data(self) -> Dict[str, Any]:
        """从YAML文件加载文明树数据"""
        return ConfigLoader.load_yaml(str(self.config_path))

    def reload_data(self) -> None:
        """重新加载数据"""
        logger.info("重新加载文明树数据")
        self.civilization_tree = self._load_data()


class DataValidator:
    @staticmethod
    def validate_tree_structure(data: Dict[str, Any]) -> bool:
        """验证树结构的有效性"""
        if not isinstance(data, dict):
            return False

        def validate_node(node: Any) -> bool:
            if isinstance(node, dict):
                # 处理包含"定义"、"类目"、"举例"等特殊节点的情况
                special_keys = {"定义", "类目", "举例"}
                if any(key in node for key in special_keys):
                    # 允许这些特殊键的值是字符串或列表
                    return all(
                        isinstance(value, (str, list))
                        for key, value in node.items()
                        if key in special_keys
                    )
                # 对于其他字典节点，递归验证
                return all(validate_node(value) for value in node.values())
            elif isinstance(node, (str, list)):
                # 允许节点值为字符串或列表
                return True
            return True

        return validate_node(data)


class TreeFormatter:
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config()

    @error_handler
    def format_json(
        self, data: Dict[str, Any], compact_arrays: bool = True, sort_keys: bool = False
    ) -> str:
        """格式化 JSON 数据"""
        if not data:
            raise ValueError("数据不能为空")

        def clean_data(obj):
            if isinstance(obj, dict):
                return {k: clean_data(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [item for item in obj if item is not None and item != ""]
            return obj

        cleaned_data = clean_data(data)
        return json.dumps(
            cleaned_data,
            ensure_ascii=False,
            indent=self.config.indent_size,
            sort_keys=sort_keys,
        )

    def format_json_without_braces(
        self, data: Dict[str, Any], sort_keys: bool = False
    ) -> str:
        """格式化 JSON 数据并移除外层花括号，保持正确的缩进结构"""
        json_str = self.format_json(data, True, sort_keys)
        lines = json_str.splitlines()
        
        if len(lines) <= 2:  # 处理内容过短的情况
            return ""
            
        # 获取内容行（去掉首尾的花括号）
        content_lines = lines[1:-1]
        
        # 计算需要减少的缩进量（第一个非空行的缩进）
        indent_to_remove = 0
        for line in content_lines:
            if line.strip():
                indent_to_remove = len(line) - len(line.lstrip())
                break
                
        # 减少每行的缩进
        formatted_lines = []
        for line in content_lines:
            if line.strip():  # 非空行
                # 确保我们不会在一行的开头之前删除空格
                spaces_to_remove = min(indent_to_remove, len(line) - len(line.lstrip()))
                formatted_lines.append(line[spaces_to_remove:])
            else:  # 空行
                formatted_lines.append(line)
                
        return "\n".join(formatted_lines)

    @error_handler
    def save_to_file(
        self,
        data: Dict[str, Any],
        filename: Path,
        compact_arrays: bool = True,
        sort_keys: bool = False,
    ) -> None:
        """将格式化后的数据保存到文件"""
        formatted_data = self.format_json(data, compact_arrays, sort_keys)
        self._save_with_backup(filename, formatted_data)

        # 保存无花括号版本
        no_braces_filename = (
            filename.parent / f"{filename.stem}_no_braces{filename.suffix}"
        )
        no_braces_data = self.format_json_without_braces(data, sort_keys)
        self._save_with_backup(no_braces_filename, no_braces_data)

    def _save_with_backup(self, filename: Path, content: str) -> None:
        """保存文件并创建备份（自动按 max_backups 轮转清理历史快照）"""
        backup_dir = Path(self.config.backup_dir)
        backup_dir.mkdir(exist_ok=True)

        if filename.exists():
            backup_name = f"{filename.stem}.bak.{datetime.now().strftime('%Y%m%d_%H%M%S')}{filename.suffix}"
            backup_path = backup_dir / backup_name
            if backup_path.exists():
                backup_path.unlink()
            filename.rename(backup_path)
            logger.info(f"创建备份文件: {backup_path}")
            if self.config.max_backups > 0:
                existing_backups = sorted(
                    backup_dir.glob(f"{filename.stem}.bak.*{filename.suffix}"),
                    key=lambda p: p.stat().st_mtime,
                )
                for stale in existing_backups[: max(0, len(existing_backups) - self.config.max_backups)]:
                    try:
                        stale.unlink()
                    except OSError:
                        pass

        with open(filename, "w", encoding=self.config.encoding) as f:
            f.write(content)
        logger.info(f"保存文件: {filename}")


class CivilizationAnalyzer:
    def __init__(self, data: Dict[str, Any]):
        if not DataValidator.validate_tree_structure(data):
            raise ValueError("无效的文明树结构")
        self.data = data

    def get_tree_depth(self) -> Dict[str, int]:
        """获取树的深度信息"""
        depths: Dict[str, int] = {}

        def calculate_depth(
            data: Dict[str, Any], path: str = "", current_depth: int = 1
        ) -> None:
            depths[path or "root"] = current_depth
            for key, value in data.items():
                current_path = f"{path}/{key}" if path else key
                if isinstance(value, dict):
                    depths[current_path] = current_depth  # 记录当前节点的深度
                    if "定义" not in value:  # 不计算定义节点的深度
                        calculate_depth(value, current_path, current_depth + 1)

        calculate_depth(self.data)
        return depths

    def count_civilizations(self) -> Dict[str, int]:
        """统计各层级文明数量"""
        stats: Dict[str, int] = {}
        depths = self.get_tree_depth()  # 获取正确的深度信息
        self._count_recursive(self.data, "", stats, depths)
        return stats

    def _count_recursive(
        self,
        data: Dict[str, Any],
        path: str,
        stats: Dict[str, int],
        depths: Dict[str, int],
    ) -> None:
        for key, value in data.items():
            current_path = f"{path}/{key}" if path else key
            if isinstance(value, dict):
                if "定义" in value:
                    definition = value["定义"]
                    if isinstance(definition, list):
                        stats[current_path] = len(definition)
                    elif isinstance(definition, dict):
                        first_key = next(iter(definition))
                        stats[current_path] = len(definition[first_key])
                    else:
                        # 如果定义是字符串，计数为1
                        stats[current_path] = 1
                else:
                    stats[current_path] = len(value)
                    self._count_recursive(value, current_path, stats, depths)

    def get_definition_details(self) -> Dict[str, List[Any]]:
        """获取所有定义节点的详细信息"""
        details: Dict[str, List[Any]] = {}
        depths = self.get_tree_depth()  # 获取正确的深度信息

        def collect_definitions(data: Dict[str, Any], path: str = "") -> None:
            for key, value in data.items():
                current_path = f"{path}/{key}" if path else key
                if isinstance(value, dict):
                    if "定义" in value:
                        definition = value["定义"]
                        if isinstance(definition, list):
                            details[current_path] = definition
                        elif isinstance(definition, dict):
                            first_key = next(iter(definition))
                            details[current_path] = definition[first_key]
                        else:
                            # 如果定义是字符串，将其转换为单元素列表
                            details[current_path] = [definition]
                    else:
                        collect_definitions(value, current_path)

        collect_definitions(self.data)
        return details


@error_handler
def main() -> None:
    config = Config()
    civ_data = CivilizationData("civilization_tree.yaml")
    formatter = TreeFormatter(config)
    analyzer = CivilizationAnalyzer(civ_data.civilization_tree)

    # 分析数据
    depths = analyzer.get_tree_depth()
    stats = analyzer.count_civilizations()
    definitions = analyzer.get_definition_details()

    # 打印深度信息
    logger.info("树结构深度信息:")
    max_depth = max(depths.values())
    logger.info(f"最大深度: {max_depth} 级")
    for path, depth in depths.items():
        if path != "root":  # 不显示根节点
            logger.info(f"{path}: 第 {depth} 级")

    # 打印统计信息
    logger.info("\n子树层级统计:")
    # 按深度分组统计信息
    depth_stats = {}
    for path, count in stats.items():
        depth = depths.get(path, 1)  # 使用正确的深度信息
        if depth not in depth_stats:
            depth_stats[depth] = []
        depth_stats[depth].append((path, count))

    # 按深度顺序输出
    for depth in sorted(depth_stats.keys()):
        for path, count in depth_stats[depth]:
            logger.info(f"(第 {depth} 级) - {path}: {count}项")

    # 打印定义节点详情
    logger.info("\n定义节点详情:")
    # 按深度分组定义信息
    depth_definitions = {}
    for path, values in definitions.items():
        depth = depths.get(path, 1)  # 使用正确的深度信息
        if depth not in depth_definitions:
            depth_definitions[depth] = []
        depth_definitions[depth].append((path, values))

    # 按深度顺序输出
    for depth in sorted(depth_definitions.keys()):
        for path, values in depth_definitions[depth]:
            logger.info(f"(第 {depth} 级) - {path}: {values}")

    # 保存到文件
    output_file = Path("civilization_tree.json")
    formatter.save_to_file(civ_data.civilization_tree, output_file, sort_keys=False)


if __name__ == "__main__":
    main()
