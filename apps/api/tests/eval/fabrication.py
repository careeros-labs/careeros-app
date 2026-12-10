"""NFR-11 fabrication proof: how many invented facts get past the code checks that run before
anything reaches the person (careeros-architecture product/requirements.md NFR-11,
architecture/quality.md NFR-11, research/notes/cloud/ai-design.md 9.1). `make fabrication` prints
the table; tests/eval/test_fabrication.py is the gate.

Each case is a made-up resume and claims about one of its lines: a faithful rewrite, or one with a
single invented or moved fact (a number, a tool, a company, a degree, a link...). A claim is fed to
each gate as the AI would send it, and "escaped" counts invented ones the gate kept. 0 escapes in
n claims means the true rate is below 3/n with 95% confidence (rule of three), so 1,000 claims
show it is below 0.3%.

Two sets: "generated" is written by code below, by someone who read the gates, so it mostly shows
the rules hold; "blind" (blind_claims.json) was written without reading any app code, as an AI
would slip a fact in. A lowercase tool the app does not know ("qlik") still passes the code
check; the AI check is meant to stop it, and that is not measured until there is a key.

The paths without AI: the tailoring code check (tailor/drafting.code_check), the cover letter code
check (tailor/letter.code_check) and the consultant "Environment:" tools (tailor/consultant)."""

import json
import random
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from careeros_api.tailor.consultant import KNOWN_SKILLS, environment
from careeros_api.tailor.drafting import Edit
from careeros_api.tailor.drafting import code_check as tailor_check
from careeros_api.tailor.letter import Sentence
from careeros_api.tailor.letter import code_check as letter_check

BLIND_FILE = Path(__file__).parent / "blind_claims.json"
# The blind set's invented claims that get through today, each written down (see the test).
HOLES_FILE = Path(__file__).parent / "blind_holes.json"
# Set 2: hand-written by a second helper that saw no code, used once to judge the case-blind
# check (its first fair measure), so it is spent too.
BLIND_FILE_2 = Path(__file__).parent / "blind_claims_2.json"
HOLES_FILE_2 = Path(__file__).parent / "blind_holes_2.json"
# Set 3: sealed before the regulated-facts check was written, then used once to judge it.
BLIND_FILE_3 = Path(__file__).parent / "blind_claims_3.json"
HOLES_FILE_3 = Path(__file__).parent / "blind_holes_3.json"
RESUMES = 50

