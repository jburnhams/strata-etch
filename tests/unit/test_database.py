"""strata-python's standard database tests: the migrations run up and down on a scratch database, and the migrated
schema is exactly what the models say (a model change without its revision fails here, and in `strata-db check`)."""

from sqlalchemy import text
from strata_python.db.migrations import upgrade
from strata_python.db.project import Project
from strata_python.db.scratch import scratch_database
from strata_python.db.testing import scratch_engine, test_migrations, test_schema_matches_models  # noqa: F401


def test_single_words_filed_as_names_become_search_words(db_backend: str, db_project: Project):
    """The aliases a deployed Etch already holds: a word its picture's emoji came with, a phrase, an exact id, a merge."""
    before = [("cable car", "taxonomy"), ("car", "taxonomy"), ("lift", "merged"), ("map:tram", "taxonomy")]
    with scratch_database(db_backend == "postgres") as url:
        eng = scratch_engine(url)
        try:
            upgrade(eng, db_project.migrations_dir, db_project.metadata, "3506868b0deb")
            with eng.begin() as c:
                c.execute(
                    text("INSERT INTO concepts (id, name, plural, category, tags) VALUES (1, 'tram', '', '', '')")
                )
                for word, source in before:
                    row = {"t": word, "s": source}
                    c.execute(text("INSERT INTO aliases (concept_id, text, source) VALUES (1, :t, :s)"), row)
            upgrade(eng, db_project.migrations_dir, db_project.metadata, "b7d2f5a90c18")
            with eng.connect() as c:
                after = [(r.text, r.source) for r in c.execute(text("SELECT text, source FROM aliases ORDER BY text"))]
        finally:
            eng.dispose()
    assert after == [("cable car", "taxonomy"), ("car", "keyword"), ("lift", "merged"), ("map:tram", "taxonomy")]
