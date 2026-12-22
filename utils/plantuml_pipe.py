import atexit
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import List, Optional, Tuple


PIPE_DELIMITER = "___AUTOPLANT_PIPE_DELIM_V5___"


from utils.svg_beautifier import beautify_plantuml_svg


def _normalize_svg_font_stack(svg: str) -> str:
    return beautify_plantuml_svg(svg)
_START_RE = re.compile(r"(?m)^\s*@start([a-zA-Z0-9_]+)\b")


class PlantUMLPipePool:
    """Thread-safe persistent warm JVM (-pipe) pool for sub-50ms PlantUML validation & SVG rendering."""

    def __init__(self, plantuml_jar: Path, project_root: Path, pool_size: int = 2):
        self.plantuml_jar = Path(plantuml_jar).resolve()
        self.project_root = Path(project_root).resolve()
        self.pool_size = max(1, pool_size)
        self._workers: "queue.LifoQueue[_PipeWorker]" = queue.LifoQueue()
        self._all_workers: List["_PipeWorker"] = []
        self._init_lock = threading.Lock()
        self._initialized = False
        atexit.register(self.shutdown)

    def _ensure_pool(self) -> None:
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            for _ in range(self.pool_size):
                w = _PipeWorker(self.plantuml_jar, self.project_root)
                self._all_workers.append(w)
                self._workers.put(w)
                threading.Thread(target=w.warm_up, daemon=True).start()
            self._initialized = True

    def render_svg(self, puml_code: str, include_dir: Optional[Path] = None) -> Tuple[bool, str, str]:
        """Validate and render PlantUML source to SVG via warm JVM pipe.

        Returns:
            (ok, svg_content, diagnostic_message)
        """
        ok_framing, framing_err = self._check_start_end_framing(puml_code)
        if not ok_framing:
            return False, "", framing_err

        self._ensure_pool()
        worker = self._workers.get()
        try:
            return worker.execute(puml_code, include_dir=include_dir)
        finally:
            self._workers.put(worker)

    @staticmethod
    def _check_start_end_framing(puml_code: str) -> Tuple[bool, str]:
        if not puml_code or not puml_code.strip():
            return False, "PlantUML 语法错误 (line 1): 内容不能为空"
        lines = puml_code.splitlines()
        starts = list(_START_RE.finditer(puml_code))
        if not starts:
            return False, "PlantUML 语法错误 (line 1): 缺少 @startuml / @startwbs / @startmindmap 等起始声明"
        if len(starts) > 1:
            second_pos = starts[1].start()
            ln = puml_code.count("\n", 0, second_pos) + 1
            return False, f"PlantUML 语法错误 (line {ln}): 单文件仅允许包含一个 @start 图表块"
        tag = starts[0].group(1)
        end_re = re.compile(rf"(?m)^\s*@end{re.escape(tag)}\b")
        if not end_re.search(puml_code):
            return False, f"PlantUML 语法错误 (line {max(1, len(lines))}): 缺少闭合的 @end{tag} 声明"
        return True, ""

    def shutdown(self) -> None:
        for w in self._all_workers:
            w.close()


