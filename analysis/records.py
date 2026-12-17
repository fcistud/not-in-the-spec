"""Join task, generation and rating records using their recorded identifiers."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

DATA = Path(__file__).resolve().parents[1] / "data"
GENERATORS = ("haiku_agent", "opus_agent", "haiku_single", "opus_single")
JUDGES = ("haiku", "opus")
ARMS = "ODR"


def read(path):
    with (DATA / path).open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        names = reader.fieldnames
        check(names and len(names) == len(set(names)), f"Missing or duplicate header in {path}")
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Wrong field count in {path} at line {reader.line_num}")
            rows.append(row)
        return rows


def check(condition, message):
    if not condition:
        raise ValueError(message)


def key(row):
    return (int(row["cluster"]), row["configuration"], row["condition"], int(row["replicate"]))


def indexed(rows, identifier):
    index = {}
    for row in rows:
        item = identifier(row)
        check(item not in index, f"Duplicate record {item!r}")
        index[item] = row
    return index


def read_output(archive, record):
    name = record["path"]
    body = archive.read(name)
    check(hashlib.sha256(body).hexdigest() == record["sha256"], f"Checksum mismatch in {name}")
    files = json.loads(body)
    check(
        isinstance(files, list) and len(files) == int(record["file_count"]), f"File count in {name}"
    )
    for entry in files:
        check(
            isinstance(entry, dict)
            and set(entry) == {"path", "code"}
            and all(isinstance(v, str) for v in entry.values()),
            f"File record in {name}",
        )
    repeated = len({f["path"] for f in files}) < len(files)
    check(int(record["duplicate_path"]) == repeated, f"Duplicate path flag in {name}")
    return files


def check_outputs(runs):
    """Read archive members in memory. Generated paths never become local paths."""
    changes = defaultdict(list)
    for change in read("ablation/masking.csv"):
        changes[change["path"]].append(change)
    archives = defaultdict(list)
    for (c, g, arm, rep), row in runs.items():
        group = "repeat" if rep else g
        expected = f"outputs/{c:03d}/{group}/{arm}.json"
        check(row["archive"] == group + ".zip" and row["path"] == expected, f"Run path {expected}")
        check(row["truncated"] in {"0", "1"}, f"Truncation flag in {expected}")
        if g.endswith("_agent"):
            check(int(row["tool_denials"]) >= 0, f"Tool denials in {expected}")
        else:
            check(row["tool_denials"] == "", f"Tool denials for a single response in {expected}")
        attempts = int(row["failed_attempts"])
        extractions = int(row["failed_extractions"])
        check(0 <= extractions <= attempts, f"Inconsistent failure counts in {expected}")
        archives[group].append(row)
    for group, rows in archives.items():
        with ZipFile(DATA / "ablation/outputs" / (group + ".zip")) as archive:
            check(
                sorted(archive.namelist()) == sorted(r["path"] for r in rows), f"Members in {group}"
            )
            for row in rows:
                files = read_output(archive, row)
                name = row["path"]
                edits = changes.pop(name, [])
                expected = "masked" if edits else ("unchanged" if files else "empty")
                check(row["status"] == expected, f"Masking status in {name}")
                for edit in edits:
                    pos, line = int(edit["file_number"]), int(edit["line"])
                    check(1 <= pos <= len(files) and line >= 1, f"Mask position in {name}")
                    lines = files[pos - 1][edit["field"]].split("\n")
                    check(
                        line <= len(lines) and edit["replacement"] in lines[line - 1],
                        f"Mask in {name} line {line}",
                    )
    check(not changes, "Masking entries without runs")


def check_judgement(row, notes, *, empty, repeat):
    """Require evidence for each completed assessment and only those assessments."""
    for judge in JUDGES:
        unassigned = repeat and judge == "opus"
        valid = {"-"} if unassigned else ({"X"} if empty else set("FPAN"))
        check(row[judge] in valid, f"Invalid verdict from {judge}")
        if empty or unassigned:
            check(judge not in notes, f"Unexpected evidence from {judge}")
        else:
            reason = notes.get(judge)
            check(isinstance(reason, str) and reason.strip(), f"Missing evidence from {judge}")


def load_experiment():
    tasks = indexed(read("ablation/tasks.csv"), lambda r: int(r["cluster"]))
    criteria = indexed(
        read("ablation/criteria.csv"), lambda r: (int(r["cluster"]), int(r["criterion"]))
    )
    check(
        set(tasks) == set(range(1, 106)) and len(criteria) == 353,
        "Expected 105 tasks and 353 criteria",
    )
    sizes = Counter(c for c, _ in criteria)
    check(
        set(sizes) == set(tasks) and all(1 <= i <= sizes[c] <= 8 for c, i in criteria),
        "Missing or invalid criterion ID",
    )
    for item, row in criteria.items():
        check(row["statement"].strip() and row["category"].strip(), f"Empty criterion {item}")
        check(row["wording"] in {"as assessed", "generalised"}, f"Unknown wording for {item}")
    runs = indexed(read("ablation/runs.csv"), key)
    primary = {(c, g, a, 0) for c in tasks for g in GENERATORS for a in ARMS}
    repeats = set(runs) - primary
    check(primary <= runs.keys(), "Incomplete primary generation grid")
    check(
        len(repeats) == 95
        and all(
            (c, "haiku_single", a, 0) in primary and g == "haiku_single" and rep == 1
            for c, g, a, rep in repeats
        ),
        "Unexpected repeats",
    )
    check_outputs(runs)
    verdicts = indexed(read("ablation/judgements.csv"), lambda r: (key(r), int(r["criterion"])))
    with (DATA / "ablation/evidence.jsonl").open(encoding="utf-8") as handle:
        evidence = indexed(map(json.loads, handle), lambda r: (key(r), int(r["criterion"])))
    expected = {(k, i) for k in runs for i in range(1, sizes[k[0]] + 1)}
    check(set(verdicts) == expected, "Missing or unexpected judgement rows")
    assessed = {item for item in expected if int(runs[item[0]]["file_count"]) > 0}
    check(set(evidence) == assessed, "Missing or unexpected evidence rows")
    for item, row in verdicts.items():
        run, criterion = item
        try:
            check_judgement(
                row, evidence.get(item, {}), empty=item not in assessed, repeat=run[3] == 1
            )
        except ValueError as exc:
            raise ValueError(f"{exc} for {run} criterion {criterion}") from exc
    return tasks, criteria, runs, verdicts


def show_output(cluster, configuration, condition, replicate):
    """Print captured records as JSON, escaping terminal controls."""
    rows = indexed(read("ablation/runs.csv"), key)
    record = rows.get((cluster, configuration, condition, replicate))
    if record is None:
        raise ValueError("No run for this combination")
    group = "repeat" if replicate else configuration
    with ZipFile(DATA / "ablation/outputs" / (group + ".zip")) as archive:
        print(json.dumps(read_output(archive, record), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Print the ordered file list for one generation")
    parser.add_argument("cluster", type=int)
    parser.add_argument("configuration", choices=GENERATORS)
    parser.add_argument("condition", choices=list(ARMS))
    parser.add_argument("--repeat", action="store_true")
    args = parser.parse_args()
    show_output(args.cluster, args.configuration, args.condition, int(args.repeat))
