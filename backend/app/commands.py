"""The options of the app's own commands (python -m app....)."""

import argparse


def asked(about: str | None, *options: str, argv: list[str] | None = None, file: bool = False) -> argparse.Namespace:
    """Which of its options a command was started with, and the file it's about, if it takes one. Anything else ends it before it has
    done a thing, and --help says what it's about. Each command used to look only for the words it knew, so `app.deps --help`
    installed packages, and `app.rotate_secrets --help` would have gone on to make new secrets."""
    parser = argparse.ArgumentParser(description=about, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    if file:
        parser.add_argument("file", nargs="?")
    for option in options:
        parser.add_argument(option, action="store_true")
    return parser.parse_args(argv)
