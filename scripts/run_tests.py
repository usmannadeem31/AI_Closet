"""Run CPU-only regression tests with temporary data and mocked model calls."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    for folder in ('web',):
        result = subprocess.run([sys.executable, '-m', 'unittest', 'discover',
                                 '-s', folder, '-p', 'test_*.py', '-v'], cwd=ROOT)
        if result.returncode:
            return result.returncode
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