class _PipeWorker:
    def __init__(self, plantuml_jar: Path, project_root: Path):
        self.plantuml_jar = plantuml_jar
        self.project_root = project_root
        self.proc: Optional[subprocess.Popen] = None
        self.err_q: "queue.Queue[str]" = queue.Queue()
        self._lock = threading.Lock()

    def _build_include_path(self) -> str:
        candidates = [
            self.project_root,
            self.project_root / "templates",
            self.project_root / "templates" / "themes",
            self.project_root / "templates" / "components",
            self.project_root / "data" / "models" / "puml",
            self.project_root / "data" / "wbs",
            self.project_root / "data" / "sequences",
            self.project_root / "data" / "activity",
            self.project_root / "data" / "mindmap",
            self.project_root / "data" / "json",
        ]
        existing = [str(p) for p in candidates if p.exists()]
        return os.pathsep.join(existing)

    def _ensure_alive(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            return
        self.close()
        inc_path = self._build_include_path()
        cmd = [
            "java",
            "-XX:TieredStopAtLevel=1",
            "-Djava.awt.headless=true",
            "-DPLANTUML_LIMIT_SIZE=16384",
            f"-Dplantuml.include.path={inc_path}",
            "-jar",
            str(self.plantuml_jar),
            "-charset",
            "UTF-8",
            "-tsvg",
            "-pipe",
            "-stdrpt:1",
            "-pipedelimitor",
            PIPE_DELIMITER,
        ]
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(self.project_root),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self.err_q = queue.Queue()
        err_stream = self.proc.stderr
        q_ref = self.err_q

        def _drain_stderr() -> None:
            if err_stream is None:
                return
            try:
                for ln in err_stream:
                    q_ref.put(ln)
            except Exception:
                pass

        threading.Thread(target=_drain_stderr, daemon=True).start()

    def warm_up(self) -> None:
        with self._lock:
            try:
                self._ensure_alive()
            except Exception:
                pass

    def execute(self, puml_code: str, include_dir: Optional[Path] = None) -> Tuple[bool, str, str]:
        with self._lock:
            try:
                self._ensure_alive()
                assert self.proc is not None and self.proc.stdin is not None and self.proc.stdout is not None
                while not self.err_q.empty():
                    try:
                        self.err_q.get_nowait()
                    except queue.Empty:
                        break

                payload = puml_code.rstrip() + "\n"
                self.proc.stdin.write(payload)
                self.proc.stdin.flush()

                chunks: List[str] = []
                while True:
                    ln = self.proc.stdout.readline()
                    if not ln:
                        break
                    if PIPE_DELIMITER in ln:
                        chunks.append(ln.replace(PIPE_DELIMITER, ""))
                        break
                    chunks.append(ln)

                svg = "".join(chunks).strip()
                is_err_svg = (not svg.startswith("<")) or (">Syntax Error" in svg) or ("Cannot include " in svg)
                if not is_err_svg:
                    return True, _normalize_svg_font_stack(svg), "语法校验通过"

                err_lines: List[str] = []
                deadline = time.perf_counter() + 0.08
                while time.perf_counter() < deadline:
                    try:
                        el = self.err_q.get(timeout=0.008)
                        err_lines.append(el.strip())
                        if "contains errors" in el:
                            break
                    except queue.Empty:
                        if err_lines:
                            break

                return False, "", self._format_error(puml_code, err_lines)
            except Exception:
                self.close()
                return self._fallback_cli(puml_code, include_dir)

    @staticmethod
    def _format_error(source_text: str, err_lines: List[str]) -> str:
        kv = {}
        for raw_ln in err_lines:
            if "=" in raw_ln:
                k, v = raw_ln.split("=", 1)
                kv[k.strip()] = v.strip()
        line_no = kv.get("lineNumber")
        label = kv.get("label") or (" ".join(err_lines).strip() if err_lines else "Syntax Error")
        if line_no and line_no.isdigit():
            ln_int = int(line_no)
            src_lines = source_text.splitlines()
            snippet = src_lines[ln_int - 1].strip() if 1 <= ln_int <= len(src_lines) else ""
            suffix = f" · `{snippet[:64]}`" if snippet else ""
            return f"PlantUML 语法错误 (line {ln_int}): {label}{suffix}"
        return f"PlantUML 语法错误: {label}"

    def _fallback_cli(self, source_text: str, include_dir: Optional[Path]) -> Tuple[bool, str, str]:
        inc = str((include_dir or self.project_root).resolve())
        cmd = [
            "java",
            "-XX:TieredStopAtLevel=1",
            "-Djava.awt.headless=true",
            "-DPLANTUML_LIMIT_SIZE=16384",
            f"-Dplantuml.include.path={inc}",
            "-jar",
            str(self.plantuml_jar),
            "-charset",
            "UTF-8",
            "-tsvg",
            "-pipe",
            "-stdrpt:1",
        ]
        res = subprocess.run(cmd, input=source_text, capture_output=True, text=True, encoding="utf-8", check=False)
        svg = (res.stdout or "").strip()
        if res.returncode == 0 and svg.startswith("<") and ">Syntax Error" not in svg:
            return True, _normalize_svg_font_stack(svg), "语法校验通过"
        return False, "", self._format_error(source_text, (res.stderr or "").splitlines())

    def close(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
                self.proc.wait(timeout=1.5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None


_GLOBAL_POOLS: dict = {}
_POOL_LOCK = threading.Lock()


def get_plantuml_pipe_pool(plantuml_jar: Path, project_root: Path) -> PlantUMLPipePool:
    key = (str(Path(plantuml_jar).resolve()), str(Path(project_root).resolve()))
    with _POOL_LOCK:
        pool = _GLOBAL_POOLS.get(key)
        if pool is None:
            pool = PlantUMLPipePool(plantuml_jar=plantuml_jar, project_root=project_root, pool_size=2)
            _GLOBAL_POOLS[key] = pool
        return pool
