import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import net.sourceforge.plantuml.FileFormat;
import net.sourceforge.plantuml.FileFormatOption;
import net.sourceforge.plantuml.SourceStringReader;

/**
 * AutoPlant Zero-Python Standalone Batch Build & Theme Engine.
 *
 * Runs directly on any Java 11+ runtime bundled with utils/src/plantuml.jar:
 *   java -cp utils/src/plantuml.jar scripts/AutoPlantStandalone.java [options]
 *
 * Options:
 *   --theme <id_or_puml_file>   Apply unified preset or custom .puml theme across all categories
 *   --import-theme <puml_file>  Import & register a custom .puml theme into templates/themes/custom/
 *   --theme-name <display_name> Optional display name when using --import-theme
 *   --dual                      Also render paired nord_light + tech_slate theme variants
 *   --categories <csv>          Subset of: models,wbs,sequences,activity,mindmap,json (default: all)
 *   --zip [output.zip]          Package rendered SVGs into a pure vector .zip archive
 *   --list-themes               List all available preset and custom themes
 *   --clean                     Clean output/ SVG files before building
 *   --jobs <N>                  Parallel render worker threads (default: min(4, CPU cores))
 */
public class AutoPlantStandalone {

    private static final String MODERN_FONT_STACK =
            "Inter, 'Plus Jakarta Sans', 'Noto Sans SC', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei UI', system-ui, -apple-system, sans-serif";

    private static final Pattern START_RE = Pattern.compile("(?m)^\\s*@start([a-zA-Z0-9_]+)\\b");
    private static final Pattern TREE_NODE_RE = Pattern.compile("(?m)^\\s*\\*+[_<>]?(?:\\[#[^\\]]+\\])?\\s+\\S");
    private static final Pattern LEGACY_TREE_BG_RE = Pattern.compile(
            "\\[#(?:Crimson|LightGoldenRodYellow|Azure|Ivory|Yellow|Red|FF0000|DC143C|FAFAD2)\\]",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern FORBIDDEN_PROTO_RE = Pattern.compile(
            "!(?:include(?:url|sub|_many|_once)?|import)\\s+[\"']?(?:https?|ftp|file)://|<\\s*script|%(?:getenv|load_json|load_json_legacy|file_exists|dirpath)\\b",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern INCLUDE_LINE_RE = Pattern.compile(
            "!(?:include(?:_many|_once|sub)?|import)\\s+([^\\r\\n<>]+)",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern VAR_DEF_RE = Pattern.compile(
            "(?m)^\\s*!\\$([A-Za-z_][A-Za-z0-9_]*)\\s*=\\s*[\"']?(#[0-9a-fA-F]{6})[\"']?\\s*$");
    private static final Pattern VIEWBOX_RE = Pattern.compile(
            "viewBox=\"(-?\\d+(?:\\.\\d+)?)\\s+(-?\\d+(?:\\.\\d+)?)\\s+(\\d+(?:\\.\\d+)?)\\s+(\\d+(?:\\.\\d+)?)\"");
    private static final Pattern STYLE_BG_RE = Pattern.compile("background\\s*:\\s*(#[0-9a-fA-F]{6})\\b");
    private static final Pattern FIRST_BG_RECT_RE = Pattern.compile(
            "<rect\\s+fill=\"(#[0-9a-fA-F]{6})\"\\s+height=\"(\\d+(?:\\.\\d+)?)\"\\s+style=\"stroke:none;[^\"]*\"\\s+width=\"(\\d+(?:\\.\\d+)?)\"\\s+x=\"0\"\\s+y=\"0\"\\s*/>");
    private static final Pattern CLUSTER_RECT_RE = Pattern.compile(
            "(<g\\s+id=\"cluster_[^\"]*\">\\s*)<rect\\s+fill=\"[^\"]*\"([^>]*?)rx=\"\\d+(?:\\.\\d+)?\"\\s+ry=\"\\d+(?:\\.\\d+)?\"([^>]*?)/>");
    private static final Pattern CARD_RECT_RE = Pattern.compile("<rect\\b([^>]*?)/>");

    static final class ThemeSpec {
        final String id;
        final String label;
        final String relPath;
        final String inlineContent;
        final boolean builtin;
        final boolean isDark;
        final String canvasBg;
        final String cardBg;
        final String zoneBg;
        final String border;
        final String accent;
        final String fg;
        final String titleFg;
        final String highlightBg;

        ThemeSpec(String id, String label, String relPath, String inlineContent, boolean builtin,
                  boolean isDark, String canvasBg, String cardBg, String zoneBg,
                  String border, String accent, String fg, String titleFg, String highlightBg) {
            this.id = id;
            this.label = label;
            this.relPath = relPath;
            this.inlineContent = inlineContent;
            this.builtin = builtin;
            this.isDark = isDark;
            this.canvasBg = canvasBg;
            this.cardBg = cardBg;
            this.zoneBg = zoneBg;
            this.border = border;
            this.accent = accent;
            this.fg = fg;
            this.titleFg = titleFg;
            this.highlightBg = highlightBg;
        }
    }

    static final class BuildTask {
        final String category;
        final String id;
        final Path sourcePuml;
        final Path outputSvg;
        final Path darkSvg;

        BuildTask(String category, String id, Path sourcePuml, Path outputSvg, Path darkSvg) {
            this.category = category;
            this.id = id;
            this.sourcePuml = sourcePuml;
            this.outputSvg = outputSvg;
            this.darkSvg = darkSvg;
        }
    }

    static final class TaskResult {
        final BuildTask task;
        final boolean ok;
        final long bytes;
        final long elapsedMs;
        final String error;

        TaskResult(BuildTask task, boolean ok, long bytes, long elapsedMs, String error) {
            this.task = task;
            this.ok = ok;
            this.bytes = bytes;
            this.elapsedMs = elapsedMs;
            this.error = error;
        }
    }

    private static Map<String, ThemeSpec> loadThemes(Path root) throws IOException {
        Map<String, ThemeSpec> map = new LinkedHashMap<>();
        map.put("classic_ivory", new ThemeSpec("classic_ivory", "默认样式 · 暖纸象牙 (style.puml)", "templates/style.puml", null,
                true, false, "#FAF8F3", "#FFFFFF", "#F4F1E9", "#CFC9B8", "#211551", "#1B1836", "#1B1836", "#F1EEE6"));
        map.put("nord_light", new ThemeSpec("nord_light", "极地白 (Nord Light)", "templates/themes/nord_light.puml", null,
                true, false, "#FFFFFF", "#FFFFFF", "#F8FAFC", "#CBD5E1", "#2563EB", "#0F172A", "#0F172A", "#DBEAFE"));
        map.put("tech_slate", new ThemeSpec("tech_slate", "岩板黑 (Tech Slate)", "templates/themes/tech_slate.puml", null,
                true, true, "#0D1117", "#172130", "#121A24", "#30435C", "#58B9F0", "#EEF2F6", "#F8FAFC", "#1E3A5F"));
        map.put("vermilion_paper", new ThemeSpec("vermilion_paper", "朱砂图志 (Vermilion Paper)", "templates/themes/vermilion_paper.puml", null,
                true, false, "#FCFBF8", "#FFFFFF", "#F3EFE6", "#C8BFAE", "#A9331A", "#141311", "#141311", "#FBECE8"));
        map.put("linear_indigo", new ThemeSpec("linear_indigo", "星云靛蓝 (Linear Indigo)", "templates/themes/linear_indigo.puml", null,
                true, false, "#FFFFFF", "#F8FAFF", "#F6F8FF", "#A5B4FC", "#4F46E5", "#0F172A", "#1E1B4B", "#EEF2FF"));
        map.put("emerald_mint", new ThemeSpec("emerald_mint", "翡翠森林 (Emerald Mint)", "templates/themes/emerald_mint.puml", null,
                true, false, "#FFFFFF", "#F7FCFA", "#F3FBF7", "#A7F3D0", "#059669", "#0F172A", "#064E3B", "#D1FAE5"));
        map.put("amethyst_dark", new ThemeSpec("amethyst_dark", "暗夜紫晶 (Amethyst Dark)", "templates/themes/amethyst_dark.puml", null,
                true, true, "#0F0E17", "#1D1A2E", "#161424", "#3D375E", "#A78BFA", "#F3F1FA", "#F3F1FA", "#2E2654"));
        map.put("tokyo_night", new ThemeSpec("tokyo_night", "东京夜幕 (Tokyo Night)", "templates/themes/tokyo_night.puml", null,
                true, true, "#16161E", "#1F2335", "#1A1B26", "#414868", "#7AA2F7", "#EAEFFF", "#EAEFFF", "#2D3F76"));

        Path customDir = root.resolve("templates/themes/custom");
        if (Files.isDirectory(customDir)) {
            List<Path> files = new ArrayList<>();
            try (var s = Files.list(customDir)) {
                s.filter(p -> p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".puml"))
                        .sorted()
                        .forEach(files::add);
            }
            for (Path pf : files) {
                String stem = pf.getFileName().toString().replaceFirst("\\.puml$", "");
                String cleanStem = stem.replaceAll("[^a-zA-Z0-9_-]+", "_").toLowerCase(Locale.ROOT);
                String id = cleanStem.startsWith("custom_") ? cleanStem : "custom_" + cleanStem;
                String content = Files.readString(pf, StandardCharsets.UTF_8);
                String rel = root.relativize(pf.toAbsolutePath().normalize()).toString().replace('\\', '/');
                map.put(id, parseCustomThemeSpec(id, stem + " (自定义)", rel, null, content));
            }
        }
        return map;
    }

    private static ThemeSpec parseCustomThemeSpec(
            String id, String label, String relPath, String inlineContent, String pumlText) {
        Map<String, String> vars = new LinkedHashMap<>();
        Matcher vm = VAR_DEF_RE.matcher(pumlText);
        while (vm.find()) {
            vars.put("$" + vm.group(1), vm.group(2).toUpperCase(Locale.ROOT));
        }

        String canvasBg = findColorProp(pumlText, vars, new String[]{
                "document\\s*\\{[^}]*?\\bBackGroundColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "(?m)^\\s*backgroundColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "(?m)^\\s*skinparam\\s+backgroundColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)"
        }, "#FFFFFF");
        boolean dark = relLum(canvasBg) < 0.22;
        String defFg = dark ? "#EEF2F6" : "#0F172A";
        String defCard = dark ? mixHex(canvasBg, "#FFFFFF", 0.075) : "#FFFFFF";
        String defZone = dark ? mixHex(canvasBg, "#FFFFFF", 0.045) : mixHex(canvasBg, "#0F172A", 0.035);
        String defBorder = dark ? mixHex(canvasBg, "#FFFFFF", 0.24) : "#CBD5E1";
        String defAccent = dark ? "#58B9F0" : "#2563EB";

        String fg = findColorProp(pumlText, vars, new String[]{
                "(?m)^\\s*defaultFontColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "FontColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)"
        }, defFg);
        String cardBg = findColorProp(pumlText, vars, new String[]{
                "skinparam\\s+(?:component|class|rectangle|activity)\\s*\\{[^}]*?\\bBackgroundColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "node\\s*\\{[^}]*?\\bBackgroundColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)"
        }, defCard);
        String zoneBg = findColorProp(pumlText, vars, new String[]{
                "skinparam\\s+package\\s*\\{[^}]*?\\bBackgroundColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)"
        }, defZone);
        String accent = findColorProp(pumlText, vars, new String[]{
                ":depth\\(0\\)\\s*\\{[^}]*?\\bBackgroundColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "ParticipantBorderColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "StereotypeFontColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "skinparam\\s+arrow\\s*\\{[^}]*?\\bColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)"
        }, defAccent);
        String border = findColorProp(pumlText, vars, new String[]{
                "skinparam\\s+(?:component|class|rectangle)\\s*\\{[^}]*?\\bBorderColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)",
                "node\\s*\\{[^}]*?\\bLineColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)"
        }, defBorder);
        String titleFg = findColorProp(pumlText, vars, new String[]{
                "skinparam\\s+title\\s*\\{[^}]*?\\bFontColor\\s+(#[0-9a-fA-F]{6}|\\$[A-Za-z_][A-Za-z0-9_]*)"
        }, fg);
        String hlBg = mixHex(canvasBg, accent, dark ? 0.24 : 0.14);

