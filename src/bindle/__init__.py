"""Bindle: carry a Python project to a PC without internet, on a stick."""

FORMAT = 1  # Goes up when an older Bindle can't open what a newer one packed.
MANIFEST = "bindle.json"


class Problem(Exception):
    """Something that the user can fix. The text says what is wrong, why, and what to do."""
