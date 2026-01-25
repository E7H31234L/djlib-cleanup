CREATE TABLE sqlite_sequence(name,seq);
CREATE TABLE tags (
  file_id INTEGER PRIMARY KEY,
  artist TEXT,
  album TEXT,
  title TEXT,
  tracknumber TEXT,
  genre TEXT,
  bpm_tag TEXT,
  key_tag TEXT,
  mb_recording_id TEXT,
  tags_hash TEXT,
  updated_utc INTEGER NOT NULL
);
CREATE TABLE analysis (
  file_id INTEGER PRIMARY KEY,
  bpm REAL,
  key TEXT,
  scale TEXT,
  camelot TEXT,
  openkey TEXT,
  energy REAL,
  mood TEXT,
  analysis_hash TEXT,
  updated_utc INTEGER NOT NULL
, genre TEXT, scale_short TEXT);
CREATE TABLE events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL,
  utc INTEGER NOT NULL,
  kind TEXT NOT NULL,
  path TEXT NOT NULL,
  detail TEXT
);
CREATE TABLE repair_state (
          file_id INTEGER PRIMARY KEY,
          last_seen_utc INTEGER,
          ffprobe_stderr TEXT,
          ffprobe_json TEXT,
          candidate_issues TEXT,   -- JSON array
          candidate_severity TEXT,
          candidate_action TEXT,

          validate_ok INTEGER,
          validate_stderr TEXT,
          validate_utc INTEGER,
          validate_cache_key TEXT,

          remux_applied INTEGER,
          remux_backup_path TEXT,
          remux_utc INTEGER,
          remux_detail TEXT
        , last_update_utc INTEGER);
CREATE TABLE schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_utc TEXT NOT NULL
);
CREATE TABLE probes (
  file_id INTEGER PRIMARY KEY,
  ffprobe_utc INTEGER,
  ffprobe_stderr TEXT,
  ffprobe_json TEXT,
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);
CREATE INDEX idx_repair_action ON repair_state(candidate_action);
CREATE INDEX idx_repair_validate ON repair_state(validate_ok);
CREATE INDEX idx_repair_remux ON repair_state(remux_applied);
CREATE TABLE tag_writes (
  file_id INTEGER,
  write_utc INTEGER,
  tag_version TEXT,
  wrote_ok INTEGER,
  detail TEXT,
  PRIMARY KEY(file_id, write_utc),
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);
CREATE TABLE runs (
  run_id TEXT PRIMARY KEY,
  started_utc INTEGER NOT NULL,
  music_root TEXT NOT NULL,
  workspace TEXT NOT NULL,
  tool_version TEXT NOT NULL,
  host TEXT,
  notes TEXT
, root_id INTEGER, run_dir TEXT, session_folder TEXT, status TEXT, completed_utc INTEGER, archived_utc INTEGER);
CREATE TABLE roots (
  root_id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,
  label TEXT,
  added_utc INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  consolidated_into INTEGER,
  FOREIGN KEY(consolidated_into) REFERENCES roots(root_id)
);
CREATE TABLE tracks (
  track_id INTEGER PRIMARY KEY,
  work_key TEXT NOT NULL UNIQUE,
  canonical_artist TEXT NOT NULL,
  canonical_title TEXT NOT NULL,
  canonical_album TEXT,
  canonical_album_artist TEXT,
  canonical_year INTEGER,
  canonical_track_no INTEGER,
  canonical_disc_no INTEGER,
  canonical_genre TEXT,
  confidence REAL,
  last_update_utc INTEGER
, canonical_artist_norm TEXT, canonical_title_norm TEXT, canonical_album_norm TEXT, acoustid_id TEXT, acoustid_score REAL);
CREATE TABLE file_tags (
  file_id INTEGER PRIMARY KEY,
  artist TEXT,
  title TEXT,
  album TEXT,
  album_artist TEXT,
  track_no INTEGER,
  disc_no INTEGER,
  year INTEGER,
  genre TEXT,
  compilation INTEGER,
  tag_json TEXT,
  fp_duration REAL,
  fp_fingerprint TEXT,
  acoustid_id TEXT,
  acoustid_score REAL,
  acoustid_artist TEXT,
  acoustid_title TEXT,
  acoustid_album TEXT,
  acoustid_json TEXT, mb_artist_id TEXT, mb_recording_id TEXT, mb_release_group_id TEXT, mb_artist_ids TEXT, mb_recording_ids TEXT, mb_release_group_ids TEXT,
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);
CREATE TABLE acoustid_cache (
  fingerprint TEXT PRIMARY KEY,
  duration REAL,
  acoustid_id TEXT,
  acoustid_score REAL,
  acoustid_artist TEXT,
  acoustid_title TEXT,
  acoustid_album TEXT,
  acoustid_json TEXT,
  last_lookup_utc INTEGER
, mb_artist_id TEXT, mb_recording_id TEXT, mb_release_group_id TEXT, mb_artist_ids TEXT, mb_recording_ids TEXT, mb_release_group_ids TEXT);
CREATE TABLE duplicates (
              track_id INTEGER,
              file_id INTEGER,
              reason TEXT,
              score REAL,
              primary_flag INTEGER DEFAULT 0,
              PRIMARY KEY(track_id, file_id),
              FOREIGN KEY(track_id) REFERENCES tracks(track_id) ON DELETE CASCADE,
              FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
            );
