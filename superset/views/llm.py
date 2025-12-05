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

logger = logging.getLogger(__name__)


class LLMApi(BaseApi):
    resource_name = "llm"

    # ===================================================================
    # ANALYZE CHARTS
    # ===================================================================
    @expose("/analyze-charts", methods=["POST"])
    @has_access_api
    def analyze_charts(self):
        try:
            body = request.get_json()
            charts_data = body.get("charts", [])

            logger.info("===== RAW REDUX CHART DATA START =====")
            logger.info(json.dumps(charts_data, indent=2, default=str))
            logger.info("===== RAW REDUX CHART DATA END =====")

            if not charts_data:
                return jsonify({"error": "No chart data provided"}), 400

            processed = self._prepare_chart_analytics(charts_data)

            logger.info("===== PROCESSED ANALYTICS SUMMARY =====")
            logger.info(json.dumps(processed, indent=2, default=str))

            system_prompt = self._build_system_prompt()
            user_prompt = self._build_user_prompt(processed)
            final_prompt = system_prompt + "\n" + user_prompt

            return Response(self._stream_ollama(final_prompt), mimetype="text/plain")

        except Exception as e:
            logger.error(f"analyze-charts failed: {e}", exc_info=True)
            return jsonify({"error": str(e)}), 500

    # ===================================================================
    # ANALYTICS ENGINE (Flexible + Safe)
    # ===================================================================
    def _prepare_chart_analytics(self, charts_data: List[Dict]) -> List[Dict]:
        results = []

        for chart in charts_data:
            name = chart.get("chartName", "Unknown Chart")
            df = pd.DataFrame(chart.get("visualizationData", []))
            metrics = chart.get("readableMetrics", [])
            dims = chart.get("dimensions", [])

            date_col = next(
                (c for c in df.columns if any(x in c.lower() for x in ["timestamp", "date", "time"])),
                None,
            )
            numeric_cols = df.select_dtypes(include=["number"]).columns.tolist()

            if date_col:
                try:
                    df[date_col] = pd.to_datetime(df[date_col], unit="ms", errors="coerce")
                except Exception:
                    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
                df = df.sort_values(by=date_col)

            trend: Dict[str, Any] = {}
            anomalies: List[Dict[str, Any]] = []
            seasonality: Optional[str] = None

            if date_col and len(df) > 5 and len(numeric_cols) > 0:
                metric_col = numeric_cols[0]

                try:
                    df["smooth"] = df[metric_col].rolling(window=3, min_periods=1).mean()
                    slope = (df["smooth"].iloc[-1] - df["smooth"].iloc[0]) / max(df["smooth"].iloc[0], 1)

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

                    trend = {"strength": trend_strength, "direction": trend_direction}

                    if df[metric_col].std() and df[metric_col].std() != 0:
                        z_scores = np.abs((df[metric_col] - df[metric_col].mean()) / df[metric_col].std())
                        anomalies = df[z_scores > 2][[date_col, metric_col]].to_dict(orient="records")

                    max_idx = df["smooth"].idxmax()
                    seasonality = "late period peak" if max_idx > len(df) / 2 else "early period peak"

                except Exception as ex:
                    logger.warning(f"Trend calculation skipped: {ex}")
                    trend = {"note": "trend analysis unavailable"}

            categories: Dict[str, Any] = {}
            if dims and len(numeric_cols) > 0:
                dim = dims[0]
                metric_col = numeric_cols[0]

                if dim in df.columns:
                    grouped = df.groupby(dim)[metric_col].sum().sort_values(ascending=False)
                    if len(grouped) > 1:
                        categories = {
                            "top": grouped.head(2).to_dict(),
                            "bottom": grouped.tail(2).to_dict(),
                        }

            for c in df.columns:
                if "date" in c.lower() or "time" in c.lower():
                    try:
                        df[c] = pd.to_datetime(df[c], errors="ignore")
                        if pd.api.types.is_datetime64_any_dtype(df[c]):
                            df[c] = df[c].dt.strftime("%Y-%m-%d")
                    except Exception:
                        pass

            sample = {
                "head": df.head(3).to_dict(orient="records"),
                "tail": df.tail(3).to_dict(orient="records"),
            }

            results.append(
                {
                    "name": name,
                    "metrics": metrics,
                    "dimensions": dims,
                    "trend": trend,
                    "anomalies": anomalies,
                    "seasonality": seasonality,
                    "categories": categories,
                    "sample": sample,
                    "rows": len(df),
                }
            )

        return results

    # ===================================================================
    # SYSTEM PROMPT
    # ===================================================================
    def _build_system_prompt(self) -> str:
        return """
You are a sharp Executive BI Analyst. Your job is to extract the "so what?" from the chart data immediately.

Guidelines for Output:
- Be Punchy & Direct: Use short, impactful sentences. Avoid fluff words like "It is interesting to note that..." or "The chart displays...". Just state the insight.
- Flexible Quantity: Do not aim for a specific number of bullets. If there is only one major trend, give one bullet. If there are five complex shifts, give five. Quality over quantity.
- Interpret, Don't Read: Do not recite the data rows. Instead, describe the shape and behavior of the data (e.g., "Volatile fluctuation," "Consistent upward trajectory," "Sudden drop-off").
- Context-Aware:
    - If it's a Time Series: Focus on direction, seasonality, and recent changes.
    - If it's a Bar/Pie: Focus on dominance, disparity, and rank.
- No Raw Numbers: Avoid specific values (e.g., "12,405"). Use relative terms (e.g., "A record high," "Nearly double the average").

Target: Crystal clear, readable insights that can be understood in seconds.
"""

    def _build_user_prompt(self, processed):
        return f"""
Here is the analytical metadata summary:
{json.dumps(processed, indent=2)}

Generate concise bullet insights now.
"""

    # ===================================================================
    # STREAM OLLAMA (ANALYZE CHART)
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
    # OLLAMA SYNC CLIENT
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
    # DATASOURCE UTILS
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
    # SQL GENERATION PROMPT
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
    # SQL CLEANING
    # ===================================================================
    def _clean_sql(self, raw_sql: str) -> str:
        """
        Take the raw LLM output and strip out explanations / markdown,
        keeping ONLY a single valid SQL statement starting with SELECT.
        """
        if not raw_sql:
            return ""

        # Try to extract between <SQL> and </SQL>
        m = re.search(r"<SQL>(.*)</SQL>", raw_sql, flags=re.IGNORECASE | re.DOTALL)
        if m:
            sql = m.group(1)
        else:
            sql = raw_sql

        # Remove markdown fences and backticks
        sql = re.sub(r"```sql|```", "", sql)
        sql = sql.replace("\r", "\n")

        # Keep only from the first SELECT onwards
        m_sel = re.search(r"\bSELECT\b", sql, flags=re.IGNORECASE)
        if not m_sel:
            return ""

        sql = sql[m_sel.start():]

        # Cut off anything after the first semicolon (if present)
        sql = sql.split(";")[0]

        # Collapse whitespace
        sql = re.sub(r"\s+", " ", sql).strip()

        # Remove trailing stray quotes if any (e.g. LIMIT 10')
        while sql and sql[-1] in ("'", '"'):
            sql = sql[:-1].rstrip()

        # Final safety: must start with SELECT
        if not sql.upper().startswith("SELECT"):
            return ""

        return sql

    # ===================================================================
    # SQL GENERATION + OPTIONAL REPAIR
    # ===================================================================
    def _generate_sql_for_question(self, question: str, datasource: SqlaTable) -> Optional[str]:
        table_name = self._get_physical_table_name(datasource)
        df = self._get_dataset_preview(datasource)
        cols = [c.column_name for c in datasource.columns]
        column_types = self._get_column_types(datasource)

        sql_model = os.getenv("OLLAMA_SQL_MODEL", "qwen2.5-coder:3b")

        # 1) First attempt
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

        # 2) Ensure we have a LIMIT
        if not re.search(r"\bLIMIT\b", sql, flags=re.IGNORECASE):
            sql = f"{sql} LIMIT 100"

        logger.info(f"[Q&A] Cleaned SQL (before test): {sql}")

        # 3) Optional: quick test / repair
        try:
            # Wrap into a subquery to validate without returning huge data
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
                # We'll still try to run original later; caller will handle failure.

        return sql

    # ===================================================================
    # EXECUTE SQL
    # ===================================================================
    def _execute_sql_and_preview(self, datasource: SqlaTable, sql: str):
        df = datasource.database.get_df(sql)
        preview = df.head(20).to_string(index=False) if not df.empty else "0 rows"
        logger.info(f"[Q&A] SQL result preview:\n{preview}")
        return df, preview

    # ===================================================================
    # FINAL ANSWER GENERATION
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

    # ===================================================================
    # MAIN Q&A ENDPOINT (PRIMARY)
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

            chart_context = self._prepare_chart_analytics([chart])[0] if chart else None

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

    # # ===================================================================
    # # BACKWARD-COMPATIBLE ALIAS (FIXES 404 FOR OLD FRONTEND)
    # # ===================================================================
    # @expose("/ask-question-hybrid", methods=["POST"])
    # @has_access_api
    # def ask_question_hybrid(self):
    #     """
    #     Backward-compatible alias for older frontend code that calls
    #     /api/v1/llm/ask-question-hybrid.
    #
    #     Internally, it just delegates to ask_chart_question.
    #     """
    #     return self.ask_chart_question()
