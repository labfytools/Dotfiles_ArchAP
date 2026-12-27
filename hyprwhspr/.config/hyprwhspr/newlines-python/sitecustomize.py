"""Preserve the explicit final line breaks emitted by the local dictation hook."""

import os
import sys
from dataclasses import replace
from pathlib import Path


def install():
    import text_injector
    from text_injector import TextInjector, _PostTranscriptionHookOutcome

    # Preserve ordinary 'grave' and let the French hook handle 'quote'.
    replacements = getattr(text_injector, '_SPOKEN_REPLACEMENTS', ())
    text_injector._SPOKEN_REPLACEMENTS = tuple(
        pair for pair in replacements if pair[0] not in ('grave', 'quote')
    )

    original = TextInjector._run_post_transcription_hook

    def run_hook(self, text):
        result = original(self, text)
        if (
            result.outcome == _PostTranscriptionHookOutcome.REPLACE
            and result.text.endswith("\n\ue1b1")
        ):
            return replace(result, text=result.text[:-1])
        return result

    TextInjector._run_post_transcription_hook = run_hook
    os.environ["HYPRWHSPR_EXACT_NEWLINES"] = "1"


root = os.environ.get("HYPRWHSPR_ROOT")
if root and sys.argv and Path(sys.argv[0]).resolve() == (Path(root) / "lib/main.py").resolve():
    sys.path.insert(0, str(Path(root) / "lib/src"))
    try:
        install()
    finally:
        sys.path.pop(0)

