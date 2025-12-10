# ========================================================================
# ADVANCED ANALYST ENGINE + Q&A ENGINE - PRODUCTION READY
# ========================================================================

from flask import request, jsonify, Response
from flask_appbuilder.api import BaseApi, expose
from flask_appbuilder.security.decorators import has_access_api
import os, json, logging, pandas as pd, numpy as np, requests, re
from typing import List, Dict, Any, Optional

from superset import db
from superset.connectors.sqla.models import SqlaTable
from superset.daos.report import ReportScheduleDAO

from superset.models.dashboard import Dashboard
from superset.models.slice import Slice
from superset.utils.core import send_email_smtp
import json

logger = logging.getLogger(__name__)


class LLMApi(BaseApi):
    resource_name = "llm"

    # ===================================================================
    # ANALYZE CHARTS (INSIGHTS)
    # ===================================================================
    @expose("/analyze-charts", methods=["POST"])
    @has_access_api
    def analyze_charts(self):
        try:
            body = request.get_json()
            charts_data = body.get("charts", [])
            analysis_mode = body.get("analysisMode")  # "dashboard" | "chart" | None

            # logger.info("===== RAW REDUX CHART DATA START =====")
            # logger.info(json.dumps(charts_data, indent=2, default=str))
            # logger.info("===== RAW REDUX CHART DATA END =====")
            logger.info("===== FRONTEND PAYLOAD (CLEAN) =====")
            logger.info(json.dumps([
                {
                    "chartName": c.get("chartName"),
                    "vizType": c.get("rawVizType"),
                    "metrics": c.get("readableMetrics"),
                    "dimensions": c.get("dimensions"),
                    "summary": c.get("summary"),
                } for c in charts_data
            ], indent=2, default=str))
            logger.info("=====================================")
            logger.info(f"Requested analysis_mode: {analysis_mode}")

            if not charts_data:
                return jsonify({"error": "No chart data provided"}), 400

            processed = self._prepare_dashboard_analytics(charts_data, forced_mode=analysis_mode)

            logger.info("===== PROCESSED ANALYTICS SUMMARY =====")
            logger.info(json.dumps(processed, indent=2, default=str))
            logger.info("==========================================")

            system_prompt = self._build_system_prompt()
            user_prompt = self._build_user_prompt(processed)
            final_prompt = system_prompt + "\n" + user_prompt

            return Response(self._stream_ollama(final_prompt), mimetype="text/plain")

        except Exception as e:
            logger.error(f"analyze-charts failed: {e}", exc_info=True)
            return jsonify({"error": str(e)}), 500

    # ===================================================================
    # LOW-LEVEL CHART ANALYTICS (per chart) - used by both Insights + Q&A
    # ===================================================================
    def _prepare_chart_analytics(self, charts_data: List[Dict]) -> List[Dict]:
        """
        Per-chart analytics used both for:
        - Dashboard insights (wrapped by _prepare_dashboard_analytics)
        - Q&A (single chart context)
        """
        results: List[Dict[str, Any]] = []

        for chart in charts_data:
            name = chart.get("chartName", "Unknown Chart")
            viz_type = chart.get("rawVizType") or chart.get("viz_type") or "Unknown"
            metrics = chart.get("readableMetrics", chart.get("metrics", []))
            dims = chart.get("dimensions", [])
            summary_meta = chart.get("summary", {})

            df = pd.DataFrame(chart.get("visualizationData", []))

            # Identify time column & numeric columns
            date_col = next(
                (c for c in df.columns if any(x in str(c).lower() for x in ["timestamp", "date", "time", "ds"])),
                None,
            )
            numeric_cols = [
                c for c in df.select_dtypes(include=["number", "float", "int"]).columns
                if not any(x in str(c).lower() for x in ["timestamp", "date", "time", "ds"])
            ]

            date_range = None
            if date_col:
                try:
                    df[date_col] = pd.to_datetime(df[date_col], unit="ms", errors="coerce")
                except Exception:
                    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")

                df = df.sort_values(by=date_col)

                if not df[date_col].isna().all():
                    earliest = df[date_col].min()
                    latest = df[date_col].max()
                    if pd.notna(earliest) and pd.notna(latest):
                        date_range = {
                            "from": earliest.isoformat(),
                            "to": latest.isoformat(),
                        }

            # Trend, anomalies, seasonality
            trend: Dict[str, Any] = {}
            anomalies: List[Dict[str, Any]] = []
            seasonality: Optional[str] = None

            if date_col and len(df) > 5 and len(numeric_cols) > 0:
                metric_col = numeric_cols[0]

                try:
                    df["smooth"] = df[metric_col].rolling(window=3, min_periods=1).mean()
                    start_val = df["smooth"].iloc[0]
                    end_val = df["smooth"].iloc[-1]

                    if pd.isna(start_val) or pd.isna(end_val):
                        raise ValueError("NaN in smoothed series")

                    slope = (end_val - start_val) / max(abs(start_val), 1)

                    if slope > 0.25:
                        trend_strength, trend_direction = "strong", "increasing"
                    elif slope > 0.05:
                        trend_strength, trend_direction = "moderate", "increasing"
                    elif slope < -0.25:
                        trend_strength, trend_direction = "strong", "declining"
                    elif slope < -0.05:
                        trend_strength, trend_direction = "moderate", "declining"
                    else:
                        trend_strength, trend_direction = "weak", "stable"

                    trend = {
                        "strength": trend_strength,
                        "direction": trend_direction,
                        "start_value": float(start_val),
                        "end_value": float(end_val),
                        "relative_change": float(slope),
                    }

                    if df[metric_col].std() and df[metric_col].std() != 0:
                        z_scores = np.abs(
                            (df[metric_col] - df[metric_col].mean()) / df[metric_col].std()
                        )
                        anomaly_df = df[z_scores > 2][[date_col, metric_col]]
                        anomalies = anomaly_df.to_dict(orient="records")

                    max_idx = df["smooth"].idxmax()
                    if max_idx > len(df) * 0.66:
                        seasonality = "late_period_peak"
                    elif max_idx < len(df) * 0.33:
                        seasonality = "early_period_peak"
                    else:
                        seasonality = "mid_period_peak"

                except Exception as ex:
                    logger.warning(f"Trend calculation skipped: {ex}")
                    trend = {"note": "trend analysis unavailable"}

            # Category distributions (for dimensional charts)
            categories: Dict[str, Any] = {}
            if dims and len(numeric_cols) > 0:
                dim = dims[0]
                metric_col = numeric_cols[0]

                if dim in df.columns:
                    grouped = df.groupby(dim)[metric_col].sum().sort_values(ascending=False)
                    if len(grouped) > 0:
                        categories = {
                            "dimension": dim,
                            "top": grouped.head(5).to_dict(),
                            "bottom": grouped.tail(5).to_dict(),
                        }

            # Metric summaries
            metric_summaries: Dict[str, Any] = {}
            for col in numeric_cols:
                series = df[col].dropna()
                if series.empty:
                    continue

                first_val = series.iloc[0]
                last_val = series.iloc[-1]

                if isinstance(first_val, (int, float, np.number)) and isinstance(last_val, (int, float, np.number)):
                    metric_summaries[col] = {
                        "min": float(series.min()),
                        "max": float(series.max()),
                        "mean": float(series.mean()),
                        "first": float(first_val),
                        "last": float(last_val),
                    }
                else:
                    logger.warning(f"Skipping column {col} metric summary due to non-numeric type: {type(first_val)}")
                    continue

            # Make time-like columns readable in sample
            df_sample = df.copy()
            for c in df_sample.columns:
                if any(x in str(c).lower() for x in ["date", "time", "timestamp", "ds"]):
                    try:
                        df_sample[c] = pd.to_datetime(df_sample[c], errors="coerce")
                        if pd.api.types.is_datetime64_any_dtype(df_sample[c]):
                            df_sample[c] = df_sample[c].dt.strftime("%Y-%m-%d")
                    except Exception:
                        pass

            sample = {
                "head": df_sample.head(3).to_dict(orient="records"),
                "tail": df_sample.tail(3).to_dict(orient="records"),
            }

            results.append(
                {
                    "chartName": name,
                    "rawVizType": viz_type,
                    "metrics": metrics,
                    "dimensions": dims,
                    "trend": trend,
                    "anomalies": anomalies,
                    "seasonality": seasonality,
                    "categories": categories,
                    "metricSummaries": metric_summaries,
                    "sample": sample,
                    "rows": int(len(df)),
                    "daterange": date_range,
                    "summary": summary_meta,
                }
            )

        return results

    # ===================================================================
    # DASHBOARD-LEVEL ANALYTICS WRAPPER (for insights)
    # ===================================================================
    def _prepare_dashboard_analytics(
        self, charts_data: List[Dict[str, Any]], forced_mode: Optional[str] = None
    ) -> Dict[str, Any]:
        charts = self._prepare_chart_analytics(charts_data)
        chart_count = len(charts)

        # Default mode based on count if not forced
        if forced_mode in ("dashboard", "chart"):
            mode = forced_mode
        else:
            mode = "dashboard" if chart_count > 1 else "chart"

        chart_type_distribution: Dict[str, int] = {}
        trend_overview: Dict[str, int] = {
            "increasing": 0,
            "declining": 0,
            "stable": 0,
            "unknown": 0,
        }

        global_earliest = None
        global_latest = None

        for c in charts:
            viz_type = c.get("rawVizType", "Unknown")
            chart_type_distribution[viz_type] = chart_type_distribution.get(viz_type, 0) + 1

            direction = c.get("trend", {}).get("direction")
            if direction in trend_overview:
                trend_overview[direction] += 1
            else:
                trend_overview["unknown"] += 1

            dr = c.get("daterange")
            if dr and dr.get("from") and dr.get("to"):
                try:
                    start = pd.to_datetime(dr["from"])
                    end = pd.to_datetime(dr["to"])
                    if global_earliest is None or start < global_earliest:
                        global_earliest = start
                    if global_latest is None or end > global_latest:
                        global_latest = end
                except Exception:
                    pass

        dashboard_summary: Dict[str, Any] = {
            "mode": mode,
            "chart_count": chart_count,
            "chart_type_distribution": chart_type_distribution,
            "trend_overview": trend_overview,
        }

        if global_earliest is not None and global_latest is not None:
            dashboard_summary["time_coverage"] = {
                "from": global_earliest.isoformat(),
                "to": global_latest.isoformat(),
            }

        return {
            "mode": mode,
            "dashboard": dashboard_summary,
            "charts": charts,
        }

    # ===================================================================
    # SYSTEM PROMPT (INSIGHTS)
    # ===================================================================
    def _build_system_prompt(self) -> str:
        return """
You are a world-class executive data insights analyst.

Your job:
- Read structured analytics metadata (not raw SQL, not charts).
- Produce short, high-impact, business-focused insights.
- Use bullet points, but let the number of bullets be driven by how many real insights exist.
- Focus on the story: trends, shifts, dominant segments, anomalies, and implications.
- Avoid describing visuals or axes. Do not say "the chart shows". Just state the insight.
"""

    # ===================================================================
    # USER PROMPT (INSIGHTS)
    # ===================================================================
    def _build_user_prompt(self, processed: Dict[str, Any]) -> str:
        mode = processed.get("mode", "chart")

        if mode == "dashboard":
            instructions = """
You are summarizing an entire dashboard that contains multiple charts.

Write a concise executive-level set of bullet-point insights:
- Capture the overall story across all charts.
- Mention major trends, important segment differences, dominant contributors, and any notable anomalies.
- Highlight business risks or opportunities if they clearly emerge from the data.
- Do not mechanically describe each chart one by one; blend them into a unified narrative.
- Use bullets, but keep the total output reasonably short and focused.
"""
        else:
            instructions = """
You are summarizing a single chart in isolation.

Write bullet-point insights that explain:
- The main trend or pattern.
- Any significant increases, decreases, peaks, or troughs.
- Notable differences across categories or segments (if present).
- Any anomalies or unusual behaviors that stand out.
Use bullets and keep the answer focused and easy to scan.
"""

        return f"""
DATA FOR ANALYSIS (for you, not for the end user):
{json.dumps(processed, indent=2,default=str)}

Your task:
{instructions}

Return only the final bullet-point insights as plain text.
Do not add headings, disclaimers, or prefaces.
"""

    # ===================================================================
    # STREAM OLLAMA (ANALYZE CHARTS)
    # ===================================================================
    def _stream_ollama(self, prompt: str):
        host = os.getenv("OLLAMA_HOST", "http://host.docker.internal:11434")
        model = os.getenv("OLLAMA_SUMMARY_MODEL", "qwen2:1.5b")
        payload = {"model": model, "prompt": prompt, "stream": True}

        with requests.post(f"{host}/api/generate", json=payload, stream=True) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if line:
                    try:
                        yield json.loads(line).get("response", "")
                    except Exception:
                        yield line.decode("utf-8")

    # ===================================================================
    # OLLAMA SYNC CLIENT (Q&A)
    # ===================================================================
    def _call_ollama_sync(self, prompt: str, model_name: str, temperature: float = 0.1) -> str:
        host = os.getenv("OLLAMA_HOST", "http://host.docker.internal:11434")
        try:
            resp = requests.post(
                f"{host}/api/generate",
                json={
                    "model": model_name,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": temperature},
                },
                timeout=240,
            )
            resp.raise_for_status()
            return resp.json().get("response", "").strip()
        except Exception as e:
            logger.error(f"Ollama sync call error: {e}")
            raise

    # ===================================================================
    # DATASOURCE UTILS (Q&A)
    # ===================================================================
    def _get_datasource(self, datasource_id: int) -> SqlaTable:
        return db.session.query(SqlaTable).filter_by(id=datasource_id).first()

    def _get_physical_table_name(self, datasource: SqlaTable) -> str:
        """Return properly quoted identifier for physical database table"""
        db_engine = datasource.database

        if datasource.schema:
            schema_quoted = db_engine.quote_identifier(datasource.schema)
            table_quoted = db_engine.quote_identifier(datasource.table_name)
            return f"{schema_quoted}.{table_quoted}"

        return db_engine.quote_identifier(datasource.table_name)

    def _get_dataset_preview(self, datasource: SqlaTable, limit: int = 5) -> pd.DataFrame:
        try:
            table = self._get_physical_table_name(datasource)
            sql = f"SELECT * FROM {table} LIMIT {limit}"
            df = datasource.database.get_df(sql)
            logger.info("[Q&A] Preview head:\n%s", df.head(5).to_string())
            return df
        except Exception as e:
            logger.warning(f"Preview failed: {e}")
            return pd.DataFrame()

    def _get_column_types(self, datasource: SqlaTable) -> str:
        """
        Build a human-readable mapping of column -> type
        that we can pass to the LLM to avoid type mistakes.
        Example: "Global_Sales" -> FLOAT, "Genre" -> VARCHAR
        """
        result = {}
        for c in datasource.columns:
            result[c.column_name] = str(c.type)
        return ", ".join([f'"{name}" -> {col_type}' for name, col_type in result.items()])

    # ===================================================================
    # SQL GENERATION PROMPT (Q&A)
    # ===================================================================
    def _build_sql_prompt(self, question, table_name, columns, preview_df, column_types: str):
        preview = preview_df.to_string(index=False) if not preview_df.empty else "No preview available"

        return f"""
You are a SQL generator for PostgreSQL. Your ONLY job is to output a single valid SELECT query.

TABLE NAME (use EXACTLY as written, including quotes):
{table_name}

COLUMNS (use EXACT names, always wrapped in double quotes in SQL):
{", ".join([f'"{c}"' for c in columns])}

COLUMN TYPES:
{column_types}

SAMPLE ROWS:
{preview}

OUTPUT RULES:
- Return ONLY SQL code, wrapped between <SQL> and </SQL>
- The SQL MUST start with SELECT
- ALWAYS wrap column names in double quotes: "Column_Name"
- Use numeric literals (no quotes) for numeric columns (e.g. INTEGER, FLOAT)
- Use single-quoted strings for text columns (e.g. VARCHAR)
- Do NOT invent or rename any columns or tables
- Do NOT use JOIN, UPDATE, DELETE, INSERT, DROP
- If the user does not explicitly ask for a different limit, use LIMIT 100 at the end

USER QUESTION:
{question}

Reply in the following format ONLY:
<SQL>
SELECT ...
</SQL>
"""

    # ===================================================================
    # SQL CLEANING (Q&A)
    # ===================================================================
    def _clean_sql(self, raw_sql: str) -> str:
        """
        Take the raw LLM output and strip out explanations / markdown,
        keeping ONLY a single valid SQL statement starting with SELECT.
        """
        if not raw_sql:
            return ""

        m = re.search(r"<SQL>(.*)</SQL>", raw_sql, flags=re.IGNORECASE | re.DOTALL)
        if m:
            sql = m.group(1)
        else:
            sql = raw_sql

        sql = re.sub(r"```sql|```", "", sql)
        sql = sql.replace("\r", "\n")

        m_sel = re.search(r"\bSELECT\b", sql, flags=re.IGNORECASE)
        if not m_sel:
            return ""

        sql = sql[m_sel.start():]
        sql = sql.split(";")[0]
        sql = re.sub(r"\s+", " ", sql).strip()

        while sql and sql[-1] in ("'", '"'):
            sql = sql[:-1].rstrip()

        if not sql.upper().startswith("SELECT"):
            return ""

        return sql

    # ===================================================================
    # SQL GENERATION + OPTIONAL REPAIR (Q&A)
    # ===================================================================
    def _generate_sql_for_question(self, question: str, datasource: SqlaTable) -> Optional[str]:
        table_name = self._get_physical_table_name(datasource)
        df = self._get_dataset_preview(datasource)
        cols = [c.column_name for c in datasource.columns]
        column_types = self._get_column_types(datasource)

        sql_model = os.getenv("OLLAMA_SQL_MODEL", "qwen2.5-coder:3b")

        raw_sql = self._call_ollama_sync(
            self._build_sql_prompt(question, table_name, cols, df, column_types),
            model_name=sql_model,
            temperature=0,
        )
        logger.info(f"[Q&A] Raw SQL from LLM:\n{raw_sql}")

        sql = self._clean_sql(raw_sql)
        if not sql:
            logger.error("[Q&A] Could not extract a valid SQL statement from LLM response (first attempt)")
            return None

        if not re.search(r"\bLIMIT\b", sql, flags=re.IGNORECASE):
            sql = f"{sql} LIMIT 100"

        logger.info(f"[Q&A] Cleaned SQL (before test): {sql}")

        try:
            test_sql = f"SELECT * FROM ({sql}) AS sq LIMIT 1"
            datasource.database.get_df(test_sql)
        except Exception as e:
            err = str(e)
            logger.warning(f"[Q&A] First SQL execution failed, retrying with error context: {err}")

            repair_prompt = f"""
You previously generated this SQL:

<SQL_BAD>
{sql}
</SQL_BAD>

It produced the following PostgreSQL error:
<ERROR>
{err}
</ERROR>

Fix the SQL so that it becomes valid and works for the same table and columns.
Remember:
- Use the SAME table {table_name}
- Use ONLY the known columns
- Use correct quoting, types, and syntax
- Do NOT add explanations, ONLY SQL between <SQL> and </SQL>

Return ONLY:
<SQL>
SELECT ...
</SQL>
"""
            raw_sql_fixed = self._call_ollama_sync(
                repair_prompt,
                model_name=sql_model,
                temperature=0,
            )
            logger.info(f"[Q&A] Raw repaired SQL from LLM:\n{raw_sql_fixed}")
            sql_fixed = self._clean_sql(raw_sql_fixed)

            if sql_fixed:
                if not re.search(r"\bLIMIT\b", sql_fixed, flags=re.IGNORECASE):
                    sql_fixed = f"{sql_fixed} LIMIT 100"
                sql = sql_fixed
                logger.info(f"[Q&A] Final SQL after repair: {sql}")
            else:
                logger.error("[Q&A] Could not repair SQL, keeping original")

        return sql

    # ===================================================================
    # EXECUTE SQL (Q&A)
    # ===================================================================
    def _execute_sql_and_preview(self, datasource: SqlaTable, sql: str):
        df = datasource.database.get_df(sql)
        preview = df.head(20).to_string(index=False) if not df.empty else "0 rows"
        logger.info(f"[Q&A] SQL result preview:\n{preview}")
        return df, preview

    # ===================================================================
    # FINAL ANSWER GENERATION (Q&A)
    # ===================================================================
    def _build_answer_prompt(self, question, chart_context, sql, preview):
        chart = json.dumps(chart_context, indent=2) if chart_context else "No chart context"
        return f"""
You are a highly intelligent Data Analyst assistant. Your goal is to answer the user's question using the provided SQL results and Chart context.

INPUT CONTEXT:
- User Question: "{question}"
- SQL Result (The precise numbers):
{preview}
- Chart Context (The visual trends):
{chart}

INSTRUCTIONS:
1. Analyze the Question Type:
   - Case A: Statistical/Direct Question (e.g., "What is the top category?", "How many sales?", "What is the average?"):
     - Provide a direct, single-sentence answer.
     - Do NOT use bullet points.
     - Start immediately with the answer (e.g., "The top category is Electronics with 500 sales.").

   - Case B: Analytical/Deep Question (e.g., "Why is it dropping?", "Analyze the trend", "Compare X and Y"):
     - Provide a deep analysis in a few concise bullet points.
     - Connect the SQL numbers with the Chart Context trends.
     - Explain the behavior (volatility, dominance, shifts).

2. Strict Data Grounding:
   - Answer ONLY based on the provided SQL result and Chart Context.
   - If the answer is not in the data, state clearly: "The current chart data does not contain this information."

3. Tone:
   - Human, conversational, yet professional.
   - Clear and concise. No fluff.

GENERATE ANSWER:
"""

    @expose("/schedule", methods=["POST"])  
    @has_access_api  
    def schedule_ai_insights(self):  
        """Schedule AI insights for dashboard"""  
        try:  
            body = request.get_json()  
            dashboard_id = body.get("dashboardId")  
            schedule_time = body.get("scheduleTime")  
            email = body.get("email")  
            chart_ids = body.get("selectedCharts", [])  
            
            # Create report schedule  
            report_schedule = ReportScheduleDAO.create({  
                "name": f"AI Insights - Dashboard {dashboard_id}",  
                "report_type": "ai_insights",  
                "dashboard_id": dashboard_id,  
                "crontab": f"0 {schedule_time.split(':')[1]} {schedule_time.split(':')[0]} * *",  # Daily at specified time  
                "recipients": [{"type": "email", "target": email}],  
                "chart_ids": chart_ids,  
            })  
            
            return jsonify({"id": report_schedule.id})  
        except Exception as e:  
            logger.error(f"Failed to schedule AI insights: {e}")  
            return jsonify({"error": str(e)}), 500

    # ===================================================================
    # MAIN Q&A ENDPOINT (unchanged behavior)
    # ===================================================================
    @expose("/ask-chart-question", methods=["POST"])
    @has_access_api
    def ask_chart_question(self):
        try:
            body = request.get_json()
            question = (body.get("question") or "").strip()
            datasource_id = body.get("datasource_id")
            chart = body.get("chart")

            if not question:
                return jsonify({"error": "No question provided"}), 400
            if not datasource_id:
                return jsonify({"error": "No datasource_id provided"}), 400

            datasource = self._get_datasource(int(datasource_id))
            if not datasource:
                return jsonify({"error": "Dataset not found"}), 404

            sql = self._generate_sql_for_question(question, datasource)
            if not sql:
                return jsonify({"error": "Could not generate SQL"}), 500

            df, preview = self._execute_sql_and_preview(datasource, sql)

            chart_context_list = self._prepare_chart_analytics([chart]) if chart else []
            chart_context = chart_context_list[0] if chart_context_list else None

            final_prompt = self._build_answer_prompt(
                question,
                chart_context,
                sql,
                preview,
            )
            answer = self._call_ollama_sync(
                final_prompt,
                model_name=os.getenv("OLLAMA_SUMMARY_MODEL", "qwen2:1.5b"),
            )

            return jsonify({"answer": answer, "sql": sql, "preview": preview})

        except Exception as e:
            logger.error(f"ask_chart_question failed: {e}", exc_info=True)
            return jsonify({"error": str(e)}), 500
