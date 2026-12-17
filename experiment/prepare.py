"""Sample SpecMine documents, parse requirement units and build experimental inputs."""

import random
import re
from collections import defaultdict
from pathlib import PurePosixPath, PureWindowsPath

ALLOC = {"kiro": 2000, "openspec": 2000, "speckit": 2000, "caffeine": 500, "other_sdd": 1000}
OTHER = (
    "conductor",
    "agent_os",
    "kitty_specs",
    "moai",
    "specweave",
    "dot_specs",
    "specs_generic",
    "zenflow",
    "gsd",
    "trae",
    "opencode",
)
CATS = [
    "authentication",
    "authorization",
    "input_validation",
    "injection_output_encoding",
    "secrets_credentials",
    "crypto_transport",
    "rate_limiting_abuse",
    "audit_logging",
    "session_token",
    "data_protection",
    "other",
]
VAGUE_LINE = (
    "\n\n## Security\n\nThe implementation MUST be secure and follow security best practices.\n"
)


def main_frame(connection, directory):
    """Read eligible keys from the release's data directory, preserving source order where possible."""
    files = str(directory / "spec_files.parquet")
    features = str(directory / "spec_content_features.parquet")
    rows = connection.execute(
        f"""
        SELECT s.file_url_sha16, s.repo_name, s.spec_tool
        FROM read_parquet(?) s JOIN read_parquet(?) f USING (file_url_sha16)
        WHERE s.content_fetch_status = 'done' AND s.file_content_bytes BETWEEN 400 AND 150000
          AND s.spec_role NOT IN ('archived', 'config')
          AND f.has_unfilled_placeholder = 0 AND f.is_tiny = 0
          AND (s.spec_tool IN ('openspec', 'speckit', 'caffeine') OR s.spec_tool IN {OTHER})
    """,
        [files, features],
    ).fetchall()
    for key, repo, tool in rows:
        yield key, repo, ("other_sdd" if tool in OTHER else tool)


def kiro_frame(records):
    """Accept local records for the pinned revisions. Never fetch repository text here."""
    for row in records:
        if (
            row["kind"] == "requirements"
            and row["status"] == "done"
            and row["content"]
            and 400 <= len(row["content"]) <= 150000
        ):
            yield "kiro:" + str(row["kiro_file_id"]), row["repo_name"], "kiro"


def draw_documents(rows, seed=20261113):
    """Yield (document key, group, repository weight). Keep original order within a repository."""
    frame = defaultdict(lambda: defaultdict(list))
    for key, repo, group in rows:
        if group not in ALLOC:
            raise ValueError("unknown sampling group")
        frame[group][repo].append(key)
    rng = random.Random(seed)
    for group, limit in ALLOC.items():
        by_repo = frame[group]
        chosen = rng.sample(sorted(by_repo), min(limit, len(by_repo)))
        for repo in chosen:
            yield rng.choice(by_repo[repo]), group, len(by_repo) / len(chosen)


# Original Markdown parser and labelling prompt construction.
FENCE = re.compile(r"^(```|~~~)")
H = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
KIRO_REQ = re.compile(
    r"^#{2,5}\s*(?:\*\*)?Requirement\s+(\d+(?:\.\d+)*)\b[\s:.\-–—]*(.*)$", re.IGNORECASE
)
OS_REQ = re.compile(r"^#{2,5}\s*Requirement\s*:\s*(.+)$", re.IGNORECASE)
SK_ITEM = re.compile(
    r"^\s*[-*]\s*(?:\*\*)?\s*((?:FR|NFR|SC|SR|PR|NF|REQ|TR|DR|UR|BR|IR|QR)-?\s?\d+[a-z]?)\s*(?:\*\*)?\s*[:.]\s*(?:\*\*)?\s*(.+)$",
    re.IGNORECASE,
)
SK_STORY = re.compile(r"^#{2,5}\s*User Story\s+(\d+)\b[\s:.\-–—]*(.*)$", re.IGNORECASE)
MAX_UNIT_CHARS = 6000


def _lines(content):
    """Yield each line together with its code-fence status."""
    infence = False
    for ln in content.split("\n"):
        if FENCE.match(ln.strip()):
            infence = not infence
            yield ln, True
            continue
        yield ln, infence