        String augmentedInline = inlineContent;
        if (augmentedInline != null) {
            augmentedInline = augmentedInline.replaceAll(
                    "(?mi)^[ \\t]*skinparam[ \\t]+(?:ParticipantPadding|BoxPadding|Padding)\\b[^\\r\\n]*\\r?\\n?", "");
            if (!Pattern.compile("<\\s*style\\s*>", Pattern.CASE_INSENSITIVE).matcher(augmentedInline).find()) {
                augmentedInline = augmentedInline.stripTrailing() + "\n"
                        + synthesizeStyleBlock(canvasBg, cardBg, zoneBg, border, accent, fg, hlBg);
            }
        }
        return new ThemeSpec(id, label, relPath, augmentedInline, false, dark,
                canvasBg, cardBg, zoneBg, border, accent, fg, titleFg, hlBg);
    }

    private static String synthesizeStyleBlock(
            String bg, String card, String zone, String border, String accent, String fg, String hl) {
        String rootFg = relLum(accent) < 0.22 ? "#FFFFFF" : "#0F172A";
        String subFg = mixHex(fg, bg, 0.22);
        String sep = mixHex(border, bg, 0.35);
        return "<style>\n"
                + "document { BackGroundColor " + bg + "; Margin 12 }\n"
                + "sequenceDiagram { participant { Padding 20 } box { Padding 18 } }\n"
                + "mindmapDiagram {\n"
                + "  node { BackgroundColor " + card + "; LineColor " + border + "; LineThickness 1.25; FontColor " + fg + "; FontSize 13; RoundCorner 12; Padding 10; Margin 6; MaximumWidth 220; Shadowing 0.0 }\n"
                + "  :depth(0) { BackgroundColor " + accent + "; LineColor " + accent + "; LineThickness 1.6; FontColor " + rootFg + "; FontSize 15; FontStyle bold; RoundCorner 14; Padding 13 }\n"
                + "  :depth(1) { BackgroundColor " + hl + "; LineColor " + accent + "; LineThickness 1.4; FontColor " + fg + "; FontStyle bold; RoundCorner 12; Padding 10 }\n"
                + "  boxless { FontColor " + subFg + "; FontSize 12; Padding 5 }\n"
                + "  arrow { LineColor " + border + "; LineThickness 1.4 }\n"
                + "}\n"
                + "wbsDiagram {\n"
                + "  node { BackgroundColor " + card + "; LineColor " + border + "; LineThickness 1.25; FontColor " + fg + "; FontSize 13; RoundCorner 10; Padding 10; Margin 6; MaximumWidth 210; Shadowing 0.0 }\n"
                + "  :depth(0) { BackgroundColor " + accent + "; LineColor " + accent + "; LineThickness 1.6; FontColor " + rootFg + "; FontSize 15; FontStyle bold; RoundCorner 12; Padding 12 }\n"
                + "  :depth(1) { BackgroundColor " + hl + "; LineColor " + accent + "; LineThickness 1.4; FontColor " + fg + "; FontStyle bold; RoundCorner 10 }\n"
                + "  boxless { FontColor " + subFg + "; FontSize 12; Padding 4 }\n"
                + "  arrow { LineColor " + border + "; LineThickness 1.4 }\n"
                + "}\n"
                + "jsonDiagram {\n"
                + "  node { BackgroundColor " + card + "; LineColor " + border + "; LineThickness 1.3; FontColor " + fg + "; FontSize 13; RoundCorner 10; Padding 8; separator { LineColor " + sep + "; LineThickness 1 } }\n"
                + "  arrow { LineColor " + accent + "; LineThickness 1.4 }\n"
                + "  highlight { BackgroundColor " + hl + "; FontColor " + fg + "; FontStyle bold }\n"
                + "}\n"
                + "nwdiagDiagram {\n"
                + "  network { BackgroundColor " + hl + "; LineColor " + accent + "; LineThickness 1.4; FontColor " + fg + " }\n"
                + "  server { BackgroundColor " + card + "; LineColor " + border + "; LineThickness 1.3; FontColor " + fg + "; RoundCorner 10; Padding 10; Shadowing 0.0 }\n"
                + "  group { BackgroundColor " + zone + "; FontColor " + subFg + " }\n"
                + "  arrow { LineColor " + border + "; FontColor " + subFg + " }\n"
                + "}\n"
                + "ganttDiagram {\n"
                + "  task { BackGroundColor " + hl + "; LineColor " + accent + "; FontColor " + fg + "; RoundCorner 6 }\n"
                + "  milestone { BackGroundColor " + accent + "; LineColor " + accent + "; FontColor " + fg + " }\n"
                + "  timeline { BackGroundColor " + zone + "; LineColor " + border + "; FontColor " + subFg + " }\n"
                + "  arrow { LineColor " + accent + "; LineThickness 1.4 }\n"
                + "}\n"
                + "timingDiagram {\n"
                + "  FontColor " + fg + "; LineColor " + border + "\n"
                + "  concise { BackgroundColor " + hl + "; LineColor " + accent + "; FontColor " + fg + " }\n"
                + "  robust { LineColor " + accent + "; FontColor " + fg + " }\n"
                + "}\n"
                + "</style>\n";
    }

    private static String findColorProp(String text, Map<String, String> vars, String[] patterns, String fallback) {
        for (String pat : patterns) {
            Matcher m = Pattern.compile(pat, Pattern.CASE_INSENSITIVE).matcher(text);
            if (m.find()) {
                String tok = m.group(1).trim().replace("\"", "").replace("'", "").replace(";", "");
                if (tok.startsWith("#") && tok.length() >= 7) {
                    return tok.substring(0, 7).toUpperCase(Locale.ROOT);
                }
                if (vars.containsKey(tok)) {
                    return vars.get(tok);
                }
            }
        }
        return fallback;
    }

    private static int[] hexToRgb(String hex) {
        String h = hex.replace("#", "").trim();
        if (h.length() == 3) {
            h = "" + h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
        }
        return new int[]{
                Integer.parseInt(h.substring(0, 2), 16),
                Integer.parseInt(h.substring(2, 4), 16),
                Integer.parseInt(h.substring(4, 6), 16)
        };
    }

    private static String mixHex(String c1, String c2, double w) {
        int[] a = hexToRgb(c1);
        int[] b = hexToRgb(c2);
        int r = Math.max(0, Math.min(255, (int) Math.round(a[0] * (1.0 - w) + b[0] * w)));
        int g = Math.max(0, Math.min(255, (int) Math.round(a[1] * (1.0 - w) + b[1] * w)));
        int bl = Math.max(0, Math.min(255, (int) Math.round(a[2] * (1.0 - w) + b[2] * w)));
        return String.format(Locale.ROOT, "#%02X%02X%02X", r, g, bl);
    }

    private static double relLum(String hex) {
        int[] rgb = hexToRgb(hex);
        double[] c = new double[3];
        for (int i = 0; i < 3; i++) {
            double v = rgb[i] / 255.0;
            c[i] = v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
        }
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    }

    private static void validateSecurity(String content, Path projectRoot) {
        String[] lines = content.split("\\r?\\n");
        for (int i = 0; i < lines.length; i++) {
            String ln = lines[i];
            if (FORBIDDEN_PROTO_RE.matcher(ln).find()) {
                throw new SecurityException("安全拦截 (line " + (i + 1) + "): 禁止外部网络协议或敏感系统指令");
            }
            if (ln.stripLeading().startsWith("'")) continue;
            Matcher im = INCLUDE_LINE_RE.matcher(ln);
            while (im.find()) {
                String target = im.group(1).trim().replace("\"", "").replace("'", "");
                int bang = target.indexOf('!');
                if (bang >= 0) target = target.substring(0, bang).trim();
                if (target.isEmpty() || (target.startsWith("<") && target.endsWith(">"))) continue;
                Path resolved = Paths.get(target);
                if (!resolved.isAbsolute()) {
                    resolved = projectRoot.resolve(resolved);
                }
                resolved = resolved.toAbsolutePath().normalize();
                if (!resolved.startsWith(projectRoot.toAbsolutePath().normalize())) {
                    throw new SecurityException("安全拦截 (line " + (i + 1) + "): 禁止跨越项目边界引用文件 -> " + target);
                }
            }
        }
    }

    private static String stripStartEnd(String raw) {
        String[] lines = raw.replace("\r\n", "\n").trim().split("\n");
        int s = 0;
        int e = lines.length;
        if (e > 0 && lines[0].trim().matches("(?i)^@start\\w+\\b.*")) s++;
        if (e > s && lines[e - 1].trim().matches("(?i)^@end\\w+\\b.*")) e--;
        StringBuilder sb = new StringBuilder();
        for (int i = s; i < e; i++) {
            sb.append(lines[i]).append("\n");
        }
        return sb.toString().trim();
    }

    private static String inferTag(String body, String category) {
        if ("wbs".equals(category)) return "wbs";
        if ("mindmap".equals(category)) return "mindmap";
        String trimmed = body.stripLeading();
        if (trimmed.startsWith("{") || trimmed.startsWith("[")) return "json";
        if (TREE_NODE_RE.matcher(body).find()) {
            String low = body.toLowerCase(Locale.ROOT);
            if (low.contains("left side") || body.contains("==定义==") || low.contains("top to bottom direction")) {
                return "mindmap";
            }
            return "wbs";
        }
        return "uml";
    }

    private static String applyThemeToPuml(String rawPuml, String category, ThemeSpec theme) {
        String normalized = rawPuml.replace("\r\n", "\n").trim();
        Matcher ms = START_RE.matcher(normalized);
        String tag;
        String body;
        if (ms.find()) {
            tag = ms.group(1).toLowerCase(Locale.ROOT);
            int nl = normalized.indexOf('\n', ms.start());
            body = nl >= 0 ? normalized.substring(nl + 1) : "";
            Matcher me = Pattern.compile("(?mi)^\\s*@end" + Pattern.quote(tag) + "\\b").matcher(body);
            if (me.find()) {
                body = body.substring(0, me.start()).trim();
            }
        } else {
            tag = inferTag(normalized, category);
            body = normalized;
        }

        if (theme == null) {
            // Keep existing model/json theme as-is; only frame native frameless PUML with classic_ivory
            if (ms.reset().find()) {
                return normalized;
            }
            ThemeSpec ivory = new ThemeSpec("classic_ivory", "默认样式 · 暖纸象牙 (style.puml)", "templates/style.puml", null,
                    true, false, "#FAF8F3", "#FFFFFF", "#F4F1E9", "#CFC9B8", "#211551", "#1B1836", "#1B1836", "#F1EEE6");
            return applyThemeToPuml(rawPuml, category, ivory);
        }

        String themeDirective = theme.inlineContent != null
                ? theme.inlineContent
                : "!include " + theme.relPath;

        if ("ebnf".equals(tag)) {
            body = body.replaceFirst("(?is)<style>.*?</style>\\s*", "");
            String ebnfStyle = "<style>\n"
                    + "document { BackGroundColor " + theme.canvasBg + " }\n"
                    + "ebnf { BackGroundColor " + theme.cardBg + "; LineColor " + theme.accent
                    + "; FontColor " + theme.fg + "; LineThickness 1.4 }\n"
                    + "title { FontColor " + theme.titleFg + "; FontSize 17; FontStyle bold }\n"
                    + "</style>";
            return "@startebnf\n" + ebnfStyle + "\n" + body + "\n@endebnf";
        }

        if ("json".equals(category)) {
            body = body.replaceFirst("(?is)<style>.*?</style>\\s*", "");
            body = body.replaceFirst("(?is)skinparam\\s*\\{.*?\\}\\s*", "");
            body = body.replaceAll("(?mi)^\\s*!include\\s+[^\\r\\n]*templates/(?:style\\.puml|themes/[^\\r\\n]+)\\s*$\\n?", "");
            if ("uml".equals(tag) && body.contains("!pragma layout smetana")) {
                body = body.replaceFirst("(?m)^\\s*!pragma\\s+layout\\s+smetana\\s*$", "").trim();
                return "@startuml\n!pragma layout smetana\n" + themeDirective + "\n" + body + "\n@enduml";
            }
            return "@start" + tag + "\n" + themeDirective + "\n" + body.trim() + "\n@end" + tag;
        }

        // Remove prior theme !include lines so unified theme cleanly replaces them
        body = body.replaceAll(
                "(?mi)^\\s*!include\\s+[^\\r\\n]*templates/(?:style\\.puml|themes/[a-zA-Z0-9_./-]+\\.puml)\\s*$\\n?",
                "").trim();

        if ("wbs".equals(tag) || "mindmap".equals(tag)) {
            body = LEGACY_TREE_BG_RE.matcher(body).replaceAll("");
            body = body.replaceAll("(?i)<size:2[2-9]>", "<size:15>");
            body = body.replaceAll("(?i)<size:1[89]>", "<size:14>");
            body = body.replaceAll("(?is)<color[:\\s]+(?:black|#000000|indigo|#4b0082)>(.*?)</color>", "$1");
            String fgAccent = theme.isDark ? "#7DD3FC" : theme.accent;
            body = body.replaceAll("(?i)<color[:\\s]+(?:red|crimson|#ff0000|#dc143c)>", "<color:" + fgAccent + ">");
        } else if (theme.isDark && "uml".equals(tag)) {
            body = body.replaceAll("(?i)\\[#blue\\b", "[#58B9F0");
        }

        StringBuilder out = new StringBuilder();
        out.append("@start").append(tag).append("\n");
        out.append(themeDirective).append("\n");
        if ("activity".equals(category) && "uml".equals(tag) && !body.toLowerCase(Locale.ROOT).contains("skinparam linetype")) {
            out.append("skinparam linetype ortho\nskinparam nodesep 38\nskinparam ranksep 48\n");
        }
        out.append(body).append("\n@end").append(tag);
        return out.toString();
    }

    private static String renderAndBeautifySvg(String pumlCode, Path projectRoot) throws IOException {
        validateSecurity(pumlCode, projectRoot);
        SourceStringReader reader = new SourceStringReader(pumlCode);
        ByteArrayOutputStream os = new ByteArrayOutputStream(32768);
        reader.outputImage(os, new FileFormatOption(FileFormat.SVG));
        String svg = os.toString(StandardCharsets.UTF_8);
        if (!svg.stripLeading().startsWith("<svg") || svg.contains(">Syntax Error") || svg.contains("Cannot include ")) {
            throw new IOException("PlantUML 语法或包含错误");
        }
        return beautifySvg(svg);
    }

    private static String beautifySvg(String svg) {
        if (svg.contains("data-ap-beautified=\"1\"")) return svg;
        svg = svg.replaceAll("font-family=\"[^\"]*\"", "font-family=\"" + MODERN_FONT_STACK + "\"");

        int defsEnd = svg.indexOf("</defs>");
        int bodyStart = defsEnd >= 0 ? defsEnd : 0;
        String bodyHead = svg.substring(bodyStart, Math.min(svg.length(), bodyStart + 3600));
        String head = svg.substring(0, Math.min(svg.length(), 900)) + bodyHead;
        String bg = "#FFFFFF";
        Matcher ms = STYLE_BG_RE.matcher(svg.substring(0, Math.min(svg.length(), 600)));
        if (ms.find()) {
            bg = ms.group(1).toUpperCase(Locale.ROOT);
        } else {
            Matcher mr = FIRST_BG_RECT_RE.matcher(bodyHead);
            if (mr.find()) bg = mr.group(1).toUpperCase(Locale.ROOT);
        }
        if ("#FFFFFF".equals(bg)) {
            Matcher mr = FIRST_BG_RECT_RE.matcher(bodyHead);
            if (mr.find() && !"#FFFFFF".equalsIgnoreCase(mr.group(1))) bg = mr.group(1).toUpperCase(Locale.ROOT);
            else if (head.contains("fill=\"#0D1117\"") || head.contains("fill=\"#172130\"")) bg = "#0D1117";
            else if (head.contains("fill=\"#0F0E17\"") || head.contains("fill=\"#1D1A2E\"")) bg = "#0F0E17";
            else if (head.contains("fill=\"#16161E\"") || head.contains("fill=\"#1F2335\"")) bg = "#16161E";
            else if (head.contains("fill=\"#FCFBF8\"")) bg = "#FCFBF8";
            else if (head.contains("fill=\"#FAF8F3\"")) bg = "#FAF8F3";
            else if (head.contains("fill=\"#FAF8F5\"")) bg = "#FAF8F5";
        }

        boolean isDark = relLum(bg) < 0.22;
        String zoneFill;
        String zoneStroke;
        String pillFill;
        if ("#0D1117".equals(bg)) {
            zoneFill = "#121A24"; zoneStroke = "#2D3F56"; pillFill = "#141D29";
        } else if ("#0F0E17".equals(bg)) {
            zoneFill = "#161424"; zoneStroke = "#3E3763"; pillFill = "#19162B";
        } else if ("#16161E".equals(bg)) {
            zoneFill = "#1A1B26"; zoneStroke = "#3B4261"; pillFill = "#1F2335";
        } else if (isDark) {
            zoneFill = mixHex(bg, "#FFFFFF", 0.045);
            zoneStroke = mixHex(bg, "#FFFFFF", 0.22);
            pillFill = mixHex(bg, "#FFFFFF", 0.075);
        } else if ("#FCFBF8".equals(bg)) {
            zoneFill = "#F3EFE6"; zoneStroke = "#C8BFAE"; pillFill = "#FFFFFF";
        } else if ("#FAF8F3".equals(bg)) {
            zoneFill = "#F4F1E9"; zoneStroke = "#CFC9B8"; pillFill = "#FFFFFF";
        } else if ("#FAF8F5".equals(bg)) {
            zoneFill = "#F3EFE8"; zoneStroke = "#D6D0C4"; pillFill = "#FCFBF9";
        } else if (!"#FFFFFF".equals(bg)) {
            zoneFill = mixHex(bg, "#0F172A", 0.035);
            zoneStroke = mixHex(bg, "#0F172A", 0.16);
            pillFill = mixHex(bg, "#FFFFFF", 0.65);
        } else {
            zoneFill = "#F8FAFC"; zoneStroke = "#CBD5E1"; pillFill = "#FFFFFF";
        }

        if (isDark) {
            String cardDark = "#0D1117".equals(bg) ? "#172130" : "#0F0E17".equals(bg) ? "#1D1A2E"
                    : "#16161E".equals(bg) ? "#1F2335" : mixHex(bg, "#FFFFFF", 0.075);
            String altDark = "#0D1117".equals(bg) ? "#1E2B3E" : "#0F0E17".equals(bg) ? "#27233F"
                    : "#16161E".equals(bg) ? "#292E42" : mixHex(bg, "#FFFFFF", 0.12);
            svg = svg.replaceAll("fill=\"#(?i:ffffff)\"", "fill=\"" + cardDark + "\"");
            svg = svg.replaceAll("fill=\"#(?i:f1f1f1|eeeeee|fefece)\"", "fill=\"" + altDark + "\"");
            svg = svg.replace("fill=\"#000000\"", "fill=\"#EEF2F6\"");
            svg = svg.replace("stroke:#000000;", "stroke:#475569;");
            svg = svg.replace("stroke:#181818;", "stroke:#475569;");
        } else {
            svg = svg.replace("fill=\"#FEFECE\"", "fill=\"#FFFFFF\"").replace("fill=\"#fefece\"", "fill=\"#FFFFFF\"");
        }

        // Strip any interactive SVG scripts or 0.3 ghost opacity styles so offline SVGs & <img> previews render at 100% opacity
        svg = svg.replaceAll("(?is)<script\\b[^>]*>.*?</script>", "");
        svg = svg.replaceAll("(?is)<script\\b[^>]*/>", "");
        svg = svg.replaceAll("(?is)<style\\b[^>]*>[^<]*(?:\\.elem,\\s*\\.link\\s*\\{\\s*opacity:\\s*0\\.3|data-mouse-over-selected|path:hover\\s*\\{).*?</style>", "");

        Matcher cm = CLUSTER_RECT_RE.matcher(svg);
        StringBuffer csb = new StringBuffer();
        while (cm.find()) {
            String pre = cm.group(2).replaceAll("stroke:#[0-9a-fA-F]{6};", "stroke:" + zoneStroke + ";");
            String post = cm.group(3).replaceAll("stroke:#[0-9a-fA-F]{6};", "stroke:" + zoneStroke + ";");
            String rep = cm.group(1) + "<rect fill=\"" + zoneFill + "\" class=\"ap-zone-box\"" + pre + "rx=\"14\" ry=\"14\"" + post + "/>";
            cm.appendReplacement(csb, Matcher.quoteReplacement(rep));
        }
        cm.appendTail(csb);
        svg = csb.toString();

        // Expand viewBox with 24x20 breathing room & solid backdrop
        Matcher vbm = VIEWBOX_RE.matcher(svg);
        String backdropTag = "";
        if (vbm.find()) {
            int nx = (int) Math.round(Double.parseDouble(vbm.group(1)) - 24);
            int ny = (int) Math.round(Double.parseDouble(vbm.group(2)) - 20);
            int nw = (int) Math.round(Double.parseDouble(vbm.group(3)) + 48);
            int nh = (int) Math.round(Double.parseDouble(vbm.group(4)) + 40);
            svg = VIEWBOX_RE.matcher(svg).replaceFirst("viewBox=\"" + nx + " " + ny + " " + nw + " " + nh + "\"");
            int openEnd = svg.indexOf('>');
            String openTag = openEnd > 0 ? svg.substring(0, openEnd) : svg.substring(0, Math.min(svg.length(), 400));
            if (openTag.contains("width=\"")) {
                svg = svg.replaceFirst("\\bwidth=\"\\d+(?:\\.\\d+)?px\"", "width=\"" + nw + "px\"");
                svg = svg.replaceFirst("\\bheight=\"\\d+(?:\\.\\d+)?px\"", "height=\"" + nh + "px\"");
            } else {
                svg = svg.replaceFirst("viewBox=\"", "width=\"" + nw + "px\" height=\"" + nh + "px\" viewBox=\"");
            }
            if (openTag.contains("style=\"width:")) {
                svg = svg.replaceFirst("style=\"width:\\d+(?:\\.\\d+)?px;height:\\d+(?:\\.\\d+)?px;([^\"]*)\"",
                        "style=\"width:" + nw + "px;height:" + nh + "px;background:" + bg + ";\"");
            } else if (!openTag.contains("style=")) {
                svg = svg.replaceFirst("viewBox=\"",
                        "style=\"width:" + nw + "px;height:" + nh + "px;background:" + bg + ";\" viewBox=\"");
            }
            int defsPos = svg.indexOf("</defs>");
            Matcher fbr = FIRST_BG_RECT_RE.matcher(svg);
            if (fbr.find(Math.max(0, defsPos)) && fbr.start() < Math.max(1200, defsPos + 1600)) {
                svg = svg.substring(0, fbr.start())
                        + "<rect class=\"ap-canvas-bg\" fill=\"" + bg + "\" height=\"" + nh
                        + "\" style=\"stroke:none;stroke-width:1.0;\" width=\"" + nw + "\" x=\"" + nx + "\" y=\"" + ny + "\"/>"
                        + svg.substring(fbr.end());
            } else {
                backdropTag = "<rect class=\"ap-canvas-bg\" fill=\"" + bg + "\" height=\"" + nh
                        + "\" style=\"stroke:none;\" width=\"" + nw + "\" x=\"" + nx + "\" y=\"" + ny + "\"/>";
            }
        }

        // Upgrade foreground card rects with class="ap-card"
        Matcher rm = CARD_RECT_RE.matcher(svg);
        StringBuffer rsb = new StringBuffer();
        while (rm.find()) {
            String attrs = rm.group(1);
            if (!attrs.contains("ap-zone-box") && !attrs.contains("ap-canvas-bg")
                    && !attrs.contains("fill=\"none\"") && !attrs.contains("stroke:none")
                    && !attrs.contains("class=")) {
                Matcher wm = Pattern.compile("\\bwidth=\"(\\d+(?:\\.\\d+)?)\"").matcher(attrs);
                Matcher hm = Pattern.compile("\\bheight=\"(\\d+(?:\\.\\d+)?)\"").matcher(attrs);
                if (wm.find() && hm.find()) {
                    double w = Double.parseDouble(wm.group(1));
                    double h = Double.parseDouble(hm.group(1));
                    if (w > 18 && h > 18 && !(w > 520 && h > 240)) {
                        attrs = attrs + " class=\"ap-card\"";
                    }
                }
            }
            rm.appendReplacement(rsb, Matcher.quoteReplacement("<rect" + attrs + "/>"));
        }
        rm.appendTail(rsb);
        svg = rsb.toString();

        String shadowFilter = isDark
                ? "<filter id=\"ap-card-shadow\" x=\"-15%\" y=\"-15%\" width=\"130%\" height=\"136%\">"
                  + "<feGaussianBlur in=\"SourceAlpha\" stdDeviation=\"3.2\" result=\"blur1\"/>"
                  + "<feOffset in=\"blur1\" dx=\"0\" dy=\"2.5\" result=\"off1\"/>"
                  + "<feColorMatrix in=\"off1\" type=\"matrix\" values=\"0 0 0 0 0.008  0 0 0 0 0.024  0 0 0 0 0.09  0 0 0 0.44 0\" result=\"sh1\"/>"
                  + "<feMerge><feMergeNode in=\"sh1\"/><feMergeNode in=\"SourceGraphic\"/></feMerge></filter>"
                : "<filter id=\"ap-card-shadow\" x=\"-15%\" y=\"-15%\" width=\"130%\" height=\"136%\">"
                  + "<feGaussianBlur in=\"SourceAlpha\" stdDeviation=\"1.4\" result=\"b1\"/>"
                  + "<feOffset in=\"b1\" dx=\"0\" dy=\"1\" result=\"o1\"/>"
                  + "<feColorMatrix in=\"o1\" type=\"matrix\" values=\"0 0 0 0 0.059  0 0 0 0 0.09  0 0 0 0 0.165  0 0 0 0.045 0\" result=\"s1\"/>"
                  + "<feGaussianBlur in=\"SourceAlpha\" stdDeviation=\"4.8\" result=\"b2\"/>"
                  + "<feOffset in=\"b2\" dx=\"0\" dy=\"3.5\" result=\"o2\"/>"
                  + "<feColorMatrix in=\"o2\" type=\"matrix\" values=\"0 0 0 0 0.059  0 0 0 0 0.09  0 0 0 0 0.165  0 0 0 0.055 0\" result=\"s2\"/>"
                  + "<feMerge><feMergeNode in=\"s2\"/><feMergeNode in=\"s1\"/><feMergeNode in=\"SourceGraphic\"/></feMerge></filter>";

        String cssRules = "<style type=\"text/css\"><![CDATA["
                + "svg{text-rendering:geometricPrecision;shape-rendering:geometricPrecision;-webkit-font-smoothing:antialiased;}"
                + ".ap-card{filter:url(#ap-card-shadow);}"
                + ".ap-zone-box{stroke-dasharray:5 4;}"
                + "path[fill=\"none\"],g[id^=\"link_\"] path,g[id^=\"link_\"] line,line{stroke-linecap:round;stroke-linejoin:round;}"
                + "polygon{stroke-linejoin:round;}"
                + "g[id^=\"link_\"] text{paint-order:stroke fill;stroke:" + pillFill + ";stroke-width:3px;stroke-linecap:round;stroke-linejoin:round;}"
                + "text{letter-spacing:0.01em;}"
                + "]]></style>";

        if (svg.contains("<defs/>")) {
            svg = svg.replaceFirst("<defs/>", Matcher.quoteReplacement("<defs>" + shadowFilter + cssRules + "</defs>"));
        } else if (svg.contains("<defs>")) {
            svg = svg.replaceFirst("<defs>", Matcher.quoteReplacement("<defs>" + shadowFilter + cssRules));
        }
        if (!backdropTag.isEmpty()) {
            svg = svg.replaceFirst("<g>", Matcher.quoteReplacement("<g>" + backdropTag));
        }
        svg = svg.replaceFirst("preserveAspectRatio=\"none\"", "preserveAspectRatio=\"xMidYMid meet\"");
        svg = svg.replaceFirst("<svg ", "<svg data-ap-beautified=\"1\" ");
        return svg;
    }

    private static List<BuildTask> discoverTasks(Path root, Set<String> categories) throws IOException {
        List<BuildTask> tasks = new ArrayList<>();
        Path dataDir = root.resolve("data");
        Path outDir = root.resolve("output");

        if (categories.contains("models")) {
            Path modelsRoot = dataDir.resolve("models");
            Path pumlDir = dataDir.resolve("models/puml");
            Path modelOut = outDir.resolve("models");
            Set<String> seenModelIds = new LinkedHashSet<>();
            if (Files.isDirectory(modelsRoot)) {
                try (var s = Files.list(modelsRoot)) {
                    s.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".puml"))
                            .sorted()
                            .forEach(pf -> {
                                String stem = pf.getFileName().toString().replaceFirst("\\.puml$", "");
                                seenModelIds.add(stem);
                                tasks.add(new BuildTask(
                                        "models",
                                        stem,
                                        pf,
                                        modelOut.resolve(stem + ".svg"),
                                        modelOut.resolve("themes").resolve(stem + ".tech_slate.svg")));
                            });
                }
            }
            if (Files.isDirectory(pumlDir)) {
                try (var s = Files.list(pumlDir)) {
                    s.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".puml"))
                            .sorted()
                            .forEach(pf -> {
                                String stem = pf.getFileName().toString().replaceFirst("\\.puml$", "");
                                if (!seenModelIds.contains(stem)) {
                                    tasks.add(new BuildTask(
                                            "models",
                                            stem,
                                            pf,
                                            modelOut.resolve(stem + ".svg"),
                                            modelOut.resolve("themes").resolve(stem + ".tech_slate.svg")));
                                }
                            });
                }
            }
        }

        for (String cat : Arrays.asList("wbs", "sequences", "activity", "mindmap")) {
            if (!categories.contains(cat)) continue;
            Path catSrc = dataDir.resolve(cat);
            Path catOut = outDir.resolve(cat + "_diagrams");
            if (!Files.isDirectory(catSrc)) continue;
            try (var s = Files.list(catSrc)) {
                s.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".puml"))
                        .sorted()
                        .forEach(pf -> {
                            String stem = pf.getFileName().toString().replaceFirst("\\.puml$", "");
                            String outName = stem + "_" + cat + ".svg";
                            tasks.add(new BuildTask(
                                    cat,
                                    stem,
                                    pf,
                                    catOut.resolve(outName),
                                    catOut.resolve("themes").resolve(stem + "_" + cat + ".tech_slate.svg")));
                        });
            }
        }

        if (categories.contains("json")) {
            Path jsonSrc = dataDir.resolve("json");
            Path jsonOut = outDir.resolve("json");
            if (Files.isDirectory(jsonSrc)) {
                for (String vid : Arrays.asList("json_simple", "json_complex")) {
                    Path pf = jsonSrc.resolve(vid + ".puml");
                    if (Files.isRegularFile(pf)) {
                        tasks.add(new BuildTask(
                                "json",
                                vid,
                                pf,
                                jsonOut.resolve(vid + ".svg"),
                                jsonOut.resolve("themes").resolve(vid + ".tech_slate.svg")));
                    }
                }
            }
        }
        return tasks;
    }

    private static void atomicWriteString(Path target, String content) throws IOException {
        Files.createDirectories(target.getParent());
        Path tmp = target.resolveSibling("." + target.getFileName().toString() + ".tmp." + System.nanoTime());
        Files.writeString(tmp, content, StandardCharsets.UTF_8);
        Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
    }

    private static void packageZip(Path outDir, Set<String> categories, Path zipTarget) throws IOException {
        Map<String, Path> dirMap = new LinkedHashMap<>();
        dirMap.put("models", outDir.resolve("models"));
        dirMap.put("wbs", outDir.resolve("wbs_diagrams"));
        dirMap.put("sequences", outDir.resolve("sequences_diagrams"));
        dirMap.put("activity", outDir.resolve("activity_diagrams"));
        dirMap.put("mindmap", outDir.resolve("mindmap_diagrams"));
        dirMap.put("json", outDir.resolve("json"));

        if (zipTarget.getParent() != null) Files.createDirectories(zipTarget.getParent());
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(zipTarget))) {
            for (Map.Entry<String, Path> entry : dirMap.entrySet()) {
                String cat = entry.getKey();
                if (!categories.contains(cat)) continue;
                Path folder = entry.getValue();
                if (!Files.isDirectory(folder)) continue;
                try (var s = Files.list(folder)) {
                    for (Path f : s.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".svg")).sorted().toList()) {
                        zos.putNextEntry(new ZipEntry(cat + "/" + f.getFileName().toString()));
                        Files.copy(f, zos);
                        zos.closeEntry();
                    }
                }
                Path sub = folder.resolve("themes");
                if (Files.isDirectory(sub)) {
                    String arcSub = "models".equals(cat) ? "dual_themes" : "dark_themes";
                    try (var s = Files.list(sub)) {
                        for (Path f : s.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".svg")).sorted().toList()) {
                            zos.putNextEntry(new ZipEntry(cat + "/" + arcSub + "/" + f.getFileName().toString()));
                            Files.copy(f, zos);
                            zos.closeEntry();
                        }
                    }
                }
            }
        }
    }

    public static void main(String[] args) throws Exception {
        Path root = Paths.get("").toAbsolutePath().normalize();
        if (!Files.isDirectory(root.resolve("templates")) && Files.isDirectory(root.getParent().resolve("templates"))) {
            root = root.getParent();
        }
        final Path projectRoot = root;

        String sep = File.pathSeparator;
        String includePath = String.join(sep, Arrays.asList(
                projectRoot.toString(),
                projectRoot.resolve("templates").toString(),
                projectRoot.resolve("templates/themes").toString(),
                projectRoot.resolve("templates/themes/custom").toString(),
                projectRoot.resolve("templates/components").toString(),
                projectRoot.resolve("data/models/puml").toString()
        ));
        System.setProperty("java.awt.headless", "true");
        System.setProperty("PLANTUML_LIMIT_SIZE", "16384");
        System.setProperty("plantuml.include.path", includePath);
        System.setProperty("user.dir", projectRoot.toString());

        String themeArg = null;
        String importThemePath = null;
        String importThemeName = null;
        boolean dual = false;
        boolean listThemes = false;
        boolean clean = false;
        String zipOutArg = null;
        Set<String> categories = new LinkedHashSet<>(Arrays.asList("models", "wbs", "sequences", "activity", "mindmap", "json"));
        int jobs = Math.min(4, Math.max(1, Runtime.getRuntime().availableProcessors()));

        for (int i = 0; i < args.length; i++) {
            String a = args[i];
            switch (a) {
                case "--theme":
                case "-t":
                    if (i + 1 < args.length) themeArg = args[++i];
                    break;
                case "--import-theme":
                    if (i + 1 < args.length) importThemePath = args[++i];
                    break;
                case "--theme-name":
                    if (i + 1 < args.length) importThemeName = args[++i];
                    break;
                case "--dual":
                    dual = true;
                    break;
                case "--categories":
                case "-c":
                    if (i + 1 < args.length) {
                        categories.clear();
                        for (String p : args[++i].split(",")) {
                            if (!p.isBlank()) categories.add(p.trim().toLowerCase(Locale.ROOT));
                        }
                    }
                    break;
                case "--zip":
                    if (i + 1 < args.length && !args[i + 1].startsWith("-")) {
                        zipOutArg = args[++i];
                    } else {
                        zipOutArg = "AutoPlant_SVG_Pack.zip";
                    }
                    break;
                case "--list-themes":
                    listThemes = true;
                    break;
                case "--clean":
                    clean = true;
                    break;
                case "--jobs":
                case "-j":
                    if (i + 1 < args.length) jobs = Math.max(1, Integer.parseInt(args[++i]));
                    break;
                case "--help":
                case "-h":
                    System.out.println("AutoPlant Zero-Python Standalone Batch Builder (JVM Direct)");
                    System.out.println("Usage: build.cmd / ./build.sh [--theme <preset|file.puml>] [--import-theme <file.puml>] [--dual] [--categories csv] [--zip [file.zip]] [--list-themes]");
                    return;
                default:
                    break;
            }
        }

        if (importThemePath != null) {
            Path srcFile = Paths.get(importThemePath).toAbsolutePath().normalize();
            if (!Files.isRegularFile(srcFile)) {
                System.err.println("ERROR: Custom theme file not found: " + srcFile);
                System.exit(1);
            }
            String rawTheme = stripStartEnd(Files.readString(srcFile, StandardCharsets.UTF_8));
            validateSecurity(rawTheme, projectRoot);
            String stem = (importThemeName != null && !importThemeName.isBlank() ? importThemeName : srcFile.getFileName().toString().replaceFirst("\\.puml$", ""))
                    .replaceAll("[^a-zA-Z0-9_-]+", "_").toLowerCase(Locale.ROOT);
            String customId = stem.startsWith("custom_") ? stem : "custom_" + stem;
            ThemeSpec parsed = parseCustomThemeSpec(customId, customId, "templates/themes/custom/" + customId + ".puml", rawTheme, rawTheme);
            Path dest = projectRoot.resolve("templates/themes/custom").resolve(customId + ".puml");
            atomicWriteString(dest, parsed.inlineContent + "\n");
            System.out.println("IMPORTED_THEME id=" + customId + " path=" + projectRoot.relativize(dest).toString().replace('\\', '/'));
            if (themeArg == null) themeArg = customId;
        }

        Map<String, ThemeSpec> themes = loadThemes(projectRoot);
        if (listThemes) {
            System.out.println("Available AutoPlant Themes (" + themes.size() + "):");
            for (ThemeSpec t : themes.values()) {
                System.out.printf("  %-22s %-34s [%s] bg=%s accent=%s (%s)%n",
                        t.id, t.label, t.isDark ? "DARK " : "LIGHT", t.canvasBg, t.accent, t.relPath);
            }
            return;
        }

        final ThemeSpec overrideTheme;
        if (themeArg == null || themeArg.isBlank() || "auto".equalsIgnoreCase(themeArg)) {
            overrideTheme = null;
        } else if (themes.containsKey(themeArg)) {
            overrideTheme = themes.get(themeArg);
        } else {
            Path externalTheme = Paths.get(themeArg);
            if (!externalTheme.isAbsolute()) externalTheme = projectRoot.resolve(externalTheme);
            if (!Files.isRegularFile(externalTheme)) {
                System.err.println("ERROR: Unknown theme preset or file not found: " + themeArg);
                System.exit(1);
                return;
            }
            String rawExternal = stripStartEnd(Files.readString(externalTheme, StandardCharsets.UTF_8));
            validateSecurity(rawExternal, projectRoot);
            String stem = externalTheme.getFileName().toString().replaceFirst("\\.puml$", "");
            overrideTheme = parseCustomThemeSpec("external_" + stem, stem + " (External)", null, rawExternal, rawExternal);
        }

        if (clean) {
            Path outRoot = projectRoot.resolve("output");
            if (Files.isDirectory(outRoot)) {
                try (var walk = Files.walk(outRoot)) {
                    for (Path p : walk.filter(f -> Files.isRegularFile(f) && f.toString().endsWith(".svg")).toList()) {
                        Files.deleteIfExists(p);
                    }
                }
            }
        }

        List<BuildTask> tasks = discoverTasks(projectRoot, categories);
        if (tasks.isEmpty()) {
            System.err.println("ERROR: No .puml diagram tasks found for categories: " + categories);
            System.exit(1);
        }

        ThemeSpec nordLight = themes.get("nord_light");
        ThemeSpec techSlate = themes.get("tech_slate");
        final boolean renderDual = dual;
        long t0 = System.currentTimeMillis();

        System.out.printf("AutoPlant Standalone Builder (No-Python JVM Mode) | tasks=%d | theme=%s | dual=%s | workers=%d%n",
                tasks.size(), overrideTheme != null ? overrideTheme.id : "auto", renderDual, jobs);

        ExecutorService pool = Executors.newFixedThreadPool(jobs);
        List<Callable<TaskResult>> callables = new ArrayList<>();
        for (BuildTask task : tasks) {
            callables.add(() -> {
                long st = System.currentTimeMillis();
                try {
                    String rawPuml = Files.readString(task.sourcePuml, StandardCharsets.UTF_8);
                    String primaryPuml = applyThemeToPuml(rawPuml, task.category, overrideTheme);
                    String primarySvg = renderAndBeautifySvg(primaryPuml, projectRoot);
                    atomicWriteString(task.outputSvg, primarySvg);

                    // Sync dark variant or dual nord_light + tech_slate variants
                    if (renderDual) {
                        if ("models".equals(task.category)) {
                            Path nordSvgPath = projectRoot.resolve("output/models/themes").resolve(task.id + ".nord_light.svg");
                            Path slateSvgPath = projectRoot.resolve("output/models/themes").resolve(task.id + ".tech_slate.svg");
                            atomicWriteString(nordSvgPath, renderAndBeautifySvg(applyThemeToPuml(rawPuml, task.category, nordLight), projectRoot));
                            atomicWriteString(slateSvgPath, renderAndBeautifySvg(applyThemeToPuml(rawPuml, task.category, techSlate), projectRoot));
                        } else if (task.darkSvg != null) {
                            atomicWriteString(task.darkSvg, renderAndBeautifySvg(applyThemeToPuml(rawPuml, task.category, techSlate), projectRoot));
                        }
                    }

                    long sz = Files.size(task.outputSvg);
                    return new TaskResult(task, true, sz, System.currentTimeMillis() - st, null);
                } catch (Exception ex) {
                    return new TaskResult(task, false, 0L, System.currentTimeMillis() - st, ex.getMessage());
                }
            });
        }

        List<Future<TaskResult>> futures = pool.invokeAll(callables);
        pool.shutdown();

        Path allDir = projectRoot.resolve("output/all");
        Files.createDirectories(allDir);
        int okCount = 0;
        for (Future<TaskResult> f : futures) {
            TaskResult r = f.get();
            if (r.ok) {
                okCount++;
                Files.copy(r.task.outputSvg, allDir.resolve(r.task.outputSvg.getFileName()), StandardCopyOption.REPLACE_EXISTING);
                System.out.printf("  [PASS] %-10s %-36s %6.1f KB (%dms)%n",
                        r.task.category, r.task.outputSvg.getFileName(), r.bytes / 1024.0, r.elapsedMs);
            } else {
                System.err.printf("  [FAIL] %-10s %-36s %s%n",
                        r.task.category, r.task.id, r.error);
            }
        }

        if (zipOutArg != null) {
            Path zipPath = Paths.get(zipOutArg);
            if (!zipPath.isAbsolute()) zipPath = projectRoot.resolve(zipPath);
            packageZip(projectRoot.resolve("output"), categories, zipPath);
            System.out.printf("  [ZIP ] Packaged vector archive -> %s (%d KB)%n",
                    zipPath, Files.size(zipPath) / 1024);
        }

        long totalMs = System.currentTimeMillis() - t0;
        System.out.printf("STANDALONE_BUILD_DONE ok=%d/%d elapsed=%.2fs theme=%s%n",
                okCount, tasks.size(), totalMs / 1000.0, overrideTheme != null ? overrideTheme.id : "auto");
        if (okCount < tasks.size()) {
            System.exit(1);
        }
    }
}
