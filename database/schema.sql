-- Lokmangal SCADA PostgreSQL Schema (public wide tables + scada_raw tall table)
CREATE SCHEMA IF NOT EXISTS scada_raw;

CREATE TABLE IF NOT EXISTS public.scada_brownsugar (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    received_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    plc_ts           TEXT,
    prds01           DOUBLE PRECISION,
    prds02           DOUBLE PRECISION,
    fc_tt            DOUBLE PRECISION,
    fc_vfd_on        BOOLEAN,
    fc_run_fb        BOOLEAN,
    fc_trip_fb       BOOLEAN,
    fc_fault_fb      BOOLEAN,
    pyt_tt           DOUBLE PRECISION,
    pyt_run_fb       BOOLEAN,
    pyt_trip_fb      BOOLEAN,
    pyt_fault_fb     BOOLEAN,
    pyt_loadcell     DOUBLE PRECISION,
    pyt_pump_active  BOOLEAN,
    pyt_pump_standby BOOLEAN,
    vc_tt            DOUBLE PRECISION,
    vc_vt            DOUBLE PRECISION,
    vaccum_hdr       DOUBLE PRECISION,
    op_vfd_on        BOOLEAN,
    op_run_fb        BOOLEAN,
    op_trip_fb       BOOLEAN,
    op_fault_fb      BOOLEAN,
    outlet_conveyor  DOUBLE PRECISION,
    extra_tags       JSONB
);
CREATE INDEX IF NOT EXISTS idx_scada_brownsugar_received_at ON public.scada_brownsugar (received_at DESC);

CREATE TABLE IF NOT EXISTS public.scada_pmm (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    received_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    plc_ts           TEXT,
    vacuum           DOUBLE PRECISION,
    rem_mixing_time  DOUBLE PRECISION,
    rem_cryst_time   DOUBLE PRECISION,
    rem_pmm_time     DOUBLE PRECISION,
    rem_vacuum_break DOUBLE PRECISION,
    rem_drop_time    DOUBLE PRECISION,
    total_rem_time   DOUBLE PRECISION,
    rpm              DOUBLE PRECISION,
    amps             DOUBLE PRECISION,
    auto_manual      BOOLEAN,
    sys_ready        BOOLEAN,
    start            BOOLEAN,
    stop             BOOLEAN,
    fault_rst        BOOLEAN,
    extra_tags       JSONB
);
CREATE INDEX IF NOT EXISTS idx_scada_pmm_received_at ON public.scada_pmm (received_at DESC);

CREATE TABLE IF NOT EXISTS public.scada_pyttank (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    received_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    plc_ts            TEXT,
    syrup_brix        DOUBLE PRECISION,
    syrup_purity      DOUBLE PRECISION,
    melt_brix         DOUBLE PRECISION,
    melt_purity       DOUBLE PRECISION,
    target_purity     DOUBLE PRECISION,
    target_brix       DOUBLE PRECISION,
    batch_weight      DOUBLE PRECISION,
    rwa_weight        DOUBLE PRECISION,
    syrup_tgt_weight  DOUBLE PRECISION,
    melt_tgt_weight   DOUBLE PRECISION,
    net_weight        DOUBLE PRECISION,
    actual_melt_tgt   DOUBLE PRECISION,
    final_tank_weight DOUBLE PRECISION,
    total_batch_count DOUBLE PRECISION,
    alarm             BOOLEAN,
    batch_complete    BOOLEAN,
    start_batch       BOOLEAN,
    syrup_complete    BOOLEAN,
    reset_batch       BOOLEAN,
    tare_scale        BOOLEAN,
    reset_batch_count BOOLEAN,
    melt_valve        BOOLEAN,
    extra_tags        JSONB
);
CREATE INDEX IF NOT EXISTS idx_scada_pyttank_received_at ON public.scada_pyttank (received_at DESC);

CREATE TABLE IF NOT EXISTS public.scada_settings (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    received_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    plc_ts             TEXT,
    crystal_rpm        DOUBLE PRECISION,
    cryst_time         DOUBLE PRECISION,
    drop_time_f1       DOUBLE PRECISION,
    drop_time_f2       DOUBLE PRECISION,
    drop_time_r1       DOUBLE PRECISION,
    drop_time_r2       DOUBLE PRECISION,
    mixing_time        DOUBLE PRECISION,
    no_of_cycle        DOUBLE PRECISION,
    normal_rpm         DOUBLE PRECISION,
    pmm_time           DOUBLE PRECISION,
    vacuum_break_time  DOUBLE PRECISION,
    vacuum_sp          DOUBLE PRECISION,
    pmm_auto_manual    BOOLEAN,
    pmm_fwd            BOOLEAN,
    pmm_l_r_fb         BOOLEAN,
    pmm_reset          BOOLEAN,
    pmm_rev            BOOLEAN,
    pmm_run_fb         BOOLEAN,
    pmm_trip_fb        BOOLEAN,
    vaccumpump_start   BOOLEAN,
    vacuumpump_lr_fb   BOOLEAN,
    vacuumpump_reset   BOOLEAN,
    vacuumpump_run_fb  BOOLEAN,
    vacuumpump_trip_fb BOOLEAN,
    extra_tags         JSONB
);
CREATE INDEX IF NOT EXISTS idx_scada_settings_received_at ON public.scada_settings (received_at DESC);

CREATE TABLE IF NOT EXISTS scada_raw.telemetry_raw_tall (
    id            BIGINT GENERATED ALWAYS AS IDENTITY,
    time          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    topic         VARCHAR(32) NOT NULL,
    tag           VARCHAR(64) NOT NULL,
    val_raw       DOUBLE PRECISION NOT NULL,
    val_bool      BOOLEAN,
    raw_packet_id BIGINT,
    PRIMARY KEY (id, time)
);
CREATE INDEX IF NOT EXISTS idx_scada_raw_tall_tag_time ON scada_raw.telemetry_raw_tall (tag, time DESC);
CREATE INDEX IF NOT EXISTS idx_scada_raw_tall_topic_time ON scada_raw.telemetry_raw_tall (topic, time DESC);
