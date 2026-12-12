"""Write test outcomes as JUnit XML, the format CI systems display."""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET

__all__ = ["write_junit"]

# XML 1.0 forbids most control characters; simulators sometimes print them.
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(text: str) -> str:
    return _ILLEGAL.sub("?", text or "")


def write_junit(path, outcomes, suite: str = "tests", seconds: float | None = None) -> None:
    """Write one <testsuite> with a <testcase> per outcome.

    `outcomes` are objects with `name`, `status` ("pass", "fail", "skip"),
    `seconds`, `message`, `detail` and `log_path` attributes.
    """
    outcomes = list(outcomes)
    total = sum(o.seconds for o in outcomes) if seconds is None else seconds
    root = ET.Element("testsuite", {
        "name": suite,
        "tests": str(len(outcomes)),
        "failures": str(sum(o.status == "fail" for o in outcomes)),
        "errors": "0",
        "skipped": str(sum(o.status == "skip" for o in outcomes)),
        "time": f"{total:.3f}",
    })
    for o in outcomes:
        case = ET.SubElement(root, "testcase", {
            "classname": suite, "name": o.name, "time": f"{o.seconds:.3f}"})
        if o.status == "fail":
            el = ET.SubElement(case, "failure", {"message": _clean(o.message)[:300]})
            el.text = _clean(o.detail)
            if o.log_path:
                ET.SubElement(case, "system-out").text = f"log file: {_clean(o.log_path)}"
        elif o.status == "skip":
            ET.SubElement(case, "skipped", {"message": _clean(o.message)[:300]})
    parent = os.path.dirname(os.fspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
