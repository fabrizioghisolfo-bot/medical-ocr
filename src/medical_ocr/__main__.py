"""Punto di ingresso unico: GUI senza argomenti, CLI con un comando."""

from __future__ import annotations

import sys

_CLI_COMMANDS = {
    "engine",
    "create-archive",
    "import",
    "list",
    "stats",
    "validate",
    "backup",
    "restore",
    "--help",
    "-h",
    "--version",
    "-V",
}


def _looks_like_cli(args: list[str]) -> bool:
    """Riconosce la CLI anche con opzioni globali prima del comando.

    Esempio: ``--json --archive file.xlsx import referto.pdf``.
    """

    if not args:
        return False
    global_flags = {"--json", "--quiet", "--help", "-h", "--version", "-V"}
    index = 0
    while index < len(args):
        token = args[index]
        if token in global_flags:
            return True
        if token == "--archive":
            index += 2
            continue
        if token.startswith("--archive="):
            index += 1
            continue
        return token in _CLI_COMMANDS
    return True


def main() -> int:
    args = sys.argv[1:]
    if _looks_like_cli(args):
        from .cli import main as cli_main

        return cli_main(args)
    from .app import main as gui_main

    return gui_main()


if __name__ == "__main__":
    raise SystemExit(main())