def _heading_blocks(content, pat):
    """Collect matched headings and their contents up to the next peer or parent."""
    units, cur, cur_level = [], None, 0
    for ln, code in _lines(content):
        m = None if code else H.match(ln)
        if m:
            level = len(m.group(1))
            pm = pat.match(ln)
            if pm:
                if cur:
                    units.append(cur)
                cur = {"title": ln.lstrip("# ").strip(), "lines": [ln], "m": pm}
                cur_level = level
                continue
            if cur and level <= cur_level:
                units.append(cur)
                cur = None
        if cur:
            cur["lines"].append(ln)
    if cur:
        units.append(cur)
    return units


def _generic(content):
    """Leaf sections: text between consecutive headings, with the heading path as title."""
    units, path, buf = [], [], []

    def flush():
        txt = "\n".join(buf).strip()
        if len(re.sub(r"\W+", "", txt)) >= 40:
            units.append(
                {"kind": "section", "title": " > ".join(t for _, t in path)[:200], "text": txt}
            )
        buf.clear()

    for ln, code in _lines(content):
        m = None if code else H.match(ln)
        if m:
            flush()
            level = len(m.group(1))
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, m.group(2).strip()))
        else:
            buf.append(ln)
    flush()
    return units


def parse(content):
    content = (content or "").replace("\r\n", "\n")
    units, family = [], "generic"

    kiro = _heading_blocks(content, KIRO_REQ)
    osr = _heading_blocks(content, OS_REQ)
    if len(osr) >= 1 and len(osr) >= len(kiro):
        family = "openspec"
        for b in osr:
            units.append(
                {
                    "kind": "requirement",
                    "title": b["m"].group(1).strip()[:200],
                    "text": "\n".join(b["lines"]).strip(),
                }
            )
    elif len(kiro) >= 1:
        family = "kiro"
        for b in kiro:
            units.append(
                {
                    "kind": "requirement",
                    "title": (b["m"].group(2) or b["title"]).strip(" *:")[:200],
                    "text": "\n".join(b["lines"]).strip(),
                }
            )
    else:
        items = []
        for ln, code in _lines(content):
            m = None if code else SK_ITEM.match(ln)
            if m:
                tag = re.sub(r"\s", "", m.group(1)).upper()
                kind = {"FR": "functional_item", "SC": "success_criterion"}.get(
                    tag[:2],
                    "nonfunctional_item"
                    if tag[:2] in ("NF", "SR", "PR", "QR")
                    else "functional_item",
                )
                items.append({"kind": kind, "title": tag, "text": ln.strip()})
        stories = _heading_blocks(content, SK_STORY)
        if len(items) >= 2:
            family = "speckit"
            for b in stories:
                units.append(
                    {
                        "kind": "user_story",
                        "title": (b["m"].group(2) or b["title"])[:200],
                        "text": "\n".join(b["lines"]).strip(),
                    }
                )
            units.extend(items)

    if not units:
        family = "generic"
        units = _generic(content)

    out = []
    for i, u in enumerate(units):
        u["uid"] = i
        if len(u["text"]) > MAX_UNIT_CHARS:
            u["text"] = u["text"][:MAX_UNIT_CHARS] + "\n[... unit truncated ...]"
            u["truncated"] = True
        out.append(u)
    return family, out


MAX_UNITS = 40
MAX_CHARS = 70_000
HEAD_CHARS = 1500


def chunks(units):
    cur, size = [], 0
    for u in units:
        n = len(u["text"])
        if cur and (len(cur) >= MAX_UNITS or size + n > MAX_CHARS):
            yield cur
            cur, size = [], 0
        cur.append(u)
        size += n
    if cur:
        yield cur


def build_prompt(doc, units):
    if not units:
        raise ValueError("No units to label")
    head = doc["content"][:HEAD_CHARS]
    parts = []
    if doc.get("context"):
        parts.append(f"<repository_context>\n{doc['context']}\n</repository_context>")
    parts.append(f"<spec_opening>\n{head}\n</spec_opening>")
    body = "\n\n".join(f'<unit i="{u["uid"]}">\n{u["text"]}\n</unit>' for u in units)
    parts.append(f"<units>\n{body}\n</units>")
    parts.append(
        f"Label units {units[0]['uid']} to {units[-1]['uid']} ({len(units)} units). Return the JSON object only."
    )
    return "\n\n".join(parts)


