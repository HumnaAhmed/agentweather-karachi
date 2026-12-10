import pandas as pd

from agentweather.sources._common import TIME_COLUMN


def quality_report(before: pd.DataFrame, after: pd.DataFrame) -> str:
    if TIME_COLUMN not in before.columns or TIME_COLUMN not in after.columns:
        raise ValueError(f"Both frames must contain {TIME_COLUMN!r}.")

    before_times = pd.to_datetime(before[TIME_COLUMN], utc=True, errors="coerce")
    after_times = pd.to_datetime(after[TIME_COLUMN], utc=True, errors="coerce")
    if before_times.isna().any() or after_times.isna().any():
        raise ValueError("Frames contain invalid timestamps.")
    if not before_times.reset_index(drop=True).equals(
        after_times.reset_index(drop=True)
    ):
        raise ValueError("Frames must have identical aligned timestamps.")

    columns = [
        column
        for column in before.columns
        if column != TIME_COLUMN and not column.endswith("_imputed")
    ]
    columns.extend(
        column
        for column in after.columns
        if column != TIME_COLUMN
        and not column.endswith("_imputed")
        and column not in columns
    )

    lines = [
        "# Data quality report",
        "",
        f"- Rows before imputation: {len(before)}.",
        f"- Rows after imputation: {len(after)}.",
        f"- UTC date range: {after_times.min().isoformat()} to "
        f"{after_times.max().isoformat()}.",
    ]
    value_columns = [
        column
        for column in after.columns
        if column != TIME_COLUMN and not column.endswith("_imputed")
    ]
    remaining_rows = int(after[value_columns].isna().any(axis=1).sum())
    lines.extend(
        [
            f"- Rows with at least one remaining missing value: {remaining_rows}.",
            "",
            "| Column | Missing before | Missing after | Imputed values |",
            "|---|---:|---:|---:|",
        ]
    )
    for column in columns:
        before_share = (
            f"{before[column].isna().mean():.2%}" if column in before else "N/A"
        )
        after_share = f"{after[column].isna().mean():.2%}" if column in after else "N/A"
        flag_column = f"{column}_imputed"
        imputed_count = (
            int(after[flag_column].fillna(False).astype(bool).sum())
            if flag_column in after
            else 0
        )
        lines.append(
            f"| `{column}` | {before_share} | {after_share} | {imputed_count} |"
        )

    report = "\n".join(lines) + "\n"
    print(report)
    return report
