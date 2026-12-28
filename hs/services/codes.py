import re

# 8504, 850440, 85044030, 8504.40.30 and 8504 40 30
HS_CODE_RE = re.compile(r"(?<![\d.])(\d{4})(?:[. ]?(\d{2})(?:[. ]?(\d{2}))?)?(?!\d)")


def extract_hs_codes(text):
    """Return the HS codes in the text as plain digits, in order, without repeats."""
    codes = ("".join(filter(None, m.groups())) for m in HS_CODE_RE.finditer(text))
    return list(dict.fromkeys(codes))