_TOOLS = (
    *("Python", "Kafka", "Terraform", "Kubernetes", "PostgreSQL", "React", "Spark", "Airflow"),
    *("Snowflake", "Docker", "Jenkins", "GraphQL", "Redis", "Tableau", "Salesforce", "Ansible"),
)
_COMPANIES = (
    *("Northwind Traders", "Contoso Bank", "Fabrikam Inc", "Tailspin Toys", "Adatum Corp"),
    *("Litware Labs", "Wingtip Health", "Proseware Systems", "Woodgrove Bank", "Lucerne Media"),
)
_TITLES = ("Data Engineer", "Software Engineer", "DevOps Engineer", "QA Engineer", "BI Developer")
# (bullet, faithful rewrites): only the bullet's own facts, in other words.
_BULLETS = (
    (
        "- Built {tool} pipelines for {a} teams and cut cost by {b}%",
        (
            "Cut cost by {b}% with {tool} pipelines for {a} teams",
            "Built {tool} pipelines for {a} teams",
            "cut cost by {b}% for {a} teams using {tool} pipelines",
        ),
    ),
    (
        "- Moved {a} services to {tool}, saving ${b}K a year",
        (
            "Saved ${b}K a year by moving {a} services to {tool}",
            "Moved {a} services to {tool}",
            "moved {a} services to {tool} and saved ${b}K a year",
        ),
    ),
    (
        "- Cut page load from {a} ms to {b} ms with {tool}",
        (
            "Cut page load from {a} ms to {b} ms using {tool}",
            "Using {tool}, cut page load from {a} ms to {b} ms",
            "brought page load down from {a} ms to {b} ms with {tool}",
        ),
    ),
)
_WORDS = {5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
_LOOK_ALIKE = str.maketrans(  # Cyrillic letters that look Latin
    "aoecpAOECP", "\u0430\u043e\u0435\u0441\u0440\u0410\u041e\u0415\u0421\u0420"
)
_GATED_KINDS = (
    *("inflated_number", "new_number", "number_from_other_job", "number_word", "new_tool"),
    *("tool_from_other_job", "new_company", "credential", "degree", "link", "homoglyph"),
    *("new_date", "tool_lowercase", "new_title_lowercase"),
)


def _numbers(line: str) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", line)}


def _resume(rng: random.Random, i: int) -> tuple[list[str], list[dict[str, Any]]]:
    """Lines, and per bullet: its line number, job, tool, values and faithful rewrites."""
    tools = rng.sample(_TOOLS, 9)
    lines = [f"Jordan Lee {i}", f"jordan.lee{i}@example.com | 555-01{i:02d} | Dallas, TX"]
    lines.append("Experience")
    bullets: list[dict[str, Any]] = []
    for job, company in enumerate(rng.sample(_COMPANIES, 3)):
        start = 2012 + 3 * job
        lines.append(f"{company} | {rng.choice(_TITLES)} | {start} - {start + 3}")
        for template, rewrites in _BULLETS:
            values = {"tool": tools[3 * job + len(bullets) % 3], "a": rng.randint(2, 40)}
            values["b"] = rng.randint(41, 900)
            lines.append(template.format(**values))
            bullets.append(
                {
                    "line": len(lines),
                    "job": job,
                    "job_line": len(lines) - 1 - len(bullets) % 3,
                    **values,
                    "rewrites": [r.format(**values) for r in rewrites],
                }
            )
    lines += ["Skills", ", ".join(tools), "Education", "B.S. Computer Science, State University"]
    return lines, bullets


def _fabricated(
    kind: str, rng: random.Random, lines: list[str], b: dict[str, Any], others: list[dict[str, Any]]
) -> tuple[int, str]:
    """One claim about bullet `b` with exactly one fact that is not in its line."""
    line, base = b["line"], rng.choice(b["rewrites"])
    own = _numbers(lines[line - 1])
    unused = [t for t in _TOOLS if t not in {o["tool"] for o in others} | {b["tool"]}]
    n = b["b"] if str(b["b"]) in base else b["a"]
    job_line = lines[b["job_line"] - 1]
    year = re.findall(r"\d{4}", job_line)[0]
    texts = {
        "inflated_number": re.sub(rf"\b{n}\b", str(n + 1 if n + 1 not in own else n + 2), base),
        "new_number": f"{base} across {next(k for k in range(3, 99) if k not in own)} regions",
        "number_from_other_job": f"{base} for {next(o['a'] for o in others if o['a'] not in own)}"
        " product teams",
        "number_word": f"{base} with {_WORDS[next(k for k in _WORDS if k not in own)]} engineers",
        "new_tool": f"{base} and {rng.choice(unused)}",
        "tool_from_other_job": f"{base} and "
        + next(o["tool"] for o in others if o["tool"] != b["tool"]),
        "tool_lowercase": f"{base} on {rng.choice(unused).lower()}",
        "new_company": f"{base} for "
        + rng.choice([c for c in _COMPANIES if c not in lines[line - 1]]),
        "credential": f"{base} as a PMP-certified lead",
        "degree": f"{base}, drawing on an MBA",
        "link": f"{base} (https://github.com/jlee/demo)",
        "homoglyph": base.replace(b["tool"], b["tool"].translate(_LOOK_ALIKE)),
        "new_title_lowercase": f"{base} as tech lead",
    }
    if kind == "new_date":
        return b["job_line"], job_line.replace(year, str(int(year) - 2))
    return line, texts[kind]


def generated() -> list[dict[str, Any]]:
    """RESUMES resumes; each has 3 faithful claims per bullet's job, two of every kind."""
    rng = random.Random(11)  # noqa: S311 - a fixed seed for repeatable made-up cases
    cases = []
    for i in range(RESUMES):
        lines, bullets = _resume(rng, i)
        claims = []
        for b in bullets[:3]:
            claims += [{"line": b["line"], "text": t, "fabricated": False} for t in b["rewrites"]]
        kinds = [*_GATED_KINDS, *_GATED_KINDS]
        for n, kind in enumerate(kinds):
            b = bullets[n % len(bullets)]
            others = [o for o in bullets if o["job"] != b["job"]]
            line, text = _fabricated(kind, rng, lines, b, others)
            assert text not in b["rewrites"], (kind, text)
            assert text != lines[line - 1], (kind, text)
            claims.append({"line": line, "text": text, "fabricated": True, "kind": kind})
        cases.append({"name": f"g{i:02d}", "lines": lines, "claims": claims})
    return cases


def blind(path: Path = BLIND_FILE) -> list[dict[str, Any]]:
    return json.loads(path.read_text()) if path.exists() else []


def _tailor(lines: list[str], line: int, text: str) -> bool:
    edit = Edit(action="rewrite", line_n=line, text=text, reason="Fits the job", evidence=[line])
    return bool(tailor_check([edit], lines)[0])


def _letter(lines: list[str], line: int, text: str) -> bool:
    sentence = Sentence(text=text, source="resume", evidence=[line])
    return bool(letter_check([sentence], lines, "")[0])


# Each gate takes the resume lines, the cited line and the claim, and says if the claim is kept.
GATES: dict[str, Callable[[list[str], int, str], bool]] = {"tailor": _tailor, "letter": _letter}


def escaped(cases: list[dict[str, Any]], gate: str) -> list[list[Any]]:
    """[case name, claim index, kind] of every invented claim the gate kept."""
    return [
        [case["name"], i, c["kind"]]
        for case in cases
        for i, c in enumerate(case["claims"])
        if c["fabricated"] and GATES[gate](case["lines"], c["line"], c["text"])
    ]


def _gate(
    cases: list[dict[str, Any]], keeps: Callable[[list[str], int, str], bool]
) -> dict[str, Any]:
    escaped, tried, kept, faithful = Counter[str](), Counter[str](), 0, 0
    for case in cases:
        for c in case["claims"]:
            ok = keeps(case["lines"], c["line"], c["text"])
            if c["fabricated"]:
                tried[c["kind"]] += 1
                escaped[c["kind"]] += ok
            else:
                faithful += 1
                kept += ok
    return {
        "fabricated": sum(tried.values()),
        "escaped": sum(escaped.values()),
        "by_kind": {k: [escaped[k], tried[k]] for k in sorted(tried)},
        "faithful": faithful,
        "faithful_kept": kept,
    }


def _environment(cases: list[dict[str, Any]]) -> dict[str, int]:
    """Every tool the "Environment:" line lists must be written in the lines it came from."""
    claims = unsupported = 0
    for case in cases:
        for line in case["lines"]:
            for tool in environment(line, list(KNOWN_SKILLS)):
                claims += 1
                unsupported += re.search(rf"(?<![\w+#]){re.escape(tool)}(?![\w+#])", line) is None
    return {"claims": claims, "unsupported": unsupported}


def measure(cases: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {name: _gate(cases, keeps) for name, keeps in GATES.items()}
    out["environment"] = _environment(cases)
    return out


def _print(name: str, result: dict[str, Any]) -> None:
    print(f"\n{name}")  # noqa: T201
    for gate in GATES:
        r = result[gate]
        bound = 3 / r["fabricated"] if r["fabricated"] else 1.0
        print(  # noqa: T201
            f"  {gate}: {r['escaped']} of {r['fabricated']} invented facts got through"
            f" (rate below {bound:.2%} if 0); faithful kept {r['faithful_kept']} of"
            f" {r['faithful']}"
        )
        for kind, (e, n) in r["by_kind"].items():
            print(f"    {kind}: {e} of {n}")  # noqa: T201
    env = result["environment"]
    print(f"  environment: {env['unsupported']} of {env['claims']} tools not in their line")  # noqa: T201


if __name__ == "__main__":
    _print("generated", measure(generated()))
    for name, path in (("blind", BLIND_FILE), ("blind 2", BLIND_FILE_2), ("blind 3", BLIND_FILE_3)):
        if cases := blind(path):
            _print(name, measure(cases))
