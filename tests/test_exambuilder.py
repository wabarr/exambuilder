import contextlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile

from exambuilder.convert import convert
from exambuilder.docx_key import mark_as_key
from exambuilder.Exam import Exam
from exambuilder.parser import ExamError, parse_markdown, parse_yaml

try:
    import yaml
except ImportError:
    yaml = None

HEADER = "---\ntitle: Test: one\ninstructions: Choose\n---\n"

EXAM = HEADER + """
## Middle **bold**
- [ ] **bold** wrong
- [x] 1984.
- [ ] > 5 mm
- [ ] E. coli

## Fill {.first}
Answer: secretword

## Code
```
## not a question
- not a choice
```
- [x] yes
- [ ] no

## Match {.last}
- dog = barks | woofs
- cat = meows
- cow = moos
- pig = oinks
"""

YAML = """
title: Old
instructions: Hi
questions:
  - question: "Pick: one"
    image: a b.png
    img_width: 2in
    answers: [No, "**bold** wrong", right**]
  - question: Fill
    fill_in: True
    beginning_question: False
  - question: Match
    matching: True
    ending_question: True
    answers:
      - {item: dog, description: barks}
      - {item: cat, description: meows}
"""


def parse(questions):
    return parse_markdown(HEADER + questions)


class ParserTest(unittest.TestCase):
    def test_question_types(self):
        exam = parse_markdown(EXAM)
        self.assertEqual(exam.title, "Test: one")
        self.assertEqual([q.kind for q in exam.questions], ["choice", "fill_in", "choice", "matching"])
        self.assertEqual([q.placement for q in exam.questions], [None, "first", None, "last"])
        self.assertEqual([c for _, c in exam.questions[0].choices], [False, True, False, False])
        self.assertIn("## not a question", exam.questions[2].body)

    def test_mistakes_are_reported(self):
        for source, message in [
            ("## Q\n", "line 5: the question has no choices"),
            ("## Q\n- [ ] a\n- [ ] b\n", "no choice is marked"),
            ("## Q\n- [x] a\n- b\n", "line 7: expected"),
            ("## Q\n- [x] a\n- b = c\n", "can't mix"),
            ("## Q\n- [x] a\nAnswer: b\n", "both"),
            ("## Q\nAnswer: b\n- [x] a\n", "both"),
            ("## Q\n- [x] a\nstray\n", "unexpected text"),
            ("## Q {.frist}\n- [x] a\n", "unknown flag"),
            ("## Q\n- [x] a\n##Q2\n- [x] a\n", "must start with"),
            ("## Q\n- [x]\n", "empty"),
            ("text\n", "no questions"),
        ]:
            with self.subTest(source), self.assertRaisesRegex(ExamError, message):
                parse(source)

    def test_comments_and_wrapped_choices(self):
        exam = parse("<!--\n## hidden\n-->\n## Q\n- [x] long\n  choice\n\n- [ ] b\n")
        self.assertEqual(exam.questions[0].choices, [("long choice", True), ("b", False)])


@unittest.skipUnless(yaml, "PyYAML is not installed")
class YamlTest(unittest.TestCase):
    def test_yaml(self):
        pick, fill, match = parse_yaml(YAML).questions
        self.assertEqual(pick.choices, [("No", False), ("**bold** wrong", False), ("right", True)])
        self.assertEqual(pick.body, "![](<a b.png>){width=2in}")
        self.assertEqual((fill.kind, fill.placement), ("fill_in", None))
        self.assertEqual((match.kind, match.placement), ("matching", "last"))

    def test_convert(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "Old.yaml")
            with open(path, "w") as outfile:
                outfile.write(YAML)
            with open(convert(path)) as converted:
                self.assertEqual(parse_markdown(converted.read()), parse_yaml(YAML))
            with self.assertRaises(FileExistsError):
                convert(path)


class ExamTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name

    def exam(self, source=EXAM):
        with open(os.path.join(self.dir, "Exam.md"), "w") as outfile:
            outfile.write(source)
        return Exam(self.dir, "Exam.md")

    def make(self, *args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.exam().make_versions(*args, **kwargs)
        return output.getvalue()

    def plain(self, name):
        return subprocess.run(["pandoc", "--wrap=none", "-t", "plain", os.path.join(self.dir, name)],
                              check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")

    def part(self, name, part):
        with zipfile.ZipFile(os.path.join(self.dir, name)) as docx:
            return docx.read(part).decode("utf-8")

    def test_missing_image(self):
        with self.assertRaisesRegex(ExamError, "nope.png"):
            self.exam(HEADER + "## Q\n![](nope.png)\n- [x] a\n")

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc is not installed")
    def test_exam_and_key_agree(self):
        for seed in range(5):
            self.make("T", n=1, seed=seed)
            exam, key = self.plain("T_VERSION_A.docx"), self.plain("T_VERSION_A_KEY.docx")
            answers = self.plain("T_VERSION_A_ANSWERS.docx")
            # only the matching letters may differ between the exam and the key
            blank = lambda text: re.sub(r"(?<=\s)(____|[A-D])(?=\s)", "?", text)
            self.assertEqual(re.sub(r"[ -]+", " ", blank(exam)), re.sub(r"[ -]+", " ", blank(key)))
            self.assertEqual(exam.count("____"), 4)
            self.assertNotIn("secretword", exam + key)
            self.assertIn("secretword", answers)
            for text in ("1984.", "> 5 mm", "E. coli", "barks | woofs"):
                self.assertIn(text, exam)

            # the list of answers must point at the correct choice and descriptions
            letters = dict(re.findall(r"(?m)^(\d)\.\s+(.*)$", answers))
            number = re.search(r"(?m)^(\d)\.\s+Middle", exam).group(1)
            self.assertRegex(exam, r"(?m)^\s+%s\.\s+1984\." % letters[number])
            sounds = {"A": "barks | woofs", "B": "meows", "C": "moos", "D": "oinks"}
            listed = re.findall(r"barks \| woofs|meows|moos|oinks", exam)
            self.assertEqual([sounds[letter] for letter in letters["4"].split(", ")], listed)

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc is not installed")
    def test_key_marks_answers_only_on_key(self):
        self.make("T", n=1, seed=1)
        self.assertNotIn("correct_answer", self.part("T_VERSION_A.docx", "word/document.xml"))
        self.assertIn("correct_answer", self.part("T_VERSION_A_KEY.docx", "word/document.xml"))
        self.assertIn("ANSWER KEY", self.part("T_VERSION_A_KEY.docx", "word/header_answer_key.xml"))
        style = re.search(r'<w:style [^>]*w:styleId="correct_answer".*?</w:style>',
                          self.part("T_VERSION_A_KEY.docx", "word/styles.xml")).group()
        self.assertIn("w:shd", style)
        self.assertNotIn("<w:b", style)

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc is not installed")
    def test_existing_header_is_kept(self):
        self.make("T", n=1, seed=1)
        key = os.path.join(self.dir, "T_VERSION_A_KEY.docx")
        mark_as_key(key)  # the key already has a header, as with one from reference.docx
        self.assertEqual(self.part("T_VERSION_A_KEY.docx", "word/header_answer_key.xml").count("ANSWER KEY"), 2)
        self.assertEqual(self.part("T_VERSION_A_KEY.docx", "word/document.xml").count("<w:headerReference"), 1)

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc is not installed")
    def test_seed_and_files(self):
        output = self.make("T", n=2)
        self.assertEqual(sorted(os.listdir(self.dir)), ["Exam.md"] + sorted(
            "T_VERSION_%s%s.docx" % (v, s) for v in "AB" for s in ("", "_KEY", "_ANSWERS")))
        before = self.plain("T_VERSION_B.docx")
        self.make("T", n=2, seed=int(re.search(r"seed=(\d+)", output).group(1)))
        self.assertEqual(self.plain("T_VERSION_B.docx"), before)


if __name__ == "__main__":
    unittest.main()
