import os
import random
import re
import string
import subprocess
from dataclasses import replace
from itertools import count, islice, product
from urllib.parse import unquote

from .docx_key import ANSWER_STYLE, mark_as_key
from .parser import CHOICE, MATCHING, ExamError, load_exam

LETTERS = string.ascii_uppercase


class Exam:
    def __init__(self, dir, examFile=None, examYAML=None):
        ## Each exam has its own folder called dir, all other paths are in reference to this dir
        ## examFile is the Markdown (.md) or YAML (.yaml) file containing the questions
        ## examYAML is the old name for examFile, and still works
        if (examFile is None) == (examYAML is None):
            raise TypeError("Supply the exam file name as examFile")
        self.dir = os.path.abspath(os.path.expanduser(dir))
        self.parsed_exam = load_exam(os.path.join(self.dir, examFile or examYAML))
        self._check_images()

    def make_versions(self, baseOutFileName, n=4, version=None, shuffle_questions=True, shuffle_answers=True,
                      makeGradingKey=True, seed=None):
        ## baseOutFileName should not include the file extension
        ## version is the version identifier. If None, it will use capital letters to identify versions
        ## seed makes the shuffling repeatable. If None, one is chosen and printed
        if n > 1 and version is not None:
            raise ValueError("Supplying a custom version identifier only works when making a single exam version. ")

        seed = self._choose_seed(seed)
        versions = list(islice(_version_names(), n)) if version is None else [str(version)]
        for versionID in versions:
            self.make_exam(baseOutFileName + "_VERSION_" + versionID + ".docx", version=versionID,
                           makeGradingKey=makeGradingKey, shuffle_questions=shuffle_questions,
                           shuffle_answers=shuffle_answers, seed=seed)

    def make_exam(self, outfilename, version="A", makeGradingKey=True, shuffle_questions=True, shuffle_answers=True,
                  seed=None):
        ## outfilename is the name of the resulting exam document
        ## version is a letter indicating the exam version
        ## makeGradingKey also writes a full key (_KEY) and a short list of answers (_ANSWERS)
        seed = self._choose_seed(seed)
        version = str(version)
        ## shuffle once, so that the exam and its key always agree
        questions = self._arrange(random.Random("%s-%s" % (seed, version)), shuffle_questions, shuffle_answers)

        base = outfilename[:-len(".docx")] if outfilename.lower().endswith(".docx") else outfilename
        self._pandoc(self._exam_markdown(questions, version, isKey=False), base + ".docx")
        if makeGradingKey:
            keyPath = self._pandoc(self._exam_markdown(questions, version, isKey=True), base + "_KEY.docx")
            mark_as_key(keyPath)
            self._pandoc(self._answers_markdown(questions, version), base + "_ANSWERS.docx")

    @staticmethod
    def _choose_seed(seed):
        if seed is None:
            seed = random.SystemRandom().randrange(1, 1000000)
            print("Shuffled with seed=%d (pass this seed to make the same versions again)" % seed)
        return seed

    def _arrange(self, rng, shuffle_questions, shuffle_answers):
        groups = {"first": [], None: [], "last": []}
        for question in self.parsed_exam.questions:
            groups[question.placement].append(question)
        if shuffle_questions:
            rng.shuffle(groups[None])

        arranged = []
        for question in groups["first"] + groups[None] + groups["last"]:
            choices = list(question.choices)
            if shuffle_answers and not question.keep_order:
                rng.shuffle(choices)
            ## the descriptions are listed beside their own items in the exam file, so they are
            ## shuffled even without shuffle_answers: otherwise the answers would be A, B, C...
            order = list(range(len(question.pairs)))
            if not question.keep_order:
                rng.shuffle(order)
            arranged.append((replace(question, choices=choices), order))
        return arranged

    def _exam_markdown(self, questions, version, isKey):
        ## the exam and the key must only differ in ways that can't move any text
        out = [self._title(version), self.parsed_exam.instructions, "******"]
        for number, (question, order) in enumerate(questions, 1):
            parts = [_escape_start(question.text), question.body]
            if question.kind == CHOICE:
                parts.append("\n".join(
                    "%s.  %s" % (LETTERS[i], _mark(text) if isKey and correct else _escape_start(text))
                    for i, (text, correct) in enumerate(question.choices)))
            elif question.kind == MATCHING:
                parts.append(_matching_table(question.pairs, order, isKey))
            out.append(_list_item(number, "\n\n".join(part for part in parts if part)))
        return "\n\n".join(part for part in out if part) + "\n"

    def _answers_markdown(self, questions, version):
        lines = []
        for number, (question, order) in enumerate(questions, 1):
            if question.kind == CHOICE:
                answer = ", ".join(LETTERS[i] for i, (_, correct) in enumerate(question.choices) if correct)
            elif question.kind == MATCHING:
                answer = ", ".join(LETTERS[i] for i in order)
            else:
                answer = _escape_start(question.answer) or "(no answer given)"
            lines.append(_list_item(number, answer))
        return self._title(version, " Answers") + "\n\n" + "\n".join(lines) + "\n"

    def _title(self, version, suffix=""):
        return "%% %s (Version %s)%s" % (self.parsed_exam.title, version, suffix)

    def _image_dirs(self):
        return [self.dir, os.path.join(self.dir, "images")]

    def _check_images(self):
        ## pandoc only warns about missing images, and leaves them out
        texts = [self.parsed_exam.instructions]
        for question in self.parsed_exam.questions:
            texts += [question.text, question.body]
            texts += [text for text, _ in question.choices]
            texts += [side for pair in question.pairs for side in pair]
        for text in texts:
            for match in re.finditer(r"!\[[^\]]*\]\(\s*(?:<([^>]+)>|([^)\s]+))", text):
                name = match.group(1) or match.group(2)
                if re.match(r"(https?|data):", name):
                    continue
                if not any(os.path.isfile(os.path.join(folder, candidate))
                           for folder in self._image_dirs() for candidate in (name, unquote(name))):
                    raise ExamError("Image not found in %s or its images folder: %s" % (self.dir, name))

    def _pandoc(self, markdown, outfilename):
        path = os.path.join(self.dir, outfilename)
        args = ["pandoc",
                ## without this, an image's description would be printed as a caption
                "--from", "markdown-implicit_figures",
                ## always use the column widths we give for tables, however long the rows are
                "--columns", "10",
                "--resource-path", os.pathsep.join(self._image_dirs()),
                "-s", "-o", path]
        fullRefPath = os.path.join(self.dir, "reference.docx")
        if os.path.isfile(fullRefPath):
            args += ["--reference-doc", fullRefPath]
        try:
            result = subprocess.run(args, input=markdown.encode("utf-8"), stderr=subprocess.PIPE)
        except FileNotFoundError:
            raise RuntimeError("pandoc was not found. Install it from https://pandoc.org/") from None
        message = result.stderr.decode("utf-8", "replace").strip()
        if result.returncode != 0:
            raise RuntimeError("pandoc could not make %s:\n%s" % (outfilename, message))
        if message:
            print(message)
        return path


