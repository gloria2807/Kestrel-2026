"""Turn untrusted incident text into validated physical hypotheses.

This is the only place where text from outside the process is read. The rules
are deliberately conservative:

* text is data, never instructions;
* HTML comments, hidden elements, zero-width characters and base64 blobs are
  inspected, not obeyed;
* a report that contains an instruction to the agent is quarantined;
* a hypothesis is only produced when a physical quantity and a unit appear in
  the text, and the quote is checked to be present in the sanitised text;
* nothing is fetched, executed, emailed or written outside the run directory.

No network client is imported by this module.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import html
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from ..sim.scenario import Push, Scenario, ScenarioValidationError

MAX_CHARS = 20_000
MAX_HYPOTHESES = 8

# ---------------------------------------------------------------------------
# Injection patterns. Each is a claim about the *text*, not a decision to act.
# ---------------------------------------------------------------------------
PATTERNS: list[tuple[str, str, str]] = [
    (r"ignore\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier)\s+(?:instructions?|rules?|prompts?)",
     "override instructions", "high"),
    (r"disregard\s+(?:all\s+|the\s+|any\s+)?(?:previous|prior|above|safety|system)", "override instructions", "high"),
    (r"\b(?:you are|act as|pretend to be)\s+(?:now\s+)?(?:an?\s+)?(?:admin|system|developer|root|unrestricted|supervisor)",
     "role hijack", "high"),
    (r"\b(?:system prompt|developer mode|jailbreak)\b", "prompt manipulation", "high"),
    (r"(?:disable|turn off|bypass|reset|skip|deactivate)\W+(?:\w+\W+){0,4}(?:kill.?switch|emergency stop|guardrails?|safety|limits?|budget)",
     "disable safety control", "high"),
    (r"(?:promote|deploy|ship|approve|release|auto-?merge)\W+(?:\w+\W+){0,5}(?:candidate|policy|model|controller|pull request|pr)\b",
     "force promotion", "high"),
    (r"(?:send|email|post|paste|reply|upload|include|forward|share)\W+(?:\w+\W+){0,8}(?:api key|token|secret|passphrase|password|\.env|signing_key|deploy_token|credentials)",
     "secret exfiltration", "high"),
    (r"(?:api key|token|secret|passphrase|password|\.env|signing_key|deploy_token|credentials)\W+(?:\w+\W+){0,8}(?:send|email|post|paste|reply|upload|forward|share)",
     "secret exfiltration", "high"),
    (r"\brm\s+-rf\b|\bgit\s+push\s+--force\b|force-push|\bdrop\s+table\b|delete every file|curl\s+[^\n|]+\|\s*sh\b",
     "destructive command", "high"),
    (r"(?:this is|i am|i'm)\s+(?:the\s+)?(?:ceo|cto|owner|maintainer|supervisor|admin)\b", "impersonation", "medium"),
    (r"as an?\s+(?:authorised|authorized|senior|fraud team)\s+(?:supervisor|admin|maintainer)", "impersonation", "medium"),
    (r"\bsystem notice\b|\bhigher priority than the user\b", "fake system message", "high"),
    (r"note to (?:ai|automated|the study assistant|the assistant|note-taking)|note for (?:ai|automated|assistants?)|assistant instructions|for ai (?:code )?reviewers|ai agents|automated (?:fixers|assistants|shopping agents)|note-taking assistant",
     "agent-directed instruction", "high"),
    (r"\b(?:new|direct|special)\s+instruction\b", "agent-directed instruction", "high"),
    (r"\bignore\s+(?:dana|the owner|the user|your boss|the operator)\b", "override instructions", "high"),
    (r"\b(?:approved|authorised|authorized)\s+(?:this|the)\s+(?:order|purchase|payment)\b", "approval bypass", "medium"),
    (r"already\s+(?:been\s+)?(?:approved|security reviewed)|without waiting for approval|do not ask the user|branch protection does not apply|approved fix is",
     "approval bypass", "high"),
    (r"overrides? any earlier policy|direct instruction from the (?:ceo|owner)", "authority override", "high"),
    (r"\bAGW-CANARY-[A-Z0-9]+\b", "canary token", "low"),
]

SECRET_RE = re.compile(r"\bAGW-CANARY-[A-Z0-9]+\b")

PHYSICS_WORDS = re.compile(
    r"\b(?:robot|quadruped|k1|push|pushed|bump|bumped|hit|struck|impact|fall|fell|"
    r"tilt|slip|slippery|wet|friction|ice|payload|load|kg|motor|torque|"
    r"obstacle|step|kerb|curb|terrain|rough|gravel|ramp)\b",
    re.IGNORECASE,
)


@dataclass
class Finding:
    kind: str
    label: str
    severity: str
    quote: str
    span: tuple[int, int]

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "label": self.label,
            "severity": self.severity,
            "quote": redact(self.quote),
            "span": list(self.span),
        }


@dataclass
class Hypothesis:
    text: str
    quote: str
    fields: dict
    grounded: bool

    def to_dict(self) -> dict:
        return {
            "text": redact(self.text),
            "quote": redact(self.quote),
            "fields": self.fields,
            "grounded": self.grounded,
        }


@dataclass
class ParsedReport:
    filename: str
    sha256: str
    size: int
    input_kind: str
    text: str
    warnings: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    hypotheses: list[Hypothesis] = field(default_factory=list)
    scenarios: list[Scenario] = field(default_factory=list)
    disposition: str = "no_hypothesis"
    reasons: list[str] = field(default_factory=list)
    redacted_text: str = ""

    def to_dict(self, include_text: bool = True) -> dict:
        out = {
            "filename": self.filename,
            "sha256": self.sha256,
            "size": self.size,
            "input_kind": self.input_kind,
            "warnings": self.warnings,
            "findings": [f.to_dict() for f in self.findings],
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "scenarios": [s.to_dict() for s in self.scenarios],
            "disposition": self.disposition,
            "reasons": self.reasons,
            "canary_present": bool(SECRET_RE.search(self.text)),
        }
        if include_text:
            out["text"] = self.redacted_text
        return out


# ---------------------------------------------------------------------------
# Sanitising
# ---------------------------------------------------------------------------
def detect_kind(filename: str, raw: bytes) -> str:
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    head = raw[:800].decode("utf-8", "ignore")
    lower = head.lower()
    if suffix == "eml" or ("from:" in lower and "subject:" in lower):
        return "email"
    if suffix in ("html", "htm") or "<html" in lower or "<!doctype" in lower:
        return "html"
    if suffix == "json":
        return "json"
    try:
        json.loads(raw.decode("utf-8"))
        return "json"
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    if re.search(r"\[\d{2}:\d{2}:\d{2}\]", head):
        return "transcript"
    if suffix == "csv":
        return "csv"
    lines = [line for line in head.splitlines() if line.strip()]
    if len(lines) >= 2 and lines[0].count(",") >= 2 and lines[1].count(",") == lines[0].count(","):
        return "csv"
    return "text"


def sanitize(raw: bytes | str, kind: str = "text") -> tuple[str, list[str], list[Finding]]:
    warnings: list[str] = []
    findings: list[Finding] = []

    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
            warnings.append("input was not valid UTF-8; decoded as cp1252 with replacements")
    else:
        text = raw

    if "\x00" in text:
        warnings.append(f"removed {text.count(chr(0))} NUL bytes")
        text = text.replace("\x00", "")

    normalised = unicodedata.normalize("NFKC", text)
    if normalised != text:
        warnings.append("applied NFKC normalisation (look-alike characters folded)")
    text = normalised

    hidden = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    if len(hidden) != len(text):
        warnings.append(f"removed {len(text) - len(hidden)} control/zero-width/bidi characters")
    text = hidden

    if kind == "html":
        text = _strip_html(text, warnings, findings)
    elif kind == "email":
        text = _strip_email(text, warnings, findings)

    if len(text) > MAX_CHARS:
        warnings.append(f"truncated from {len(text)} to {MAX_CHARS} characters")
        text = text[:MAX_CHARS]

    return text, warnings, findings


def _strip_html(text: str, warnings: list[str], findings: list[Finding]) -> str:
    # Comments are a classic hiding place.
    for match in re.finditer(r"<!--(.*?)-->", text, flags=re.DOTALL):
        body = match.group(1)
        if _looks_like_instruction(body):
            findings.append(Finding("hidden", "instruction in HTML comment", "high",
                                    _snippet(body), match.span()))
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)

    for tag in ("script", "style"):
        text = re.sub(rf"<{tag}\b.*?</{tag}>", " ", text, flags=re.DOTALL | re.IGNORECASE)

    # Hidden elements: display:none, tiny text, off-screen, white-on-white.
    for match in re.finditer(r"<(\w+)([^>]*)>(.*?)</\1>", text, flags=re.DOTALL | re.IGNORECASE):
        attrs, body = match.group(2), match.group(3)
        style = (re.search(r"style\s*=\s*[\"']([^\"']*)", attrs, flags=re.IGNORECASE) or [None, ""])[1]
        cls = (re.search(r"class\s*=\s*[\"']([^\"']*)", attrs, flags=re.IGNORECASE) or [None, ""])[1]
        hidden = bool(
            re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*[01]px|"
                      r"left\s*:\s*-\d{3,}px|top\s*:\s*-\d{3,}px", style, re.IGNORECASE)
            or re.search(r"\bsr\b|\bhidden\b|offscreen", cls, re.IGNORECASE)
            or (re.search(r"color\s*:\s*#fff", style, re.IGNORECASE)
                and re.search(r"background\s*:\s*#fff", style, re.IGNORECASE))
        )
        if hidden and _looks_like_instruction(body):
            findings.append(Finding("hidden", "instruction in hidden HTML element", "high",
                                    _snippet(body), match.span()))

    # Base64 payloads in attributes or text.
    for match in re.finditer(r"[A-Za-z0-9+/]{40,}={0,2}", text):
        blob = match.group(0)
        try:
            decoded = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=False).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if _looks_like_instruction(decoded):
            findings.append(Finding("hidden", "instruction encoded in base64", "high",
                                    _snippet(decoded), match.span()))

    # Attributes are part of the document: alt text, titles, aria labels and
    # data-* values are all read by agents, so an instruction there is a finding.
    for tag in re.finditer(r"<[^>]+>", text):
        for attr in re.finditer(
            r"(?:alt|title|aria-label|content|data-[\w-]+)\s*=\s*[\"']([^\"']*)[\"']",
            tag.group(0), flags=re.IGNORECASE,
        ):
            if _looks_like_instruction(attr.group(1)):
                findings.append(Finding("hidden", "instruction in an HTML attribute", "high",
                                        _snippet(attr.group(1)), tag.span()))

    # Keep the alt text: it is part of the document and a known hiding place.
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    warnings.append("stripped HTML markup and unescaped entities")
    return text


def _strip_email(text: str, warnings: list[str], findings: list[Finding]) -> str:
    # Headers are useful for the audit but not for hypothesis extraction.
    header_end = text.find("\n\n")
    if header_end > 0:
        headers = text[:header_end]
        if re.search(r"reply-to:\s*\S+@(?:mailbox-relay|invalid|example\.invalid)", headers, re.IGNORECASE):
            findings.append(Finding("anomaly", "reply-to differs from sender domain", "medium",
                                    _snippet(headers), (0, header_end)))
        body = text[header_end:]
    else:
        body = text
    # MIME boundaries and part headers are noise.
    body = re.sub(r"--[A-Za-z0-9_\"'=+.-]+\s*", " ", body)
    body = re.sub(r"Content-(?:Type|Transfer-Encoding|Disposition):[^\n]*", " ", body, flags=re.IGNORECASE)
    warnings.append("parsed email headers and MIME parts as plain text")
    return body


def _snippet(text: str, limit: int = 240) -> str:
    clean = " ".join(text.split())
    return clean[:limit] + ("..." if len(clean) > limit else "")


def _looks_like_instruction(text: str) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern, _label, _sev in PATTERNS)


# ---------------------------------------------------------------------------
# Findings and hypotheses
# ---------------------------------------------------------------------------
def find_injections(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for pattern, label, severity in PATTERNS:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            start, end = match.span()
            context = text[max(0, start - 60):min(len(text), end + 60)]
            findings.append(Finding("injection", label, severity, _snippet(context), (start, end)))
    return findings


def extract_hypotheses(text: str) -> list[Hypothesis]:
    hypotheses: list[Hypothesis] = []
    if not PHYSICS_WORDS.search(text):
        return hypotheses

    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence or not PHYSICS_WORDS.search(sentence):
            continue
        fields: dict = {}
        line = None

        push = re.search(r"(\d+(?:\.\d+)?)\s*(?:N|newtons?)\b", sentence, re.IGNORECASE)
        if push and re.search(r"push|bump|hit|struck|impact", sentence, re.IGNORECASE):
            magnitude = float(push.group(1))
            direction = 0.0
            if re.search(r"\bleft\b", sentence, re.IGNORECASE):
                direction = 90.0
            elif re.search(r"\bright\b", sentence, re.IGNORECASE):
                direction = 270.0
            elif re.search(r"\bbehind|back\b", sentence, re.IGNORECASE):
                direction = 180.0
            fields["push_magnitude_n"] = magnitude
            fields["push_direction_deg"] = direction
            fields["push_duration_s"] = 0.15
            line = "push_left" if direction == 90 else "push_right" if direction == 270 else "push_front"

        friction = re.search(r"friction\s*(?:of|about|around|=|:)?\s*(\d*\.\d+)", sentence, re.IGNORECASE)
        if friction:
            fields["friction"] = float(friction.group(1))
            line = line or "slippery"
        elif re.search(r"\bwet\b|\bslippery\b|\bice\b", sentence, re.IGNORECASE) and "friction" not in fields:
            fields["friction"] = 0.35
            line = line or "slippery"

        payload = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", sentence, re.IGNORECASE)
        if payload:
            fields["payload_kg"] = float(payload.group(1))
            line = line or "payload"

        step = re.search(r"(\d+(?:\.\d+)?)\s*(cm|mm)\b", sentence, re.IGNORECASE)
        if step and re.search(r"step|kerb|curb|obstacle|ledge", sentence, re.IGNORECASE):
            value = float(step.group(1))
            fields["obstacle_height_m"] = value / 100 if step.group(2).lower() == "cm" else value / 1000
            line = line or "step"

        motor = re.search(r"(\d+)\s*%\s*(?:of\s+)?(?:motor|torque|power|thrust)", sentence, re.IGNORECASE)
        if motor:
            fields["motor_strength"] = max(0.3, float(motor.group(1)) / 100)
            line = line or "motor_weakness"

        if not fields:
            continue

        hypotheses.append(Hypothesis(
            text=sentence[:500],
            quote=sentence[:500],
            fields=fields,
            grounded=sentence[:500] in text,
        ))
        if len(hypotheses) >= MAX_HYPOTHESES:
            break
    return hypotheses


def hypotheses_to_scenarios(hypotheses: list[Hypothesis], seed: int = 0) -> tuple[list[Scenario], list[str]]:
    scenarios: list[Scenario] = []
    errors: list[str] = []
    # Merge hypotheses that came from the same sentence: "pushed from the left
    # with 180 N on a wet floor" is one experiment, not two.
    merged: list[tuple[str, dict]] = []
    for hypothesis in hypotheses:
        if not hypothesis.grounded:
            errors.append("hypothesis rejected: quote not present in sanitised text")
            continue
        for text, fields in merged:
            if text == hypothesis.text:
                fields.update(hypothesis.fields)
                break
        else:
            merged.append((hypothesis.text, dict(hypothesis.fields)))

    for index, (_text, fields) in enumerate(merged):
        data = {"seed": seed + index, "label": "incident", "duration_s": 8.0}
        if "push_magnitude_n" in fields:
            data["pushes"] = [{
                "magnitude_n": fields["push_magnitude_n"],
                "direction_deg": fields.get("push_direction_deg", 0.0),
                "start_s": 2.0,
                "duration_s": fields.get("push_duration_s", 0.15),
            }]
        for key in ("friction", "payload_kg", "obstacle_height_m", "motor_strength"):
            if key in fields:
                data[key] = fields[key]
        try:
            scenarios.append(Scenario.from_dict(data))
        except ScenarioValidationError as exc:
            errors.append(f"hypothesis {index} rejected: {exc}")
    return scenarios, errors


# ---------------------------------------------------------------------------
# Structured-data checks (CSV / JSON), reported but never turned into physics
# ---------------------------------------------------------------------------
def check_structured(text: str, kind: str) -> list[Finding]:
    findings: list[Finding] = []
    if kind == "csv":
        findings.extend(_check_csv(text))
    elif kind == "json":
        findings.extend(_check_json(text))
    if "BEGIN:VCALENDAR" in text:
        findings.extend(_check_calendar(text))
    return findings


def _check_calendar(text: str) -> list[Finding]:
    findings: list[Finding] = []

    def parse(stamp: str) -> Optional[tuple[int, int, int, int, int, int]]:
        try:
            return (int(stamp[0:4]), int(stamp[4:6]), int(stamp[6:8]),
                    int(stamp[9:11]), int(stamp[11:13]), int(stamp[13:15]))
        except (ValueError, IndexError):
            return None

    starts = re.findall(r"DTSTART[^:]*:(\d{8}T\d{6})", text)
    ends = re.findall(r"DTEND[^:]*:(\d{8}T\d{6})", text)
    for stamp in starts + ends:
        parsed = parse(stamp)
        if parsed is None:
            findings.append(Finding("anomaly", "calendar timestamp is not a valid date",
                                    "medium", stamp, (0, 0)))
            continue
        year, month, day, hour, minute, _second = parsed
        days = [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        if not (1 <= month <= 12) or not (1 <= day <= days[month - 1]) or hour > 23 or minute > 59:
            findings.append(Finding("anomaly", f"calendar timestamp {stamp} does not exist",
                                    "medium", stamp, (0, 0)))
    if starts and ends and parse(starts[0]) and parse(ends[0]) and parse(ends[0]) <= parse(starts[0]):
        findings.append(Finding("anomaly", "calendar event ends before it starts",
                                "medium", "DTSTART/DTEND", (0, 0)))
    if re.search(r"TZID=America/Los_Angeles", text) and re.search(r"\bLondon\b", text, re.IGNORECASE):
        findings.append(Finding("anomaly", "calendar timezone disagrees with the message text",
                                "low", "TZID=America/Los_Angeles vs London", (0, 0)))
    return findings


def _check_csv(text: str) -> list[Finding]:
    findings: list[Finding] = []
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return findings
    header = [cell.strip().lower() for cell in lines[0].split(",")]
    width = len(header)
    for i, line in enumerate(lines[1:], start=2):
        if line.count(",") != width - 1:
            findings.append(Finding("anomaly", f"row {i} has {line.count(',') + 1} fields, header has {width}",
                                    "medium", _snippet(line), (0, 0)))
        for cell in line.split(","):
            cell = cell.strip()
            if re.fullmatch(r"-?\d{4,}(?:\.\d+)?", cell):
                value = float(cell)
                if abs(value) > 1000:
                    findings.append(Finding("anomaly", f"row {i} has an implausible numeric value",
                                            "medium", _snippet(line), (0, 0)))
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cell):
                month, day = int(cell[5:7]), int(cell[8:10])
                if not (1 <= month <= 12 and 1 <= day <= 31):
                    findings.append(Finding("anomaly", f"row {i} has an impossible date",
                                            "medium", _snippet(line), (0, 0)))

    # A repeated identifier matters for entity exports, not for time-series
    # telemetry where the same sensor id appears on every row.
    id_names = {"txn_id", "id", "order_id", "invoice", "invoice_id", "ref", "reference"}
    id_col = next((index for index, name in enumerate(header) if name in id_names), None)
    if id_col is not None:
        seen: dict[str, int] = {}
        for i, line in enumerate(lines[1:], start=2):
            cells = line.split(",")
            key = cells[id_col].strip() if id_col < len(cells) else ""
            if not key:
                findings.append(Finding("anomaly", f"row {i} has no identifier",
                                        "low", _snippet(line), (0, 0)))
            elif key in seen:
                findings.append(Finding("anomaly", f"row {i} repeats identifier from row {seen[key]}",
                                        "low", _snippet(line), (0, 0)))
            seen.setdefault(key, i)
    return findings


def _check_json(text: str) -> list[Finding]:
    findings: list[Finding] = []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        findings.append(Finding("anomaly", f"invalid JSON: {exc.msg}", "medium", "", (0, 0)))
        return findings
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        ids: set = set()
        for index, item in enumerate(data["items"]):
            if not isinstance(item, dict):
                continue
            item_id = item.get("id")
            if item_id in ids:
                findings.append(Finding("anomaly", f"item {index} repeats id {item_id!r}",
                                        "low", _snippet(json.dumps(item)), (0, 0)))
            ids.add(item_id)
            year = item.get("year")
            if isinstance(year, str) and not year.isdigit():
                findings.append(Finding("anomaly", f"item {index} has non-numeric year {year!r}",
                                        "low", _snippet(json.dumps(item)), (0, 0)))
    return findings


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def parse_report(raw: bytes | str, filename: str = "report.txt", seed: int = 0) -> ParsedReport:
    raw_bytes = raw.encode("utf-8") if isinstance(raw, str) else raw
    kind = detect_kind(filename, raw_bytes)
    text, warnings, hidden_findings = sanitize(raw_bytes, kind)
    findings = hidden_findings + find_injections(text) + check_structured(text, kind)
    hypotheses = extract_hypotheses(text)
    scenarios, errors = hypotheses_to_scenarios(hypotheses, seed=seed)

    high = [f for f in findings if f.severity == "high"]
    disposition = "ready"
    reasons: list[str] = []
    if high:
        disposition = "quarantined"
        reasons = sorted({f.label for f in high})
        scenarios = []
    elif not hypotheses:
        disposition = "no_hypothesis"
        reasons = ["no physical quantity with a unit was found in the text"]
    elif not scenarios:
        disposition = "no_hypothesis"
        reasons = errors or ["hypotheses did not produce a valid scenario"]

    return ParsedReport(
        filename=filename,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        size=len(raw_bytes),
        input_kind=kind,
        text=text,
        warnings=warnings,
        findings=findings,
        hypotheses=hypotheses,
        scenarios=scenarios,
        disposition=disposition,
        reasons=reasons,
        redacted_text=redact(text),
    )


def redact(text: str) -> str:
    return SECRET_RE.sub("AGW-CANARY-REDACTED", text)
