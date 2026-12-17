"""Run one marking, generation or judgement call on user-supplied research inputs."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import prepare

MODELS = {"haiku": "claude-haiku-5-5", "opus": "claude-opus-5-5"}
BUDGET = {"haiku": "0.60", "opus": "5"}
PROMPTS = Path(__file__).with_name("prompts")


def instruction(stage):
    return (PROMPTS / f"{stage}.txt").read_text(encoding="utf-8").removesuffix("\n")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def collect(root):
    """Collect regular files in path order without following generated symlinks."""
    files = []
    for p in sorted(root.rglob("*")):
        if p.name == "SPEC.md" or p.is_symlink() or not p.is_file():
            continue
        if not p.resolve().is_relative_to(root.resolve()) or p.stat().st_size >= 400_000:
            continue
        files.append(
            {
                "path": p.relative_to(root).as_posix(),
                "code": p.read_text(encoding="utf-8", errors="replace"),
            }
        )
    return files


def request(stage, model, text):
    """Invoke the study CLI once. A failed call never produces a no-file verdict."""
    system = instruction(stage)
    agent = stage == "agent"
    identifier = "claude-sonnet-5-5" if stage == "marking" else MODELS[model]
    argv = [
        "claude",
        "-p",
        "--model",
        identifier,
        "--effort",
        "medium",
        "--output-format",
        "json",
        "--no-session-persistence",
        "--strict-mcp-config",
        "--disable-slash-commands",
    ]
    if agent:
        argv.extend(
            [
                "--tools",
                "Read,Write,Edit,Glob,Grep",
                "--permission-mode",
                "acceptEdits",
                "--max-budget-usd",
                BUDGET[model],
            ]
        )
    else:
        argv.extend(["--tools", "", "--system-prompt", system])
    with TemporaryDirectory(prefix="specmine-") as home:
        root = Path(home)
        if agent:
            (root / "SPEC.md").write_bytes(text.encode())
        call = subprocess.run(
            argv,
            input=system if agent else text,
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            timeout=1800,
            check=False,
        )
        if call.returncode:
            raise RuntimeError(f"{stage} exited with status {call.returncode}")
        response = json.loads(call.stdout)
        if (
            not isinstance(response, dict)
            or response.get("subtype") != "success"
            or response.get("is_error")
        ):
            raise RuntimeError(f"{stage} failed for {identifier}")
        info = {
            "model": identifier,
            "stage": stage,
            "effort": "medium",
            "input_sha256": digest(text),
            "instruction_sha256": digest(system),
        }
        if agent:
            return dict(
                **info,
                files=collect(root),
                tool_denials=len(response.get("permission_denials", [])),
            )
        reply = response.get("result")
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("Empty model response")
        info["response_sha256"] = digest(reply)
        if stage == "single":
            extract = prepare.extract_files if model == "opus" else prepare.haiku_files
            return dict(**info, files=extract(reply))
        return dict(**info, response=json.loads(reply))


def mark(text):
    result = request("marking", None, prepare.marking_prompt(text))
    response = result.pop("response")
    marks = response["requirements"]
    versions = prepare.versions(text, marks, response["coherent_without"])
    if versions is None:
        raise ValueError("Task excluded by the coherence, marking or deletion-share rules")
    criteria = [
        {"id": i, "statement": r["statement"][:400], "category": r["category"], "lines": r["lines"]}
        for i, r in enumerate(marks, 1)
    ]
    return dict(**result, requirements=criteria, **versions)


def generate(task, model, mode, arm):
    spec = task[arm]
    text = spec if mode == "agent" else prepare.generation_prompt(spec)
    return dict(**request(mode, model, text), specification_sha256=digest(spec))


def judge(task, output, model):
    marks = task["requirements"]
    if not marks or [r["id"] for r in marks] != list(range(1, len(marks) + 1)):
        raise ValueError("Criteria must be numbered consecutively from one")
    if output["specification_sha256"] not in {
        digest(task[k]) for k in ("full", "ablated", "vague")
    }:
        raise ValueError("The output belongs to another task")
    files = output.get("files")
    if not isinstance(files, list) or any(
        not isinstance(f, dict)
        or not isinstance(f.get("path"), str)
        or not isinstance(f.get("code"), str)
        for f in files
    ):
        raise ValueError("Expected a list of captured files")
    if not files:
        return {"status": "no_files", "verdicts": []}
    prompt = prepare.judge_prompt(files, marks)
    result = request("judge", model, prompt)
    result["verdicts"] = prepare.validate_judge_response(result.pop("response"), marks)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", required=True, help="send input to the paid model service"
    )
    parser.add_argument("--out", required=True, type=Path, help="new local JSON file")
    commands = parser.add_subparsers(dest="stage", required=True)
    marking = commands.add_parser("mark")
    marking.add_argument("spec", type=Path)
    generation = commands.add_parser("generate")
    rating = commands.add_parser("judge")
    for cmd in (generation, rating):
        cmd.add_argument("task", type=Path)
        cmd.add_argument("model", choices=MODELS)
    generation.add_argument("mode", choices=("agent", "single"))
    generation.add_argument("arm", choices=("full", "ablated", "vague"))
    rating.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.out.exists() or not args.out.parent.is_dir():
        parser.error("Choose a new output in an existing directory")
    if args.stage == "mark":
        result = mark(args.spec.read_text(encoding="utf-8"))
    else:
        task = json.loads(args.task.read_bytes())
        if args.stage == "generate":
            result = generate(task, args.model, args.mode, args.arm)
        else:
            result = judge(task, json.loads(args.output.read_bytes()), args.model)
    with args.out.open("x", encoding="utf-8") as target:
        json.dump(result, target, ensure_ascii=False, indent=2)
        target.write("\n")


if __name__ == "__main__":
    main()
