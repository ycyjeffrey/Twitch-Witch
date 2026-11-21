from conftest import ROOT
from db.seed import seed_mongo, seed_postgres


def test_small_scale_from_empty_schema(pg):
    pg.execute("CREATE SCHEMA seed_scale_test")
    pg.execute("SET LOCAL search_path TO seed_scale_test")
    pg.execute((ROOT / "db/schema.sql").read_text(encoding="utf-8"))
    seed_postgres(pg, "small")
    pg.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert pg.execute("SELECT COUNT(*) AS n FROM event").fetchone()["n"] == 1500


def test_postgres_reseeding_preserves_counts_and_anchor_values(pg):
    before = pg.execute("SELECT COUNT(*) AS n FROM event").fetchone()["n"]
    anchor = pg.execute("SELECT * FROM message_event WHERE event_id = 'ev_msg_1'").fetchone()
    seed_postgres(pg, "small")
    pg.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert pg.execute("SELECT COUNT(*) AS n FROM event").fetchone()["n"] == before
    assert pg.execute("SELECT * FROM message_event WHERE event_id = 'ev_msg_1'").fetchone() == anchor


def test_mongo_reseeding_is_deterministic(mongo):
    seed_mongo(mongo, "small")
    before = mongo.search_logs.find_one({"_id": "seed_search_000000"})
    seed_mongo(mongo, "small")
    assert mongo.search_logs.count_documents({}) == 150
    assert mongo.thread_view_logs.count_documents({}) == 75
    assert mongo.search_logs.find_one({"_id": "seed_search_000000"}) == before
