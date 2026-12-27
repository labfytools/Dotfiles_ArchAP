import os
import re
import sys

from src.text_script import ends_with_no_space_script


HORIZONTAL = r"[^\S\r\n]"
SPOKEN_MARKS = {
    "points de suspension": "…",
    "point d’interrogation": "?",
    "point d’exclamation": "!",
    "point virgule": ";",
    "deux points": ":",
    "virgule": ",",
    "point": ".",
}
LINE_COMMAND = re.compile(
    r"(?<![\w'’\-])(?P<command>nouveau paragraphe|saut de ligne|(?:retour )?[àa] la ligne)"
    r"\b(?![ \t]+(?:\d|suivante\b|précédente\b))[ \t]*[.?!,:;…]*[ \t]*",
    re.IGNORECASE,
)
MARK_FORMS = (
    r"points? de suspension",
    r"point d['’]interrogation",
    r"point d['’]exclamation",
    r"point[- ]virgule",
    r"(?:deux|2)[ -]points?",
    r"virgule",
    r"point",
)
MARK_COMMAND = re.compile(
    rf"(?P<previous>[.,:;?!…])?{HORIZONTAL}*"
    rf"(?<![\w'’\-])(?P<command>{'|'.join(MARK_FORMS)})(?![\w'’\-])"
    rf"{HORIZONTAL}*[.,:;?!…]*{HORIZONTAL}*",
    re.IGNORECASE,
)
NOUN_PREFIX = re.compile(
    r"\b(?:un|une|le|la|les|ce|ces|chaque|du|des|de|au|aux|"
    r"mon|ton|son|notre|votre|leur|quel|par|\d+)[ \t]+$",
    re.IGNORECASE,
)
POINT_SUFFIX = re.compile(r"^[ \t]+(?:de\b|d['’]|par\b|commun\b)", re.IGNORECASE)


FORMAT_FORMS = {
    "bullet": r"tir(?:et|er|é)(?:[- ]du[- ](?:6|six))?(?:[ \t]*[,.:]?[ \t]+)espace",
    "square_open": r"crochet ouvrant|ouvrir (?:le )?crochet",
    "square_close": r"crochet fermant|fermer (?:le )?crochet",
    "paren_open": r"parenthèse ouvrante|ouv(?:rir|rez) (?:la )?parenth[eè]se",
    "paren_close": r"parenthèse fermante|ferm(?:er|ez) (?:la )?parenth[eè]se",
    "dash": r"tiret(?:[- ]du[- ](?:6|six))?",
    "at": r"arr?obase",
    "vertical_bar": r"barre verticale|pipe",
    "space": r"espace",
    "tabulation": r"tabulation",
    "quote_open": r"ouvrir les guillemets",
    "quote_close": r"fermer les guillemets",
}
FORMAT_MARKERS = {name: chr(0xe180 + index) for index, name in enumerate(FORMAT_FORMS)}
FORMAT_COMMAND = re.compile(
    r"(?<![\w'’\-])(?:"
    + "|".join(f"(?P<{name}>{form})" for name, form in FORMAT_FORMS.items())
    + rf")(?![\w'’\-])(?:{HORIZONTAL}*[.,:;?!…]+)?",
    re.IGNORECASE,
)
SPACE_SUFFIX = re.compile(
    r"^[ \t]+(?:de\b|d['’]|public\b|priv[ée]\b|vert\b|commun\b|disque\b)",
    re.IGNORECASE,
)


def apply_formatting(text):
    if re.fullmatch(r"tir(?:er|é)[.,:;?!…]*", text, re.IGNORECASE):
        return "-"

    def replace_format(match):
        command = match.lastgroup
        if command in {"dash", "space", "tabulation", "vertical_bar"} and NOUN_PREFIX.search(text[:match.start()]):
            return match[0]
        if command == "space" and SPACE_SUFFIX.match(text[match.end():]):
            return match[0]
        return FORMAT_MARKERS[command]

    text = FORMAT_COMMAND.sub(replace_format, text)
    for command, symbol in (("square_open", "["), ("paren_open", "("), ("bullet", "- ")):
        text = re.sub(FORMAT_MARKERS[command] + HORIZONTAL + "*", lambda _: symbol, text)
    text = re.sub(HORIZONTAL + "*" + FORMAT_MARKERS["square_close"], "]", text)
    text = re.sub("(?:" + HORIZONTAL + "*,)?" + HORIZONTAL + "*"
                  + FORMAT_MARKERS["paren_close"], ")", text)
    text = text.replace(FORMAT_MARKERS["dash"], "-")
    text = text.replace(FORMAT_MARKERS["vertical_bar"], "|")
    text = re.sub(HORIZONTAL + "*" + FORMAT_MARKERS["at"] + HORIZONTAL + "*", "@", text)
    tabulation = FORMAT_MARKERS["tabulation"]
    text = re.sub(HORIZONTAL + "*" + tabulation + HORIZONTAL + "*", tabulation, text)
    return re.sub(HORIZONTAL + "*" + FORMAT_MARKERS["space"] + HORIZONTAL + "*", " ", text)


