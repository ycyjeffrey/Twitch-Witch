// mongosh <database-url> --file db/mongo_init.js
// Uses the selected database, not an implicitly hard-coded database name.
for (const name of ["search_logs", "thread_view_logs"]) {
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
