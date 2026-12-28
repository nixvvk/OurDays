"""Every table of the album's database, made in the order of a real start.

Each part of the album owns its tables and says there what they hold. This file only puts the parts together: to read the
whole schema in one place, and for a test that needs a real database instead of a few tables written by hand.
docs/reference/data-model.md describes the tables."""
if __package__:
    from . import grown_up, highlights, import_codes, import_connect, import_history, music, recognition_results, uploads
    from .store import Store
else:
    import grown_up, highlights, import_codes, import_connect, import_history, music, recognition_results, uploads
    from store import Store

# Not there in a new album: they come when a family uses that part for the first time.
ON_FIRST_USE = (highlights.migrate, music.removed_table, recognition_results.migrate, grown_up.migrate,
                import_codes.tables, import_connect.tables, import_history.tables)


def create(db, *, used=False):
    """The tables that a start of the album makes in `db`, a new database or that of an older version. With `used` also
    those of the parts that a family may never use. What is there already stays as it is."""
    Store.create_tables(db)
    uploads.create_tables(db)
    Store.ensure_revision_triggers(db)      # `serve` does this again too: now the tables of the uploads are there
    if used:
        for part in ON_FIRST_USE:
            part(db)