HEADING_LEVELS = ("un", "double", "trois", "quatre", "cinq", "six")
HEADING_COMMAND = re.compile(
    rf"^[ \t]*(?:(?P<level>[13-6]|{'|'.join(HEADING_LEVELS)})[ \t]+"
    r"(?:hashtags?\b|#(?![#\w]))|hashtag\b)(?:[ \t]*[.,:;?!…]+)?[ \t]*",
    re.IGNORECASE | re.MULTILINE,
)


def replace_heading(match):
    spoken_level = (match["level"] or "un").lower()
    level = int(spoken_level) if spoken_level.isdecimal() else HEADING_LEVELS.index(spoken_level) + 1
    return "#" * level + " "


REPEATED_MARK_SEPARATOR = r"(?:[ \t]*[,;:.][ \t]*|[ \t]+)"
STAR_WORD = r"(?:ast[ée]risque|[ée]toile)"
INLINE_MARKS = (
    (
        rf"[ée]gale?{REPEATED_MARK_SEPARATOR}[ée]gale?|=[ \t]+=",
        "==",
    ),
    (
        rf"{STAR_WORD}{REPEATED_MARK_SEPARATOR}{STAR_WORD}|(?:deux|2|double) {STAR_WORD}s?|\*[ \t]+\*",
        "**",
    ),
)


def apply_inline_formatting(text):
    for spoken, marks in INLINE_MARKS:
        delimiter = rf"(?<![\w'’\-])(?:{spoken})(?![\w'’\-])(?:[ \t]*[.,:;?!…]+)?"
        pair = re.compile(rf"{delimiter}(?P<inner>[^\r\n]+?){delimiter}", re.IGNORECASE)

        def replace_pair(match):
            content = re.sub(r",[ \t]+$", "", match["inner"]).strip()
            return marks + content + marks

        text = pair.sub(replace_pair, text)
        text = re.sub(delimiter, lambda _: marks, text, flags=re.IGNORECASE)
    return text


BACKTICK_WORD = r"back(?:tick|stick)s?|quotes?"
CODE_WORD = rf"c[oô]te|{BACKTICK_WORD}|accent (?:grave|`)"
CODE_DELIMITER = rf"(?<![\w'’\-])(?:{CODE_WORD})(?![\w'’\-])(?:[ \t]*[.,:;?!…]+)?"
CODE_SPAN_OR_BACKTICK = re.compile(
    rf"{CODE_DELIMITER}(?P<inner>[^\r\n]+?){CODE_DELIMITER}"
    rf"|(?<![\w'’\-])(?:{BACKTICK_WORD})(?![\w'’\-])",
    re.IGNORECASE,
)
CODE_FENCE = re.compile(
    rf"[ \t]*(?<![\w'’\-])(?:triple|trois|3)[ \t]+(?:c[oô]tes?|back(?:tick|stick)s?|"
    r"""accents? (?:graves?|`)|quotes?|")(?![\w'’\-])(?:[ \t]*[.,:;?!…]+)?[ \t]*""",
    re.IGNORECASE,
)


def apply_code_formatting(text):
    def replace_fence(match):
        before = text[:match.start()]
        after = text[match.end():]
        prefix = "\n" if before and not before.endswith("\n") else ""
        suffix = "" if after.startswith("\n") else "\n"
        return prefix + "```" + suffix

    text = CODE_FENCE.sub(replace_fence, text)

    def replace_code(match):
        if match["inner"] is None:
            return "`"
        content = re.sub(r",[ \t]+$", "", match["inner"]).strip()
        if content.casefold() in {"à", "a"} and re.fullmatch(
            r"c[oô]te[ \t]+[àa][ \t]+c[oô]te[.,:;?!…]*", match[0], re.IGNORECASE,
        ):
            return match[0]
        return "`" + content + "`"

    if re.fullmatch(CODE_DELIMITER, text, re.IGNORECASE):
        return "`"
    return CODE_SPAN_OR_BACKTICK.sub(replace_code, text)


