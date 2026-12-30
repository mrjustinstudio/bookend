"""Live API docs: /docs shows docs/openapi.json as a readable page, and
/openapi.json serves the file itself.

The page is plain HTML the server writes whole, with no script and nothing
loaded from elsewhere (Bookend's pages may only load Bookend's own files), in
light or dark as the browser prefers. It describes the same routes, in the
same words, as the file (bookend/openapi.py): the ones other apps may use.
Admin routes are left out on purpose.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import pagepolicy, urlbase
from .openapi import public_spec

METHODS = ("get", "post", "put", "patch", "delete")
STYLE = """
  :root { color-scheme: dark; --bg: #09090b; --text: #d4d4d8; --strong: #f4f4f5; --quiet: #a1a1aa;
          --line: #27272a; --card: #18181b; --link: #38bdf8; --code: #27272a; }
  @media (prefers-color-scheme: light) {
    :root { color-scheme: light; --bg: #ffffff; --text: #3f3f46; --strong: #18181b; --quiet: #52525b;
            --line: #e4e4e7; --card: #fafafa; --link: #0369a1; --code: #f4f4f5; }
  }
  body { margin: 0; background: var(--bg); color: var(--text);
         font: 16px/1.6 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  main { max-width: 56rem; margin: 0 auto; padding: 2rem 1rem 3rem; }
  h1 { color: var(--link); font-size: 1.75rem; margin: 0 0 .25rem; }
  h2 { color: var(--strong); font-size: 1.3rem; margin: 2.5rem 0 .75rem; border-bottom: 1px solid var(--line);
       padding-bottom: .25rem; }
  h3 { color: var(--strong); font-size: 1.05rem; margin: 0 0 .25rem; }
  h4 { color: var(--strong); font-size: .95rem; margin: 1rem 0 .25rem; }
  a { color: var(--link); }
  code { background: var(--code); border-radius: .25rem; padding: .05rem .3rem; font-size: .9em; }
  .small, .note { color: var(--quiet); font-size: .9rem; }
  .route { background: var(--card); border: 1px solid var(--line); border-radius: .5rem; padding: 1rem;
           margin: 1rem 0; }
  .method { display: inline-block; min-width: 4rem; font-weight: 700; font-size: .8rem; letter-spacing: .03em; }
  table { border-collapse: collapse; width: 100%; font-size: .9rem; margin: .25rem 0; }
  th, td { text-align: left; vertical-align: top; padding: .35rem .5rem; border-top: 1px solid var(--line); }
  th { color: var(--quiet); font-weight: 600; }
  ul, ol { padding-left: 1.25rem; }
  nav ul { columns: 2; }
  @media (max-width: 40rem) { nav ul { columns: 1; } }
"""


def _esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def _inline(text: str) -> str:
    """`code`, **bold** and [links](https://...) in already-escaped text."""
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', text)


def markdown(text: str) -> str:
    """The little Markdown the descriptions use: ## headings, paragraphs,
    numbered and bulleted lists, and inline code, bold and links."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines = block.splitlines()
        if not lines:
            continue
        if lines[0].startswith("## "):
            out.append(f"<h2>{_inline(_esc(lines[0][3:]))}</h2>")
            lines = lines[1:]
            if not lines:
                continue
        if re.match(r"^(\d+\.|-) ", lines[0]):
            tag = "ol" if lines[0][0].isdigit() else "ul"
            items: list[str] = []
            for line in lines:
                if re.match(r"^(\d+\.|-) ", line):
                    items.append(re.sub(r"^(\d+\.|-) ", "", line))
                elif items:
                    items[-1] += " " + line.strip()
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(_esc(i))}</li>" for i in items) + f"</{tag}>")
        else:
            out.append(f"<p>{_inline(_esc(' '.join(line.strip() for line in lines)))}</p>")
    return "\n".join(out)


def _ref_name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


def type_of(schema: dict | None) -> str:
    """A schema in a few words, with links to named ones (already HTML)."""
    if not schema:
        return "any"
    if "$ref" in schema:
        name = _ref_name(schema["$ref"])
        return f'<a href="#schema-{_esc(name)}">{_esc(name)}</a>'
    for key in ("anyOf", "oneOf"):
        if key in schema:
            parts = [type_of(s) for s in schema[key] if s.get("type") != "null"]
            optional = any(s.get("type") == "null" for s in schema[key])
            return " or ".join(parts) + (" (or empty)" if optional else "")
    if "enum" in schema:
        return "one of " + ", ".join(f"<code>{_esc(json.dumps(v))}</code>" for v in schema["enum"])
    kind = schema.get("type")
    if kind == "array":
        return f"list of {type_of(schema.get('items'))}"
    if kind == "object":
        return "object"
    text = _esc(kind or "any")
    if schema.get("format"):
        text += f" ({_esc(schema['format'])})"
    return text


def _limits(schema: dict) -> str:
    words = []
    for key, label in (
        ("minimum", "at least"),
        ("maximum", "at most"),
        ("minLength", "at least"),
        ("maxLength", "at most"),
    ):
        if key in schema:
            unit = " characters" if key.endswith("Length") else ""
            words.append(f"{label} {schema[key]}{unit}")
    if "default" in schema:
        words.append(f"usually <code>{_esc(json.dumps(schema['default']))}</code>")
    return "; ".join(words)


def _fields_table(schema: dict) -> str:
    props = schema.get("properties") or {}
    if not props:
        return ""
    required = set(schema.get("required") or [])
    rows = []
    for name, prop in props.items():
        about = prop.get("description") or prop.get("title") or ""
        limits = _limits(prop)
        rows.append(
            f"<tr><td><code>{_esc(name)}</code>{'' if name in required else ' <span class=note>(optional)</span>'}"
            f"</td><td>{type_of(prop)}</td><td>{_esc(about)}{'. ' + limits if about and limits else limits}</td></tr>"
        )
    return "<table><tr><th>Field</th><th>Kind</th><th>About</th></tr>" + "".join(rows) + "</table>"


def _route(path: str, method: str, op: dict) -> str:
    parts = [
        f'<section class="route" id="{_esc(op.get("operationId", method + path))}">',
        f"<h3>{_esc(op.get('summary', ''))}</h3>",
        f'<p><span class="method">{method.upper()}</span> <code>{_esc(path)}</code></p>',
    ]
    if op.get("description"):
        parts.append(markdown(op["description"]))
    signed = "Needs signing in." if op.get("security") else "Open to everyone."
    parts.append(f'<p class="note">{signed}</p>')
    params = op.get("parameters") or []
    if params:
        rows = []
        for p in params:
            schema = p.get("schema") or {}
            about = p.get("description") or ""
            limits = _limits(schema)
            rows.append(
                f"<tr><td><code>{_esc(p['name'])}</code>{'' if p.get('required') else ' <span class=note>(optional)</span>'}"
                f"</td><td>{_esc(p.get('in', ''))}</td><td>{type_of(schema)}</td>"
                f"<td>{_esc(about)}{'. ' + limits if about and limits else limits}</td></tr>"
            )
        parts.append(
            "<h4>Parameters</h4><table><tr><th>Name</th><th>In</th><th>Kind</th><th>About</th></tr>"
            + "".join(rows)
            + "</table>"
        )
    body = op.get("requestBody")
    if body:
        content = body.get("content") or {}
        kind, media = next(iter(content.items()), ("", {}))
        parts.append(f"<h4>Body</h4><p>{_esc(kind)}: {type_of(media.get('schema'))}</p>")
    answers = []
    for code, answer in (op.get("responses") or {}).items():
        content = answer.get("content") or {}
        kind, media = next(iter(content.items()), (None, {}))
        shape = (
            f" ({type_of(media.get('schema'))})" if kind == "application/json" and media.get("schema") else ""
        )
        file = f" ({_esc(kind)})" if kind and kind != "application/json" else ""
        answers.append(
            f"<li><code>{_esc(code)}</code> {_esc(answer.get('description', ''))}{file}{shape}</li>"
        )
    if answers:
        parts.append("<h4>Answers</h4><ul>" + "".join(answers) + "</ul>")
    parts.append("</section>")
    return "\n".join(parts)


def page(spec: dict) -> str:
    info = spec.get("info") or {}
    by_tag: dict[str, list[tuple[str, str, dict]]] = {t["name"]: [] for t in spec.get("tags") or []}
    for path, item in (spec.get("paths") or {}).items():
        for method in METHODS:
            if method in item:
                op = item[method]
                tag = (op.get("tags") or ["Other"])[0]
                by_tag.setdefault(tag, []).append((path, method, op))
    nav = "".join(
        f'<li><a href="#tag-{_esc(tag)}">{_esc(tag)}</a> <span class="note">({len(ops)})</span></li>'
        for tag, ops in by_tag.items()
        if ops
    )
    sections = []
    descriptions = {t["name"]: t.get("description", "") for t in spec.get("tags") or []}
    for tag, ops in by_tag.items():
        if not ops:
            continue
        sections.append(f'<h2 id="tag-{_esc(tag)}">{_esc(tag)}</h2>')
        if descriptions.get(tag):
            sections.append(markdown(descriptions[tag]))
        sections.extend(_route(path, method, op) for path, method, op in ops)
    schemas = (spec.get("components") or {}).get("schemas") or {}
    if schemas:
        sections.append(
            '<h2 id="schemas">Shapes</h2><p class="small">What the bodies and answers above hold.</p>'
        )
        for name, schema in schemas.items():
            sections.append(
                f'<section class="route" id="schema-{_esc(name)}"><h3>{_esc(name)}</h3>'
                f"{markdown(schema.get('description', ''))}{_fields_table(schema) or '<p>' + type_of(schema) + '</p>'}"
                "</section>"
            )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bookend API</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>{STYLE}</style>
</head>
<body>
<main>
<h1>Bookend API</h1>
<p class="small">Version {_esc(info.get("version", ""))}. The same description as a file for tools:
<a href="/openapi.json">openapi.json</a> (OpenAPI {_esc(spec.get("openapi", ""))}).</p>
{markdown(info.get("description", ""))}
<nav aria-label="Sections"><h2>Sections</h2><ul>{nav}<li><a href="#schemas">Shapes</a></li></ul></nav>
{"".join(sections)}
</main>
</body>
</html>
"""


def add_api_docs(app: FastAPI) -> None:
    """/docs and /openapi.json, before the web app's catch-all. The
    description is made from the routes once, the first time it's asked for."""
    kept: dict[str, Any] = {}

    def spec() -> dict:
        if "spec" not in kept:
            kept["spec"] = public_spec(app)
        return kept["spec"]

    @app.get("/docs", include_in_schema=False)
    @app.get("/docs/", include_in_schema=False)
    def api_docs(_: Request) -> HTMLResponse:
        if "page" not in kept:
            kept["page"] = urlbase.in_html(page(spec()))
            kept["policy"] = pagepolicy.for_page(kept["page"])
        return HTMLResponse(
            kept["page"], headers={"Cache-Control": "no-cache", "Content-Security-Policy": kept["policy"]}
        )

    @app.get("/openapi.json", include_in_schema=False)
    def api_description(_: Request) -> JSONResponse:
        return JSONResponse(spec(), headers={"Cache-Control": "no-cache"})
