"""For all tests."""

import os
import sys

import pytest


@pytest.fixture(autouse=True)
def quick(request, monkeypatch):
    """Waiting for the disk makes a file safe if the power fails. Tests don't need that.

    Reading in pieces of 4 MB costs time too, if the file has three letters.
    """
    if "slow" not in request.keywords:
        monkeypatch.setattr(os, "fsync", lambda _: None)
        for module in list(sys.modules.values()):
            if getattr(module, "PIECE", None) == 4 * 1024 * 1024:
                monkeypatch.setattr(module, "PIECE", 64 * 1024)
