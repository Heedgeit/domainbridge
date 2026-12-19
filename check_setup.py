"""Prove your keys and services work:   python check_setup.py
Prints a pass/fail line for each one with the provider's real error message and how to fix it."""
import sys
from core import diagnostics

checks = diagnostics.run_checks()
print(diagnostics.render(checks))
sys.exit(1 if any(c.status == diagnostics.FAIL for c in checks) else 0)
