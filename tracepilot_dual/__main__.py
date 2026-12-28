"""Run from the project root with python -m tracepilot_dual setup or compare."""
import argparse
import asyncio
import getpass
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path
from dotenv import dotenv_values

from .router import ROOT, Facts, Source, analyse

TEMPLATE = Path(__file__).with_name("TracePilot_Env.txt")


def prepare(key=""):
    target = ROOT / ".env"
    ignore = ROOT / ".gitignore"
    if target.is_symlink() or ignore.is_symlink():
        raise ValueError("Refusing to edit a symbolic link")
    template = dotenv_values(TEMPLATE, interpolate=False)
    src = target if target.exists() else TEMPLATE
    old = src.read_text(encoding="utf-8-sig")
    values = dotenv_values(src, encoding="utf-8-sig", interpolate=False)
    if values.get("APP_ENV", "development") != "development":
        raise ValueError("Use setup only in a local development folder")
    if key and not re.fullmatch(r"[A-Za-z0-9_.-]{12,512}", key):
        raise ValueError("Unexpected key format")
    changes = {k: template[k] for k in (
        "AI_ENABLED", "AI_PROVIDER", "GROQ_ENABLED", "GROQ_MODEL",
        "OLLAMA_BASE_URL", "OLLAMA_MODEL", "AI_TIMEOUT_SECONDS")}
    if key:
        changes["GROQ_API_KEY"] = key
    elif not (values.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY")):
        raise ValueError("Provide the Groq key locally before setup")
    secret = values.get("JWT_SECRET") or ""
    if not secret or secret.startswith("dev-only-change-this"):
        changes["JWT_SECRET"] = secrets.token_hex(32)
    # Only support simple one-line .env files like the original TracePilot template.
    for line in old.splitlines():
        if line.strip() and not line.lstrip().startswith("#") and not re.match(
                r"^\s*(?:export\s+)?[A-Za-z_]\w*\s*=", line):
            raise ValueError("Unexpected .env format, edit manually")
    for name, value in changes.items():
        pattern = re.compile(r"^[ \t]*(?:export[ \t]+)?" + name + r"[ \t]*=.*$", re.M)
        replacement = name + "=" + value
        old, count = pattern.subn(lambda _: replacement, old)
        if count > 1:
            raise ValueError("Duplicate variable " + name)
        if count == 0:
            old = old.rstrip("\n") + "\n" + replacement + "\n"
    if not ignore.exists() or not any(x.strip() in (".env", "/.env") for x in
                                         ignore.read_text(encoding="utf-8-sig").splitlines()):
        with ignore.open("a", encoding="utf8") as out:
            out.write("\n# Keep local credentials private\n.env\n")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=ROOT,
                                         prefix=".env-setup-", delete=False) as out:
            tmp = Path(out.name)
            out.write(old)
        os.replace(tmp, target)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def main():
    cli = argparse.ArgumentParser(description="TracePilot local setup and synthetic AI check")
    cli.add_argument("command", choices=["setup", "compare", "ollama", "groq", "auto"])
    cmd = cli.parse_args().command
    if cmd == "setup":
        print("This updates the local .env provider settings and ignores .env in Git.")
        print("A blank or original dummy JWT secret will be replaced. Sign in again if it changes.")
        if not sys.stdin.isatty():
            sys.exit("Use a local interactive terminal for setup.")
        key = getpass.getpass("Groq API key (hidden, Enter keeps the existing key): ").strip()
        try:
            prepare(key)
        except (OSError, ValueError) as err:
            sys.exit("Setup stopped: " + str(err))
        print("Settings written. Restart your app after connecting the router.")
        return
    # A fixed synthetic smoke test. No access to uploaded cases or the real database.
    result = asyncio.run(analyse(Facts("rate_limit", 200, 150),
                                 source=Source.BUILTIN_SAMPLE, mode=cmd))
    print(json.dumps(result, indent=2))
    if result["mode"] == "rules_only" or (cmd == "compare" and result["mode"] != "compare"):
        sys.exit(1)


if __name__ == "__main__":
    main()
