#!/usr/bin/env python3
"""Tests for main.ts: public sample, edge cases, fuzz vs a reference
implementation, and 100k-line timing runs.

Run with: python3 tests/test_entry.py
Uses MAKEFUN_INPUT_DIR/MAKEFUN_OUTPUT_DIR to simulate the /input +
/output layout in temporary directories, exactly as grade-local's
process driver hands them to the entry.
"""

import os
import random
import re
import statistics
import string
import subprocess
import tempfile
import time
from pathlib import Path

# In the repo this file lives in tests/; allow running a copy beside main.ts.
HERE = Path(__file__).resolve().parent
MAIN = HERE / "main.ts" if (HERE / "main.ts").exists() else HERE.parent / "main.ts"


def mod97(cleaned):
    rearranged = cleaned[4:] + cleaned[:4]
    digits = "".join(
        str(int(ch, 36)) if ch.isalpha() else ch for ch in rearranged
    )
    return int(digits) % 97


def make_checksum_passing(cc, body):
    """Return cc + check digits + body with a passing mod-97 checksum."""
    for check in range(100):
        candidate = f"{cc}{check:02d}{body}"
        if mod97(candidate) == 1:
            return candidate
    raise AssertionError(f"no check digits found for {cc} + {body!r}")


def make_with_check_digits(cc, check, body_len=14):
    """Checksum-passing string whose check digits are exactly `check`."""
    for i in range(1_000_000):
        candidate = f"{cc}{check}{i:0{body_len}d}"
        if mod97(candidate) == 1:
            return candidate
    raise AssertionError(f"no body found for {cc}{check}")


