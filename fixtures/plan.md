# Plan: Tags for notes

Users want to label notes and list only the ones with a given label.

## #0 Add tags to the Note model
- intent: notes can carry labels that later steps add and filter by
- touches: notes/model.py, tests/test_model.py
- acceptance: Note(tags=[" Work", "work", "Home"]) stores ["work", "home"]; notes saved before tags existed load with []

## #1 Accept --tag on `notes add`
- intent: users attach tags when they write a note
- touches: notes/cli.py, tests/test_cli.py
- acceptance: `notes add "x" --tag a,b` stores tags ["a", "b"]
- depends-on: #0

## #2 Query helper for tags
- intent: one place decides whether a note has a tag, using the same normalization as the model
- touches: notes/query.py, tests/test_query.py
- acceptance: with_tag(notes, " WORK ") returns exactly the notes tagged "work"
- depends-on: #0

## #3 Filter `notes list` by tag
- intent: users see only the notes with a tag
- touches: notes/cli.py, tests/test_cli.py
- acceptance: `notes list --tag work` prints only notes tagged "work", through query.with_tag, and shows their tags
- depends-on: #1, #2

## #4 Storage format v2 with migration
- intent: tags are part of the stored format, and files written before this change keep loading
- touches: notes/store.py, notes/migrations/__init__.py, notes/migrations/v1_to_v2.py, tests/test_store.py
- acceptance: a v1 file loads with tags [] and is written back as version 2; unknown versions are refused
- depends-on: #0
- risk: schema

## #5 Document tags
- intent: users can find out how tags work
- touches: README.md
- acceptance: README shows adding and listing by tag
- depends-on: #3
