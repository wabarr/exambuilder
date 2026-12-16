## exambuilder

Simple python class that reads a Markdown file containing multiple choice, fill-in or matching exam questions and produces multiple versions of `.docx` exam files with randomized question order, each with a matching answer key.

### Dependencies

*   Python 3.7 or later
*   recent version of [`pandoc`](https://pandoc.org/) in search path
*   PyYAML, only if you have exams in the old YAML format (`python3 -m pip install -r requirements.txt`)

### Usage

    from exambuilder.Exam import Exam
    test = Exam(dir="~/ExamDirectory", examFile="Exam.md")
    test.make_versions("Midterm", n=4)

The `dir` argument provides a directory where all the associated exam files will be placed. If this directory doesn't exist you will get an error. `examFile` must be located within `dir`.

For each version, this writes three files to `dir`:

*   `Midterm_VERSION_A.docx`: the exam
*   `Midterm_VERSION_A_KEY.docx`: the same exam with the correct answers shaded and "ANSWER KEY" in the page header
*   `Midterm_VERSION_A_ANSWERS.docx`: a short list of the answers, for quick grading

Existing files with the same names are replaced. Other arguments to `make_versions()`:

*   `shuffle_questions=False` keeps the questions in order
*   `shuffle_answers=False` keeps multiple choice answers in order. Matching questions are still shuffled.
*   `makeGradingKey=False` writes only the exams
*   `version="Makeup"` names the version yourself (requires `n=1`)
*   `seed=1234` makes the same versions every time, as long as the exam file doesn't change. If you don't supply a seed, the one used is printed.

### Writing an exam

    ---
    title: Midterm 1
    instructions: These appear below the title, and **can contain markdown formatting**
    ---

    ## Which of these is a primate?
    ![](lemur.png){width=3in}
    - [ ] Dog
    - [x] Lemur
    - [ ] Cow

    ## The powerhouse of the cell is the ________.
    Answer: mitochondrion

    ## Match each animal to its sound. {.last}
    - dog = barks
    - cat = meows

Every question starts with `## ` and has one of these:

*   **Multiple choice:** a list with `[x]` for the correct choice and `[ ]` for the others. You can mark more than one as correct.
*   **Fill in the blank:** an `Answer:` line. The answer only appears in the `_ANSWERS` file, because adding it to the key would move the text below it. You can leave it blank.
*   **Matching:** a list of pairs separated by ` = `. The right-hand side is shuffled.

You can put more text, images or code between the question and its answers. For a bulleted list there, start the lines with `+`.

These flags go at the end of the question line, and can be combined, as in `{.last .keep-order}`:

*   `{.first}` keeps the question at the beginning of the exam
*   `{.last}` keeps the question at the end of the exam
*   `{.keep-order}` doesn't shuffle its answers (useful for "all of the above")

Text inside `<!-- -->` is ignored. If something is wrong with the file, such as a question with no correct answer, you get an error with its line number.

### Images

Images can be in `dir` or in an `images/` folder inside it. Set the width with a number and a unit: `px`, `cm`, `mm`, `in`, `inch` or `%`, without a space (e.g. `{width=2in}`). If a correct choice is only an image or an equation, the shading won't show on the key, so check the `_ANSWERS` file.

### Styles

If a file named `reference.docx` exists in `dir` then the styles in this document will be applied to the output files. Read more on the `pandoc` documentation for details on how this works. The key always uses grey shading for correct answers, even if `reference.docx` has its own `correct_answer` style, because bold or larger text would make the key's layout differ from the exam.

### Old YAML exams

YAML exams still work: use the `.yaml` file as `examFile`. To convert one to Markdown:

    python3 -m exambuilder.convert path/to/Exam.yaml

This writes `Exam.md` next to it, and won't overwrite an existing file.

### Tests

    python3 -m unittest
