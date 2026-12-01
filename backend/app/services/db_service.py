import asyncio
import datetime
import json
import queue
import threading
from typing import Any, Dict, List, Optional, Set, Tuple
from psycopg import sql
from psycopg_pool import ConnectionPool
from app.core.config import settings


TOPIC_TABLE_MAP: Dict[str, str] = {
    "brownsugar": "scada_brownsugar",
    "PMM": "scada_pmm",
    "PytTank": "scada_pyttank",
    "Settings": "scada_settings",
}

TABLE_TOPIC_MAP: Dict[str, str] = {v: k for k, v in TOPIC_TABLE_MAP.items()}


def serialize_scada_row(row_dict: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Convert PostgreSQL row types (datetime, etc.) to JSON-serializable values."""
    if not row_dict:
        return None
    out: Dict[str, Any] = {}
    for k, v in row_dict.items():
        if isinstance(v, (datetime.datetime, datetime.date)):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out

SPECIAL_TAG_MAP: Dict[str, str] = {
    "AUTO/MANUAL": "auto_manual",
    "PMM_AUTO/MANUAL": "pmm_auto_manual",
    "NO.OF.CYCLE": "no_of_cycle",
    "DROP_TIME(F1)": "drop_time_f1",
    "DROP_TIME(F2)": "drop_time_f2",
    "DROP_TIME(R1)": "drop_time_r1",
    "DROP_TIME(R2)": "drop_time_r2",
}

TABLE_NUMERIC_COLS: Dict[str, Set[str]] = {
    "scada_brownsugar": {
        "prds01", "prds02", "fc_tt", "pyt_tt", "pyt_loadcell",
        "vc_tt", "vc_vt", "vaccum_hdr", "outlet_conveyor",
    },
    "scada_pmm": {
        "vacuum", "rem_mixing_time", "rem_cryst_time", "rem_pmm_time",
        "rem_vacuum_break", "rem_drop_time", "total_rem_time", "rpm", "amps",
    },
    "scada_pyttank": {
        "syrup_brix", "syrup_purity", "melt_brix", "melt_purity",
        "target_purity", "target_brix", "batch_weight", "rwa_weight",
        "syrup_tgt_weight", "melt_tgt_weight", "net_weight",
        "actual_melt_tgt", "final_tank_weight", "total_batch_count",
    },
    "scada_settings": {
        "crystal_rpm", "cryst_time", "drop_time_f1", "drop_time_f2",
        "drop_time_r1", "drop_time_r2", "mixing_time", "no_of_cycle",
        "normal_rpm", "pmm_time", "vacuum_break_time", "vacuum_sp",
    },
}

TABLE_BOOL_COLS: Dict[str, Set[str]] = {
    "scada_brownsugar": {
        "fc_vfd_on", "fc_run_fb", "fc_trip_fb", "fc_fault_fb",
        "pyt_run_fb", "pyt_trip_fb", "pyt_fault_fb",
        "pyt_pump_active", "pyt_pump_standby",
        "op_vfd_on", "op_run_fb", "op_trip_fb", "op_fault_fb",
    },
    "scada_pmm": {
        "auto_manual", "sys_ready", "start", "stop", "fault_rst",
    },
    "scada_pyttank": {
        "alarm", "batch_complete", "start_batch", "syrup_complete",
        "reset_batch", "tare_scale", "reset_batch_count", "melt_valve",
    },
    "scada_settings": {
        "pmm_auto_manual", "pmm_fwd", "pmm_l_r_fb", "pmm_reset",
        "pmm_rev", "pmm_run_fb", "pmm_trip_fb", "vaccumpump_start",
        "vacuumpump_lr_fb", "vacuumpump_reset", "vacuumpump_run_fb",
        "vacuumpump_trip_fb",
    },
}


def unwrap_scada_value(raw: Any) -> Any:
    """Extract scalar from MQTT [val] wrapper or bare scalar, preserving None."""
    if isinstance(raw, list):
        return raw[0] if raw else None
    return raw


def normalize_tag_name(raw_tag: str) -> str:
    """Convert raw PLC tag name to SQL-safe lowercase column name."""
    if raw_tag in SPECIAL_TAG_MAP:
        return SPECIAL_TAG_MAP[raw_tag]
    return raw_tag.strip().lower()


def build_wide_row(topic: str, payload: Dict[str, Any]) -> Optional[Tuple[str, Dict[str, Any]]]:
    """
    Map an incoming MQTT JSON payload {"d": {...}, "ts": "..."} into
    (table_name, row_dict) for wide-table insertion.
    """
    table_name = TOPIC_TABLE_MAP.get(topic)
    if not table_name:
        return None

    d_map = payload.get("d")
    if not isinstance(d_map, dict):
        return None

    num_cols = TABLE_NUMERIC_COLS[table_name]
    bool_cols = TABLE_BOOL_COLS[table_name]

    row: Dict[str, Any] = {"plc_ts": payload.get("ts")}
    extra: Dict[str, Any] = {}

    for raw_tag, raw_val in d_map.items():
        col = normalize_tag_name(raw_tag)
        val = unwrap_scada_value(raw_val)

        if col in num_cols:
            if val is None:
                row[col] = None
            else:
                try:
                    row[col] = float(val)
                except (TypeError, ValueError):
                    row[col] = None
        elif col in bool_cols:
            row[col] = None if val is None else bool(val)
        else:
            extra[raw_tag] = val

    row["extra_tags"] = json.dumps(extra) if extra else None
    return table_name, row


def build_tall_rows(topic: str, payload: Dict[str, Any]) -> List[Tuple[str, str, float, Optional[bool]]]:
    """
    Build batch-insert tuples (topic, tag, val_raw, val_bool) for scada_raw.telemetry_raw_tall.
    Skips null values since val_raw is NOT NULL.
    """
    d_map = payload.get("d")
    if not isinstance(d_map, dict):
        return []

    rows: List[Tuple[str, str, float, Optional[bool]]] = []
    for raw_tag, raw_val in d_map.items():
        val = unwrap_scada_value(raw_val)
        if val is None:
            continue
        if isinstance(val, bool):
            rows.append((topic, raw_tag, 1.0 if val else 0.0, val))
        else:
            try:
                rows.append((topic, raw_tag, float(val), None))
            except (TypeError, ValueError):
                continue
    return rows


class ScadaDatabaseService:
    """Thread-safe PostgreSQL wide + tall historian with non-blocking queue writer."""

    def __init__(self):
        self.pool: Optional[ConnectionPool] = None
        self._queue: queue.Queue[Optional[Tuple[str, Dict[str, Any], List[Tuple[str, str, float, Optional[bool]]]]]] = queue.Queue(maxsize=2000)
        self._worker: Optional[threading.Thread] = None
        self._running = False
        self.is_connected = False
        self.rows_written = 0
        self._sub_lock = threading.Lock()
        self._subscribers: Set[Tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._latest_cache: Dict[str, Optional[Dict[str, Any]]] = {t: None for t in TOPIC_TABLE_MAP}

    def subscribe(self, loop: asyncio.AbstractEventLoop) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        with self._sub_lock:
            self._subscribers.add((loop, q))
        return q

    def unsubscribe(self, loop: asyncio.AbstractEventLoop, q: asyncio.Queue):
        with self._sub_lock:
            self._subscribers.discard((loop, q))

    def _broadcast_update(self, updated_topic: str, row_dict: Dict[str, Any]):
        serialized = serialize_scada_row(row_dict)
        with self._sub_lock:
            self._latest_cache[updated_topic] = serialized
            payload = {
                "updated_topic": updated_topic,
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                **{t: self._latest_cache.get(t) for t in TOPIC_TABLE_MAP},
            }
            subs = list(self._subscribers)

        for loop, q in subs:
            if loop.is_closed():
                continue
            try:
                loop.call_soon_threadsafe(self._safe_put, q, payload)
            except RuntimeError:
                pass

    @staticmethod
    def _safe_put(q: asyncio.Queue, payload: Dict[str, Any]):
        if q.full():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass

    def start(self):
        if self._running:
            return
        try:
            self.pool = ConnectionPool(
                conninfo=settings.postgres_dsn,
                min_size=1,
                max_size=5,
                timeout=5.0,
                open=True,
            )
            with self.pool.connection() as conn:
                conn.execute("SELECT 1")
            self.is_connected = True
            self._running = True
            snapshots = self.get_latest_snapshots()
            with self._sub_lock:
                for t in TOPIC_TABLE_MAP:
                    self._latest_cache[t] = snapshots.get(t)
            self._worker = threading.Thread(target=self._writer_loop, daemon=True, name="pg-scada-writer")
            self._worker.start()
            print(f"[DB SERVICE] Connected to PostgreSQL {settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}")
        except Exception as e:
            self.is_connected = False
            print(f"[DB SERVICE WARNING] PostgreSQL unavailable on startup: {e}")

    def stop(self):
        self._running = False
        if self._worker and self._worker.is_alive():
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
            self._worker.join(timeout=3.0)
        if self.pool:
            self.pool.close()
            self.pool = None
        self.is_connected = False

    def enqueue_packet(self, topic: str, payload: Dict[str, Any]):
        if not self._running or not self.pool:
            return
        parsed = build_wide_row(topic, payload)
        if not parsed:
            return
        table_name, wide_row = parsed
        tall_rows = build_tall_rows(topic, payload)
        try:
            self._queue.put_nowait((table_name, wide_row, tall_rows))
        except queue.Full:
            print(f"[DB SERVICE WARNING] Write queue full; dropping packet for topic '{topic}'")

    def write_row_sync(
        self,
        table_name: str,
        row: Dict[str, Any],
        tall_rows: Optional[List[Tuple[str, str, float, Optional[bool]]]] = None,
    ):
        if not self.pool:
            return
        cols = list(row.keys())
        wide_query = sql.SQL("INSERT INTO {tbl} ({fields}) VALUES ({placeholders}) RETURNING *").format(
            tbl=sql.Identifier("public", table_name),
            fields=sql.SQL(", ").join(sql.Identifier(c) for c in cols),
            placeholders=sql.SQL(", ").join(sql.Placeholder() for _ in cols),
        )
        committed_row: Optional[Dict[str, Any]] = None
        with self.pool.connection() as conn:
            cur = conn.execute(wide_query, [row[c] for c in cols])
            fetched = cur.fetchone()
            if fetched and cur.description:
                col_names = [desc[0] for desc in cur.description]
                committed_row = dict(zip(col_names, fetched))
            if tall_rows:
                with conn.cursor() as tall_cur:
                    tall_cur.executemany(
                        "INSERT INTO scada_raw.telemetry_raw_tall (topic, tag, val_raw, val_bool) "
                        "VALUES (%s, %s, %s, %s)",
                        tall_rows,
                    )
            conn.commit()
        self.rows_written += 1
        topic = TABLE_TOPIC_MAP.get(table_name)
        if topic and committed_row:
            self._broadcast_update(topic, committed_row)

    def _writer_loop(self):
        while self._running or not self._queue.empty():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            table_name, row, tall_rows = item
            try:
                self.write_row_sync(table_name, row, tall_rows)
            except Exception as e:
                print(f"[DB SERVICE ERROR] Failed inserting into {table_name}: {e}")

    def get_latest_snapshots(self) -> Dict[str, Optional[Dict[str, Any]]]:
        """Fetch latest wide row for each SCADA topic table."""
        snapshots: Dict[str, Optional[Dict[str, Any]]] = {t: None for t in TOPIC_TABLE_MAP}
        if not self.pool:
            return snapshots
        with self.pool.connection() as conn:
            for topic, table_name in TOPIC_TABLE_MAP.items():
                query = sql.SQL("SELECT * FROM {tbl} ORDER BY received_at DESC LIMIT 1").format(
                    tbl=sql.Identifier("public", table_name)
                )
                cur = conn.execute(query)
                row = cur.fetchone()
                if row and cur.description:
                    col_names = [desc[0] for desc in cur.description]
                    snapshots[topic] = serialize_scada_row(dict(zip(col_names, row)))
        return snapshots


db_service = ScadaDatabaseService()