def run_with_id(lines, test_id="case1"):
    """Write lines to <input>/<id>.in, run `node main.ts <id>`, return output."""
    with tempfile.TemporaryDirectory() as tmp:
        input_dir = Path(tmp) / "input"
        output_dir = Path(tmp) / "output"
        input_dir.mkdir()
        output_dir.mkdir()
        text = "".join(line + "\n" for line in lines)
        (input_dir / f"{test_id}.in").write_text(text, encoding="utf-8")
        env = {
            **os.environ,
            "MAKEFUN_INPUT_DIR": str(input_dir),
            "MAKEFUN_OUTPUT_DIR": str(output_dir),
        }
        proc = subprocess.run(
            ["node", str(MAIN), test_id],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert proc.returncode == 0, f"exit {proc.returncode}: {proc.stderr}"
        return (output_dir / f"{test_id}.out").read_text(encoding="utf-8")


def check_cases(cases, label):
    lines = [line for line, _ in cases]
    expected = "".join(answer + "\n" for _, answer in cases)
    got = run_with_id(lines)
    assert got == expected, (
        f"{label} mismatch:\n"
        + "\n".join(
            f"  in={line!r} expected={exp!r} got={act!r}"
            for (line, exp), act in zip(cases, got.splitlines())
            if exp != act
        )
        + f"\nfull expected={expected!r}\nfull got={got!r}"
    )
    print(f"PASS {label} ({len(cases)} lines)")


def reference(line):
    cleaned = line.replace(" ", "").upper()
    if (
        len(cleaned) < 2
        or cleaned[0] not in string.ascii_uppercase
        or cleaned[1] not in string.ascii_uppercase
    ):
        return "XX INVALID"
    cc = cleaned[:2]
    if (
        15 <= len(cleaned) <= 34
        and re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", cleaned)
        and mod97(cleaned) == 1
    ):
        return f"{cc} VALID"
    return f"{cc} INVALID"


def main():
    # Public sample (the DE line as given is INVALID; ending 00 is VALID).
    check_cases(
        [
            ("GB82 WEST 1234 5698 7654 32", "GB VALID"),
            ("DE89 3704 0044 0532 0130 01", "DE INVALID"),
            ("12345", "XX INVALID"),
        ],
        "public sample",
    )

    # Constructed checksum-passing strings; verify the construction first.
    built = {}
    for name, s in [
        ("len14", make_checksum_passing("GB", "1234567890")),
        ("len15", make_checksum_passing("GB", "1" * 11)),
        ("len20", make_checksum_passing("GB", "WEST1234567890AB")),
        ("len34", make_checksum_passing("GB", "1" * 30)),
        ("len35", make_checksum_passing("GB", "1" * 31)),
        ("len70", make_checksum_passing("GB", "1" * 66)),
        ("xx", make_checksum_passing("XX", "12345678901234")),
    ] + [
        (f"check{cd}", make_with_check_digits("GB", cd))
        for cd in ("00", "01", "02", "97", "98", "99")
    ]:
        assert mod97(s) == 1, (name, s)
        built[name] = s
    assert len(built["len14"]) == 14 and len(built["len35"]) == 35
    assert len(built["len15"]) == 15 and len(built["len34"]) == 34
    print("constructed:", " ".join(f"{k}={v}" for k, v in built.items()))

    check_cases(
        [
            # Valid IBANs: compact, grouped, lower/mixed case, extra spaces.
            ("GB82WEST12345698765432", "GB VALID"),
            ("DE89370400440532013000", "DE VALID"),
            ("FR1420041010050500013M02606", "FR VALID"),
            ("gb82west12345698765432", "GB VALID"),
            ("Gb82WeSt12345698765432", "GB VALID"),
            ("  GB82  WEST   1234 5698 7654 32  ", "GB VALID"),
            (" GB82WEST12345698765432 ", "GB VALID"),
            ("GB82WEST12345698765433", "GB INVALID"),  # last digit changed
            # Empty / spaces-only lines still get an answer.
            ("", "XX INVALID"),
            ("     ", "XX INVALID"),
            # Length bounds: checksum passes, length decides.
            (built["len14"], "GB INVALID"),
            (built["len15"], "GB VALID"),
            (built["len20"], "GB VALID"),
            (built["len34"], "GB VALID"),
            (built["len35"], "GB INVALID"),
            (built["len70"], "GB INVALID"),
            # No country list, no check-digit range: XX and 00..99 can pass.
            (built["xx"], "XX VALID"),
            *[(built[f"check{cd}"], "GB VALID")
              for cd in ("00", "01", "02", "97", "98", "99")],
            # Letter in either check-digit position.
            ("GBA2WEST12345698765432", "GB INVALID"),
            ("GB8AWEST12345698765432", "GB INVALID"),
            # Punctuation inside, at the end, and as leading characters.
            # '[' and '{' must not be read as letters (range one too wide).
            ("GB82-WEST-1234-5698-7654-32", "GB INVALID"),
            ("GB82WEST1234569876543@", "GB INVALID"),
            ("GB82WEST1234569876543!", "GB INVALID"),
            ("[B82WEST12345698765432", "XX INVALID"),
            ("G[82WEST12345698765432", "XX INVALID"),
            ("g{82west12345698765432", "XX INVALID"),
            ("`B82WEST12345698765432", "XX INVALID"),
            ("G-82WEST12345698765432", "XX INVALID"),
            ("-GB82WEST12345698765432", "XX INVALID"),
            # Fewer than 2 leading letters.
            ("1B82WEST12345698765432", "XX INVALID"),
            ("G182WEST12345698765432", "XX INVALID"),
            ("G", "XX INVALID"),
            ("G ", "XX INVALID"),
            ("123456789012345678", "XX INVALID"),
            ("GB", "GB INVALID"),
            ("GB82", "GB INVALID"),
            # Non-ASCII letters (accented Latin, Greek, Cyrillic; lower and
            # upper): never leading ASCII letters, never pattern matches.
            ("éB82WEST12345698765432", "XX INVALID"),
            ("Gé82WEST12345698765432", "XX INVALID"),
            ("ΩB82WEST12345698765432", "XX INVALID"),
            ("GЖ82WEST12345698765432", "XX INVALID"),
            ("GB82WEST1234569876543é", "GB INVALID"),
            ("GB82WEST1234Ω698765432", "GB INVALID"),
            ("GBé2WEST12345698765432", "GB INVALID"),
        ],
        "edge cases",
    )

    # Empty input file -> empty output; a single LF -> one empty line.
    assert run_with_id([]) == "", "empty input should give empty output"
    assert run_with_id([""]) == "XX INVALID\n"
    print("PASS empty input / single empty line")

    # Stdin/stdout fallback (no id), incl. no trailing LF.
    proc = subprocess.run(
        ["node", str(MAIN)],
        input="GB82 WEST 1234 5698 7654 32\n\n12345",
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "GB VALID\nXX INVALID\nXX INVALID\n", repr(proc.stdout)
    print("PASS stdin/stdout fallback")

    # Missing output directory is created on demand.
    with tempfile.TemporaryDirectory() as tmp:
        input_dir = Path(tmp) / "input"
        output_dir = Path(tmp) / "missing" / "output"
        input_dir.mkdir()
        (input_dir / "x.in").write_text("12345\n", encoding="utf-8")
        env = {
            **os.environ,
            "MAKEFUN_INPUT_DIR": str(input_dir),
            "MAKEFUN_OUTPUT_DIR": str(output_dir),
        }
        proc = subprocess.run(
            ["node", str(MAIN), "x"], env=env, capture_output=True, text=True
        )
        assert proc.returncode == 0, proc.stderr
        assert (output_dir / "x.out").read_text(encoding="utf-8") == "XX INVALID\n"
    print("PASS missing output directory created")

    # Deterministic fuzz vs the reference implementation. The alphabet
    # holds non-ASCII letters whose uppercase stays one non-ASCII letter,
    # which is what the rules guarantee the tests contain.
    rng = random.Random(20261220)
    alphabet = (
        string.ascii_letters * 3
        + string.digits * 3
        + "     "
        + "-!.@[{`~\téΩжÉ"
    )
    fuzz_lines = [
        "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 41)))
        for _ in range(5000)
    ]
    # Seed near-valid lines and mutations so VALID answers occur too.
    seeds = [
        "GB82 WEST 1234 5698 7654 32",
        "de89 3704 0044 0532 0130 00",
        built["xx"],
        built["check00"],
        built["len34"],
    ]
    for idx in range(0, len(fuzz_lines), 97):
        fuzz_lines[idx] = seeds[(idx // 97) % len(seeds)]
    for idx in range(50, len(fuzz_lines), 131):
        s = list(rng.choice(seeds))
        pos = rng.randrange(len(s))
        s[pos] = rng.choice(alphabet)
        fuzz_lines[idx] = "".join(s)
    expected = "".join(reference(line) + "\n" for line in fuzz_lines)
    got = run_with_id(fuzz_lines, test_id="fuzz")
    assert got == expected, "fuzz mismatch vs reference implementation"
    print(f"PASS fuzz cross-check ({len(fuzz_lines)} lines)")

    # Timing: 100k lines in mixes shaped like the hidden tests, Node
    # startup included, median of 5 runs each. Limit is 1.9s per case.
    mixes = {
        "mixed": [
            "GB82 WEST 1234 5698 7654 32",
            "de89 3704 0044 0532 0130 00",
            "DE89 3704 0044 0532 0130 01",
            "FR14 2004 1010 0505 0001 3M02 606",
            built["xx"],
            "12345",
            "",
            "  gb82  west 1234 5698 7654 32 ",
        ],
        "xx-heavy": ["", "   ", "12345", "1B82WEST12345698765432",
                     "éB82WEST12345698765432", "GB82 WEST 1234 5698 7654 32"],
        "long-lines": [built["len70"], built["len35"], built["len34"],
                       "GB82 WEST 1234 5698 7654 32"],
        "odd-chars": ["GB82WEST1234569876543é", "GB82-WEST-1234-5698-7654-32",
                      "GBA2WEST12345698765432", "GB82WEST12345698765432"],
    }
    total = 100_000
    for label, patterns in mixes.items():
        lines = [patterns[i % len(patterns)] for i in range(total)]
        expected_lines = [reference(p) for p in patterns]
        expected_out = [expected_lines[i % len(patterns)] for i in range(total)]
        with tempfile.TemporaryDirectory() as tmp:
            input_dir = Path(tmp) / "input"
            output_dir = Path(tmp) / "output"
            input_dir.mkdir()
            output_dir.mkdir()
            (input_dir / "timing.in").write_text(
                "".join(line + "\n" for line in lines), encoding="utf-8"
            )
            env = {
                **os.environ,
                "MAKEFUN_INPUT_DIR": str(input_dir),
                "MAKEFUN_OUTPUT_DIR": str(output_dir),
            }
            times = []
            for _ in range(5):
                start = time.perf_counter()
                proc = subprocess.run(
                    ["node", str(MAIN), "timing"],
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                times.append(time.perf_counter() - start)
                assert proc.returncode == 0, proc.stderr
            out_lines = (output_dir / "timing.out").read_text(
                encoding="utf-8"
            ).splitlines()
            assert out_lines == expected_out, f"{label} 100k output mismatch"
        median = statistics.median(times)
        print(
            f"TIMING {label} 100k lines: median {median:.3f}s "
            f"min {min(times):.3f}s (incl. Node startup, limit 1.9s)"
        )
        assert median < 1.9, f"too slow: {median:.3f}s"
    print("PASS timing")

    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