UPPERCASE_MARKER = "\ue1b0"
UPPERCASE_COMMAND = r"(?<![\w'’\-])en[ \t]+majuscules?\b(?:[ \t]*[.,:;?!…]+)?"
UPPERCASE_SPAN = re.compile(
    rf"{UPPERCASE_COMMAND}(?P<inner>.+?){UPPERCASE_COMMAND}",
    re.IGNORECASE | re.DOTALL,
)


def mark_uppercase(match):
    content = re.sub(r",[ \t]+$", "", match["inner"]).strip(" \t")
    return UPPERCASE_MARKER + content + UPPERCASE_MARKER


CALLOUT_HEADERS = {"note": "> [!NOTE]", "warning": "> [!WARNING]"}
CALLOUT_COMMAND = re.compile(
    rf"^[ \t]*(?P<action>ouvrir|fermer)[ \t]+(?:un|une)[ \t]+(?P<kind>{'|'.join(CALLOUT_HEADERS)})"
    r"\b(?:[ \t]*[.,:;?!…]+)?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def apply_commands(text):
    def replace_line(match):
        return "\n\n" if match["command"].lower() == "nouveau paragraphe" else "\n"

    text = LINE_COMMAND.sub(replace_line, text)
    def replace_callout(match):
        if match["action"].lower() == "ouvrir":
            return CALLOUT_HEADERS[match["kind"].lower()]
        # Une citation suivie d'un paragraphe a besoin d'une ligne vide.
        before = text[max(0, match.start() - 2):match.start()]
        after = text[match.end():match.end() + 2]
        return "\n" * max(0, 2 - before.count("\n") - after.count("\n"))

    text = CALLOUT_COMMAND.sub(replace_callout, text)
    text = HEADING_COMMAND.sub(replace_heading, text)
    text = UPPERCASE_SPAN.sub(mark_uppercase, text)
    text = re.sub(r"[ \t]+\n", "\n", text)

    def replace_mark(match):
        name = match["command"].lower().replace("'", "’").replace("-", " ")
        before = text[:match.start("command")]
        after = text[match.end():]
        if NOUN_PREFIX.search(before):
            return match[0]
        if name == "point" and POINT_SUFFIX.match(text[match.end("command"):]):
            return match[0]

        if name.startswith(("deux ", "2 ")):
            if re.match(r"^[ \t]+(?:à|qui|communs|importants|clés|principaux)\b",
                        text[match.end("command"):], re.IGNORECASE):
                return match[0]
            name = "deux points"
        elif name == "point de suspension":
            name = "points de suspension"
        mark = SPOKEN_MARKS[name]
        previous = match["previous"] or ""
        if previous == mark or (previous == "," and mark != ","):
            previous = ""
        prefix = " " if mark in ":;?!" and (before.strip() or previous) else ""
        suffix = " " if after and not after.startswith(("\n", " ", ")", "]", "==", "**")) else ""
        return previous + prefix + mark + suffix

    text = apply_formatting(text)
    text = apply_inline_formatting(text)
    text = apply_code_formatting(text)
    text = MARK_COMMAND.sub(replace_mark, text)
    text = re.sub(HORIZONTAL + "*" + FORMAT_MARKERS["quote_close"], "\u202f»", text)
    text = re.sub(FORMAT_MARKERS["quote_open"] + HORIZONTAL + "*", "«\u202f", text)
    text = text.replace(FORMAT_MARKERS["tabulation"], "\t")
    return text


def format_for_paste(text):
    text = apply_commands(text)
    if re.fullmatch(r"\|[.,:;?!…]*", text):
        return "|"

    # « plus » est une commande anglaise intégrée, même en dictée française.
    text = re.sub(r"(?<=\d)\+(?=\d)", " plus ", text)
    text = re.sub(r"(?<![\w+])\+(?![\w+])", "plus", text)
    text = re.sub(
        rf"{UPPERCASE_MARKER}(.*?){UPPERCASE_MARKER}",
        lambda match: match[1].strip(" ").upper(),
        text,
        flags=re.DOTALL,
    )
    # Le service laisse le hook décider de l'espacement du collage.
    # Une commande terminée par un délimiteur ouvrant colle au texte suivant.
    if text.endswith("\n"):
        return text + ("\ue1b1" if os.environ.get("HYPRWHSPR_EXACT_NEWLINES") == "1" else " ")
    if text.rpartition("\n")[-1] in CALLOUT_HEADERS.values():
        return text
    if not text or text in ("==", "**", "`") or text.endswith((" ", "\t", "«\u202f", "[", "(", "-", "@")) or ends_with_no_space_script(text):
        return text
    return text + " "


if __name__ == "__main__":
    sys.stdout.write(format_for_paste(sys.stdin.read()))
