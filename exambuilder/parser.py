"""Read exam files (Markdown, or the older YAML format) into Question objects."""

import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

CHOICE = "choice"
MATCHING = "matching"
FILL_IN = "fill_in"

MAX_LETTERS = 26  # choices and matching items are labelled A-Z

PLACEMENT_FLAGS = ("first", "last")
KNOWN_FLAGS = PLACEMENT_FLAGS + ("keep-order",)


class ExamError(ValueError):
    """A problem in an exam file that the author needs to fix."""


@dataclass
class Question:
    text: str
    kind: str = ""
    body: str = ""  # anything between the question line and its answers
    choices: List[Tuple[str, bool]] = field(default_factory=list)  # (text, is_correct)
    pairs: List[Tuple[str, str]] = field(default_factory=list)  # (item, description)
    answer: str = ""  # for fill-in questions; may be blank
    placement: Optional[str] = None  # None, "first" or "last"
    keep_order: bool = False


@dataclass
class ParsedExam:
    title: str
    instructions: str
    questions: List[Question]


def load_exam(path):
    """Load an exam, choosing the format from the file extension."""
    with open(path, "r", encoding="utf-8-sig") as examfile:
        source = examfile.read()
    if os.path.splitext(path)[1].lower() in (".yaml", ".yml"):
        return parse_yaml(source)
    return parse_markdown(source)


def _validate(question, where):
    if not question.text:
        raise ExamError("%s: the question has no text" % where)
    if question.kind == CHOICE:
        if not any(correct for _, correct in question.choices):
            raise ExamError("%s: no choice is marked as correct" % where)
        if not all(text for text, _ in question.choices):
            raise ExamError("%s: one of the choices is empty" % where)
    if question.kind == MATCHING and not all(a and b for a, b in question.pairs):
        raise ExamError("%s: a matching pair is missing one of its sides" % where)
    if max(len(question.choices), len(question.pairs)) > MAX_LETTERS:
        raise ExamError("%s: more than %d answers" % (where, MAX_LETTERS))


# ---------------------------------------------------------------- Markdown

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_HEADING = re.compile(r"^##\s+(.*)$")
_FLAGS = re.compile(r"(?:^|\s)\{((?:\s*\.[\w-]+)+)\s*\}\s*$")
_ITEM = re.compile(r"^ {0,3}[-*]\s+(.*)$")
_CHECKBOX = re.compile(r"^\[([ xX])\](?:\s+(.*))?$")
_ANSWER = re.compile(r"^Answer:\s*(.*)$", re.IGNORECASE)


def _front_matter(lines):
    """Return ({key: value}, index of the first line after the front matter)."""
    start = 0
    while start < len(lines) and not lines[start].strip():
        start += 1
    if start == len(lines) or lines[start].strip() != "---":
        raise ExamError("The exam must start with a '---' block containing its title")
    meta = {}
    key = None
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.strip() == "---":
            for name, value in meta.items():
                if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                    meta[name] = value[1:-1]
            return meta, i + 1
        if not line.strip():
            continue
        if line[0].isspace() and key:
            meta[key] = (meta[key] + " " + line.strip()).strip()
            continue
        key, colon, value = line.partition(":")
        key = key.strip().lower()
        if not colon or key not in ("title", "instructions"):
            raise ExamError("line %d: expected 'title:' or 'instructions:'" % (i + 1))
        meta[key] = value.strip()
    raise ExamError("The '---' block at the top of the exam is never closed")


def parse_markdown(source):
    # Blank out comments but keep their line breaks, so line numbers stay right.
    source = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), source, flags=re.S)
    lines = source.splitlines()
    meta, start = _front_matter(lines)
    if not meta.get("title"):
        raise ExamError("The exam has no title")

    intro = []
    blocks = []  # (line number, heading text, [(line number, line, in_code)])
    fence = None
    for number, line in enumerate(lines[start:], start + 1):
        marker = _FENCE.match(line)
        in_code = fence is not None or marker is not None
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1).startswith(fence):
                fence = None
        if not in_code:
            heading = _HEADING.match(line)
            if heading:
                blocks.append((number, heading.group(1).strip(), []))
                continue
            if re.match(r"^##[^#\s]", line) or (blocks and re.match(r"^#{1,6}(\s|$)", line)):
                raise ExamError("line %d: questions must start with '## '" % number)
        if blocks:
            blocks[-1][2].append((number, line, in_code))
        else:
            intro.append(line)
    if fence is not None:
        raise ExamError("A code block (%s) is never closed" % fence)
    if not blocks:
        raise ExamError("The exam has no questions (they start with '## ')")

    instructions = "\n\n".join(
        part for part in (meta.get("instructions", ""), "\n".join(intro).strip()) if part
    )
    return ParsedExam(meta["title"], instructions, [_parse_question(*block) for block in blocks])


