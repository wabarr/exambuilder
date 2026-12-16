## run this from the root exambuilder directory: python3 -m example.example_usage

import os

from exambuilder.Exam import Exam

test = Exam(dir=os.path.dirname(os.path.abspath(__file__)), examFile="Exam.md")

test.make_versions("BaseFilenameForVersions", n=2)
