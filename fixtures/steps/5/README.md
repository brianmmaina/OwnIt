# notes

A tiny note-taking CLI.

```bash
python -m notes.cli add "buy milk"
python -m notes.cli list
```

Notes are stored in `~/.notes.json`; override with `--file` or `NOTES_FILE`.

## Tags

Attach tags when you add a note, separated by commas. Tags are lowercased and trimmed.

```bash
python -m notes.cli add "quarterly report" --tag work,urgent
python -m notes.cli list --tag work
```

Run the tests with `python -m pytest`.
