"""Explicit maintenance command. Stop other writers and verify a backup first."""
import argparse

from sqlalchemy import Text, select, type_coerce


def migrate(engine, tables, apply=False):
    counts = {}
    for table in tables:
        after = 0
        counts[table.name] = 0
        raw = type_coerce(table.c.body, Text)
        while True:
            with engine.begin() as connection:
                query = select(table.c.id, raw).where(table.c.id > after).order_by(table.c.id).limit(250)
                rows = connection.execute(query.with_for_update() if apply else query).all()
                if not rows:
                    break
                for after, stored in rows:
                    # Validate existing envelopes as well, without rewriting them.
                    body = table.c.body.type.process_result_value(stored, engine.dialect)
                    if stored == body:
                        counts[table.name] += 1
                        if apply:
                            connection.execute(table.update().where(table.c.id == after).values(body=body))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    from .main import Message, GroupPost, engine
    targets = [Message.__table__, GroupPost.__table__]
    pending = migrate(engine, targets)
    print("Pesan lama:", pending)
    if args.apply:
        print("Dienkripsi:", migrate(engine, targets, True))
        print("Tersisa:", migrate(engine, targets))