CREATE TABLE IF NOT EXISTS "files" (
  file_id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL,
  dev INTEGER,
  inode INTEGER,
  size INTEGER NOT NULL,
  mtime_ns INTEGER NOT NULL,
  ctime_ns INTEGER,
  partial_sig TEXT,
  sha256 TEXT,
  duration_sec REAL,
  codec TEXT,
  bitrate INTEGER,
  sample_rate INTEGER,
  last_seen_run_id INTEGER,
  status TEXT NOT NULL DEFAULT 'active',
  last_probe_size INTEGER,
  last_probe_mtime_ns INTEGER,
  last_analyze_partial_sig TEXT,
  last_analyze_tool_id TEXT,
  track_id INTEGER,
  root_id INTEGER,
  original_path TEXT,
  first_seen_utc INTEGER,
  last_seen_utc INTEGER,
  keep_flag INTEGER DEFAULT 0,
  quality_score REAL,
  quarantine_path TEXT,
  UNIQUE(root_id, path)
);
CREATE INDEX idx_files_dev_inode ON files(dev, inode);
CREATE INDEX idx_files_partial ON files(partial_sig);
CREATE INDEX idx_files_sha256 ON files(sha256);
CREATE INDEX idx_files_status ON files(status);
CREATE INDEX idx_files_partial_sig ON files(partial_sig);
CREATE INDEX idx_files_track_id ON files(track_id);
CREATE UNIQUE INDEX idx_files_root_path ON files(root_id, path);
CREATE INDEX idx_tracks_artist_title_norm ON tracks(canonical_artist_norm, canonical_title_norm);
CREATE INDEX idx_tracks_title_norm ON tracks(canonical_title_norm);
CREATE TABLE artist_aliases (
  alias_id INTEGER PRIMARY KEY,
  canonical_artist TEXT NOT NULL,
  canonical_artist_norm TEXT NOT NULL,
  alias_artist TEXT NOT NULL,
  alias_artist_norm TEXT NOT NULL,
  approved_by TEXT,
  approved_utc INTEGER,
  notes TEXT,
  UNIQUE(canonical_artist_norm, alias_artist_norm)
);
CREATE INDEX idx_artist_aliases_alias_norm ON artist_aliases(alias_artist_norm);
CREATE INDEX idx_artist_aliases_canonical_norm ON artist_aliases(canonical_artist_norm);
CREATE TABLE runbooks (
  run_id TEXT NOT NULL,
  created_utc INTEGER NOT NULL,
  operator TEXT,
  problem_json TEXT,
  theories_json TEXT,
  tests_json TEXT,
  plan TEXT,
  rollback_plan TEXT,
  verification_json TEXT,
  resolution TEXT,
  category TEXT,
  escalation_level TEXT,
  escalation_notes TEXT,
  PRIMARY KEY(run_id, created_utc),
  FOREIGN KEY(run_id) REFERENCES runs(run_id)
);
