"""
Unified Theme Registry for AutoPlant Studio.

Manages:
1. Built-in curated architectural PlantUML preset themes (8 presets: 5 light, 3 dark)
2. User-uploaded custom PlantUML (.puml) themes persisted under `templates/themes/custom/`
3. Automatic palette extraction (canvas_bg, card_bg, zone_bg, accent, border, fg, is_dark)
   from arbitrary `.puml` theme files so EBNF, JSON, SVG Beautifier, and Frontend Swatches
   render consistently across built-in and custom user themes.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from utils.security_validator import SecurityValidator

_REGISTRY_LOCK = threading.RLock()
_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_VAR_DEF_RE = re.compile(r"(?m)^\s*!\$([A-Za-z_][A-Za-z0-9_]*)\s*=\s*[\"']?(#[0-9a-fA-F]{6})[\"']?\s*$")


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) < 6:
        return (255, 255, 255)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (255, 255, 255)


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(round(v)))) for v in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def mix_hex(c1: str, c2: str, weight_c2: float) -> str:
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    w = max(0.0, min(1.0, weight_c2))
    return rgb_to_hex((r1 * (1.0 - w) + r2 * w, g1 * (1.0 - w) + g2 * w, b1 * (1.0 - w) + b2 * w))


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    vals = []
    for ch in (r, g, b):
        v = ch / 255.0
        vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def is_dark_hex(hex_color: str) -> bool:
    return relative_luminance(hex_color) < 0.22


DEFAULT_THEME_ID = "classic_ivory"

BUILTIN_THEMES: List[Dict[str, Any]] = [
    {
        "id": "classic_ivory",
        "name": "暖纸象牙",
        "label": "默认样式 · 暖纸象牙 (style.puml)",
        "rel_path": "templates/style.puml",
        "builtin": True,
        "is_dark": False,
        "is_ivory": True,
        "palette": {
            "canvas_bg": "#FAF8F3",
            "card_bg": "#FFFFFF",
            "zone_bg": "#F4F1E9",
            "border": "#CFC9B8",
            "accent": "#211551",
            "fg": "#1B1836",
            "title_fg": "#1B1836",
            "highlight_bg": "#F1EEE6",
        },
    },
    {
        "id": "nord_light",
        "name": "极地白",
        "label": "极地白 (Nord Light)",
        "rel_path": "templates/themes/nord_light.puml",
        "builtin": True,
        "is_dark": False,
        "is_ivory": False,
        "palette": {
            "canvas_bg": "#FFFFFF",
            "card_bg": "#FFFFFF",
            "zone_bg": "#F8FAFC",
            "border": "#CBD5E1",
            "accent": "#2563EB",
            "fg": "#0F172A",
            "title_fg": "#0F172A",
            "highlight_bg": "#DBEAFE",
        },
    },
    {
        "id": "tech_slate",
        "name": "岩板黑",
        "label": "岩板黑 (Tech Slate)",
        "rel_path": "templates/themes/tech_slate.puml",
        "builtin": True,
        "is_dark": True,
        "is_ivory": False,
        "palette": {
            "canvas_bg": "#0D1117",
            "card_bg": "#172130",
            "zone_bg": "#121A24",
            "border": "#30435C",
            "accent": "#58B9F0",
            "fg": "#EEF2F6",
            "title_fg": "#F8FAFC",
            "highlight_bg": "#1E3A5F",
        },
    },
    {
        "id": "vermilion_paper",
        "name": "朱砂图志",
        "label": "朱砂图志 (Vermilion Paper)",
        "rel_path": "templates/themes/vermilion_paper.puml",
        "builtin": True,
        "is_dark": False,
        "is_ivory": True,
        "palette": {
            "canvas_bg": "#FCFBF8",
            "card_bg": "#FFFFFF",
            "zone_bg": "#F3EFE6",
            "border": "#C8BFAE",
            "accent": "#A9331A",
            "fg": "#141311",
            "title_fg": "#141311",
            "highlight_bg": "#FBECE8",
        },
    },
    {
        "id": "linear_indigo",
        "name": "星云靛蓝",
        "label": "星云靛蓝 (Linear Indigo)",
        "rel_path": "templates/themes/linear_indigo.puml",
        "builtin": True,
        "is_dark": False,
        "is_ivory": False,
        "palette": {
            "canvas_bg": "#FFFFFF",
            "card_bg": "#F8FAFF",
            "zone_bg": "#F6F8FF",
            "border": "#A5B4FC",
            "accent": "#4F46E5",
            "fg": "#0F172A",
            "title_fg": "#1E1B4B",
            "highlight_bg": "#EEF2FF",
        },
    },
    {
        "id": "emerald_mint",
        "name": "翡翠森林",
        "label": "翡翠森林 (Emerald Mint)",
        "rel_path": "templates/themes/emerald_mint.puml",
        "builtin": True,
        "is_dark": False,
        "is_ivory": False,
        "palette": {
            "canvas_bg": "#FFFFFF",
            "card_bg": "#F7FCFA",
            "zone_bg": "#F3FBF7",
            "border": "#A7F3D0",
            "accent": "#059669",
            "fg": "#0F172A",
            "title_fg": "#064E3B",
            "highlight_bg": "#D1FAE5",
        },
    },
    {
        "id": "amethyst_dark",
        "name": "暗夜紫晶",
        "label": "暗夜紫晶 (Amethyst Dark)",
        "rel_path": "templates/themes/amethyst_dark.puml",
        "builtin": True,
        "is_dark": True,
        "is_ivory": False,
        "palette": {
            "canvas_bg": "#0F0E17",
            "card_bg": "#1D1A2E",
            "zone_bg": "#161424",
            "border": "#3D375E",
            "accent": "#A78BFA",
            "fg": "#F3F1FA",
            "title_fg": "#F3F1FA",
            "highlight_bg": "#2E2654",
        },
    },
    {
        "id": "tokyo_night",
        "name": "东京夜幕",
        "label": "东京夜幕 (Tokyo Night)",
        "rel_path": "templates/themes/tokyo_night.puml",
        "builtin": True,
        "is_dark": True,
        "is_ivory": False,
        "palette": {
            "canvas_bg": "#16161E",
            "card_bg": "#1F2335",
            "zone_bg": "#1A1B26",
            "border": "#414868",
            "accent": "#7AA2F7",
            "fg": "#EAEFFF",
            "title_fg": "#EAEFFF",
            "highlight_bg": "#2D3F76",
        },
    },
]


def extract_palette_from_puml(puml_text: str) -> Dict[str, Any]:
    """Deterministically extract semantic colors from any PlantUML theme (.puml) file."""
    var_map: Dict[str, str] = {}
    for vm in _VAR_DEF_RE.finditer(puml_text or ""):
        var_map["$" + vm.group(1)] = vm.group(2).upper()

    def _resolve_token(raw_tok: Optional[str], fallback: str) -> str:
        if not raw_tok:
            return fallback
        tok = raw_tok.strip().strip("\"'").rstrip(";")
        if tok.startswith("#") and len(tok) >= 7:
            return tok[:7].upper()
        if tok in var_map:
            return var_map[tok]
        return fallback

    def _find_prop(patterns: List[str], fallback: str) -> str:
        for pat in patterns:
            m = re.search(pat, puml_text or "", re.IGNORECASE | re.MULTILINE)
            if m:
                val = _resolve_token(m.group(1), "")
                if val.startswith("#"):
                    return val
        return fallback

    canvas_bg = _find_prop(
        [
            r"document\s*\{[^}]*?\bBackGroundColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"^\s*backgroundColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"^\s*skinparam\s+backgroundColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
        ],
        "#FFFFFF",
    )
    dark = is_dark_hex(canvas_bg)
    default_fg = "#EEF2F6" if dark else "#0F172A"
    default_card = mix_hex(canvas_bg, "#FFFFFF", 0.07) if dark else "#FFFFFF"
    default_zone = mix_hex(canvas_bg, "#FFFFFF", 0.04) if dark else mix_hex(canvas_bg, "#0F172A", 0.035)
    default_border = mix_hex(canvas_bg, "#FFFFFF", 0.24) if dark else "#CBD5E1"
    default_accent = "#58B9F0" if dark else "#2563EB"

    fg = _find_prop(
        [
            r"^\s*defaultFontColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"^\s*skinparam\s+defaultFontColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"FontColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
        ],
        default_fg,
    )
    card_bg = _find_prop(
        [
            r"skinparam\s+(?:component|class|rectangle|activity)\s*\{[^}]*?\bBackgroundColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"node\s*\{[^}]*?\bBackgroundColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
        ],
        default_card,
    )
    zone_bg = _find_prop(
        [
            r"skinparam\s+package\s*\{[^}]*?\bBackgroundColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
        ],
        default_zone,
    )
    accent = _find_prop(
        [
            r":depth\(0\)\s*\{[^}]*?\bBackgroundColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"ParticipantBorderColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"StereotypeFontColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"skinparam\s+arrow\s*\{[^}]*?\bColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
        ],
        default_accent,
    )
    border = _find_prop(
        [
            r"skinparam\s+(?:component|class|rectangle)\s*\{[^}]*?\bBorderColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
            r"node\s*\{[^}]*?\bLineColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
        ],
        default_border,
    )
    title_fg = _find_prop(
        [
            r"skinparam\s+title\s*\{[^}]*?\bFontColor\s+(#[0-9a-fA-F]{6}|\$[A-Za-z_][A-Za-z0-9_]*)",
        ],
        fg,
    )
    highlight_bg = mix_hex(canvas_bg, accent, 0.24 if dark else 0.14)
    ivory = (not dark) and canvas_bg not in ("#FFFFFF", "#F8FAFC", "#F8FAFF")

    return {
        "is_dark": dark,
        "is_ivory": ivory,
        "palette": {
            "canvas_bg": canvas_bg,
            "card_bg": card_bg,
            "zone_bg": zone_bg,
            "border": border,
            "accent": accent,
            "fg": fg,
            "title_fg": title_fg,
            "highlight_bg": highlight_bg,
        },
    }


def synthesize_missing_style_block(clean_puml: str, palette: Dict[str, str], is_dark: bool) -> str:
    """Strip deprecated Padding skinparams (which trigger yellow warning banners in PlantUML 1.2025+)
    and ensure a harmonized `<style>` block covers Sequence padding, MindMap, WBS, JSON, Gantt, NWDiag, and Timing.
    """
    part_m = re.search(r"(?mi)^\s*skinparam\s+ParticipantPadding\s+(\d+)", clean_puml)
    box_m = re.search(r"(?mi)^\s*skinparam\s+BoxPadding\s+(\d+)", clean_puml)
    part_pad = part_m.group(1) if part_m else "20"
    box_pad = box_m.group(1) if box_m else "18"
    clean_puml = re.sub(
        r"(?mi)^[ \t]*skinparam[ \t]+(?:ParticipantPadding|BoxPadding|Padding)\b[^\r\n]*\r?\n?",
        "",
        clean_puml,
    )
    seq_pad_block = (
        f"sequenceDiagram {{\n  participant {{\n    Padding {part_pad}\n  }}\n"
        f"  box {{\n    Padding {box_pad}\n  }}\n}}"
    )
    if re.search(r"<\s*style\s*>", clean_puml, re.IGNORECASE):
        if "sequenceDiagram" not in clean_puml:
            clean_puml = re.sub(
                r"(<\s*style\s*>)",
                rf"\1\n{seq_pad_block}",
                clean_puml,
                count=1,
                flags=re.IGNORECASE,
            )
        return clean_puml
    bg = palette["canvas_bg"]
    card = palette["card_bg"]
    zone = palette["zone_bg"]
    border = palette["border"]
    accent = palette["accent"]
    fg = palette["fg"]
    hl = palette["highlight_bg"]
    root_fg = "#FFFFFF" if is_dark_hex(accent) else "#0F172A"
    sub_fg = mix_hex(fg, bg, 0.22)
    sep = mix_hex(border, bg, 0.35)
    style_tail = f"""