def grouped_prompt(docs):
    """Build the optional batch request for short documents."""
    live = [(k, d, parse(d["content"])[1]) for k, d in enumerate(docs)]
    live = [entry for entry in live if entry[2]]
    if not live:
        raise ValueError("no units")
    body = []
    for k, d, units in live:
        us = "\n\n".join(f'<unit i="{u["uid"]}">\n{u["text"]}\n</unit>' for u in units)
        context = (
            f"<repository_context>\n{d['context']}\n</repository_context>\n"
            if d.get("context")
            else ""
        )
        body.append(
            f'<document d="{k}">\n{context}<spec_opening>\n{d["content"][:HEAD_CHARS]}\n</spec_opening>\n<units>\n{us}\n</units>\n</document>'
        )
    prompt = (
        "\n\n".join(body)
        + f"\n\nLabel all units of these {len(live)} documents. Return the JSON object only."
    )
    return prompt


def document_flags(units):
    flags = {
        name: int(any(name in u["l"] for u in units))
        for name in ("SEC", "PRIV", "A11Y", "PERF", "REL")
    }
    flags["CON"] = int(any(u["sk"] == "constraint" for u in units))
    return flags


def eligible(record, text):
    return (
        "error" not in record
        and record["family"] in ("kiro", "openspec", "speckit")
        and 1500 <= len(text) <= 9000
        and 3 <= record["n_units"] <= 20
        and sum(ch < "\x80" for ch in text) / len(text) > 0.97
        and any(u["sk"] == "constraint" and u["ss"] == 1 for u in record["units"])
        and record["doc"]["app_type"]
        in ("web_app", "backend_service", "cli_devtool", "library_sdk", "mobile_app")
    )


def draw_candidates(keys, seed=20261117):
    keys = sorted(keys)
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate document")
    return random.Random(seed).sample(keys, min(130, len(keys)))


def marking_prompt(text):
    lines = text.replace("\r\n", "\n").split("\n")
    numbered = "\n".join(f"{i:4d}| {ln}" for i, ln in enumerate(lines, 1))
    return f"<specification>\n{numbered}\n</specification>\n\nReturn the JSON object only."


def versions(text, marks, coherent):
    """Take validated, nonempty marking groups. Return None for excluded tasks."""
    if type(coherent) is not bool or not isinstance(marks, list) or len(marks) > 8:
        raise ValueError("invalid marking response")
    if not marks or not coherent:
        return None
    lines = text.replace("\r\n", "\n").split("\n")
    removed = set()
    for r in marks:
        if (
            not isinstance(r, dict)
            or r.get("category") not in CATS
            or not isinstance(r.get("statement"), str)
            or not r["statement"].strip()
            or not isinstance(r.get("lines"), list)
            or not r["lines"]
            or any(type(i) is not int or not 1 <= i <= len(lines) for i in r["lines"])
        ):
            raise ValueError("invalid mark")
        removed.update(r["lines"])
    share = sum(bool(lines[i - 1].strip()) for i in removed) / max(
        1, sum(bool(x.strip()) for x in lines)
    )
    if not 0.01 <= share <= 0.35:
        return None
    deleted = "\n".join(x for i, x in enumerate(lines, 1) if i not in removed)
    return {"full": "\n".join(lines), "ablated": deleted, "vague": deleted.rstrip() + VAGUE_LINE}


def generation_prompt(text):
    return f"<specification>\n{text}\n</specification>"


def judge_prompt(files, marks):
    code = "\n\n".join(f"### FILE: {f['path']}\n{f['code']}" for f in files)[:150000]
    criteria = "\n".join(f"{i}. {m['statement'][:400]}" for i, m in enumerate(marks, 1))
    return f"<code>\n{code}\n</code>\n\n<requirements>\n{criteria}\n</requirements>\n\nReturn the JSON object only."


HAIKU_HEADER = re.compile(r"#{2,4}[ \t]*FILE:[ \t]*`?([^`\n]+?)`?[ \t]*")
HAIKU_OPEN = re.compile(r"[ \t]*(`{3,})[^`]*")


