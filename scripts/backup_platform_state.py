"""Back up, verify, restore, and rotate platform-state archives (LAN-277).

The platform root is always explicit. The passphrase is read from a file or
from a keyring that points at a file. It is never a command-line argument.
"""

from __future__ import annotations

import argparse
import stat
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.backup.platform_state import (  # noqa: E402
    BackupError,
    load_keyring,
    parse_binds,
    prompt_passphrase,
    restore_archive,
    rotate_key,
    run_backup,
    summary_lines,
    validate_key_id,
    verify_archive,
    write_passphrase_file,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="backup_platform_state.py",
        description="Encrypt platform state with AES-256-GCM. There is no default root.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    backup = sub.add_parser("backup", help="write an encrypted archive")
    backup.add_argument("--root", type=Path, required=True)
    backup.add_argument("--output", type=Path, required=True)
    backup.add_argument("--key-id")
    backup.add_argument("--passphrase-file", type=Path)
    backup.add_argument("--keyring", type=Path)
    backup.add_argument("--bind", action="append", default=[])

    verify = sub.add_parser("verify", help="decrypt, check the tag, and check every member")
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--passphrase-file", type=Path)
    verify.add_argument("--keyring", type=Path)

    restore = sub.add_parser("restore", help="verify and write an empty destination")
    restore.add_argument("--archive", type=Path, required=True)
    restore.add_argument("--dest", type=Path, required=True)
    restore.add_argument("--passphrase-file", type=Path)
    restore.add_argument("--keyring", type=Path)

    rotate = sub.add_parser("rotate-key", help="add a key id without deleting old ids")
    rotate.add_argument("--keyring", type=Path, required=True)
    rotate.add_argument("--key-id", required=True)
    rotate.add_argument("--passphrase-file", type=Path, required=True)
    return parser


def _cleanup_new_passphrase_file(path: Path) -> None:
    """Best-effort overwrite and delete a passphrase file created by this invocation."""
    try:
        st = path.lstat()
    except OSError:
        return
    if stat.S_ISREG(st.st_mode):
        try:
            with open(path, "r+b") as handle:
                remaining = st.st_size
                while remaining > 0:
                    chunk = b"\x00" * min(1024 * 1024, remaining)
                    handle.write(chunk)
                    remaining -= len(chunk)
                handle.flush()
        except OSError:
            pass
    try:
        path.unlink()
    except OSError:
        pass


def _interactive_passphrase(args: argparse.Namespace, *, confirm: bool) -> str | None:
    """Prompt only when neither a passphrase file nor a keyring was given."""
    if getattr(args, "passphrase_file", None) is not None or getattr(args, "keyring", None) is not None:
        return None
    return prompt_passphrase(confirm=confirm)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    command = str(args.command)
    try:
        if command == "backup":
            if args.passphrase_file is None and args.keyring is None:
                if not args.key_id:
                    raise BackupError("passphrase file and key id are required")
                validate_key_id(args.key_id)
            manifest = run_backup(
                args.root,
                args.output,
                passphrase_file=args.passphrase_file,
                keyring=args.keyring,
                key_id=args.key_id,
                passphrase=_interactive_passphrase(args, confirm=True),
                binds=parse_binds(args.bind),
            )
            print(f"backup: ok {args.output}")
            print("\n".join(summary_lines(manifest, key_id=str(manifest.get("key_id", "")))))
            return 0
        if command == "verify":
            manifest = verify_archive(
                args.archive,
                passphrase_file=args.passphrase_file,
                keyring=args.keyring,
                passphrase=_interactive_passphrase(args, confirm=False),
            )
            print(f"verify: ok {args.archive}")
            print("\n".join(summary_lines(manifest)))
            return 0
        if command == "restore":
            manifest = restore_archive(
                args.archive,
                args.dest,
                passphrase_file=args.passphrase_file,
                keyring=args.keyring,
                passphrase=_interactive_passphrase(args, confirm=False),
            )
            print(f"restore: ok {args.dest}")
            print("\n".join(summary_lines(manifest)))
            return 0
        validate_key_id(args.key_id)
        if args.keyring.exists():
            existing = load_keyring(args.keyring)
            if args.key_id in existing["keys"]:
                raise BackupError("key id already exists")
        passphrase_file = args.passphrase_file
        created_passphrase = False
        if not passphrase_file.exists():
            write_passphrase_file(passphrase_file, prompt_passphrase(confirm=True))
            created_passphrase = True
        try:
            data = rotate_key(args.keyring, key_id=args.key_id, passphrase_file=passphrase_file)
        except BaseException:
            if created_passphrase:
                _cleanup_new_passphrase_file(passphrase_file)
            raise
        print(f"rotate-key: current={data['current']}")
        return 0
    except BackupError as exc:
        print(f"{command}: failed: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        name = exc.filename or "os error"
        print(f"{command}: failed: {name}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
