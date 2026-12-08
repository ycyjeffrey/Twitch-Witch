// mongosh <database-url> --file db/mongo_init.js
// Uses the selected database, not an implicitly hard-coded database name.
for (const name of [
  "search_logs",
  "thread_view_logs",
  "follower_snapshot_meta",
  "follower_snapshot_buckets",
]) {
  if (!db.getCollectionNames().includes(name)) {
    db.createCollection(name);
  }
}

db.search_logs.createIndex(
  { broadcaster_id: 1, searched_at: -1 },
  { name: "idx_search_broadcaster_time" }
);
db.search_logs.createIndex(
  { searched_at: -1, keyword: 1 },
  { name: "idx_search_time_keyword" }
);
db.thread_view_logs.createIndex(
  { broadcaster_id: 1, viewed_at: -1 },
  { name: "idx_thread_broadcaster_time" }
);
db.thread_view_logs.createIndex(
  { root_event_id: 1, viewed_at: -1 },
  { name: "idx_thread_root_time" }
);
db.thread_view_logs.createIndex(
  { viewed_at: -1 },
  { name: "idx_thread_time" }
);
db.follower_snapshot_meta.createIndex(
  { last_sync_date: -1 },
  { name: "idx_follower_meta_sync_date" }
);
db.follower_snapshot_buckets.createIndex(
  { broadcaster_id: 1, gen: 1, bucket: 1 },
  { name: "uq_follower_bucket_broadcaster_gen_idx", unique: true }
);
