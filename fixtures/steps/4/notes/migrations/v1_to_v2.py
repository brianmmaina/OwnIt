"""Format v1 -> v2: every note gains a "tags" list."""


def migrate(data: dict) -> dict:
    notes = [{**note, "tags": note.get("tags", [])} for note in data["notes"]]
    return {"version": 2, "notes": notes}
