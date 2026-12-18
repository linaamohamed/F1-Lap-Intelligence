"""
F1 Lap Intelligence — shared PySpark pipeline.

Used by dashboard.py: the same cleaning and feature steps as the notebook, as functions, so that every
artefact is built from exactly the same cleaning and feature logic.

Stages
------
1. load_raw()              explicit schema, CSV -> Spark DataFrame
2. standardise()           parse session_key, normalise categories, ns -> seconds
3. deduplicate()           exact + business-key duplicates, invalid lap numbers
4. treat_missing()         justified, column-by-column treatment
5. engineer_features()     pit/stint/tyre-age/pace/track-condition features
6. enrich()                calendar (datetime), circuit metadata, driver -> team
7. iqr_report()/apply_outlier_treatment()   IQR on >= 2 columns, no blind removal
8. validate()              types, nulls, ranges, duplicates, formats
"""
from __future__ import annotations

import os
import sys
import shutil
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

ROOT = Path(__file__).resolve().parents[2]
RAW_PATH = ROOT / "data" / "raw" / "laps.csv"
REF_DIR = ROOT / "data" / "reference"
PROCESSED_PATH = ROOT / "data" / "processed" / "dashboard_laps.parquet"   # dashboard cache; the notebook writes laps_clean.parquet
OUTPUT_DIR = ROOT / "outputs"

NS = 1_000_000_000.0
SESSION_RE = r"-(practice-\d|qualifying|sprint-qualifying|sprint-shootout|sprint|race|day-\d)$"
KEY = ["session_key", "driver_number", "lap"]
VALID_COMPOUNDS = ["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET", "UNKNOWN"]
DRY_COMPOUNDS = ["SOFT", "MEDIUM", "HARD"]
COMPETITIVE = ["Qualifying", "Sprint", "Race"]  # sessions with consistent deletion recording

RAW_SCHEMA = T.StructType([
    T.StructField("session_key", T.StringType()),
    T.StructField("driver_number", T.IntegerType()),
    T.StructField("abbreviation", T.StringType()),
    T.StructField("lap", T.IntegerType()),
    T.StructField("lap_time_ns", T.LongType()),
    T.StructField("s1_ns", T.LongType()),
    T.StructField("s2_ns", T.LongType()),
    T.StructField("s3_ns", T.LongType()),
    T.StructField("lap_start_ns", T.LongType()),
    T.StructField("lap_end_ns", T.LongType()),
    T.StructField("pit_in_ns", T.LongType()),
    T.StructField("pit_out_ns", T.LongType()),
    T.StructField("position", T.IntegerType()),
    T.StructField("speed_i1", T.DoubleType()),
    T.StructField("speed_i2", T.DoubleType()),
    T.StructField("speed_fl", T.DoubleType()),
    T.StructField("speed_st", T.DoubleType()),
    T.StructField("is_personal_best", T.BooleanType()),
    T.StructField("track_status", T.StringType()),
    T.StructField("deleted", T.BooleanType()),
    T.StructField("deleted_reason", T.StringType()),
    T.StructField("is_accurate", T.BooleanType()),
    T.StructField("fastf1_generated", T.BooleanType()),
    T.StructField("compound", T.StringType()),
])

TEAM_COLORS = {
    "Red Bull Racing": "#3671C6", "Ferrari": "#E8002D", "Mercedes": "#27F4D2",
    "McLaren": "#FF8000", "Aston Martin": "#229971", "Alpine": "#FF87BC",
    "Williams": "#64C4FF", "AlphaTauri": "#5E8FAA", "RB": "#6692FF",
    "Racing Bulls": "#6692FF", "Alfa Romeo": "#C92D4B", "Kick Sauber": "#52E252",
    "Audi": "#C7C3B8", "Haas F1 Team": "#8B8F94", "Cadillac": "#F2F2F2",
    "Reserve / Rookie": "#5A5A66",
}
COMPOUND_COLORS = {"SOFT": "#FF3333", "MEDIUM": "#FFD12E", "HARD": "#F0F0EC",
                   "INTERMEDIATE": "#39B54A", "WET": "#00AEEF", "UNKNOWN": "#777777"}


