import os
import subprocess
import sys

from api.services.post_generation import is_valid_groq_key
from manage import main as run_django


def main():
    input("Copy the full Groq API key, then return here and press Enter: ")

    try:
        clipboard = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Get-Clipboard -Raw"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("Could not read the Windows clipboard. Copy your key and try again.")

    key = clipboard.stdout.strip()
    if not is_valid_groq_key(key):
        raise SystemExit("The clipboard does not contain a full Groq key starting with gsk_.")

    os.environ["GROQ_API_KEY"] = key
    sys.argv.insert(1, "runserver")
    run_django()


if __name__ == "__main__":
    main()
