"""Run the standalone builder in an isolated interpreter from an installed wheel."""

from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    builder = Path(__file__).resolve().with_name("builder.py")
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(builder)]
    args = sys.argv[1:]
    if args == ["serve-demo"]:
        # This special registry launch uses only bundled fictional conversations.
        # Suppress build output so the server's stdout stays newline-delimited JSON-RPC.
        status = subprocess.call([*command, "doctor"], stdout=subprocess.DEVNULL)
        if status:
            return status
        with tempfile.TemporaryDirectory(prefix="pmb-demo-") as tmp:
            release = Path(tmp).resolve() / "practice"
            status = subprocess.call([*command, "demo", "--out", str(release)],
                                     stdout=subprocess.DEVNULL)
            if status:
                return status
            return subprocess.call([*command, "serve", "--release", str(release), "--owner", "demo"])
    return subprocess.call([*command, *args])


if __name__ == "__main__":
    raise SystemExit(main())