' --- Auto-synthesized multi-diagram <style> parity block ---
<style>
document {{
  BackGroundColor {bg}
  Margin 12
}}
{seq_pad_block}
mindmapDiagram {{
  node {{
    BackgroundColor {card}
    LineColor {border}
    LineThickness 1.25
    FontColor {fg}
    FontSize 13
    RoundCorner 12
    Padding 10
    Margin 6
    MaximumWidth 220
    Shadowing 0.0
  }}
  :depth(0) {{
    BackgroundColor {accent}
    LineColor {accent}
    LineThickness 1.6
    FontColor {root_fg}
    FontSize 15
    FontStyle bold
    RoundCorner 14
    Padding 13
  }}
  :depth(1) {{
    BackgroundColor {hl}
    LineColor {accent}
    LineThickness 1.4
    FontColor {fg}
    FontStyle bold
    RoundCorner 12
    Padding 10
  }}
  boxless {{
    FontColor {sub_fg}
    FontSize 12
    Padding 5
  }}
  arrow {{
    LineColor {border}
    LineThickness 1.4
  }}
}}
wbsDiagram {{
  node {{
    BackgroundColor {card}
    LineColor {border}
    LineThickness 1.25
    FontColor {fg}
    FontSize 13
    RoundCorner 10
    Padding 10
    Margin 6
    MaximumWidth 210
    Shadowing 0.0
  }}
  :depth(0) {{
    BackgroundColor {accent}
    LineColor {accent}
    LineThickness 1.6
    FontColor {root_fg}
    FontSize 15
    FontStyle bold
    RoundCorner 12
    Padding 12
  }}
  :depth(1) {{
    BackgroundColor {hl}
    LineColor {accent}
    LineThickness 1.4
    FontColor {fg}
    FontStyle bold
    RoundCorner 10
  }}
  boxless {{
    FontColor {sub_fg}
    FontSize 12
    Padding 4
  }}
  arrow {{
    LineColor {border}
    LineThickness 1.4
  }}
}}
jsonDiagram {{
  node {{
    BackgroundColor {card}
    LineColor {border}
    LineThickness 1.3
    FontColor {fg}
    FontSize 13
    RoundCorner 10
    Padding 8
    separator {{
      LineColor {sep}
      LineThickness 1
    }}
  }}
  arrow {{
    LineColor {accent}
    LineThickness 1.4
  }}
  highlight {{
    BackgroundColor {hl}
    FontColor {fg}
    FontStyle bold
  }}
}}
nwdiagDiagram {{
  network {{
    BackgroundColor {hl}
    LineColor {accent}
    LineThickness 1.4
    FontColor {fg}
  }}
  server {{
    BackgroundColor {card}
    LineColor {border}
    LineThickness 1.3
    FontColor {fg}
    RoundCorner 10
    Padding 10
    Shadowing 0.0
  }}
  group {{
    BackgroundColor {zone}
    FontColor {sub_fg}
  }}
  arrow {{
    LineColor {border}
    FontColor {sub_fg}
  }}
}}
ganttDiagram {{
  task {{
    BackGroundColor {hl}
    LineColor {accent}
    FontColor {fg}
    RoundCorner 6
  }}
  milestone {{
    BackGroundColor {accent}
    LineColor {accent}
    FontColor {fg}
  }}
  timeline {{
    BackGroundColor {zone}
    LineColor {border}
    FontColor {sub_fg}
  }}
  arrow {{
    LineColor {accent}
    LineThickness 1.4
  }}
}}
timingDiagram {{
  FontColor {fg}
  LineColor {border}
  concise {{
    BackgroundColor {hl}
    LineColor {accent}
    FontColor {fg}
  }}
  robust {{
    LineColor {accent}
    FontColor {fg}
  }}
}}
</style>
"""
    return clean_puml.rstrip() + "\n" + style_tail


class ThemeRegistry:
    """Thread-safe registry for built-in preset themes and user-uploaded custom .puml themes."""

    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir).resolve()
        self.custom_dir = self.base_dir / "templates" / "themes" / "custom"
        self.registry_file = self.custom_dir / "registry.json"

    def _read_custom_records(self) -> List[Dict[str, Any]]:
        with _REGISTRY_LOCK:
            records: List[Dict[str, Any]] = []
            if self.registry_file.is_file():
                try:
                    raw = json.loads(self.registry_file.read_text(encoding="utf-8"))
                    if isinstance(raw, list):
                        records = [r for r in raw if isinstance(r, dict)]
                except Exception:
                    records = []

            # Reconcile with actual .puml files on disk in templates/themes/custom/
            valid_records: List[Dict[str, Any]] = []
            seen_ids = set()
            for rec in records:
                tid = str(rec.get("id") or "")
                rel_p = str(rec.get("rel_path") or "")
                if not tid or not rel_p:
                    continue
                full_p = (self.base_dir / rel_p).resolve()
                try:
                    full_p.relative_to(self.custom_dir.resolve())
                except ValueError:
                    continue
                if full_p.is_file():
                    seen_ids.add(tid)
                    valid_records.append(rec)

            # Auto-discover any drop-in .puml files placed directly into templates/themes/custom/
            if self.custom_dir.is_dir():
                for pf in sorted(self.custom_dir.glob("*.puml")):
                    stem = _SAFE_SLUG_RE.sub("_", pf.stem).strip("_").lower()
                    if not stem:
                        continue
                    tid = stem if stem.startswith("custom_") else f"custom_{stem}"
                    if tid in seen_ids:
                        continue
                    try:
                        content = pf.read_text(encoding="utf-8")
                    except OSError:
                        continue
                    extracted = extract_palette_from_puml(content)
                    valid_records.append({
                        "id": tid,
                        "name": pf.stem,
                        "label": f"{pf.stem} (自定义)",
                        "rel_path": pf.resolve().relative_to(self.base_dir).as_posix(),
                        "builtin": False,
                        "is_dark": extracted["is_dark"],
                        "is_ivory": extracted["is_ivory"],
                        "palette": extracted["palette"],
                    })
                    seen_ids.add(tid)
            return valid_records

    def _write_custom_records(self, records: List[Dict[str, Any]]) -> None:
        with _REGISTRY_LOCK:
            self.custom_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.registry_file.with_name(f".registry.json.tmp.{os.getpid()}")
            tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(str(tmp), str(self.registry_file))

    def list_themes(self) -> List[Dict[str, Any]]:
        return [*BUILTIN_THEMES, *self._read_custom_records()]

    def get_theme(self, theme_key: Optional[str]) -> Dict[str, Any]:
        key = (theme_key or DEFAULT_THEME_ID).strip().lower()
        if key in ("", "auto", "default", "style", "style.puml", "templates/style.puml"):
            key = DEFAULT_THEME_ID
        for t in self.list_themes():
            if t["id"] == key:
                return t
        return BUILTIN_THEMES[0]

    def get_theme_map(self) -> Dict[str, str]:
        return {t["id"]: t["rel_path"] for t in self.list_themes()}

    def get_theme_labels(self) -> Dict[str, str]:
        return {t["id"]: t["label"] for t in self.list_themes()}

    def get_dark_theme_ids(self) -> set[str]:
        return {t["id"] for t in self.list_themes() if t.get("is_dark")}

    def register_custom_theme(
        self,
        name: str,
        content: str,
        slug: Optional[str] = None,
        plantuml_jar: Optional[Path] = None,
    ) -> Dict[str, Any]:
        raw_content = (content or "").replace("\r\n", "\n").strip()
        if not raw_content:
            raise ValueError("自定义主题 .puml 内容不能为空")
        if len(raw_content.encode("utf-8")) > 256 * 1024:
            raise ValueError("自定义主题文件过大（上限 256 KB）")

        # Strip accidental @startuml / @enduml wrappers so !include works inside any @start<tag> diagram
        lines = raw_content.splitlines()
        if lines and re.match(r"^\s*@start\w+\b", lines[0], re.IGNORECASE):
            lines = lines[1:]
        if lines and re.match(r"^\s*@end\w+\b", lines[-1], re.IGNORECASE):
            lines = lines[:-1]
        clean_puml = "\n".join(lines).strip() + "\n"
        if not clean_puml.strip():
            raise ValueError("移除首尾 @start/@end 后主题内容为空")

        validator = SecurityValidator(self.base_dir)
        is_safe, sec_msg = validator.validate_puml_security(clean_puml)
        if not is_safe:
            raise ValueError(sec_msg or "自定义主题未通过安全沙箱检查")

        if plantuml_jar and Path(plantuml_jar).is_file():
            from utils.plantuml_pipe import get_plantuml_pipe_pool

            probe_puml = f"@startuml\n{clean_puml}\n[NodeA] -> [NodeB] : theme_probe\n@enduml"
            pool = get_plantuml_pipe_pool(Path(plantuml_jar), self.base_dir)
            ok, _svg, diag = pool.render_svg(probe_puml, include_dir=self.base_dir)
            if not ok:
                raise ValueError(f"主题 PlantUML 语法校验未通过：{diag}")

        base_slug = _SAFE_SLUG_RE.sub("_", (slug or name or "theme").strip()).strip("_").lower()
        if not base_slug:
            base_slug = f"theme_{int(datetime.now().timestamp())}"
        theme_id = base_slug if base_slug.startswith("custom_") else f"custom_{base_slug}"
        if any(b["id"] == theme_id for b in BUILTIN_THEMES):
            theme_id = f"custom_{theme_id}"

        display_name = (name or base_slug).strip()[:40] or theme_id
        extracted = extract_palette_from_puml(clean_puml)
        clean_puml = synthesize_missing_style_block(
            clean_puml, extracted["palette"], extracted["is_dark"]
        )

        with _REGISTRY_LOCK:
            self.custom_dir.mkdir(parents=True, exist_ok=True)
            target_file = self.custom_dir / f"{theme_id}.puml"
            tmp_f = target_file.with_name(f".{target_file.name}.tmp.{os.getpid()}")
            tmp_f.write_text(clean_puml, encoding="utf-8")
            os.replace(str(tmp_f), str(target_file))

            rec = {
                "id": theme_id,
                "name": display_name,
                "label": f"{display_name} (自定义)",
                "rel_path": target_file.resolve().relative_to(self.base_dir).as_posix(),
                "builtin": False,
                "is_dark": extracted["is_dark"],
                "is_ivory": extracted["is_ivory"],
                "palette": extracted["palette"],
                "updated_at": datetime.now().isoformat(),
            }
            existing = [r for r in self._read_custom_records() if r.get("id") != theme_id]
            existing.append(rec)
            self._write_custom_records(existing)
            return rec

    def delete_custom_theme(self, theme_id: str) -> bool:
        tid = (theme_id or "").strip()
        if any(b["id"] == tid for b in BUILTIN_THEMES):
            raise ValueError("内置预设主题不可删除")
        with _REGISTRY_LOCK:
            records = self._read_custom_records()
            target = next((r for r in records if r.get("id") == tid), None)
            if not target:
                return False
            full_p = (self.base_dir / target["rel_path"]).resolve()
            try:
                full_p.relative_to(self.custom_dir.resolve())
                if full_p.is_file():
                    full_p.unlink()
            except (ValueError, OSError):
                pass
            remaining = [r for r in records if r.get("id") != tid]
            self._write_custom_records(remaining)
            if not remaining and self.registry_file.is_file():
                try:
                    self.registry_file.unlink()
                except OSError:
                    pass
            return True
