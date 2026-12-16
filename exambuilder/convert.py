"""Convert an old YAML exam to Markdown: python3 -m exambuilder.convert Exam.yaml"""

import os
import sys

from .parser import ExamError, load_exam, parse_markdown, to_markdown


def convert(yaml_path):
    """Write a .md file next to the YAML file, and return its path."""
    markdown_path = os.path.splitext(yaml_path)[0] + ".md"
    exam = load_exam(yaml_path)
    markdown = to_markdown(exam)

    # Read the result back, so that nothing can be lost or changed without notice.
    converted = parse_markdown(markdown)
    for number, (before, after) in enumerate(zip(exam.questions, converted.questions), 1):
        if before != after:
            raise ExamError("question %d can't be converted exactly: %s" % (number, before.text))
    if converted != exam:
        raise ExamError("The title, instructions or number of questions can't be converted exactly")

    with open(markdown_path, "x", encoding="utf-8") as outfile:  # "x" never overwrites a file
        outfile.write(markdown)
    return markdown_path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 -m exambuilder.convert Exam.yaml")
    try:
        print("Wrote " + convert(sys.argv[1]))
    except FileExistsError as error:
        sys.exit("%s already exists, so nothing was written" % error.filename)
    except (ExamError, OSError) as error:
        sys.exit("Error: %s" % error)
