PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS imports(
  snapshot_date TEXT PRIMARY KEY, period TEXT NOT NULL,
  fingerprint TEXT NOT NULL, source_name TEXT NOT NULL,
  imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  bill_count INTEGER NOT NULL CHECK(bill_count>0)
);
CREATE TABLE IF NOT EXISTS bills(
  bill_id TEXT PRIMARY KEY, period TEXT NOT NULL, merchant TEXT NOT NULL,
  floor TEXT NOT NULL, category TEXT NOT NULL, operation TEXT NOT NULL,
  stall TEXT, description TEXT NOT NULL, fee_item TEXT NOT NULL,
  charge_start TEXT NOT NULL, charge_end TEXT NOT NULL,
  original_cents INTEGER NOT NULL, waiver_cents INTEGER NOT NULL,
  adjustment_cents INTEGER NOT NULL, due_cents INTEGER NOT NULL,
  paid_cents INTEGER NOT NULL, balance_cents INTEGER NOT NULL,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
  CHECK(original_cents+adjustment_cents-waiver_cents=due_cents),
  CHECK(due_cents>=0 AND paid_cents BETWEEN 0 AND due_cents),
  CHECK(balance_cents=due_cents-paid_cents)
);
CREATE TABLE IF NOT EXISTS snapshots(
  snapshot_date TEXT NOT NULL REFERENCES imports(snapshot_date),
  bill_id TEXT NOT NULL REFERENCES bills(bill_id),
  period TEXT NOT NULL, merchant TEXT NOT NULL, floor TEXT NOT NULL,
  category TEXT NOT NULL, operation TEXT NOT NULL, stall TEXT,
  description TEXT NOT NULL, fee_item TEXT NOT NULL,
  charge_start TEXT NOT NULL, charge_end TEXT NOT NULL,
  original_cents INTEGER NOT NULL, waiver_cents INTEGER NOT NULL,
  adjustment_cents INTEGER NOT NULL, due_cents INTEGER NOT NULL,
  paid_cents INTEGER NOT NULL, balance_cents INTEGER NOT NULL,
  PRIMARY KEY(snapshot_date,bill_id),
  CHECK(original_cents+adjustment_cents-waiver_cents=due_cents),
  CHECK(due_cents>=0 AND paid_cents BETWEEN 0 AND due_cents),
  CHECK(balance_cents=due_cents-paid_cents)
);
CREATE INDEX IF NOT EXISTS snapshot_bill ON snapshots(bill_id,snapshot_date);
CREATE TABLE IF NOT EXISTS followups(
  bill_id TEXT PRIMARY KEY REFERENCES bills(bill_id),
  promised_date TEXT, collection_note TEXT, reason TEXT,
  last_contact TEXT, next_contact TEXT,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS followup_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bill_id TEXT NOT NULL REFERENCES bills(bill_id),
  field TEXT NOT NULL, old_value TEXT, new_value TEXT,
  changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE VIEW IF NOT EXISTS current_receivables AS
SELECT b.*, f.promised_date, f.collection_note, f.reason, f.last_contact, f.next_contact,
 CASE WHEN b.balance_cents=0 THEN '已结清' WHEN b.paid_cents=0 THEN '未收缴' ELSE '部分收缴' END AS financial_status,
 CASE WHEN b.balance_cents=0 THEN '已结清'
      WHEN f.promised_date IS NULL THEN '未约定'
      WHEN f.promised_date < b.last_seen THEN '逾期'
      WHEN f.promised_date = b.last_seen THEN '今日到期'
      ELSE '未到期' END AS deadline_status,
 CASE WHEN b.balance_cents>0 AND f.promised_date < b.last_seen
      THEN CAST(julianday(b.last_seen)-julianday(f.promised_date) AS INTEGER) ELSE 0 END AS overdue_days
FROM bills b LEFT JOIN followups f ON b.bill_id=f.bill_id;

-- Upgrade-safe: retain the old view for older database files, use an active
-- snapshot join to exclude identities kept only for manual follow-up retention.
CREATE VIEW IF NOT EXISTS active_receivables AS
SELECT c.* FROM current_receivables c
WHERE EXISTS (SELECT 1 FROM snapshots s
              WHERE s.bill_id=c.bill_id
              AND s.snapshot_date=(SELECT MAX(snapshot_date) FROM imports));
CREATE TABLE IF NOT EXISTS undo_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  snapshot_date TEXT NOT NULL, source_name TEXT NOT NULL,
  bill_count INTEGER NOT NULL, undone_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_analysis_records(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, day TEXT NOT NULL,
 fingerprint TEXT NOT NULL, created TEXT NOT NULL, version TEXT NOT NULL,
 model TEXT NOT NULL, source TEXT NOT NULL, result TEXT NOT NULL, usage TEXT NOT NULL
);
