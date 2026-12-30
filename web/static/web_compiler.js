/* AutoPlant web compiler: pure browser YAML-lite parser, model->PlantUML compiler,
   self-contained include resolver and SVG beautifier. No network, no DOM. */
(function (root) {
  "use strict";

  /* ---------------- YAML subset parser ---------------- */
  function stripComment(s) {
    let q = null;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { if (c === q && s[i - 1] !== "\\") q = null; }
      else if (c === '"' || c === "'") q = c;
      else if (c === "#" && (i === 0 || /\s/.test(s[i - 1]))) return s.slice(0, i);
    }
    return s;
  }

  function splitTop(s, sep) {
    const out = []; let depth = 0, q = null, cur = "";
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { cur += c; if (c === q && s[i - 1] !== "\\") q = null; continue; }
      if (c === '"' || c === "'") { q = c; cur += c; continue; }
      if (c === "[" || c === "{") depth++;
      if (c === "]" || c === "}") depth--;
      if (c === sep && depth === 0) { out.push(cur); cur = ""; } else cur += c;
    }
    if (cur.trim() !== "" || out.length) out.push(cur);
    return out;
  }

  function parseScalar(raw) {
    const s = raw.trim();
    if (s === "" || s === "~" || s === "null") return null;
    if (s === "true") return true;
    if (s === "false") return false;
    if (/^-?\d+$/.test(s)) return parseInt(s, 10);
    if (/^-?\d+\.\d+$/.test(s)) return parseFloat(s);
    if (s[0] === '"' && s[s.length - 1] === '"' && s.length >= 2) {
      try { return JSON.parse(s); } catch (_) { return s.slice(1, -1); }
    }
    if (s[0] === "'" && s[s.length - 1] === "'" && s.length >= 2) return s.slice(1, -1).replace(/''/g, "'");
    if (s[0] === "[" && s[s.length - 1] === "]") {
      return splitTop(s.slice(1, -1), ",").filter((x) => x.trim() !== "").map(parseScalar);
    }
    if (s[0] === "{" && s[s.length - 1] === "}") {
      const o = {};
      splitTop(s.slice(1, -1), ",").forEach((kv) => {
        const k = findKeySep(kv);
        if (k > 0) o[unquote(kv.slice(0, k).trim())] = parseScalar(kv.slice(k + 1));
      });
      return o;
    }
    return s;
  }

  function unquote(k) {
    if ((k[0] === '"' && k[k.length - 1] === '"') || (k[0] === "'" && k[k.length - 1] === "'")) return k.slice(1, -1);
    return k;
  }

  function findKeySep(s) {
    let q = null, depth = 0;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { if (c === q) q = null; continue; }
      if (c === '"' || c === "'") { q = c; continue; }
      if (c === "[" || c === "{") depth++;
      if (c === "]" || c === "}") depth--;
      if (c === ":" && depth === 0 && (i === s.length - 1 || s[i + 1] === " ")) return i;
    }
    return -1;
  }

  function parseYamlLite(text) {
    const rawLines = String(text || "").replace(/\r\n/g, "\n").replace(/^\uFEFF/, "").split("\n");
    const lines = [];
    rawLines.forEach((ln, i) => {
      if (/\t/.test(ln.match(/^\s*/)[0])) throw yamlErr("不允许使用 Tab 缩进", i + 1);
      const body = stripComment(ln).replace(/\s+$/, "");
      if (body.trim() === "" || body.trim() === "---") {
        lines.push({ blank: true, raw: ln, line: i + 1, indent: 0, text: "" });
        return;
      }
      lines.push({ blank: false, raw: ln, line: i + 1, indent: body.match(/^ */)[0].length, text: body.trim() });
    });
    let pos = 0;
    const skipBlank = () => { while (pos < lines.length && lines[pos].blank) pos++; };

    function yamlErr(msg, line) { const e = new Error(`YAML 语法错误 (line ${line}): ${msg}`); e.line = line; return e; }

    function parseBlock(indent) {
      skipBlank();
      if (pos >= lines.length) return null;
      const ln = lines[pos];
      if (ln.text.startsWith("- ") || ln.text === "-") return parseList(ln.indent);
      return parseMap(ln.indent);
    }

    function parseList(indent) {
      const arr = [];
      for (;;) {
        skipBlank();
        if (pos >= lines.length) break;
        const ln = lines[pos];
        if (ln.indent !== indent || !(ln.text.startsWith("- ") || ln.text === "-")) break;
        const rest = ln.text === "-" ? "" : ln.text.slice(2).trim();
        if (rest === "") { pos++; skipBlank(); arr.push(pos < lines.length && lines[pos].indent > indent ? parseBlock(lines[pos].indent) : null); continue; }
        const ks = findKeySep(rest);
        if (ks > 0 && !(rest[0] === "[" || rest[0] === "{" || rest[0] === '"' && findKeySep(rest) < 0)) {
          const off = ln.text.length - rest.length;
          lines[pos] = { ...ln, indent: indent + off, text: rest };
          arr.push(parseMap(indent + off));
        } else {
          pos++;
          arr.push(parseScalar(rest));
        }
      }
      return arr;
    }

    function parseMap(indent) {
      const obj = {};
      for (;;) {
        skipBlank();
        if (pos >= lines.length) break;
        const ln = lines[pos];
        if (ln.indent < indent) break;
        if (ln.indent > indent) throw yamlErr("缩进层级异常", ln.line);
        if (ln.text.startsWith("- ")) break;
        const ks = findKeySep(ln.text);
        if (ks <= 0) throw yamlErr(`无法解析键值对: ${ln.text.slice(0, 40)}`, ln.line);
        const key = unquote(ln.text.slice(0, ks).trim());
        const rest = ln.text.slice(ks + 1).trim();
        pos++;
        if (rest === "|" || rest === ">" || rest === "|-" || rest === ">-") {
          const parts = [];
          while (pos < lines.length && (lines[pos].blank || lines[pos].indent > indent)) {
            parts.push(lines[pos].blank ? "" : lines[pos].raw.slice(indent + 2));
            pos++;
          }
          obj[key] = rest[0] === "|" ? parts.join("\n").replace(/\n+$/, "") : parts.join(" ").trim();
        } else if (rest === "") {
          skipBlank();
          if (pos < lines.length && (lines[pos].indent > indent || (lines[pos].indent === indent && lines[pos].text.startsWith("- ")))) {
            obj[key] = parseBlock(lines[pos].indent);
          } else obj[key] = null;
        } else obj[key] = parseScalar(rest);
      }
      return obj;
    }

    skipBlank();
    if (pos >= lines.length) return {};
    const result = parseBlock(lines[pos].indent);
    skipBlank();
    if (pos < lines.length) throw yamlErr("存在无法解析的多余内容", lines[pos].line);
    return result;
  }

  /* ---------------- Model -> PlantUML ---------------- */
  const S = (v) => (v === null || v === undefined ? "" : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  const alias = (o, n) => S(o.alias || S(o[n]).replace(/\s+/g, "_"));

  function compileYamlModelToPuml(model, opts) {
    opts = opts || {};
    if (!model || typeof model !== "object" || Array.isArray(model)) throw new Error("YAML 顶层必须是键值映射");
    const id = S(model.id || "km_unnamed");
    const title = S(model.title || "未命名模型");
    const version = S(model.version || "1.0.0");
    const dtype = S(model.diagram_type || model.type || "activity").toLowerCase();
    const themeKey = S(opts.theme || model.theme || "classic_ivory").trim().toLowerCase();
    const md = model.metadata || {};
    const source = S(md.source || "未知源");
    const unit = S(md.unit || "指标");
    const updated = S(md.updated_at || new Date().toISOString().slice(0, 10));
    const pal = (opts.themeMeta && opts.themeMeta.palette) || {};
    const isDark = Boolean(opts.themeMeta && opts.themeMeta.is_dark);
    const themeInc = themeKey === "classic_ivory" ? "!include templates/style.puml" : `!include templates/themes/${themeKey}.puml`;
    const macroInc = "!include templates/components/common_macros.puml";
    const L = [];

    const framed = (tag, body, extra) => {
      L.push(`@start${tag}`);
      if (themeInc && !extra) L.push(themeInc);
      if (extra) L.push(...extra);
      L.push(`title ${title}`);
      L.push(...body);
      L.push(`@end${tag}`);
      return L.join("\n");
    };

    if (dtype === "gantt") return framed("gantt", gantt(model, isDark, pal.canvas_bg || "#0D1117"));
    if (dtype === "wbs") return framed("wbs", wbs(model));
    if (dtype === "mindmap") return framed("mindmap", mindmap(model));
    if (dtype === "ebnf") {
      const style = ["<style>", `document { BackGroundColor ${pal.canvas_bg || "#FFFFFF"} }`,
        `ebnf { BackGroundColor ${pal.card_bg || "#F8FAFC"}; LineColor ${pal.accent || "#2563EB"}; FontColor ${pal.fg || "#0F172A"}; LineThickness 1.4 }`,
        `title { FontColor ${pal.title_fg || pal.fg || "#0F172A"}; FontSize 17; FontStyle bold }`, "</style>"];
      return framed("ebnf", arr(model.rules).map(S), style);
    }
    if (dtype === "nwdiag") return framed("nwdiag", nwdiag(model, pal.highlight_bg || "#EFF6FF"));
    if (dtype === "chart") return framed("salt", chart(model, id, version, source, unit));

    L.push("@startuml", themeInc, macroInc);
    if (["component", "class", "state"].includes(dtype)) L.push("skinparam linetype ortho", "skinparam nodesep 42", "skinparam ranksep 56");
    L.push(`title ${title}`);
    if (dtype !== "timing") {
      L.push(`$model_meta("${id}", "${version}", "${updated}")`);
      if (source && source !== "未知源") L.push(`$citation("${source}", "${unit}")`);
    }
    L.push("");
    const fn = { activity, sequence, state, component, timing: (m) => timing(m, isDark), class: classModel }[dtype];
    if (!fn) throw new Error(`暂不支持的模型类型: ${dtype}`);
    L.push(...fn(model));
    L.push("@enduml");
    return L.join("\n");
  }

  function activity(m) {
    const o = ["start", ""];
    arr(m.steps).forEach((st) => {
      const t = S(st.type || "action");
      if (t === "action") { o.push(`:${S(st.text)};`); if (st.note) o.push(`note right: ${S(st.note)}`); }
      else if (t === "decision" || t === "condition") {
        o.push(`if (${S(st.condition || st.question || "是否满足判定")}) then (yes)`, `  :${S(st.yes || st.yes_action || "继续流转")};`,
          "else (no)", `  :${S(st.no || st.no_action || "终止或回退")};`, "endif");
      }
    });
    legendBlock(o, m, "floating note right", "end note", "[知识模型约束与未定事项]");
    o.push("", "stop");
    return o;
  }

  function legendBlock(o, m, open, close, head) {
    const u = arr(m.uncertainties);
    if (!u.length) return;
    o.push("", open, `  <b>${head}</b>`);
    u.forEach((x) => o.push(`  • ${S(x)}`));
    o.push(close);
  }

  function sequence(m) {
    const o = [];
    arr(m.participants).forEach((p) => o.push(`${S(p.type || "participant")} "${S(p.name)}" as ${S(p.alias || p.name)}`));
    o.push("");
    const call = (x) => `"${S(x.from)}" -> "${S(x.to)}": ${S(x.content)}`;
    arr(m.messages).forEach((g) => {
      const t = S(g.type || "call");
      if (t === "call") o.push(call(g));
      else if (t === "response") o.push(`"${S(g.from)}" --> "${S(g.to)}": ${S(g.content)}`);
      else if (t === "alt") {
        o.push(`alt ${S(g.condition || "分支场景")}`);
        arr(g.cases).forEach((c) => o.push("  " + call(c)));
        if (arr(g.else_cases).length) { o.push(`else ${S(g.else_condition || "异常或其他")}`); arr(g.else_cases).forEach((c) => o.push("  " + call(c))); }
        o.push("end");
      }
      if (g.note) o.push(`note right of "${S(g.to)}": ${S(g.note)}`);
    });
    return o;
  }

  function chart(m, id, version, source, unit) {
    const mt = m.metrics_table || {};
    const headers = arr(mt.headers).length ? mt.headers : ["指标维度", "旧方案", "DiagramLoop", "复利提升"];
    const o = ["{", `  "知识资产 ID: ${id}  ·  版本: v${version}  ·  计量单位: ${unit}"`, "  .", "  {#",
      "    " + headers.map((h) => `<b>${S(h)}</b>`).join(" | ")];
    arr(mt.rows).forEach((r) => o.push("    " + arr(r).map(S).join(" | ")));
    o.push("  }", "  .");
    if (source) o.push(`  "数据基准来源: ${source}"`);
    if (m.chart_note) o.push(`  "评估备注: ${S(m.chart_note)}"`);
    o.push("}");
    return o;
  }

  function state(m) {
    const o = [];
    arr(m.declared_states).forEach((d) => o.push(`state "${S(d.name)}" as ${S(d.alias)}`));
    const initial = S(m.initial || "初始待命");
    o.push(`[*] --> ${initial}`, "");
    arr(m.composite_states).forEach((cs) => {
      const a = S(cs.alias || S(cs.name).replace(/\s+/g, "_"));
      o.push(`state "${S(cs.name)}" as ${a} {`);
      const regs = arr(cs.regions);
      if (regs.length) {
        regs.forEach((r, i) => {
          if (i > 0) o.push("  --");
          if (r.initial) o.push(`  [*] --> ${S(r.initial)}`);
          arr(r.states).forEach((s) => o.push(`  ${S(s)}`));
          arr(r.transitions).forEach((t) => o.push(`  ${S(t.from)} --> ${S(t.to)}: ${S(t.event)}`));
        });
      } else {
        if (cs.initial) o.push(`  [*] --> ${S(cs.initial)}`);
        arr(cs.transitions).forEach((t) => o.push(`  ${S(t.from)} --> ${S(t.to)}: ${S(t.event)}`));
      }
      o.push("}", "");
    });
    arr(m.transitions).forEach((t) => {
      const label = t.guard ? `[${S(t.guard)}] ${S(t.event)}` : S(t.event);
      o.push(label ? `${S(t.from)} --> ${S(t.to)}: ${label}` : `${S(t.from)} --> ${S(t.to)}`);
    });
    legendBlock(o, m, "legend bottom", "endlegend", "[状态机未定边界与约束]");
    return o;
  }

  function component(m) {
    const o = [];
    arr(m.packages).forEach((p) => {
      const pa = S(p.alias || S(p.name).replace(/\s+/g, "_"));
      o.push(`package "${S(p.name)}" as ${pa}${p.stereotype ? ` <<${S(p.stereotype)}>>` : ""} {`);
      arr(p.components).forEach((c) => {
        const ca = S(c.alias || S(c.name).replace(/\s+/g, "_"));
        const st = c.stereotype ? ` <<${S(c.stereotype)}>>` : "";
        const t = S(c.type || "component");
        if (["database", "queue", "cloud", "node"].includes(t)) o.push(`  ${t} "${S(c.name)}" as ${ca}${st}`);
        else o.push(`  [${S(c.name)}] as ${ca}${st}`);
      });
      arr(p.databases).forEach((d) => o.push(`  database "${S(d.name)}" as ${S(d.alias || S(d.name).replace(/\s+/g, "_"))}`));
      arr(p.interfaces).forEach((d) => o.push(`  () "${S(d.name)}" as ${S(d.alias || S(d.name).replace(/\s+/g, "_"))}`));
      o.push("}", "");
    });
    arr(m.standalone_components).forEach((c) => {
      const ca = S(c.alias || S(c.name).replace(/\s+/g, "_"));
      const st = c.stereotype ? ` <<${S(c.stereotype)}>>` : "";
      const t = S(c.type || "component");
      if (["cloud", "node", "actor"].includes(t)) o.push(`${t} "${S(c.name)}" as ${ca}${t === "actor" ? "" : st}`);
      else o.push(`[${S(c.name)}] as ${ca}${st}`);
    });
    o.push("");
    arr(m.connections).forEach((c) => {
      let label = S(c.desc);
      if (c.desc && c.protocol) label = `${S(c.desc)}\\n<size:10><color:$META_INK>[${S(c.protocol)}]</color></size>`;
      else if (c.protocol) label = `<size:10><color:$META_INK>[${S(c.protocol)}]</color></size>`;
      o.push(label ? `${S(c.from)} --> ${S(c.to)} : ${label}` : `${S(c.from)} --> ${S(c.to)}`);
    });
    legendBlock(o, m, "legend bottom", "endlegend", "[零信任架构约束与未定事项]");
    return o;
  }

  function gantt(m, isDark, canvasBg) {
    const o = [`projectscale ${S(m.scale || "daily")}`];
    if (m.start_date) o.push(`Project starts ${S(m.start_date)}`);
    o.push("");
    const tintDarkBar = (hex) => {
      const c = S(hex).trim();
      if (!isDark || !/^#[0-9a-fA-F]{6}$/.test(c)) return c;
      const n = parseInt(c.slice(1), 16);
      const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
      const lum = [r, g, b].map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); });
      if (0.2126 * lum[0] + 0.7152 * lum[1] + 0.0722 * lum[2] <= 0.18) return c;
      const bn = parseInt(S(canvasBg || "#0D1117").replace(/^#/, ""), 16) || 0x0d1117;
      const br = (bn >> 16) & 255, bg = (bn >> 8) & 255, bb = bn & 255;
      const mix = (a, d) => Math.round(a * 0.66 + d * 0.34).toString(16).padStart(2, "0").toUpperCase();
      return `#${mix(br, r)}${mix(bg, g)}${mix(bb, b)}`;
    };
    arr(m.tasks).forEach((t) => {
      let ln = `[${S(t.name)}] lasts ${S(t.duration || "5 days")}`;
      if (t.color) ln += ` and is colored in ${tintDarkBar(t.color)}`;
      o.push(ln);
      if (t.starts) o.push(`[${S(t.name)}] starts at [${S(t.starts)}]'s end`);
      if (t.progress !== undefined && t.progress !== null) o.push(`[${S(t.name)}] is ${S(t.progress)}% completed`);
    });
    arr(m.milestones).forEach((x) => o.push(`[${S(x.name)}] happens at [${S(x.after)}]'s end`));
    legendBlock(o, m, "note bottom", "end note", "[项目里程碑交付窗口与不确定项]");
    return o;
  }

  function timing(m, isDark) {
    const o = [];
    arr(m.signals).forEach((s) => {
      const a = S(s.alias || S(s.name).replace(/\s+/g, "_"));
      if (S(s.type) === "clock") o.push(`clock "${S(s.name)}" as ${a} with period ${S(s.period || 50)}`);
      else o.push(`${S(s.type || "robust")} "${S(s.name)}" as ${a}`);
    });
    o.push("");
    arr(m.timeline).forEach((pt) => {
      o.push(`@${S(pt.at)}`);
      arr(pt.events).forEach((e) => o.push(`${S(e.target)} is ${S(e.state)}`));
    });
    arr(m.highlights).forEach((h) => o.push(`highlight ${S(h.from)} to ${S(h.to)} ${isDark ? "#3B2F13" : "#FEF3C7"} : ${S(h.label)}`));
    if (m.caption) o.push(`caption ${S(m.caption)}`);
    return o;
  }

  function classModel(m) {
    const o = [];
    arr(m.packages).forEach((p) => {
      o.push(`package "${S(p.name)}" as ${S(p.alias || S(p.name).replace(/\s+/g, "_"))} {`);
      arr(p.elements).forEach((e) => {
        o.push(`  ${S(e.kind || "class")} "${S(e.name)}" as ${S(e.alias || S(e.name).replace(/\s+/g, "_"))}${e.stereotype ? ` <<${S(e.stereotype)}>>` : ""} {`);
        arr(e.attributes).forEach((a) => o.push(`    ${S(a)}`));
        arr(e.methods).forEach((a) => o.push(`    ${S(a)}`));
        o.push("  }");
      });
      o.push("}", "");
    });
    arr(m.relations).forEach((r) => o.push(`${S(r.from)} ${S(r.type || "-->").trim()} ${S(r.to)}${r.label ? ` : ${S(r.label)}` : ""}`));
    const inv = arr(m.invariants);
    if (inv.length) {
      o.push("", `note ${m.invariants_target ? `right of ${S(m.invariants_target)}` : "bottom"}`, "  <b>[领域约束与不变量 (Invariants)]</b>");
      inv.forEach((x) => o.push(`  • ${S(x)}`));
      o.push("end note");
    }
    legendBlock(o, m, "legend bottom", "endlegend", "[领域建模未决与演进边界]");
    return o;
  }

  function nwdiag(m, bg) {
    const o = ["nwdiag {"];
    arr(m.networks).forEach((n) => {
      o.push(`  network ${S(n.name)} {`);
      if (n.address) o.push(`    address = "${S(n.address)}"`);
      o.push(`    color = "${bg}"`);
      arr(n.nodes).forEach((nd) => {
        const at = [];
        if (nd.address) at.push(`address = "${S(nd.address)}"`);
        if (nd.shape) at.push(`shape = "${S(nd.shape)}"`);
        if (nd.description) at.push(`description = "${S(nd.description)}"`);
        o.push(`    ${S(nd.name)}${at.length ? ` [${at.join(", ")}]` : ""}`);
      });
      o.push("  }");
    });
    o.push("}");
    return o;
  }

  function wbs(m) {
    const o = [`* ${S(m.root || "WBS 项目分解")}`];
    arr(m.nodes).forEach((n) => o.push(`${"*".repeat(Number(n.level) || 2)} ${S(n.text)}`));
    return o;
  }

  function mindmap(m) {
    const o = [`* ${S(m.root || "核心脑图")}`];
    arr(m.nodes).forEach((n) => {
      const side = S(n.side || "+");
      const lvl = Number(n.level) || 2;
      o.push(`${side === "+" || side === "-" ? side.repeat(lvl) : "*".repeat(lvl)} ${S(n.text)}`);
    });
    return o;
  }

  /* ---------------- Self-contained include resolver ---------------- */
  const START_RE = /^\s*@start(\w+)/im;
  const THEME_INC_RE = /^[ \t]*!include\s+\S*templates\/(?:style\.puml|themes\/([\w./-]+?)\.puml)[ \t]*$/gim;
  const MACRO_INC_RE = /^[ \t]*!include\s+\S*common_macros\.puml[ \t]*$/gim;

  function inferStartTag(body, category) {
    const c = S(category).toLowerCase();
    if (c === "wbs") return "wbs";
    if (c === "mindmap") return "mindmap";
    const t = body.trim();
    if (t.startsWith("{") || t.startsWith("[")) return "json";
    return "uml";
  }

  const DEPRECATED_PAD_RE = /^[ \t]*(?:skinparam[ \t]+)?(?:ParticipantPadding|BoxPadding|Padding)\b[ \t]+\d+[^\r\n]*$/gim;

  function sanitizeDeprecatedSkinparams(src) {
    if (!src) return "";
    const pm = src.match(/^[ \t]*(?:skinparam[ \t]+)?ParticipantPadding[ \t]+(\d+)/im);
    const bm = src.match(/^[ \t]*(?:skinparam[ \t]+)?BoxPadding[ \t]+(\d+)/im);
    let cleaned = src.replace(DEPRECATED_PAD_RE, "");
    if (pm || bm) {
      const pRule = `participant { Padding ${pm ? pm[1] : 20} } box { Padding ${bm ? bm[1] : 18} }`;
      if (/sequenceDiagram\s*\{/i.test(cleaned)) {
        if (!/sequenceDiagram\s*\{[\s\S]*?\bparticipant\s*\{/i.test(cleaned)) {
          cleaned = cleaned.replace(/sequenceDiagram\s*\{/i, (m0) => `${m0}\n  ${pRule}`);
        }
      } else if (/<\s*style\s*>/i.test(cleaned)) {
        cleaned = cleaned.replace(/<\s*style\s*>/i, (m0) => `${m0}\nsequenceDiagram { ${pRule} }`);
      } else {
        cleaned += `\n<style>\nsequenceDiagram { ${pRule} }\n</style>`;
      }
    }
    return cleaned;
  }

  function synthesizeStyleBlock(themeSrc, meta) {
    const cleaned = sanitizeDeprecatedSkinparams(themeSrc);
    if (/<\s*style\s*>/i.test(cleaned) || !meta || !meta.palette) return cleaned;
    const p = meta.palette;
    const rootFg = meta.is_dark ? "#FFFFFF" : "#0F172A";
    return `${cleaned}\n<style>\ndocument { BackGroundColor ${p.canvas_bg}; Margin 12 }\n` +
      `sequenceDiagram { participant { Padding 20 } box { Padding 18 } }\n` +
      `mindmapDiagram { node { BackgroundColor ${p.card_bg}; LineColor ${p.border}; FontColor ${p.fg}; RoundCorner 12; Padding 10 }\n` +
      `  :depth(0) { BackgroundColor ${p.accent}; LineColor ${p.accent}; FontColor ${rootFg}; FontStyle bold } }\n` +
      `wbsDiagram { node { BackgroundColor ${p.card_bg}; LineColor ${p.border}; FontColor ${p.fg}; RoundCorner 8 }\n` +
      `  :depth(0) { BackgroundColor ${p.accent}; LineColor ${p.accent}; FontColor ${rootFg}; FontStyle bold } }\n` +
      `jsonDiagram { node { BackgroundColor ${p.card_bg}; LineColor ${p.border}; FontColor ${p.fg} }\n  highlight { BackGroundColor ${p.highlight_bg} } }\n` +
      `ganttDiagram { task { BackGroundColor ${p.accent}; LineColor ${p.accent}; FontColor ${p.fg} } }\n</style>`;
  }

  /* opts: { category, themeId (override), fallbackThemeId, themeSource, themeMeta, macrosSource } */
  function buildSelfContainedPuml(raw, opts) {
    let body = S(raw).replace(/\r\n/g, "\n").trim();
    if (!body) throw new Error("PlantUML 源码为空");
    if (/!include(?:url|sub|_many|_once)?\s+["']?(?:https?|ftp|file):\/\//i.test(body) || /%(?:getenv|load_json|file_exists|dirpath)\b/i.test(body)) {
      throw new Error("安全拦截：源码包含禁止的外部包含或系统函数");
    }
    body = sanitizeDeprecatedSkinparams(body);
    let m = body.match(START_RE);
    let tag;
    if (!m) { tag = inferStartTag(body, opts.category); body = `@start${tag}\n${body}\n@end${tag}`; }
    else tag = m[1].toLowerCase();

    if (tag === "uml") {
      if (/^[ \t]*nwdiag[ \t]*\{/im.test(body)) {
        tag = "nwdiag";
        body = body.replace(/^\s*@startuml\b/im, "@startnwdiag").replace(/^\s*@enduml\b/im, "@endnwdiag");
      } else if (/^[ \t]*salt[ \t]*\n[ \t]*\{/im.test(body)) {
        tag = "salt";
        body = body
          .replace(/^\s*@startuml\b/im, "@startsalt")
          .replace(/^[ \t]*salt[ \t]*\n([ \t]*\{)/im, "$1")
          .replace(/^\s*@enduml\b/im, "@endsalt");
      }
    }

    const hadTheme = (body.match(new RegExp(THEME_INC_RE.source, "im")) || [])[0];
    const hadThemeId = hadTheme
      ? (/templates\/style\.puml/i.test(hadTheme)
          ? "classic_ivory"
          : ((hadTheme.match(/themes\/([\w./-]+?)\.puml/i) || [])[1] || "classic_ivory").split("/").pop())
      : null;
    const usedThemeId = opts.themeId || hadThemeId || opts.fallbackThemeId || "classic_ivory";
    const needsMacros = /\$(?:model_meta|citation|status_badge)\s*\(/.test(body);

    body = body.replace(THEME_INC_RE, "").replace(MACRO_INC_RE, "");
    const stripIncludeAndComments = (s) =>
      S(s)
        .replace(/^[ \t]*!include\b.*$/gim, "")
        .replace(/^[ \t]*'.*$/gm, "");
    const inject = [];
    if (tag !== "ebnf" && opts.themeSource) inject.push(synthesizeStyleBlock(stripIncludeAndComments(opts.themeSource), opts.themeMeta));
    if (needsMacros && opts.macrosSource) inject.push(stripIncludeAndComments(opts.macrosSource));
    const injected = inject.join("\n");
    body = body.replace(/^[ \t]*'.*!include.*$/gim, "").replace(START_RE, (full) => `${full.trim()}\n${injected}`);
    return { puml: body, themeId: usedThemeId, tag };
  }

  /* ---------------- SVG beautifier (browser port, reduced) ---------------- */
  const FONT_STACK = "Inter, 'Plus Jakarta Sans', 'Noto Sans SC', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei UI', system-ui, -apple-system, sans-serif";

  function beautifySvg(svg) {
    if (!svg || !/^\s*<svg/.test(svg) || svg.includes('data-ap-beautified="1"')) return svg;
    if (svg.includes(">Syntax Error") || svg.includes("Cannot include ")) return svg;
    let out = svg
      .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "")
      .replace(/<script\b[^>]*\/>/gi, "")
      .replace(/<style\b[^>]*>[^<]*(?:\.elem,\s*\.link\s*\{\s*opacity:\s*0\.3|data-mouse-over-selected|path:hover\s*\{)[\s\S]*?<\/style>/gi, "")
      .replace(/font-family="[^"]*"/g, `font-family="${FONT_STACK}"`);
    let bg = "#FFFFFF";
    const defsIdx = out.indexOf("</defs>");
    const bodyHead = defsIdx >= 0 ? out.slice(defsIdx, defsIdx + 3600) : out.slice(0, 3600);
    const mb = out.slice(0, 700).match(/background\s*:\s*(#[0-9a-fA-F]{6})/);
    if (mb) bg = mb[1].toUpperCase();
    else {
      const mr = bodyHead.match(/<rect\s+fill="(#[0-9a-fA-F]{6})"[^>]*x="0"\s+y="0"/);
      if (mr) bg = mr[1].toUpperCase();
    }
    const vb = out.slice(0, 700).match(/viewBox="(-?[\d.]+)\s+(-?[\d.]+)\s+([\d.]+)\s+([\d.]+)"/);
    let backdrop = "";
    if (vb) {
      const nx = Math.round(parseFloat(vb[1]) - 24), ny = Math.round(parseFloat(vb[2]) - 20);
      const nw = Math.round(parseFloat(vb[3]) + 48), nh = Math.round(parseFloat(vb[4]) + 40);
      const openEnd = out.indexOf(">");
      const openTag = openEnd > 0 ? out.slice(0, openEnd) : out.slice(0, 400);
      out = out.replace(/viewBox="[^"]*"/, `viewBox="${nx} ${ny} ${nw} ${nh}"`);
      if (/\bwidth="/.test(openTag)) {
        out = out.replace(/\bwidth="[\d.]+px"/, `width="${nw}px"`).replace(/\bheight="[\d.]+px"/, `height="${nh}px"`);
      } else {
        out = out.replace('viewBox="', `width="${nw}px" height="${nh}px" viewBox="`);
      }
      if (/style="width:/.test(openTag)) {
        out = out.replace(/style="width:[\d.]+px;height:[\d.]+px;([^"]*)"/, `style="width:${nw}px;height:${nh}px;background:${bg};"`);
      } else if (!/\bstyle=/.test(openTag)) {
        out = out.replace('viewBox="', `style="width:${nw}px;height:${nh}px;background:${bg};" viewBox="`);
      }
      const firstBgRe = /<rect\s+fill="#[0-9a-fA-F]{6}"\s+height="[\d.]+"\s+style="stroke:none;[^"]*"\s+width="[\d.]+"\s+x="0"\s+y="0"\s*\/>/;
      if (firstBgRe.test(out)) {
        out = out.replace(firstBgRe, `<rect class="ap-canvas-bg" fill="${bg}" height="${nh}" style="stroke:none;stroke-width:1.0;" width="${nw}" x="${nx}" y="${ny}"/>`);
      } else {
        backdrop = `<rect class="ap-canvas-bg" fill="${bg}" height="${nh}" style="stroke:none;" width="${nw}" x="${nx}" y="${ny}"/>`;
      }
    }
    out = out.replace(/<rect\b([^>]*?)\/>/g, (full, attrs) => {
      if (/ap-canvas-bg|fill="none"|fill-opacity=|stroke:none/.test(attrs)) return full;
      const w = parseFloat((attrs.match(/\bwidth="([\d.]+)"/) || [])[1]);
      const h = parseFloat((attrs.match(/\bheight="([\d.]+)"/) || [])[1]);
      if (!(w > 18 && h > 18)) return full;
      let a = attrs.replace(/\brx="(\d+(?:\.\d+)?)"\s+ry="\d+(?:\.\d+)?"/, (x, r) => (parseFloat(r) >= 1.5 && parseFloat(r) < 10 ? `rx="${h >= 32 ? 10 : 7}" ry="${h >= 32 ? 10 : 7}"` : x));
      if (!(w > 520 && h > 240) && !/class=/.test(a)) a += ' class="ap-card"';
      return `<rect${a}/>`;
    });
    const filter = '<filter id="ap-card-shadow" x="-15%" y="-15%" width="130%" height="136%"><feGaussianBlur in="SourceAlpha" stdDeviation="2.4" result="b"/><feOffset in="b" dx="0" dy="1.6" result="o"/><feColorMatrix in="o" type="matrix" values="0 0 0 0 0.06  0 0 0 0 0.09  0 0 0 0 0.16  0 0 0 0.12 0" result="s"/><feMerge><feMergeNode in="s"/><feMergeNode in="SourceGraphic"/></feMerge></filter>';
    const css = '<style type="text/css"><![CDATA[svg{text-rendering:geometricPrecision;shape-rendering:geometricPrecision}.ap-card{filter:url(#ap-card-shadow)}path[fill="none"],line{stroke-linecap:round;stroke-linejoin:round}text{letter-spacing:0.01em}]]></style>';
    if (out.includes("<defs/>")) out = out.replace("<defs/>", () => `<defs>${filter}${css}</defs>`);
    else if (out.includes("<defs>")) out = out.replace("<defs>", () => `<defs>${filter}${css}`);
    else out = out.replace(/(<svg\b[^>]*>)/, (m0) => `${m0}<defs>${filter}${css}</defs>`);
    if (backdrop && !/class="ap-canvas-bg"/.test(out)) out = out.replace("<g>", () => `<g>${backdrop}`);
    return out.replace("<svg ", '<svg data-ap-beautified="1" ');
  }

  function extractPumlMeta(rawPuml, fallbackId) {
    const text = S(rawPuml);
    let theme = "classic_ivory";
    const incM = text.match(/^[ \t]*!include\s+\S*templates\/(style\.puml|themes\/([\w./-]+?)\.puml)/im);
    if (incM) {
      theme = /^style\.puml$/i.test(incM[1]) ? "classic_ivory" : (incM[2] || "classic_ivory").split("/").pop().toLowerCase();
    }
    let title = S(fallbackId || "未命名模型");
    const tm = text.match(/^[ \t]*title[ \t]+(.+?)[ \t]*$/im);
    if (tm) {
      const c = tm[1].replace(/<[^>]+>/g, "").trim().replace(/^["']|["']$/g, "");
      if (c) title = c;
    } else {
      const rm = text.match(/^[ \t]*\*(?:\[[^\]]*\])?[ \t]+(.+?)[ \t]*$/m);
      if (rm) {
        const c = rm[1].replace(/<[^>]+>/g, "").trim().replace(/^["']|["']$/g, "");
        if (c) title = c;
      }
    }
    const low = text.toLowerCase();
    let diagram_type = "component";
    if (low.includes("@startwbs")) diagram_type = "wbs";
    else if (low.includes("@startmindmap")) diagram_type = "mindmap";
    else if (low.includes("@startgantt")) diagram_type = "gantt";
    else if (low.includes("@startebnf")) diagram_type = "ebnf";
    else if (low.includes("@startnwdiag") || /^[ \t]*nwdiag[ \t]*\{/m.test(low)) diagram_type = "nwdiag";
    else if (low.includes("@startsalt") || /^[ \t]*salt\b/m.test(low)) diagram_type = "chart";
    else if (low.includes("@startjson") || /^[ \t]*json[ \t]+\w+/m.test(low)) diagram_type = "json";
    else if (/^[ \t]*(?:clock|robust|concise)[ \t]+/m.test(low)) diagram_type = "timing";
    else if (/^[ \t]*(?:class|interface|enum|abstract)[ \t]+/m.test(low)) diagram_type = "class";
    else if (/^[ \t]*state[ \t]+|^[ \t]*\[\*\][ \t]*--?>/m.test(low)) diagram_type = "state";
    else if (/^[ \t]*start[ \t]*$|^[ \t]*:[^;\n]+;/m.test(text)) diagram_type = "activity";
    else if (/^[ \t]*(?:participant|actor|boundary|control|entity)\b|->|-->/m.test(text)) diagram_type = "sequence";
    return { theme, title, diagram_type };
  }

  function applyThemeDirectiveToPuml(rawPuml, themeId, themeMeta) {
    let text = S(rawPuml).replace(/\r\n/g, "\n");
    const tid = S(themeId || "classic_ivory").trim().toLowerCase();
    const rel = (themeMeta && themeMeta.rel_path) || (tid === "classic_ivory" ? "templates/style.puml" : `templates/themes/${tid}.puml`);
    const incLine = `!include ${rel}`;
    if (/^\s*@startebnf\b/im.test(text) && themeMeta && themeMeta.palette) {
      const p = themeMeta.palette;
      const st = `<style>\ndocument { BackGroundColor ${p.canvas_bg || "#FAF8F3"} }\nebnf { BackGroundColor ${p.card_bg || "#FFFFFF"}; LineColor ${p.accent || "#211551"}; FontColor ${p.fg || "#1B1836"}; LineThickness 1.4 }\ntitle { FontColor ${p.title_fg || p.fg || "#1B1836"}; FontSize 17; FontStyle bold }\n</style>`;
      if (/<\s*style\s*>[\s\S]*?<\s*\/\s*style\s*>/i.test(text)) {
        return text.replace(/<\s*style\s*>[\s\S]*?<\s*\/\s*style\s*>/i, st);
      }
      return text.replace(/^(\s*@startebnf\b[^\n]*)/im, `$1\n${st}`);
    }
    const incRe = /^[ \t]*!include\s+\S*templates\/(?:style\.puml|themes\/[\w./-]+?\.puml)[ \t]*$/im;
    if (incRe.test(text)) {
      return text.replace(incRe, incLine);
    }
    if (START_RE.test(text)) {
      return text.replace(/^(\s*@start\w+\b[^\n]*)/im, `$1\n${incLine}`);
    }
    return `${incLine}\n${text}`;
  }

  root.AutoPlantWeb = {
    parseYamlLite, compileYamlModelToPuml, buildSelfContainedPuml, beautifySvg, synthesizeStyleBlock,
    extractPumlMeta, applyThemeDirectiveToPuml,
  };
})(typeof window !== "undefined" ? window : globalThis);
