"""The publish scan (scripts/scan_secrets.sh) must stop every kind of key the project uses.

A check that never fails looks the same as one that works, so these tests feed it fake keys and expect it to stop.
The fake keys are assembled at run time, so this file itself does not look like a key to the scan.
"""

import subprocess
from pathlib import Path

import pytest

SCAN = Path(__file__).resolve().parents[1] / "scripts" / "scan_secrets.sh"

FAKE_KEYS = {
    "OpenRouter": "sk-or-v1-" + "a1" * 20,
    "Anthropic": "sk-ant-" + "b2" * 20,
    "OpenAI project": "sk-proj-" + "c3" * 20,
    "Tavily": "tvly-" + "d4" * 10,
    "Context7": "ctx7sk-" + "e5" * 10,
    "GitHub classic token": "ghp_" + "f6" * 18,
    "GitHub fine-grained token": "github" + "_pat_" + "g7" * 20,
}


def scan(diff: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", str(SCAN)], input=diff, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("name", sorted(FAKE_KEYS))
def test_an_added_key_stops_the_publish(name):
    key = FAKE_KEYS[name]
    result = scan(f"+++ b/.env.example\n+API_KEY={key}\n")
    assert result.returncode == 1
    assert key in result.stdout


def test_removed_and_unchanged_lines_are_not_reported():
    diff = f"-OLD_KEY={FAKE_KEYS['OpenRouter']}\n KEPT={FAKE_KEYS['Tavily']}\n"
    result = scan(diff)
    assert result.returncode == 0
    assert result.stdout == ""


def test_placeholders_and_ordinary_lines_pass():
    diff = (
        "+OPENROUTER_API_KEY=sk-or-v1-your-key-here\n"
        "+TAVILY_API_KEY=tvly-your-key-here\n"
        "+print('hello')\n"
    )
    result = scan(diff)
    assert result.returncode == 0
    assert result.stdout == ""


def test_a_key_written_in_pieces_is_a_known_gap():
    # Documented in scan_secrets.sh: the scan reads lines, so a key joined at run time is not seen. If the scan learns
    # to see it, update this test and the note in the script.
    diff = '+key = "sk-or-v1-" + "' + "a1" * 20 + '"\n'
    assert scan(diff).returncode == 0
