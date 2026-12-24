"""Bronze: every version of every match document, exactly as collected."""

from contract import to_ddl
from pyspark import pipelines as dp
from pyspark.sql import functions as F

LANDING = spark.conf.get("landing_path")  # noqa: F821 (spark is provided by the pipeline)


@dp.table(comment="Match documents from the league collectors, one row per collected version.")
@dp.expect("fits the contract", "_rescued_data IS NULL")
@dp.expect_or_drop(
    "has a match id and fetch time", "match_id IS NOT NULL AND fetched_at IS NOT NULL"
)
def bronze_match_documents():
    return (
        spark.readStream.format("cloudFiles")  # noqa: F821
        .option("cloudFiles.format", "json")
        .option("rescuedDataColumn", "_rescued_data")
        .option("recursiveFileLookup", "true")
        .schema(to_ddl())
        .load(LANDING)
        .withColumns({"_file": F.col("_metadata.file_path"), "_ingested_at": F.current_timestamp()})
    )
