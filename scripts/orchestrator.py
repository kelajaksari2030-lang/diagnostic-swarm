#!/usr/bin/env python3
"""Diagnostic Swarm orchestrator.

50 agentni partiyalab ishga tushiradi, natijalarni tekshiradi va birlashtiradi.

Bu skript faqat guruhlash, ishga tushirish va yig'ish bilan shug'ullanadi.
Agentlar O'ZI kod o'zgartirmaydi (standart rejim: o'qish va diagnostika).

Misollar:
  # 1. Faqat partiya promptlarini tayyorlash (agentlarni chaqirmasdan)
  python3 scripts/orchestrator.py --dry-run --scope "src/, Dockerfile" --symptom "500 xato login da"

  # 2. O'z runneringiz bilan ishga tushirish
  python3 scripts/orchestrator.py --scope "src/" --symptom "sekin javob" \\
      --runner 'my-agent-cli run --prompt {prompt_file} --out {out_file}' --parallel 2

  # 3. Tayyor natijalarni qayta birlashtirish
  python3 scripts/orchestrator.py --merge-only results/swarm-20261218-120000

Runner buyrug'ida quyidagi joy egallovchilar ishlaydi:
  {prompt_file}  partiya uchun tayyorlangan prompt fayli
  {out_file}     agent yozishi kerak bo'lgan JSON natija fayli
  {batch_dir}    partiya papkasi
  {batch_id}     partiya nomi (batch-01)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

SEVERITIES = ("Critical", "High", "Medium", "Low")
CONFIDENCES = ("high", "medium", "low")
FINDING_FIELDS = (
    "id",
    "title",
    "severity",
    "confidence",
    "evidence",
    "trigger",
    "expected_behavior",
    "actual_behavior",
    "impact",
    "verification",
    "recommendation",
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_json(path: Path):
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def load_roles(path: Path, areas: list[str], ids: list[int]) -> list[dict]:
    roles = load_json(path)
    if not isinstance(roles, list):
        raise SystemExit(f"Xato: {path} ro'yxat bo'lishi kerak.")
    for role in roles:
        if not all(k in role for k in ("id", "area", "name")):
            raise SystemExit(f"Xato: {path} da id/area/name yo'q: {role}")
    if ids:
        wanted = set(ids)
        roles = [r for r in roles if r["id"] in wanted]
    if areas:
        lowered = {a.lower() for a in areas}
        roles = [r for r in roles if r["area"].lower() in lowered]
    return sorted(roles, key=lambda r: r["id"])


def chunk(items: list[dict], size: int) -> list[list[dict]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def build_prompt(batch: list[dict], args, batch_id: str) -> str:
    worker = (REPO_ROOT / "prompts" / "worker.md").read_text(encoding="utf-8")
    role_lines = "\n".join(
        f"- agent {r['id']}: {r['name']} (soha: {r['area']})" for r in batch
    )
    scope = args.scope or "loyiha ildizi"
    symptom = args.symptom or "ko'rsatilmagan"
    return f"""# Partiya {batch_id}: agentlar {[r['id'] for r in batch]}

## Umumiy topshiriq (1-50 agent)

{worker}

## Tekshiruv chegarasi

- Hudud: {scope}
- Alomat yoki savol: {symptom}
- Rejim: faqat o'qish. Kod o'zgartirilmaydi. Exploit yozilmaydi.

## Bu partiyadagi rollar

{role_lines}

## Natija formati (majburiy)

Faqat bitta JSON obyekt yozing. Sxema: `schema/result.schema.json`.
Har bir topilma uchun `evidence` ichida kamida bitta `file` bo'lsin.
Topilma bo'lmasa, `findings: []` yozing va sababini `not_checked` yoki
`summary` da tushuntiring. Maxfiy qiymatlarni yozmang.

Yuqori darajadagi tuzilish:

