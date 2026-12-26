import os
import re

# "@everyone" or "@here" detection
def is_everyone_or_here(who):
    return who is not None and who.strip().lower() in ("@everyone", "@here")

def sanitize_mass_mentions(text):
    if text is None:
        return text
    return re.sub(
        r'@(everyone|here)',
        lambda m: "@\u200b" + m.group(1),
        text,
        flags=re.IGNORECASE,
    )