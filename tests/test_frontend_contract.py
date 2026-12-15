"""Keep the client's retry classification aligned with the server receipt contract."""

import ast
import re
from pathlib import Path

from nutrium.mini_service import READ_ACTIONS


def test_client_and_server_read_actions_agree():
    state = (Path(__file__).resolve().parents[1] / "webapp/src/runtime/state.ts").read_text()
    declaration = re.search(r"const\s+readActions\s*=\s*new\s+Set\(\s*(\[[^]]*\])\s*\)", state)
    assert declaration, "Update this check if the action declaration moves"
    actions = ast.literal_eval(declaration[1])
    assert len(actions) == len(set(actions))
    assert set(actions) == READ_ACTIONS