```json
{{
  "schema_version": "1.0",
  "agent_id": {batch[0]['id']},
  "area": {json.dumps(batch[0]['area'], ensure_ascii=False)},
  "scope": {json.dumps(scope, ensure_ascii=False)},
  "generated_at": "ISO-8601 vaqt",
  "summary": "2-4 gap",
  "findings": [
    {{
      "id": "A{batch[0]['id']}-1",
      "title": "Qisqa nom",
      "severity": "High",
      "confidence": "high",
      "evidence": [{{"file": "path/to/file", "line": 42}}],
      "trigger": "qachon yuz beradi",
      "expected_behavior": "kutilgan",
      "actual_behavior": "haqiqiy",
      "impact": "ta'sir",
      "verification": "xavfsiz tekshirish",
      "recommendation": "minimal tuzatish"
    }}
  ],
  "not_checked": [{{"item": "...", "reason": "..."}}]
}}
```

Natijani `{args.out_file_placeholder}` fayliga yozing.
"""


def validate_result(data, schema_path: Path | None = None) -> list[str]:
    """Sxemaga moslikni tekshiradi. jsonschema bo'lsa, to'liq tekshiradi."""
    errors: list[str] = []
    if schema_path is not None:
        try:
            import jsonschema  # type: ignore

            validator = jsonschema.Draft202012Validator(load_json(schema_path))
            for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
                where = ".".join(str(p) for p in err.path) or "(root)"
                errors.append(f"{where}: {err.message}")
            return errors
        except ImportError:
            pass

    # Oddiy zaxira tekshiruv (kutubxona kerak emas).
    if not isinstance(data, dict):
        return ["(root): obyekt bo'lishi kerak"]
    if data.get("schema_version") != "1.0":
        errors.append("schema_version: '1.0' bo'lishi kerak")
    findings = data.get("findings")
    if not isinstance(findings, list):
        errors.append("findings: ro'yxat bo'lishi kerak")
        return errors
    seen_ids: set[str] = set()
    for i, f in enumerate(findings):
        p = f"findings[{i}]"
        if not isinstance(f, dict):
            errors.append(f"{p}: obyekt bo'lishi kerak")
            continue
        for key in FINDING_FIELDS:
            value = f.get(key)
            if key == "evidence":
                if not isinstance(value, list) or not value:
                    errors.append(f"{p}.evidence: kamida bitta dalil kerak")
                else:
                    for j, ev in enumerate(value):
                        if not isinstance(ev, dict) or not ev.get("file"):
                            errors.append(f"{p}.evidence[{j}].file: kerak")
            elif key == "severity":
                if value not in SEVERITIES:
                    errors.append(f"{p}.severity: {SEVERITIES} dan biri kerak")
            elif key == "confidence":
                if value not in CONFIDENCES:
                    errors.append(f"{p}.confidence: {CONFIDENCES} dan biri kerak")
            elif key == "id":
                if not isinstance(value, str) or not value:
                    errors.append(f"{p}.id: bo'sh bo'lmagan matn kerak")
                elif value in seen_ids:
                    errors.append(f"{p}.id: '{value}' takrorlangan")
                else:
                    seen_ids.add(value)
            elif not isinstance(value, str) or not value.strip():
                errors.append(f"{p}.{key}: bo'sh bo'lmagan matn kerak")
    return errors


def run_batch(batch_dir: Path, runner: str, timeout: int) -> dict:
    prompt_file = batch_dir / "prompt.md"
    out_file = batch_dir / "out.json"
    batch_id = batch_dir.name
    command = runner.format(
        prompt_file=shlex.quote(str(prompt_file)),
        out_file=shlex.quote(str(out_file)),
        batch_dir=shlex.quote(str(batch_dir)),
        batch_id=batch_id,
    )
    started = dt.datetime.now(dt.timezone.utc)
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=REPO_ROOT,
            timeout=timeout,
            capture_output=True,
            text=True,
        )
        duration = (dt.datetime.now(dt.timezone.utc) - started).total_seconds()
        (batch_dir / "stdout.log").write_text(proc.stdout or "", encoding="utf-8")
        (batch_dir / "stderr.log").write_text(proc.stderr or "", encoding="utf-8")
        if proc.returncode != 0:
            return {"exit_code": proc.returncode, "error": f"runner exit {proc.returncode}", "duration_sec": round(duration, 2)}
        return {"exit_code": 0, "duration_sec": round(duration, 2)}
    except subprocess.TimeoutExpired as exc:
        duration = timeout
        return {"exit_code": None, "error": f"timeout ({timeout}s)", "duration_sec": round(duration, 2)}
    except OSError as exc:
        return {"exit_code": None, "error": str(exc), "duration_sec": 0}


def prepare_run(args) -> tuple[Path, list[dict], list[dict]]:
    roles_path = (REPO_ROOT / args.roles).resolve()
    roles = load_roles(roles_path, args.area or [], args.ids or [])
    if not roles:
        raise SystemExit("Xato: filtrga mos rol topilmadi.")

    now = dt.datetime.now(dt.timezone.utc)
    if args.run_dir:
        run_dir = Path(args.run_dir)
    else:
        run_dir = (REPO_ROOT / args.out / f"swarm-{now:%Y%m%d-%H%M%S}").resolve()
    batches_dir = run_dir / "batches"
    batches_dir.mkdir(parents=True, exist_ok=True)

    # Dry-run
    args.out_file_placeholder = "out.json"
    batches: list[dict] = []
    for index, batch in enumerate(chunk(roles, args.batch_size), start=1):
        batch_id = f"batch-{index:02d}"
        batch_dir = batches_dir / batch_id
        batch_dir.mkdir(parents=True, exist_ok=True)
        prompt = build_prompt(batch, args, batch_id)
        (batch_dir / "prompt.md").write_text(prompt, encoding="utf-8")
        write_json(batch_dir / "roles.json", batch)
        batches.append(
            {
                "batch_id": batch_id,
                "batch_dir": batch_dir,
                "agent_ids": [r["id"] for r in batch],
                "area": batch[0]["area"] if len({r["area"] for r in batch}) == 1 else "aralash",
            }
        )
    write_json(
        run_dir / "run.json",
        {
            "created_at": now.isoformat(),
            "scope": args.scope or "loyiha ildizi",
            "symptom": args.symptom or "",
            "batch_size": args.batch_size,
            "roles_file": args.roles,
            "agent_ids": [r["id"] for r in roles],
            "batches": [{"batch_id": b["batch_id"], "agent_ids": b["agent_ids"]} for b in batches],
        },
    )
    return run_dir, roles, batches


def collect_batch(result, batch: dict, schema_path: Path) -> dict:
    """Bitta partiya natijasini tekshiradi va topilmalarni ajratadi."""
    out_file = batch["batch_dir"] / "out.json"
    info = {
        "batch_id": batch["batch_id"],
        "agent_ids": batch["agent_ids"],
        "status": "ok",
        "exit_code": None,
    }
    if not out_file.exists():
        info["status"] = "missing"
        info["error"] = "out.json topilmadi"
        return {"info": info, "findings": []}

    try:
        data = load_json(out_file)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        info["status"] = "invalid"
        info["error"] = f"JSON xato: {exc}"
        return {"info": info, "findings": []}

    errors = validate_result(data, schema_path)
    if errors:
        info["status"] = "invalid"
        info["error"] = "; ".join(errors[:5])
        return {"info": info, "findings": []}

    findings = []
    for f in data["findings"]:
        item = dict(f)
        item.setdefault("status", "new")
        item.setdefault("agent_id", data.get("agent_id", batch["agent_ids"][0]))
        findings.append(item)
    info["findings_count"] = len(findings)
    return {"info": info, "findings": findings}


def merge_results(run_dir: Path, batches: list[dict], schema_path: Path) -> dict:
    """Barcha partiyalarni birlashtiradi, dublikatlarni belgilaydi."""
    all_infos: list[dict] = []
    raw_findings: list[dict] = []

    for batch in batches:
        collected = collect_batch(None, batch, schema_path)
        all_infos.append(collected["info"])
        raw_findings.extend(collected["findings"])

    # Yaqin dublikatlar: bir xil fayl + bir xil sarlavha (kichik harf bilan).
    seen: dict[tuple, str] = {}
    merged: list[dict] = []
    for f in sorted(raw_findings, key=lambda x: SEVERITIES.index(x["severity"])):
        first_file = f["evidence"][0]["file"].strip().lower()
        key = (first_file, " ".join(f["title"].lower().split()))
        if key in seen:
            f["status"] = "duplicate"
            f["duplicate_of"] = seen[key]
        else:
            seen[key] = f["id"]
        merged.append(f)

    counts = {s: 0 for s in SEVERITIES}
    for f in merged:
        counts[f["severity"]] += 1

    meta = load_json(run_dir / "run.json") if (run_dir / "run.json").exists() else {}
    result = {
        "schema_version": "1.0",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scope": meta.get("scope", ""),
        "summary": (
            f"{len(all_infos)} partiya, {sum(len(i['agent_ids']) for i in all_infos)} agent. "
            f"Topilmalar: {len(merged)} "
            f"(Critical {counts['Critical']}, High {counts['High']}, "
            f"Medium {counts['Medium']}, Low {counts['Low']})."
        ),
        "findings": merged,
        "batches": all_infos,
    }
    write_json(run_dir / "merged.json", result)
    (run_dir / "summary.md").write_text(render_summary(result), encoding="utf-8")
    return result


def render_summary(result: dict) -> str:
    lines = [
        "# Diagnostic Swarm xulosasi",
        "",
        result["summary"],
        "",
        "| # | Daraja | Ishonch | Agent | Sarlavha | Fayl |",
        "|---|--------|---------|-------|----------|------|",
    ]
    for i, f in enumerate(result["findings"], start=1):
        title = f["title"].replace("|", "\\|")
        file = str(f["evidence"][0]["file"]).replace("|", "\\|")
        lines.append(
            f"| {i} | {f['severity']} | {f['confidence']} | {f.get('agent_id', '')} | {title} | {file} |"
        )
    if not result["findings"]:
        lines.append("| - | - | - | - | Topilma yo'q | - |")
    lines += ["", "## Partiyalar holati", "", "| Partiya | Agentlar | Holat | Izoh |", "|---|---|---|---|"]
    for b in result.get("batches", []):
        lines.append(
            f"| {b['batch_id']} | {','.join(map(str, b['agent_ids']))} | {b['status']} | {b.get('error', '')} |"
        )
    return "\n".join(lines) + "\n"


def parse_ids(value: str | None) -> list[int]:
    if not value:
        return []
    ids = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            ids.extend(range(int(start), int(end) + 1))
        else:
            ids.append(int(part))
    return ids


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Diagnostic Swarm: agentlarni partiyalab ishga tushirish va natijalarni birlashtirish."
    )
    parser.add_argument("--roles", default="agents/roles.json", help="Rollar fayli (default: agents/roles.json)")
    parser.add_argument("--out", default="results", help="Natija papkasi (default: results)")
    parser.add_argument("--run-dir", help="Aniq run papkasi (default: results/swarm-<vaqt>)")
    parser.add_argument("--batch-size", type=int, default=10, help="Har partiyada agentlar soni (default: 10)")
    parser.add_argument("--area", action="append", help="Soha bo'yicha filtr. Bir necha marta beriladi.")
    parser.add_argument("--ids", help="Agent raqamlari: 1,2,5-10")
    parser.add_argument("--scope", help="Tekshiriladigan papka yoki fayllar")
    parser.add_argument("--symptom", help="Alomat yoki savol")
    parser.add_argument("--runner", help="Agentni ishga tushirish buyrug'i (bayonotga qarang)")
    parser.add_argument("--timeout", type=int, default=600, help="Bitta partiya uchun vaqt chegarasi, sekund (default: 600)")
    parser.add_argument("--dry-run", action="store_true", help="Faqat promptlarni tayyorlash, runner chaqirilmaydi")
    parser.add_argument("--merge-only", metavar="RUN_DIR", help="Mavjud run natijalarini qayta birlashtirish")
    args = parser.parse_args(argv)

    try:
        args.ids = parse_ids(args.ids)
    except ValueError as exc:
        print(f"Xato: --ids noto'g'ri: {exc}", file=sys.stderr)
        return 2

    schema_path = REPO_ROOT / "schema" / "result.schema.json"
    if not schema_path.exists():
        print(f"Diqqat: sxema topilmadi: {schema_path}", file=sys.stderr)

    if args.merge_only:
        run_dir = Path(args.merge_only).resolve()
        batches_dir = run_dir / "batches"
        if not batches_dir.exists():
            print(f"Xato: {batches_dir} topilmadi.", file=sys.stderr)
            return 2
        batches = []
        for batch_dir in sorted(p for p in batches_dir.iterdir() if p.is_dir()):
            roles_file = batch_dir / "roles.json"
            roles = load_json(roles_file) if roles_file.exists() else []
            batches.append(
                {
                    "batch_id": batch_dir.name,
                    "batch_dir": batch_dir,
                    "agent_ids": [r.get("id") for r in roles],
                }
            )
        result = merge_results(run_dir, batches, schema_path)
        bad = [b for b in result["batches"] if b["status"] != "ok"]
        print_summary(run_dir, result, bad)
        return 0 if not bad else 1

    roles_path = (REPO_ROOT / args.roles).resolve()
    if not roles_path.exists():
        print(f"Xato: {roles_path} topilmadi.", file=sys.stderr)
        return 2
    if args.batch_size < 1:
        print("Xato: --batch-size 1 yoki katta bo'lishi kerak.", file=sys.stderr)
        return 2
    if not args.dry_run and not args.runner:
        print("Xato: --runner bering yoki --dry-run ishlating.", file=sys.stderr)
        return 2

    try:
        run_dir, roles, batches = prepare_run(args)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 2

    print(f"Run papkasi: {run_dir}")
    print(f"Agentlar: {len(roles)}, partiyalar: {len(batches)}")

    if args.dry_run or not args.runner:
        for b in batches:
            print(f"  {b['batch_id']}: agentlar {b['agent_ids']} -> {b['batch_dir'] / 'prompt.md'}")
        print("Dry-run tugadi. Runner chaqirilmadi.")
        return 0

    failures: list[str] = []
    for b in batches:
        print(f"  {b['batch_id']} ishga tushdi: agentlar {b['agent_ids']}", flush=True)
        status = run_batch(b["batch_dir"], args.runner, args.timeout)
        if status.get("exit_code") != 0:
            failures.append(f"{b['batch_id']}: {status.get('error')}")
            print(f"  {b['batch_id']} xato: {status.get('error')}", flush=True)
        else:
            print(f"  {b['batch_id']} tugadi ({status['duration_sec']}s)", flush=True)

    result = merge_results(run_dir, batches, schema_path)
    bad = [b for b in result["batches"] if b["status"] != "ok"]
    print_summary(run_dir, result, bad)
    return 0 if not bad else 1


def print_summary(run_dir: Path, result: dict, bad: list[dict]) -> None:
    print(f"Birlashtirilgan natija: {run_dir / 'merged.json'}")
    print(f"Xulosa fayli: {run_dir / 'summary.md'}")
    print(result["summary"])
    if bad:
        print("Muammoli partiyalar:")
        for b in bad:
            print(f"  {b['batch_id']}: {b['status']} - {b.get('error', '')}")


if __name__ == "__main__":
    sys.exit(main())