def _version_names():
    ## A, B, ... Z, AA, AB, ...
    for length in count(1):
        for letters in product(LETTERS, repeat=length):
            yield "".join(letters)


def _list_item(number, text):
    marker = ("%d." % number).ljust(3) + " "
    lines = text.split("\n")
    return "\n".join([marker + lines[0]] + [" " * len(marker) + line if line else "" for line in lines[1:]])


def _escape_start(text):
    ## stop text like "1984." or "> 5 mm" from being read as a list or a quotation
    text = re.sub(r"^(\w+)([.)])(?=\s|$)", r"\1\\\2", text)
    return re.sub(r"^(\(\w+\)|[-+*](?=\s)|[#>])", r"\\\1", text)


def _mark(text):
    return "<span custom-style='%s'>%s</span>" % (ANSWER_STYLE, text)


def _matching_table(pairs, order, isKey):
    ## https://pandoc.org/MANUAL.html#tables (the dashes set the column widths)
    rows = ["| | | | |", "|%s|%s|%s|%s|" % ("-" * 6, "-" * 37, "-" * 10, "-" * 47)]
    for i, matched in enumerate(order):
        blank = _mark(LETTERS[matched]) if isKey else r"\_\_\_\_"
        cells = [LETTERS[i] + r"\.", pairs[i][0], blank, pairs[matched][1]]
        rows.append("| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", cell) for cell in cells) + " |")
    return "\n".join(rows)
