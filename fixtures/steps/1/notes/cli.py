"""notes: add and list short notes."""

import argparse
import os
import sys

from notes import store
from notes.model import Note


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="notes")
    parser.add_argument("--file", default=os.environ.get("NOTES_FILE", store.DEFAULT_PATH))
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="add a note")
    add.add_argument("text")
    add.add_argument("--tag", default="", help="comma-separated tags, e.g. work,urgent")
    sub.add_parser("list", help="list notes")
    return parser


def main(argv: list[str] | None = None, out=sys.stdout) -> int:
    args = build_parser().parse_args(argv)
    notes = store.load(args.file)
    if args.command == "add":
        note = Note(id=store.next_id(notes), text=args.text, tags=args.tag.split())
        notes.append(note)
        store.save(args.file, notes)
        print(note.id, file=out)
    else:
        for note in notes:
            print(f"{note.id}\t{note.text}", file=out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
