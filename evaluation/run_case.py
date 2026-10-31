"""Run the unchanged CLI; preserve both streams and its trace for grading."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    request = json.loads(Path(sys.argv[1]).read_text())
    with tempfile.TemporaryDirectory(prefix="closet-eval-") as directory:
        log = Path(directory) / "trace.jsonl"
        command = [sys.executable, str(ROOT / "scripts/prototype.py"),
                   "--query", request["query"], "--color", request.get("color", ""),
                   "--gender", request.get("gender", "Men"), "--log", str(log)]
        process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        raw = process.stdout if process.returncode == 0 else process.stderr
        try:
            output = json.loads(raw)
        except ValueError:
            output = None
        trace = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        print(json.dumps({"output": output, "pipeline_exit_code": process.returncode,
                          "raw_stdout": process.stdout, "raw_stderr": process.stderr,
                          "trace": trace}))
        return process.returncode

if __name__ == "__main__":
    sys.exit(main())
