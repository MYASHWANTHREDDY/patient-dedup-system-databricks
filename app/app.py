"""Stage 6: steward review workbench.

A Databricks App (Streamlit) over the Stage 5 steward-decision data model
(mdm.gold.review_queue / mdm.gold.steward_decisions) -- the UI the CLI
(scripts/steward_decide.py) stood in for while this was being built. Same underlying
write: a SQL INSERT into gold.steward_decisions, executed against the app's bound SQL
warehouse via the Databricks SDK, not a new write path.

Auth: queries run as the app's service principal (the documented, simple path for a
Streamlit app's SQL warehouse access -- see 2-app-resources.md / 3-frameworks.md). The
steward's own identity for the audit trail (decided_by) comes from the user's forwarded
access token instead, via the identity-only scope every Databricks App gets by default
(iam.current-user:read) -- no extra user_api_scopes needed for that lookup alone.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import UTC, datetime

import pandas as pd
import streamlit as st
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config
from databricks.sdk.service.sql import StatementParameterListItem as Param
from databricks.sdk.service.sql import StatementState

st.set_page_config(page_title="MDM Steward Workbench", layout="wide")

CATALOG = os.environ.get("MDM_CATALOG", "mdm")
WAREHOUSE_ID = os.environ["DATABRICKS_WAREHOUSE_ID"]
VALID_DECISIONS = ("merge", "split", "defer")


@st.cache_resource
def get_sp_client() -> WorkspaceClient:
    return WorkspaceClient()


def get_current_steward() -> tuple[str, str | None]:
    """The logged-in steward's email, from their forwarded token -- not the app's service
    principal. auth_type="pat" is required: the app's own OAuth service-principal
    credentials (DATABRICKS_CLIENT_ID/SECRET) are already in the environment, and without
    forcing the auth method the SDK sees both that and this explicit token and refuses to
    guess, raising "more than one authorization method configured: oauth and pat" instead
    of resolving the identity (found via a real decision logged as "unknown" in use).
    Returns ('unknown', reason) instead of silently swallowing any other failure -- a
    decision logged as 'unknown' with no explanation in the moment is much harder to make
    sense of after the fact than a warning shown right when it happens."""
    user_token = st.context.headers.get("x-forwarded-access-token")
    if not user_token:
        return "unknown", (
            "No forwarded identity token on this request (expected for a local dev run "
            "outside the App proxy)."
        )
    try:
        w = WorkspaceClient(host=Config().host, token=user_token, auth_type="pat")
        return w.current_user.me().user_name, None
    except Exception as e:
        return "unknown", f"Could not verify your identity ({e})."


def _execute(statement: str, params: list[Param] | None = None):
    """Run a statement and block until it actually reaches a terminal state.

    execute_statement's own wait_timeout maxes out at 50s -- not long enough to cover a
    cold SQL warehouse spinning up from idle. Without this poll loop, a still-PENDING
    result silently looks like an empty result set (no manifest, no rows) instead of the
    "still starting up" it actually is, and a real failure looks the same way instead of
    raising. Both were happening: the Review queue tab's "No pending pairs" and the
    Pipeline metrics tab's KeyError on a missing "status" column were the same root cause.
    """
    client = get_sp_client()
    result = client.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID, statement=statement, parameters=params, wait_timeout="50s"
    )
    deadline = time.monotonic() + 240
    while result.status.state in (StatementState.PENDING, StatementState.RUNNING):
        if time.monotonic() > deadline:
            raise TimeoutError("Warehouse did not return a result within 4 minutes.")
        time.sleep(2)
        result = client.statement_execution.get_statement(result.statement_id)
    if result.status.state != StatementState.SUCCEEDED:
        raise RuntimeError(f"Query failed ({result.status.state}): {result.status.error}")
    return result


def run_query(statement: str, params: list[Param] | None = None) -> pd.DataFrame:
    result = _execute(statement, params)
    columns = [c.name for c in result.manifest.schema.columns] if result.manifest else []
    rows = result.result.data_array if result.result and result.result.data_array else []
    return pd.DataFrame(rows, columns=columns)


def run_statement(statement: str, params: list[Param] | None = None) -> None:
    _execute(statement, params)


def log_decision(
    record_key_a: str, record_key_b: str, score: float, decision: str, decided_by: str, reason: str
) -> None:
    run_statement(f"""
        CREATE TABLE IF NOT EXISTS {CATALOG}.gold.steward_decisions (
            decision_id STRING, record_key_a STRING, record_key_b STRING,
            score DOUBLE, decision STRING, decided_by STRING,
            decided_at TIMESTAMP, reason STRING
        )
    """)
    run_statement(
        f"""
            INSERT INTO {CATALOG}.gold.steward_decisions
            (decision_id, record_key_a, record_key_b, score, decision, decided_by,
             decided_at, reason)
            VALUES (:decision_id, :a, :b, :score, :decision, :by, :at, :reason)
        """,
        params=[
            Param(name="decision_id", value=str(uuid.uuid4())),
            Param(name="a", value=record_key_a),
            Param(name="b", value=record_key_b),
            Param(name="score", value=str(score), type="DOUBLE"),
            Param(name="decision", value=decision),
            Param(name="by", value=decided_by),
            Param(name="at", value=datetime.now(UTC).isoformat(), type="TIMESTAMP"),
            Param(name="reason", value=reason),
        ],
    )


steward, identity_warning = get_current_steward()

st.title("MDM Steward Workbench")
st.caption(f"Catalog: `{CATALOG}` -- logged in as `{steward}`")
if identity_warning:
    st.warning(identity_warning)

tab_review, tab_history, tab_metrics, tab_tuning = st.tabs(
    ["Review queue", "Decision history", "Pipeline metrics", "Threshold tuning"]
)

with tab_review:
    total_pending = int(
        run_query(
            f"SELECT count(*) AS n FROM {CATALOG}.gold.review_queue WHERE status = 'pending'"
        ).iloc[0]["n"]
    )
    queue = run_query(f"""
        SELECT record_key_a, record_key_b, score
        FROM {CATALOG}.gold.review_queue
        WHERE status = 'pending'
        ORDER BY score DESC
        LIMIT 200
    """)

    if queue.empty:
        st.info("No pending gray-zone pairs right now.")
    else:
        queue["score"] = queue["score"].astype(float)
        # total_pending, not len(queue) -- the query above is capped at 200 rows for the
        # dropdown, so len(queue) silently reads as "200" once there are more than 200
        # pending pairs, understating the real total (found via a real click-through: the
        # dropdown showed 200 while this tab's own total is 476).
        shown_note = (
            f" (showing top {len(queue)} by score)" if total_pending > len(queue) else ""
        )
        st.write(f"{total_pending} pending pair(s) total{shown_note}.")

        options = [
            f"{row.record_key_a}  <->  {row.record_key_b}   (score {row.score:.4f})"
            for row in queue.itertuples()
        ]
        choice_idx = st.selectbox(
            "Pick a pair to review", range(len(options)), format_func=lambda i: options[i]
        )
        chosen = queue.iloc[choice_idx]
        record_key_a, record_key_b, score = (
            chosen["record_key_a"],
            chosen["record_key_b"],
            float(chosen["score"]),
        )

        records = run_query(
            f"""
                SELECT record_key, source_vendor, source_record_id, first_name, last_name,
                       dob, gender, right(ssn, 4) AS ssn_last4
                FROM {CATALOG}.silver.patient_normalized
                WHERE record_key IN (:a, :b)
            """,
            params=[Param(name="a", value=record_key_a), Param(name="b", value=record_key_b)],
        )
        records = records.set_index("record_key")

        col_a, col_b = st.columns(2)
        for col, key in ((col_a, record_key_a), (col_b, record_key_b)):
            with col:
                st.subheader(key)
                if key in records.index:
                    st.table(records.loc[[key]].T)
                else:
                    st.warning("Record not found in silver.patient_normalized.")

        st.metric("Fellegi-Sunter score", f"{score:.4f}")

        with st.form("decision_form"):
            decision = st.radio("Decision", VALID_DECISIONS, horizontal=True)
            reason = st.text_area("Reason", placeholder="Why this call -- what you compared")
            submitted = st.form_submit_button("Submit decision")
            if submitted:
                if not reason.strip():
                    st.error("A reason is required.")
                else:
                    log_decision(record_key_a, record_key_b, score, decision, steward, reason)
                    st.success(f"Logged: {decision} on ({record_key_a}, {record_key_b}).")
                    st.rerun()

with tab_history:
    history = run_query(f"""
        SELECT decided_at, decision, decided_by, score, record_key_a, record_key_b, reason
        FROM {CATALOG}.gold.steward_decisions
        ORDER BY decided_at DESC
        LIMIT 100
    """)
    if history.empty:
        st.info("No decisions logged yet.")
    else:
        history["decided_at"] = pd.to_datetime(history["decided_at"]).dt.strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        )
        history = history.rename(
            columns={
                "decided_at": "Decided At",
                "decision": "Decision",
                "decided_by": "Decided By",
                "score": "Score",
                "record_key_a": "Record A",
                "record_key_b": "Record B",
                "reason": "Reason",
            }
        )
        st.dataframe(history, use_container_width=True)

with tab_metrics:
    col1, col2, col3 = st.columns(3)

    status_counts = run_query(f"""
        SELECT status, count(*) AS n FROM {CATALOG}.gold.review_queue GROUP BY status
    """)
    pending = int(status_counts.loc[status_counts["status"] == "pending", "n"].sum() or 0)
    col1.metric("Pending review pairs", pending)

    metrics = run_query(f"""
        SELECT precision, recall, f1, num_golden_records
        FROM {CATALOG}.gold.evaluation_metrics
        ORDER BY run_id DESC LIMIT 1
    """)
    if not metrics.empty:
        row = metrics.iloc[0]
        col2.metric(
            "Precision / Recall", f"{float(row['precision']):.4f} / {float(row['recall']):.4f}"
        )
        col3.metric("Golden records", f"{int(float(row['num_golden_records']))}")

    st.subheader("Review queue by status")
    st.dataframe(status_counts, use_container_width=True)

    st.subheader("Threshold recommendation history (Stage 5b)")
    recs = run_query(f"""
        SELECT recommended_at, num_decisions, num_merge, num_split,
               current_upper, current_lower, recommended_upper, recommended_lower
        FROM {CATALOG}.gold.threshold_recommendations
        ORDER BY recommended_at DESC LIMIT 20
    """)
    st.dataframe(recs, use_container_width=True)


def log_threshold_approval(recommendation_id: str, decision: str, decided_by: str, note: str):
    run_statement(f"""
        CREATE TABLE IF NOT EXISTS {CATALOG}.gold.threshold_approvals (
            approval_id STRING, recommendation_id STRING, decision STRING,
            decided_by STRING, decided_at TIMESTAMP, note STRING
        )
    """)
    run_statement(
        f"""
            INSERT INTO {CATALOG}.gold.threshold_approvals
            (approval_id, recommendation_id, decision, decided_by, decided_at, note)
            VALUES (:id, :rec, :decision, :by, :at, :note)
        """,
        params=[
            Param(name="id", value=str(uuid.uuid4())),
            Param(name="rec", value=recommendation_id),
            Param(name="decision", value=decision),
            Param(name="by", value=decided_by),
            Param(name="at", value=datetime.now(UTC).isoformat(), type="TIMESTAMP"),
            Param(name="note", value=note),
        ],
    )


with tab_tuning:
    st.write(
        "Proposed thresholds from accumulated steward decisions. Approving here records the "
        "decision for audit; it does not change the deployed thresholds. After approval, "
        "run `python scripts/apply_approved_thresholds.py` and redeploy the bundle."
    )
    latest = run_query(f"""
        SELECT recommendation_id, recommended_at, num_decisions, current_upper, current_lower,
               recommended_upper, recommended_lower, impact_json
        FROM {CATALOG}.gold.threshold_recommendations
        WHERE recommended_upper IS NOT NULL
        ORDER BY recommended_at DESC LIMIT 1
    """)
    if latest.empty:
        st.info(
            "No numeric recommendation yet. It needs at least 20 human decisions with both "
            "a merge and a split."
        )
    else:
        rec = latest.iloc[0]
        c1, c2 = st.columns(2)
        c1.metric(
            "Current upper / lower",
            f"{float(rec['current_upper']):.4f} / {float(rec['current_lower']):.4f}",
        )
        c2.metric(
            "Recommended upper / lower",
            f"{float(rec['recommended_upper']):.4f} / {float(rec['recommended_lower']):.4f}",
        )
        if rec["impact_json"]:
            data = json.loads(rec["impact_json"])
            table = pd.DataFrame(
                {
                    label: {
                        "Auto-match": d["auto_match"],
                        "Review": d["review"],
                        "Non-match": d["non_match"],
                        "False merges": d["false_merges"],
                        "Missed matches": d["missed_matches"],
                    }
                    for label, d in (
                        ("Current", data["current"]),
                        ("Recommended", data["recommended"]),
                    )
                }
            )
            st.caption(
                f"Where the {int(float(rec['num_decisions']))} steward-labeled pairs would land."
            )
            st.table(table)
        with st.form("threshold_approval_form"):
            verdict = st.radio("Decision", ("approve", "reject"), horizontal=True)
            note = st.text_area("Note", placeholder="Why approve or reject")
            if st.form_submit_button("Record decision"):
                if not note.strip():
                    st.error("A note is required.")
                else:
                    log_threshold_approval(rec["recommendation_id"], verdict, steward, note)
                    st.success(f"Recorded: {verdict}.")
