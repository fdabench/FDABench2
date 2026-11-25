"""Runtime menu-copy calculations for AUT-REV-02."""
import json
import re
from datetime import date, datetime
from pathlib import Path

from sources import src

SPACE = "us_automotive_quality_supply_chain"
CATALOG = "datasets/vpic_api/raw/variable_values_BODY_CLASS.json"
HISTORY = "documents/vpic_api/vpic_release_notes.visible_text.txt"


def aut_rev_02_sources():
    rows = json.loads(Path(src(CATALOG, scenario=SPACE)).read_text())["Results"]
    text = Path(src(HISTORY, scenario=SPACE)).read_text()
    releases = re.split(r"^Version [\d.]+ +released on (\d+/\d+/\d+)\s*$",
                        text, flags=re.MULTILINE)
    changes = []
    for released, body in zip(releases[1::2], releases[2::2]):
        match = re.search(
            r"The text was modified for the following\s+Body Class\s+attribute:"
            r"\s+Attribute ID\s+Current Attribute Name\s+Modified Attribute Name"
            r"\s+(\d+)\n([^\n]+)\n([^\n]+)", body)
        if match:
            identifier, before, after = match.groups()
            changes.append((datetime.strptime(released, "%m/%d/%Y").date(),
                            int(identifier), before.strip(), after.strip()))
    if len(changes) != 1:
        raise ValueError("Expected one dated Body Class label replacement")
    effective, identifier, before, after = changes[0]
    catalog = {row["Id"]: row["Name"] for row in rows}
    if len(catalog) != len(rows) or catalog.get(identifier) not in (before, after):
        raise ValueError("Release-history replacement does not reconcile to the catalog")
    return catalog, effective, identifier, before, after


def aut_rev_02_metrics(catalog, identifier, wording, kind):
    labels = dict(catalog)
    labels[identifier] = wording
    parentheses = sum(bool(re.search(r"\([^()]+\)", label)) for label in labels.values())
    brackets = sum(bool(re.search(r"\[[^\[\]]+\]", label)) for label in labels.values())
    if kind == "qa":
        cases = parentheses + 2 * brackets
        return dict(parenthetical_choices=parentheses, bracketed_choices=brackets,
                    test_cases=cases, review_minutes=3 * cases)
    if kind not in ("audit", "copy"):
        raise ValueError(f"Unknown deliverable: {kind}")
    answer = dict(menu_choices=len(labels), parenthetical_choices=parentheses,
                  bracketed_choices=brackets,
                  parenthetical_share_pct=round(100 * parentheses / len(labels), 4))
    if kind == "copy":
        answer["rear_pair_label"] = labels[identifier]
    return answer


def aut_rev_02_solve(task_id, as_of, kind):
    catalog, effective, identifier, before, after = aut_rev_02_sources()
    old = aut_rev_02_metrics(catalog, identifier, before, kind)
    new = aut_rev_02_metrics(catalog, identifier, after, kind)
    answer, other = (new, old) if date.fromisoformat(as_of) >= effective else (old, new)
    context = (f"Menu copy as of {as_of}; the other rule applies the opposite side "
               f"of the {effective.isoformat()} Body Class wording replacement.")
    fingerprints = {
        field: dict(correct=value, naive=other[field],
                    tol=0.0001 if field.endswith("_pct") else
                    0.01 if isinstance(value, (int, float)) else 0,
                    context=context)
        for field, value in answer.items()
    }
    return dict(task_id=task_id, answer=answer, fingerprints=fingerprints)


def aut_rev_02_main(task_id, as_of, kind):
    result = aut_rev_02_solve(task_id, as_of, kind)
    output = dict(answer=result["answer"], naive={
        field: values["naive"] for field, values in result["fingerprints"].items()
    })
    print(json.dumps(output, sort_keys=True,
                     separators=(",", ":"), allow_nan=False))
