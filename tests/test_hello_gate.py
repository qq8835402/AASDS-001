import pytest

from scripts.hello_gate import is_allowed_extension


@pytest.mark.parametrize(
    ("filename", "allowed_exts", "expected"),
    [
        ("report.txt", [".txt"], True),
        ("report.txt", ["txt"], True),
        ("REPORT.TXT", [".txt"], True),
        ("archive.tar.gz", [".gz"], True),
        ("report.csv", [".txt", ".csv"], True),
        ("report.txt", [".csv"], False),
        ("README", [".txt"], False),
        ("report.", ["."], False),
        ("", [".txt"], False),
        ("folder.with.dot/report", [".dot"], False),
    ],
)
def test_is_allowed_extension(filename, allowed_exts, expected):
    assert is_allowed_extension(filename, allowed_exts) is expected