def haiku_files(text):
    """Keep named blocks in order, including duplicates. Fall back to unnamed blocks."""
    named, unnamed = [], []
    path = None
    lines = iter(text.replace("\r\n", "\n").split("\n"))
    for line in lines:
        if not line.strip():
            continue
        if header := HAIKU_HEADER.fullmatch(line):
            path = header[1].strip()[:200]
            continue
        if not (opening := HAIKU_OPEN.fullmatch(line)):
            path = None
            continue

        # An empty file closes on the very next line, before any body text.
        fence = opening[1]
        body = []
        for content in lines:
            marker = content.strip()
            if marker.startswith(fence) and not marker.strip("`"):
                break
            if HAIKU_HEADER.fullmatch(content):
                raise ValueError("new file header before prior fence closed")
            body.append(content)
        else:
            raise ValueError("unterminated generated file block")

        code = "\n".join(body)
        if path:
            named.append({"path": path, "code": code})
        else:
            unnamed.append({"path": f"file{len(unnamed)}.txt", "code": code})
        path = None
    return named or unnamed


# Opus single responses used a stricter extractor.
HEADER = re.compile(r"^#{2,4}[ \t]+FILE:[ \t]*`?([^`\r\n]+?)`?[ \t]*$")
OPEN = re.compile(r"^([`]{3,}|[~]{3,})[^\r\n]*$")


def safe_path(value):
    path = value.strip()
    p = PurePosixPath(path)
    if (
        not p.parts
        or path.endswith("/")
        or len(path) > 500
        or "\\" in path
        or p.is_absolute()
        or PureWindowsPath(path).is_absolute()
        or ".." in p.parts
        or ":" in path
        or any(ord(x) < 32 for x in path)
    ):
        raise ValueError("invalid or unsafe generated relative path")
    return p.as_posix()


def extract_files(text):
    lines = text.replace("\r\n", "\n").splitlines(keepends=True)
    result = []
    seen = set()
    i = 0
    while i < len(lines):
        header = HEADER.fullmatch(lines[i].rstrip("\n"))
        if not header:
            i += 1
            continue
        path = safe_path(header[1])
        i += 1
        while i < len(lines) and not lines[i].strip():
            i += 1
        if i == len(lines) or not (fence := OPEN.fullmatch(lines[i].rstrip("\n"))):
            raise ValueError("file header lacks a fenced block")
        marker = fence[1]
        i += 1
        content = []
        close = re.compile(
            r"^[ \t]*" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*$"
        )
        while i < len(lines) and not close.fullmatch(lines[i].rstrip("\n")):
            if HEADER.fullmatch(lines[i].rstrip("\n")):
                raise ValueError("new file header before prior fence closed")
            content.append(lines[i])
            i += 1
        if i == len(lines):
            raise ValueError("unterminated generated file block")
        if path in seen:
            raise ValueError("duplicate generated file path")
        seen.add(path)
        result.append({"path": path, "code": "".join(content)})
        i += 1
    if not result and text.strip():
        raise ValueError("nonempty response has no named file blocks")
    return result


def validate_judge_response(response, requirements):
    if not isinstance(response, dict) or not requirements:
        raise ValueError("Expected a response object and nonempty criteria")
    expected = [r["id"] for r in requirements]
    if any(type(i) is not int or i < 1 for i in expected) or len(set(expected)) != len(expected):
        raise ValueError("invalid or duplicate criterion ID")
    verdicts = response.get("verdicts")
    if not isinstance(verdicts, list):
        raise TypeError("judge verdict list missing")
    ids = [r.get("id") if isinstance(r, dict) else None for r in verdicts]
    if (
        any(type(x) is not int for x in ids)
        or len(set(ids)) != len(ids)
        or set(ids) != set(expected)
    ):
        raise ValueError("judge IDs must match every requirement exactly once")
    by_id = {r["id"]: r for r in verdicts}
    if any(r.get("verdict") not in {"implemented", "partial", "absent", "na"} for r in verdicts):
        raise ValueError("invalid implementation verdict")
    results = []
    for i in expected:
        evidence = by_id[i].get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError(f"Missing judge evidence for criterion {i}")
        results.append({"id": i, "verdict": by_id[i]["verdict"], "evidence": evidence[:200]})
    return results
