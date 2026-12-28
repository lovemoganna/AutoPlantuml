import os
import re
import subprocess
from pathlib import Path
from typing import Tuple, Optional, List

class SecurityError(Exception):
    """安全限制违规异常"""
    pass


class SecurityValidator:
    """DiagramLoop 安全沙箱与语法校验器"""
    
    FORBIDDEN_PROTOCOLS = [
        re.compile(r"!(?:include(?:url|sub|_many|_once)?|import)\s+[\"']?(?:https?|ftp|file)://", re.IGNORECASE),
        re.compile(r"<\s*script", re.IGNORECASE),
        re.compile(r"%(?:getenv|load_json|load_json_legacy|file_exists|dirpath)\b", re.IGNORECASE),
    ]

    def __init__(self, project_root: Optional[Path] = None):
        self.project_root = (project_root or Path(__file__).parent.parent).resolve()

    def validate_puml_security(self, content: str, source_path: Optional[Path] = None) -> Tuple[bool, Optional[str]]:
        """检查 PlantUML 源代码的安全规则
        
        1. 禁止任何外部网络 URL 引用（!include http://...）
        2. 禁止目录遍历逃逸（../../ 逃离项目根目录）
        3. 禁止危险系统环境探测指令
        """
        # 1. 检查危险协议与指令（精确定位行号）
        lines = content.splitlines()
        for pattern in self.FORBIDDEN_PROTOCOLS:
            for idx, line in enumerate(lines, start=1):
                if pattern.search(line):
                    return False, f"安全拦截 (line {idx}): 检测到禁止的外部网络协议或指令 ({pattern.pattern})"

        # 2. 检查本地 include / includesub / include_many / include_once / import 路径安全性
        include_pattern = re.compile(
            r"!(?:include(?:_many|_once|sub)?|import)\s+([^\r\n<>]+)", re.IGNORECASE
        )
        for idx, line in enumerate(lines, start=1):
            stripped_ln = line.lstrip()
            if stripped_ln.startswith("'"):
                continue
            for match in include_pattern.finditer(line):
                inc_target = match.group(1).strip().strip('"\'')
                # Strip !SUBSECTION suffix used by !includesub file.puml!SUB
                if "!" in inc_target:
                    inc_target = inc_target.split("!", 1)[0].strip().strip('"\'')
                if not inc_target or (inc_target.startswith("<") and inc_target.endswith(">")):
                    # 内置 stdlib，允许
                    continue

                if os.name != "nt" and (
                    re.match(r"^[a-zA-Z]:[\\/]", inc_target) or inc_target.startswith("\\\\")
                ):
                    return False, f"安全拦截 (line {idx}): 禁止跨越项目边界引用本地文件 -> {inc_target}"

                inc_path = Path(inc_target)
                if not inc_path.is_absolute():
                    if source_path and (source_path.parent / inc_path).exists():
                        inc_path = (source_path.parent / inc_path).resolve()
                    else:
                        inc_path = (self.project_root / inc_path).resolve()
                else:
                    inc_path = inc_path.resolve()

                # 校验包含路径是否严格位于项目根目录内部（杜绝同名目录子串绕过）
                try:
                    inc_path.relative_to(self.project_root)
                except ValueError:
                    return False, f"安全拦截 (line {idx}): 禁止跨越项目边界引用本地文件 -> {inc_target}"

        return True, None

    def check_syntax_text(
        self,
        source_text: str,
        plantuml_jar: Path,
        include_dir: Optional[Path] = None,
        category_hint: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """基于常驻热 JVM (-pipe) 执行亚 50ms 离线语法检查与精确行号诊断"""
        from utils.plantuml_pipe import get_plantuml_pipe_pool

        pool = get_plantuml_pipe_pool(plantuml_jar=plantuml_jar, project_root=self.project_root)
        ok, _svg, msg = pool.render_svg(
            source_text,
            include_dir=include_dir or self.project_root,
            category_hint=category_hint,
        )
        return ok, msg

    def check_syntax(self, puml_file: Path, plantuml_jar: Path) -> Tuple[bool, str]:
        """执行本地 PlantUML 离线语法检查 (优先复用常驻热 JVM 进程池)"""
        if not puml_file.exists():
            return False, f"文件不存在: {puml_file}"

        source_text = puml_file.read_text(encoding="utf-8")
        return self.check_syntax_text(
            source_text=source_text,
            plantuml_jar=plantuml_jar,
            include_dir=puml_file.resolve().parent,
        )
