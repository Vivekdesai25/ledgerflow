"""One local session per run, no JVM artifact downloads at startup."""
import os
import sys
import tomllib
from pathlib import Path


def settings():
    return tomllib.loads(Path("config/processing.toml").read_text())


def start(root):
    from pyspark.sql import SparkSession

    config = settings()
    jars = sorted(Path(".runtime/jars").resolve().glob("*.jar"))
    if len(jars) != 2:
        raise RuntimeError("Run scripts/setup_spark.sh first")
    if Path(".runtime/java/bin/java").is_file():
        os.environ["JAVA_HOME"] = str(Path(".runtime/java").resolve())
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    os.environ["PYSPARK_PYTHON"] = sys.executable
    options = {
        "spark.ui.enabled": "false",
        "spark.ui.showConsoleProgress": "false",
        "spark.driver.memory": config["driver_memory"],
        "spark.driver.extraJavaOptions": "-XX:ActiveProcessorCount=2",
        "spark.sql.shuffle.partitions": config["shuffle_partitions"],
        "spark.default.parallelism": config["parallelism"],
        "spark.sql.session.timeZone": config["timezone"],
        "spark.sql.warehouse.dir": str(root / "warehouse"),
        "spark.databricks.delta.snapshotPartitions": 2,
        "spark.sql.extensions": "io.delta.sql.DeltaSparkSessionExtension",
        "spark.sql.catalog.spark_catalog": "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        "spark.jars": ",".join(map(str, jars)),
    }
    spark = (SparkSession.builder.master(config["master"]).appName("LedgerFlow M04")
             .config(map=options).getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark
