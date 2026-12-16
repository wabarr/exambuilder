"""Turn a .docx made by pandoc into an answer key without moving any text.

Pandoc can't set these from Markdown, so they are edited in the .docx (a zip of XML files).
"""

import re
import zipfile

ANSWER_STYLE = "correct_answer"
KEY_LABEL = "ANSWER KEY"

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_HEADER_FILE = "header_answer_key.xml"
_HEADER_ID = "rIdAnswerKeyHeader"
# Small, because a label taller than the header's own text could push the page down.
_LABEL_RUN = (
    '<w:r xmlns:w="%s"><w:rPr><w:b/><w:sz w:val="16"/></w:rPr>'
    '<w:t xml:space="preserve">%%s%s</w:t></w:r>' % (_W, KEY_LABEL)
)


def mark_as_key(path):
    """Shade the correct answers and put a label in the page header."""
    with zipfile.ZipFile(path) as docx:
        files = {name: docx.read(name) for name in docx.namelist()}

    files["word/styles.xml"] = _shade_answers(files["word/styles.xml"].decode("utf-8")).encode("utf-8")
    _label_headers(files)

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as docx:
        for name, data in files.items():
            docx.writestr(name, data)


def _shade_answers(styles):
    # Replace the whole style: bold or larger text inherited from reference.docx would
    # make answers wrap differently on the key than on the exam.
    def replace(match):
        style = match.group()
        if not re.search(r'<w:name w:val="%s"\s*/>' % ANSWER_STYLE, style):
            return style
        style_id = re.search(r'w:styleId="([^"]*)"', style).group(1)
        return (
            '<w:style w:type="character" w:customStyle="1" w:styleId="%s"><w:name w:val="%s"/>'
            '<w:rPr><w:shd w:val="clear" w:color="auto" w:fill="BFBFBF"/></w:rPr></w:style>'
            % (style_id, ANSWER_STYLE)
        )

    return re.sub(r"<w:style\b.*?</w:style>", replace, styles, flags=re.S)


def _label_headers(files):
    document = files["word/document.xml"].decode("utf-8")
    rels = files["word/_rels/document.xml.rels"].decode("utf-8")

    # The page setup is the last sectPr in the document.
    sections = list(re.finditer(r"<w:sectPr\b[^>]*?/>|<w:sectPr\b.*?</w:sectPr>", document, re.S))
    if sections:
        start, end = sections[-1].span()
        section = sections[-1].group()
        if section.endswith("/>") and "</w:sectPr>" not in section:
            section = section[:-2].rstrip() + "></w:sectPr>"
    else:
        start = end = document.rindex("</w:body>")
        section = "<w:sectPr></w:sectPr>"

    # Add the label to any header that reference.docx already has...
    present = set()
    for reference in re.findall(r"<w:headerReference\b[^>]*>", section):
        present.add(re.search(r'w:type="(\w+)"', reference).group(1))
        rel_id = re.search(r'r:id="([^"]+)"', reference).group(1)
        for rel in re.findall(r"<Relationship\b[^>]*>", rels):
            if 'Id="%s"' % rel_id in rel:
                name = "word/" + re.search(r'Target="([^"]+)"', rel).group(1)
                files[name] = _label_header(files[name].decode("utf-8")).encode("utf-8")

    # ...and create one where there is none.
    missing = {"default"} - present
    if "<w:titlePg" in section:
        missing |= {"first"} - present
    if not missing:
        return
    references = "".join(
        '<w:headerReference xmlns:r="%s" w:type="%s" r:id="%s"/>' % (_R, kind, _HEADER_ID)
        for kind in sorted(missing)
    )
    section = re.sub(r"^(<w:sectPr\b[^>]*>)", lambda m: m.group() + references, section)
    files["word/document.xml"] = (document[:start] + section + document[end:]).encode("utf-8")
    files["word/_rels/document.xml.rels"] = rels.replace(
        "</Relationships>",
        '<Relationship Id="%s" Type="%s/header" Target="%s"/></Relationships>'
        % (_HEADER_ID, _R, _HEADER_FILE),
    ).encode("utf-8")
    types = files["[Content_Types].xml"].decode("utf-8")
    files["[Content_Types].xml"] = types.replace(
        "</Types>",
        '<Override PartName="/word/%s" ContentType="application/vnd.openxmlformats-'
        'officedocument.wordprocessingml.header+xml"/></Types>' % _HEADER_FILE,
    ).encode("utf-8")
    files["word/" + _HEADER_FILE] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr xmlns:w="%s"><w:p><w:pPr>'
        '<w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="right"/>'
        "</w:pPr>%s</w:p></w:hdr>" % (_W, _LABEL_RUN % "")
    ).encode("utf-8")


def _label_header(header):
    # Reuse the first paragraph, because a new one would make the header taller.
    if "</w:p>" in header:
        return header.replace("</w:p>", _LABEL_RUN % "  " + "</w:p>", 1)
    return header.replace("</w:hdr>", "<w:p>%s</w:p></w:hdr>" % (_LABEL_RUN % ""))