# --------------------------------------------------------------------------- #
# Spark session & IO
# --------------------------------------------------------------------------- #
def _default_driver_memory() -> str:
    """4g on a laptop; on a small Linux server (e.g. Streamlit Community Cloud) stay well inside
    the container's memory limit so the app is not killed."""
    limits = []
    for f in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            v = open(f).read().strip()
            if v.isdigit():
                limits.append(int(v))
        except OSError:
            pass
    try:
        limits.append(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
    except (ValueError, OSError, AttributeError):
        pass
    if not limits:
        return "4g"
    mb = int(min(limits) * 0.40 / 2**20)
    return "4g" if mb >= 4096 else f"{max(mb, 700)}m"


def get_spark(app_name: str = "F1-Lap-Intelligence", shuffle_partitions: int = 8) -> SparkSession:
    """Local SparkSession tuned for a ~0.3-1M row dataset on a laptop."""
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    spark = (
        SparkSession.builder.appName(app_name)
        .master(os.environ.get("SPARK_MASTER", "local[*]"))
        .config("spark.driver.memory", os.environ.get("SPARK_DRIVER_MEMORY", _default_driver_memory()))
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.adaptive.enabled", "true")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def load_raw(spark: SparkSession, path: Path | str = RAW_PATH) -> DataFrame:
    return spark.read.csv(str(path), header=True, schema=RAW_SCHEMA, mode="PERMISSIVE")


def load_reference(spark: SparkSession) -> tuple[DataFrame, DataFrame]:
    cal = (spark.read.csv(str(REF_DIR / "event_calendar.csv"), header=True, inferSchema=True)
           .withColumn("event_date", F.to_date("event_date")))
    teams = spark.read.csv(str(REF_DIR / "driver_teams.csv"), header=True, inferSchema=True)
    return cal, teams


# --------------------------------------------------------------------------- #
# Quality profiling
# --------------------------------------------------------------------------- #
def missing_report(df: DataFrame, cols: list[str] | None = None) -> DataFrame:
    """One row per column: missing count & percentage (single Spark job)."""
    cols = cols or df.columns
    total = df.count()
    agg = df.select([F.sum(F.col(c).isNull().cast("int")).alias(c) for c in cols]).collect()[0].asDict()
    spark = df.sparkSession
    rows = [(c, int(agg[c] or 0), round(100.0 * (agg[c] or 0) / total, 3)) for c in cols]
    return spark.createDataFrame(rows, "col_name string, missing long, missing_pct double").orderBy(F.desc("missing"))


def quality_summary(df: DataFrame) -> dict:
    """Missing / duplicate / invalid counts on the RAW frame."""
    total = df.count()
    exact_dupes = total - df.dropDuplicates().count()
    key_dupes = total - df.dropDuplicates(KEY).count()
    invalid = df.select(
        F.sum((F.col("lap") <= 0).cast("int")).alias("non_positive_lap_number"),
        F.sum((F.col("lap_time_ns") <= 0).cast("int")).alias("non_positive_lap_time"),
        F.sum((F.col("lap_time_ns") > 400 * NS).cast("int")).alias("lap_time_over_400s"),
        F.sum(((F.col("speed_fl") < 50) | (F.col("speed_st") < 50)).cast("int")).alias("speed_below_50kph"),
        F.sum((~F.upper("compound").isin(*VALID_COMPOUNDS) | F.col("compound").isNull()).cast("int")).alias("non_standard_compound"),
        F.sum((F.abs(F.col("lap_time_ns") - (F.col("s1_ns") + F.col("s2_ns") + F.col("s3_ns"))) > 0.5 * NS).cast("int")).alias("sector_sum_mismatch_gt_0_5s"),
    ).collect()[0].asDict()
    return {"rows": total, "exact_duplicates": exact_dupes, "business_key_duplicates": key_dupes,
            **{k: int(v or 0) for k, v in invalid.items()}}


# --------------------------------------------------------------------------- #
# Cleaning
# --------------------------------------------------------------------------- #
def standardise(df: DataFrame) -> DataFrame:
    """Parse the composite key, normalise categories, convert ns -> s."""
    c = F.upper(F.trim(F.col("compound")))
    compound = (F.when(c.isin("SOFT", "TEST_SOFT", "SUPERSOFT", "HYPERSOFT", "ULTRASOFT"), "SOFT")
                 .when(c == "MEDIUM", "MEDIUM").when(c == "HARD", "HARD")
                 .when(c == "INTERMEDIATE", "INTERMEDIATE").when(c == "WET", "WET")
                 .otherwise("UNKNOWN"))
    ts = F.coalesce(F.trim(F.col("track_status")), F.lit("1"))
    out = (
        df.withColumn("session_key", F.lower(F.trim("session_key")))
        .withColumn("abbreviation", F.upper(F.trim("abbreviation")))
        .withColumn("season", F.substring("session_key", 1, 4).cast("int"))
        .withColumn("session_type", F.regexp_extract("session_key", SESSION_RE, 1))
        .withColumn("event", F.expr("substring(session_key, 6, length(session_key) - 6 - length(session_type))"))
        .withColumn("compound_raw", F.col("compound"))
        .withColumn("compound", compound)
        .withColumn("track_status", ts)
        .withColumn("deleted_reason", F.upper(F.trim("deleted_reason")))
    )
    for c_ in ["lap_time", "s1", "s2", "s3", "lap_start", "lap_end", "pit_in", "pit_out"]:
        out = out.withColumn(f"{c_}_s", F.round(F.col(f"{c_}_ns") / NS, 3))
    is_test = F.col("event").startswith("pre-season")
    st = F.col("session_type")
    out = (
        out.withColumn("session_group",
                       F.when(is_test, "Testing")
                       .when(st.isin("qualifying", "sprint-qualifying", "sprint-shootout"), "Qualifying")
                       .when(st == "sprint", "Sprint").when(st == "race", "Race").otherwise("Practice"))
        .withColumn("session_name",
                    F.when(is_test, F.concat(F.lit("Test Day "), F.regexp_extract(st, r"(\d)$", 1)))
                    .when(st == "practice-1", "FP1").when(st == "practice-2", "FP2").when(st == "practice-3", "FP3")
                    .when(st == "qualifying", "Qualifying").when(st == "sprint-qualifying", "Sprint Qualifying")
                    .when(st == "sprint-shootout", "Sprint Shootout").when(st == "sprint", "Sprint")
                    .otherwise("Race"))
    )
    return out


def deduplicate(df: DataFrame) -> tuple[DataFrame, dict]:
    """
    1) exact duplicates -> drop
    2) lap <= 0 -> drop. These are FastF1 garage / installation records without a lap
       number; they cannot be placed in a stint and are not competitive laps.
    3) business-key duplicates (session, driver, lap) -> keep the most complete record.
    """
    n0 = df.count()
    d1 = df.dropDuplicates()
    n1 = d1.count()
    d2 = d1.filter(F.col("lap") > 0)
    n2 = d2.count()
    info = sum(F.col(c).isNotNull().cast("int") for c in
               ["lap_time_ns", "s1_ns", "s2_ns", "s3_ns", "speed_i1", "speed_i2", "speed_fl", "speed_st", "compound_raw"])
    w = Window.partitionBy(*KEY).orderBy(info.desc(), F.col("lap_end_ns").desc_nulls_last())
    d3 = d2.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")
    n3 = d3.count()
    return d3, {"rows_in": n0, "exact_duplicates_removed": n0 - n1,
                "non_positive_lap_rows_removed": n1 - n2, "key_duplicates_removed": n2 - n3, "rows_out": n3}


def treat_missing(df: DataFrame) -> tuple[DataFrame, dict]:
    """
    lap_time_s      : rebuilt from s1+s2+s3 when all sectors exist (exact identity in
                      timing data); otherwise left NULL (in/out laps, aborted laps — no
                      honest value exists) and excluded from pace metrics.
    compound        : NULL already mapped to 'UNKNOWN' in standardise().
    position        : structurally missing outside Race/Sprint -> kept NULL (not imputable).
    pit_in/pit_out  : structural (only set on pit laps) -> converted to boolean flags.
    deleted_reason  : NULL means "not deleted" -> 'NONE'.
    speeds          : sensor gaps, left NULL (imputing a speed would invent telemetry).
    """
    rebuildable = (F.col("lap_time_s").isNull() & F.col("s1_s").isNotNull()
                   & F.col("s2_s").isNotNull() & F.col("s3_s").isNotNull())
    n_rebuild = df.filter(rebuildable).count()
    out = (df.withColumn("lap_time_imputed", rebuildable)
             .withColumn("lap_time_s", F.when(rebuildable, F.round(F.col("s1_s") + F.col("s2_s") + F.col("s3_s"), 3))
                         .otherwise(F.col("lap_time_s")))
             .withColumn("deleted_reason", F.coalesce("deleted_reason", F.lit("NONE")))
             .withColumn("is_pit_in_lap", F.col("pit_in_s").isNotNull())
             .withColumn("is_pit_out_lap", F.col("pit_out_s").isNotNull())
             .withColumn("deleted", F.coalesce("deleted", F.lit(False)))
             .withColumn("is_accurate", F.coalesce("is_accurate", F.lit(False))))
    return out, {"lap_time_rebuilt_from_sectors": n_rebuild}


# --------------------------------------------------------------------------- #
# Features & enrichment
# --------------------------------------------------------------------------- #
def engineer_features(df: DataFrame) -> DataFrame:
    w_drv = Window.partitionBy("session_key", "driver_number").orderBy("lap")
    w_drv_all = Window.partitionBy("session_key", "driver_number")
    w_sess = Window.partitionBy("session_key")
    ts = F.col("track_status")
    out = (
        df.withColumn("track_condition",
                      F.when(ts.contains("5"), "Red Flag").when(ts.contains("4"), "Safety Car")
                      .when(ts.contains("6") | ts.contains("7"), "VSC").when(ts.contains("2"), "Yellow")
                      .otherwise("Green"))
        .withColumn("is_pit_lap", F.col("is_pit_in_lap") | F.col("is_pit_out_lap"))
        .withColumn("deletion_type",
                    F.when(~F.col("deleted"), "None")
                    .when(F.col("deleted_reason").contains("TRACK LIMITS"), "Track limits").otherwise("Other"))
        # stint & tyre age (first out-lap of a session does not start a new stint)
        .withColumn("_first_lap", F.min("lap").over(w_drv_all))
        .withColumn("_new_stint", (F.col("is_pit_out_lap") & (F.col("lap") > F.col("_first_lap"))).cast("int"))
        .withColumn("stint", 1 + F.sum("_new_stint").over(w_drv.rowsBetween(Window.unboundedPreceding, 0)))
        .withColumn("stint_lap", F.row_number().over(
            Window.partitionBy("session_key", "driver_number", "stint").orderBy("lap")))
        # lap-to-lap evolution
        .withColumn("lap_delta_s", F.round(F.col("lap_time_s") - F.lag("lap_time_s").over(w_drv), 3))
        # pit-lane time: pit entry on lap N -> pit exit stamped on lap N+1 (races only)
        .withColumn("_next_pit_out", F.lead("pit_out_s").over(w_drv))
        .withColumn("pit_lane_s", F.when(
            F.col("session_group").isin("Race", "Sprint") & F.col("is_pit_in_lap"),
            F.round(F.col("_next_pit_out") - F.col("pit_in_s"), 3)))
        .withColumn("pit_lane_s", F.when(F.col("pit_lane_s").between(10, 60), F.col("pit_lane_s")))
        # speed & pace
        .withColumn("top_speed_kph", F.greatest("speed_i1", "speed_i2", "speed_fl", "speed_st"))
        .withColumn("session_best_s", F.min(F.when(~F.col("deleted"), F.col("lap_time_s"))).over(w_sess))
        .withColumn("pace_gap_pct", F.round((F.col("lap_time_s") / F.col("session_best_s") - 1) * 100, 3))
        .withColumn("s1_share", F.round(F.col("s1_s") / F.col("lap_time_s"), 4))
        .withColumn("s3_share", F.round(F.col("s3_s") / F.col("lap_time_s"), 4))
        .drop("_first_lap", "_new_stint", "_next_pit_out")
    )
    return out


def enrich(df: DataFrame, cal: DataFrame, teams: DataFrame) -> DataFrame:
    """Calendar join gives the datetime column; team join is round-aware (mid-season swaps)."""
    sprint_weekend = F.max(F.col("session_group").isin("Sprint").cast("int")).over(
        Window.partitionBy("season", "event")) == 1
    st = F.col("session_type")
    offset = (F.when(F.col("session_group") == "Testing",
                     F.regexp_extract(st, r"(\d)$", 1).cast("int") - 1)
              .when(st.isin("practice-1", "practice-2", "sprint-qualifying"), -2)
              .when(st.isin("practice-3", "sprint", "sprint-shootout"), -1)
              .when((st == "qualifying") & (F.col("season") == 2023) & F.col("is_sprint_weekend"), -2)
              .when(st == "qualifying", -1)
              .otherwise(0))
    out = (df.join(F.broadcast(cal), on=["season", "event"], how="left")
             .withColumn("is_sprint_weekend", sprint_weekend)
             .withColumn("day_offset", offset)
             .withColumn("session_date", F.expr("date_add(event_date, day_offset)"))
             .withColumn("session_ts", F.to_timestamp("session_date"))
             .withColumn("year_month", F.date_format("session_date", "yyyy-MM")))
    t = teams.withColumnRenamed("driver", "abbreviation").withColumnRenamed("season", "t_season")
    cond = ((out["season"] == t["t_season"]) & (out["abbreviation"] == t["abbreviation"])
            & (out["round"] >= t["from_round"]) & (out["round"] <= t["to_round"]))
    out = (out.join(F.broadcast(t), cond, "left")
              .drop(t["abbreviation"]).drop("t_season", "from_round", "to_round")
              .withColumn("team", F.coalesce("team", F.lit("Reserve / Rookie"))))
    return out


# --------------------------------------------------------------------------- #
# Outliers (IQR) — report + justified treatment, never blind removal
# --------------------------------------------------------------------------- #
def iqr_report(df: DataFrame, cols: list[str], k: float = 1.5, rel_err: float = 0.0005) -> list[dict]:
    rows = []
    for c in cols:
        base = df.filter(F.col(c).isNotNull())
        n = base.count()
        q1, q3 = base.approxQuantile(c, [0.25, 0.75], rel_err)
        iqr = q3 - q1
        lo, hi = q1 - k * iqr, q3 + k * iqr
        cnt = base.select(F.sum((F.col(c) < lo).cast("int")).alias("low"),
                          F.sum((F.col(c) > hi).cast("int")).alias("high")).collect()[0]
        low, high = int(cnt["low"] or 0), int(cnt["high"] or 0)
        rows.append({"column": c, "n": n, "Q1": round(q1, 3), "Q3": round(q3, 3), "IQR": round(iqr, 3),
                     "lower": round(lo, 3), "upper": round(hi, 3), "n_low": low, "n_high": high,
                     "n_outliers": low + high, "pct_outliers": round(100 * (low + high) / max(n, 1), 3)})
    return rows


def apply_outlier_treatment(df: DataFrame, bounds: dict[str, tuple[float, float]]) -> DataFrame:
    """
    pace_gap_pct / lap_time_s : high values are REAL laps (cool-down, traffic, SC, rain);
        they are FLAGGED (is_pace_outlier) and excluded from pace KPIs — rows are kept.
    speed_st / speed_fl : extreme low readings come from pit/aborted laps or sensor
        drop-outs. Raw values are kept; winsorised copies (*_w) clipped to the IQR fences
        are used for averages so a single glitch cannot drag a team mean.
    """
    lo_p, hi_p = bounds["pace_gap_pct"]
    out = df.withColumn("is_pace_outlier", F.coalesce(F.col("pace_gap_pct") > hi_p, F.lit(False)))
    for c in ["speed_st", "speed_fl"]:
        lo, hi = bounds[c]
        out = out.withColumn(f"{c}_w", F.when(F.col(c).isNull(), None)
                             .otherwise(F.least(F.greatest(F.col(c), F.lit(lo)), F.lit(hi))))
    out = out.withColumn(
        "is_clean_lap",
        F.col("lap_time_s").isNotNull() & ~F.col("is_pit_lap") & (F.col("track_condition") == "Green")
        & ~F.col("deleted") & ~F.col("is_pace_outlier") & (F.col("session_group") != "Testing"))
    out = out.withColumn("is_clean_lap", F.coalesce("is_clean_lap", F.lit(False)))
    return out


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def validate(df: DataFrame) -> list[dict]:
    checks = []
    def add(name, ok, detail):
        checks.append({"check": name, "passed": bool(ok), "detail": str(detail)})

    dtypes = dict(df.dtypes)
    expected = {"season": "int", "lap": "int", "lap_time_s": "double", "session_date": "date",
                "is_clean_lap": "boolean", "pace_gap_pct": "double", "team": "string"}
    bad = {k: dtypes.get(k) for k, v in expected.items() if dtypes.get(k) != v}
    add("types", not bad, bad or "all expected types")

    nulls = df.select([F.sum(F.col(c).isNull().cast("int")).alias(c) for c in
                       ["session_key", "driver_number", "abbreviation", "lap", "season", "session_group",
                        "compound", "team", "session_date"]]).collect()[0].asDict()
    add("no nulls in key/categorical columns", all(v == 0 for v in nulls.values()), nulls)

    r = df.select(
        F.sum((F.col("lap") <= 0).cast("int")).alias("lap_le_0"),
        F.sum((F.col("lap_time_s") <= 0).cast("int")).alias("lap_time_le_0"),
        F.sum((F.col("is_clean_lap") & ((F.col("lap_time_s") < 55) | (F.col("lap_time_s") > 200))).cast("int")).alias("clean_lap_out_of_55_200s"),
        F.sum((F.col("speed_st_w") > 380).cast("int")).alias("speed_over_380"),
        F.sum(((F.col("pace_gap_pct") < 0) & ~F.col("deleted")).cast("int")).alias("negative_pace_gap_valid_laps"),
    ).collect()[0].asDict()
    add("ranges", all((v or 0) == 0 for v in r.values()), r)

    dup = df.count() - df.dropDuplicates(KEY).count()
    add("no business-key duplicates", dup == 0, f"{dup} duplicates")

    fmt = df.select(
        F.sum((~F.col("abbreviation").rlike("^[A-Z]{3}$")).cast("int")).alias("bad_abbreviation"),
        F.sum((~F.col("compound").isin(*VALID_COMPOUNDS)).cast("int")).alias("bad_compound"),
        F.sum((F.col("session_type") == "").cast("int")).alias("unparsed_session_type"),
    ).collect()[0].asDict()
    add("formats", all((v or 0) == 0 for v in fmt.values()), fmt)
    return checks


# --------------------------------------------------------------------------- #
# One-call build (used by the dashboard / clustering if parquet is missing)
# --------------------------------------------------------------------------- #
OUTLIER_COLS = ["lap_time_s", "pace_gap_pct", "speed_st", "speed_fl"]


def build_clean(spark: SparkSession, write: bool = True) -> tuple[DataFrame, dict]:
    raw = load_raw(spark)
    cal, teams = load_reference(spark)
    std = standardise(raw)
    dd, dup_info = deduplicate(std)
    mm, miss_info = treat_missing(dd)
    feat = engineer_features(mm)
    enr = enrich(feat, cal, teams)
    iqr = iqr_report(enr, OUTLIER_COLS)
    bounds = {r["column"]: (r["lower"], r["upper"]) for r in iqr}
    clean = apply_outlier_treatment(enr, bounds)
    if write:
        save_clean(clean)
    return clean, {"dedup": dup_info, "missing": miss_info, "iqr": iqr}


def save_clean(clean: DataFrame) -> bool:
    """Write Parquet partitioned by season.

    Returns True when Spark itself wrote the files (so ``spark.read.parquet`` can read them back).
    On Windows without winutils.exe / hadoop.dll Spark cannot touch local Parquet at all; the same
    partitioned Parquet is then written with pyarrow as a cache that ``load_clean`` reads, and the
    function returns False so callers keep using the in-memory DataFrame."""
    try:
        PROCESSED_PATH.parent.mkdir(parents=True, exist_ok=True)
        clean.repartition("season").write.mode("overwrite").partitionBy("season").parquet(str(PROCESSED_PATH))
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[f1lab] Spark Parquet write unavailable ({type(exc).__name__}); writing the cache with pyarrow instead.")
    try:
        _save_clean_arrow(clean)
        print(f"[f1lab] cleaned data cached with pyarrow at {PROCESSED_PATH}")
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(PROCESSED_PATH, ignore_errors=True)
        print(f"[f1lab] pyarrow cache skipped ({type(exc).__name__}: {exc}); using the in-memory DataFrame.")
    return False


def _save_clean_arrow(clean: DataFrame) -> None:
    """Hadoop-free Parquet writer (same layout: one folder per season, plus a _SUCCESS marker)."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = clean.toArrow() if hasattr(clean, "toArrow") else pa.Table.from_pandas(clean.toPandas(), preserve_index=False)
    shutil.rmtree(PROCESSED_PATH, ignore_errors=True)  # also clears a half-written Spark attempt
    PROCESSED_PATH.mkdir(parents=True)
    pq.write_to_dataset(table, str(PROCESSED_PATH), partition_cols=["season"],
                        coerce_timestamps="us", allow_truncated_timestamps=True)
    (PROCESSED_PATH / "_SUCCESS").touch()


def _read_clean(spark: SparkSession) -> DataFrame:
    """Read the cleaned Parquet with Spark; without the Windows Hadoop libraries read it with pyarrow
    and hand the Arrow table to Spark (the result is a normal Spark DataFrame)."""
    try:
        return spark.read.parquet(str(PROCESSED_PATH))
    except Exception as exc:  # noqa: BLE001
        print(f"[f1lab] Spark Parquet read unavailable ({type(exc).__name__}); loading the cache via pyarrow.")
    import pandas as pd
    import pyarrow.parquet as pq

    table = pq.read_table(str(PROCESSED_PATH))
    spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "true")
    try:
        sdf = spark.createDataFrame(table)
    except (TypeError, ValueError):  # Spark < 4 has no Arrow-table input
        pdf = table.to_pandas()
        # pandas 3 keeps text in Arrow-backed columns, which Spark 3.5's fast Arrow path cannot take
        txt = [c for c in pdf.columns if pd.api.types.is_string_dtype(pdf[c]) and pdf[c].dtype != object]
        pdf[txt] = pdf[txt].astype(object)
        sdf = spark.createDataFrame(pdf)
    # pandas stores missing numbers as NaN; Spark treats NaN as a real value (max(NaN) = NaN),
    # so turn every NaN back into a proper null
    floats = {f.name for f in sdf.schema.fields if isinstance(f.dataType, (T.DoubleType, T.FloatType))}
    return sdf.select([F.when(F.isnan(c), None).otherwise(F.col(c)).alias(c) if c in floats else F.col(c)
                       for c in sdf.columns])


def load_clean(spark: SparkSession) -> DataFrame:
    """Cleaned lap data: from Parquet if available, otherwise rebuilt from the raw CSV."""
    if (PROCESSED_PATH / "_SUCCESS").exists():
        try:
            return _read_clean(spark)
        except Exception as exc:  # noqa: BLE001 - corrupt / partial cache: rebuild below
            print(f"[f1lab] cached Parquet unreadable ({type(exc).__name__}); rebuilding from the raw CSV.")
            shutil.rmtree(PROCESSED_PATH, ignore_errors=True)
    clean, _ = build_clean(spark, write=True)
    if (PROCESSED_PATH / "_SUCCESS").exists():
        try:
            return _read_clean(spark)
        except Exception:  # noqa: BLE001
            pass
    return clean
