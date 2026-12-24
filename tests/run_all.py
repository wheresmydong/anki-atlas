"""Run every test, spread over a few processes at once. Usage: <Anki's Python> tests/run_all.py [workers]"""

import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
os.environ["QT_QPA_PLATFORM"] = "offscreen"  # never a window on screen
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def ids(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from ids(item)
        else:
            yield item.id()


files = sorted(f[:-3] for f in os.listdir("tests") if f.startswith("test_") and f.endswith(".py"))
names = sorted(set(ids(unittest.defaultTestLoader.loadTestsFromNames([f"tests.{f}" for f in files]))))
broken = [n for n in names if "_FailedTest" in n]
workers = int(sys.argv[1]) if len(sys.argv) > 1 else 3
procs = [
    subprocess.Popen(
        [sys.executable, "-m", "unittest", *names[i::workers]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    for i in range(workers)
]
ran = 0
bad = bool(broken)
for p in procs:
    out = p.communicate()[0]
    ran += sum(int(n) for n in re.findall(r"^Ran (\d+) test", out, re.M))
    if p.returncode:
        bad = True
        print("\n".join(l for l in out.splitlines() if re.match(r"(FAIL|ERROR|[A-Za-z.]*(Error|Exception)\b|FAILED)|Fatal", l)))
print(f"{ran} of {len(names)} tests ran:", "PROBLEMS" if bad or not names or ran != len(names) else "all fine")
sys.exit(1 if bad or not names or ran != len(names) else 0)
