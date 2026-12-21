-- FITEC V5: raw row preservation, normalized UTC and explicit quality status.
-- No deduplication at ingest; every duplicate arc-hour is unusable.
CREATE TABLE traffic_raw (
    source_row INTEGER PRIMARY KEY CHECK (source_row > 0),
    iu_ac TEXT NOT NULL,
    t_1h TEXT NOT NULL,
    local_month TEXT NOT NULL,
    q TEXT NOT NULL,
    k TEXT NOT NULL,
    etat_trafic TEXT NOT NULL,
    etat_barre TEXT NOT NULL,
    q_status TEXT NOT NULL CHECK (q_status IN ('valid','missing','invalid')),
    k_status TEXT NOT NULL CHECK (k_status IN ('valid','missing','invalid'))
);
CREATE INDEX traffic_arc_hour ON traffic_raw(iu_ac, t_1h, source_row);
CREATE INDEX traffic_month_arc_hour ON traffic_raw(local_month, iu_ac, t_1h, source_row);
CREATE VIEW hour_quality AS
SELECT iu_ac, t_1h, local_month, COUNT(*) AS row_count,
       CASE WHEN COUNT(*)=1 AND MAX(k_status)='valid' AND MAX(etat_barre)='Ouvert' THEN 1 ELSE 0 END AS usable,
       SUM(CASE WHEN q_status='missing' THEN 1 ELSE 0 END) AS missing_q_rows,
       SUM(CASE WHEN q_status='invalid' THEN 1 ELSE 0 END) AS invalid_q_rows,
       SUM(CASE WHEN k_status='missing' THEN 1 ELSE 0 END) AS missing_k_rows,
       SUM(CASE WHEN k_status='invalid' THEN 1 ELSE 0 END) AS invalid_k_rows
FROM traffic_raw GROUP BY iu_ac,t_1h,local_month;
CREATE VIEW monthly_quality AS
SELECT iu_ac, local_month, SUM(row_count) AS rows, COUNT(*) AS unique_hours,
       SUM(CASE WHEN row_count>1 THEN 1 ELSE 0 END) AS duplicate_hours,
       SUM(row_count-1) AS duplicate_extra_rows, SUM(usable) AS usable_hours,
       SUM(CASE WHEN row_count=1 AND usable=0 THEN 1 ELSE 0 END) AS unusable_singleton_hours,
       SUM(missing_q_rows) AS missing_q_rows, SUM(invalid_q_rows) AS invalid_q_rows,
       SUM(missing_k_rows) AS missing_k_rows, SUM(invalid_k_rows) AS invalid_k_rows
FROM hour_quality GROUP BY iu_ac,local_month;