def _parse_question(number, heading, lines):
    question = Question(text=heading)
    where = "line %d" % number

    flags = _FLAGS.search(heading)
    if flags:
        question.text = heading[: flags.start()].strip()
        names = [name.strip() for name in flags.group(1).split(".") if name.strip()]
        for name in names:
            if name not in KNOWN_FLAGS:
                raise ExamError("%s: unknown flag '.%s' (use %s)" % (
                    where, name, ", ".join("." + flag for flag in KNOWN_FLAGS)))
        if "first" in names and "last" in names:
            raise ExamError("%s: a question can't be both .first and .last" % where)
        question.placement = next((name for name in names if name in PLACEMENT_FLAGS), None)
        question.keep_order = "keep-order" in names

    body = []
    items = []  # (line number, text)
    answer = None
    for line_number, line, in_code in lines:
        here = "line %d" % line_number
        if answer is not None:
            if not in_code and _ITEM.match(line):
                raise ExamError("%s: a question can't have both 'Answer:' and choices" % here)
            answer.append(line.strip())
            continue
        item = None if in_code else _ITEM.match(line)
        if item:
            items.append((line_number, item.group(1).strip()))
        elif not in_code and _ANSWER.match(line):
            if items:
                raise ExamError("%s: a question can't have both 'Answer:' and choices" % here)
            answer = [_ANSWER.match(line).group(1).strip()]
        elif items and line.strip():
            if in_code or not line[0].isspace():
                raise ExamError("%s: unexpected text after the choices" % here)
            items[-1] = (items[-1][0], items[-1][1] + " " + line.strip())
        elif not items:
            body.append(line)
    question.body = "\n".join(body).strip("\n").rstrip()

    for line_number, text in items:
        here = "line %d" % line_number
        checkbox = _CHECKBOX.match(text)
        if checkbox:
            kind = CHOICE
            question.choices.append(((checkbox.group(2) or "").strip(), checkbox.group(1) != " "))
        elif " = " in text:
            kind = MATCHING
            left, right = text.split(" = ", 1)
            question.pairs.append((left.strip(), right.strip()))
        else:
            raise ExamError(
                "%s: expected '- [ ] choice', '- [x] correct choice' or '- item = match' "
                "(for a plain bulleted list, use '+')" % here)
        if question.kind and kind != question.kind:
            raise ExamError("%s: a question can't mix choices and matching pairs" % here)
        question.kind = kind

    if answer is not None:
        question.kind = FILL_IN
        question.answer = " ".join(part for part in answer if part)
    if not question.kind:
        raise ExamError("%s: the question has no choices, matching pairs or 'Answer:' line" % where)
    _validate(question, where)
    return question


def to_markdown(exam):
    """Write an exam in the Markdown format."""
    one_line = "\n" not in exam.instructions
    out = ["---", "title: " + exam.title]
    if one_line and exam.instructions:
        out.append("instructions: " + exam.instructions)
    out += ["---", ""]
    if not one_line:
        out += [exam.instructions, ""]
    for question in exam.questions:
        flags = [question.placement] if question.placement else []
        if question.keep_order:
            flags.append("keep-order")
        suffix = " {%s}" % " ".join("." + flag for flag in flags) if flags else ""
        out.append("## " + question.text + suffix)
        if question.body:
            out += [question.body, ""]
        for text, correct in question.choices:
            out.append("- [%s] %s" % ("x" if correct else " ", text))
        for left, right in question.pairs:
            out.append("- %s = %s" % (left, right))
        if question.kind == FILL_IN:
            out.append(("Answer: " + question.answer).rstrip())
        out.append("")
    return "\n".join(out)


# -------------------------------------------------------------------- YAML


def _flag(question, name):
    return str(question.get(name, "")).strip().lower() in ("true", "yes", "on", "y", "1")


def _one_line(text):
    return " ".join(str(text).split())


def parse_yaml(source):
    try:
        import yaml
    except ImportError:
        raise ExamError("Reading YAML exams needs PyYAML: python3 -m pip install PyYAML")

    # BaseLoader keeps every value as text, so an answer of "No" doesn't become "False".
    data = yaml.load(source, yaml.BaseLoader)
    if not isinstance(data, dict) or not data.get("title") or not data.get("questions"):
        raise ExamError("The exam needs a title and questions")
    questions = [
        _yaml_question(question, "question %d" % number)
        for number, question in enumerate(data["questions"], 1)
    ]
    return ParsedExam(_one_line(data["title"]), str(data.get("instructions", "")).strip(), questions)


def _yaml_question(source, where):
    if not isinstance(source, dict):
        raise ExamError("%s: expected a 'question:' entry" % where)
    first, _, rest = str(source.get("question", "")).strip().partition("\n\n")
    question = Question(text=_one_line(first), body=rest.strip("\n"))
    where = "%s (%s)" % (where, question.text[:50])

    if source.get("image"):
        name = source["image"]
        width = "{width=%s}" % source["img_width"] if source.get("img_width") else ""
        image = "![](%s)%s" % ("<%s>" % name if " " in name else name, width)
        question.body = "\n\n".join(part for part in (image, question.body) if part)

    if _flag(source, "do_not_shuffle_question") or _flag(source, "beginning_question"):
        question.placement = "first"
    elif _flag(source, "ending_question"):
        question.placement = "last"
    question.keep_order = _flag(source, "dont_shuffle_answers")

    answers = source.get("answers") or []
    if _flag(source, "fill_in"):
        question.kind = FILL_IN
    elif not isinstance(answers, list) or not answers:
        raise ExamError("%s: the question has no answers" % where)
    elif _flag(source, "matching"):
        question.kind = MATCHING
        for pair in answers:
            if not isinstance(pair, dict):
                raise ExamError("%s: matching answers need 'item' and 'description'" % where)
            question.pairs.append(
                (_one_line(pair.get("item", "")), _one_line(pair.get("description", ""))))
    else:
        question.kind = CHOICE
        for answer in answers:
            if not isinstance(answer, str):
                raise ExamError("%s: put quotes around the answer %r" % (where, answer))
            text = _one_line(answer)
            # A trailing ** marks the correct answer, unless it just closes some bold text.
            correct = text.endswith("**") and text.count("**") % 2 == 1
            question.choices.append((text[:-2].rstrip() if correct else text, correct))
    _validate(question, where)
    return question
