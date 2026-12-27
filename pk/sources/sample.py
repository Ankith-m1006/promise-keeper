"""A sample inbox (fixtures/inbox.json) for the offline demo and tests."""
import json
import os

from ..gateway import FIX


def messages(since):
    with open(os.path.join(FIX, "inbox.json")) as f:
        return [m for m in json.load(f) if m["date"] >= since]
