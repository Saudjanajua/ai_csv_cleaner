import os
import re
import json
import pandas as pd

class AIFormulaPlanner:
    ALLOWED_TOP_KEYS = {
        "dedup_cols",
        "currency_cols",
        "date_cols",
        "title_case_cols",
        "preserve_zero_cols",
        "custom_rules",
    }

    def __init__(self, api_key=None, model_name="gemini-2.5-flash"):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model_name = model_name

    def generate_plan(self, df, client_instruction=""):
        # Step 1: Pehle Value-Verified Offline Heuristic se safe base plan banayein (0.002s)
        plan = self._offline_heuristic_plan(df)

        # Step 2: Agar API Key maujood ho toh Gemini AI se smart refinement lein
        if self.api_key:
            try:
                ai_plan = self._gemini_json_plan(df, client_instruction)
                for key in self.ALLOWED_TOP_KEYS:
                    if key in ai_plan and ai_plan[key] is not None:
                        if key == "custom_rules" and isinstance(ai_plan[key], dict):
                            plan["custom_rules"] = ai_plan[key]
                        elif isinstance(ai_plan[key], list):
                            # Sirf woh columns rakhein jo asli DataFrame mein maujood hain
                            valid_cols = [c for c in ai_plan[key] if c in df.columns]
                            plan[key] = valid_cols
            except Exception as e:
                print(f"[AI Planner Note] Offline Smart Engine used ({e})")

        return plan

    def _offline_heuristic_plan(self, df):
        dedup_cols = []
        currency_cols = []
        date_cols = []
        title_case_cols = []
        preserve_zero_cols = []

        sample = df.head(25)

        for col in df.columns:
            col_low = str(col).lower().strip()
            s = sample[col].dropna().astype(str).str.strip()
            s = s[s != ""]

            # 1. Leading Zeros Protection (Phone, Zip, Postal, CNIC, SKU, Tracking, Account)
            if any(
                k in col_low
                for k in ["phone", "mobile", "contact", "zip", "postal", "pin", "cnic", "sku", "code", "account"]
            ):
                preserve_zero_cols.append(col)
                continue

            # 2. Primary ID Columns for Deduplication
            if any(k in col_low for k in ["order_id", "invoice_id", "txn_id", "transaction_id", "id", "order"]):
                if not dedup_cols:
                    dedup_cols.append(col)

            # 3. Currency / Numeric Columns (Name + Value Verification)
            is_currency_name = any(
                k in col_low
                for k in ["price", "amount", "total", "cost", "fee", "salary", "revenue", "bill", "balance", "rate"]
            )
            has_currency_vals = (
                len(s) > 0
                and s.str.contains(r"[\$€£₹]|usd|pkr|rs\.|^\([\d,.]+\)$", case=False, regex=True).mean() > 0.3
            )
            if is_currency_name or has_currency_vals:
                currency_cols.append(col)
                continue

            # 4. Date Columns (Name + Real Date Value Verification — skips pure "14:30" times)
            is_date_name = any(
                k in col_low for k in ["date", "dob", "created_at", "updated_at", "joined", "expiry", "timestamp"]
            )
            if is_date_name and len(s) > 0:
                parsed_test = pd.to_datetime(s.head(10), format="mixed", errors="coerce")
                if parsed_test.notna().mean() >= 0.4:
                    date_cols.append(col)
                    continue

            # 5. Title Case Columns (Names, Cities, Countries)
            if any(k in col_low for k in ["name", "customer", "client", "city", "country", "state"]):
                title_case_cols.append(col)

        return {
            "dedup_cols": dedup_cols,
            "currency_cols": currency_cols,
            "date_cols": date_cols,
            "title_case_cols": title_case_cols,
            "preserve_zero_cols": preserve_zero_cols,
            "custom_rules": {},
        }

    def _build_schema_summary(self, df):
        lines = []
        for col in df.columns:
            samples = df[col].dropna().astype(str).unique()[:4].tolist()
            lines.append(f"- '{col}': sample values = {samples}")
        return "\n".join(lines)

    def _get_live_gemini_models(self, client):
        if getattr(self, "_cached_model", None):
            return [self._cached_model]

        available = []
        for m in client.models.list():
            name = getattr(m, "name", "")
            clean_name = name.replace("models/", "")
            methods = (
                getattr(m, "supported_generation_methods", None)
                or getattr(m, "supported_actions", None)
                or []
            )
            if "gemini" in clean_name.lower() and (not methods or "generateContent" in methods):
                if not any(
                    skip in clean_name.lower()
                    for skip in ["embedding", "imagen", "veo", "aqa", "tts", "audio", "robotics", "computer-use"]
                ):
                    available.append(clean_name)

        # Speed Priority: Tier 1 (flash-lite) -> Tier 2 (flash) -> Tier 3 (other)
        tier1 = sorted([m for m in available if "flash-lite" in m.lower()], reverse=True)
        tier2 = sorted([m for m in available if "flash" in m.lower() and "flash-lite" not in m.lower()], reverse=True)
        tier3 = sorted([m for m in available if "flash" not in m.lower()], reverse=True)

        return tier1 + tier2 + tier3

    def _gemini_json_plan(self, df, client_instruction):
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.api_key)
        live_models = self._get_live_gemini_models(client)
        if not live_models:
            raise RuntimeError("No live Gemini models returned for this API key")

        schema_summary = self._build_schema_summary(df)
        sample_csv = df.head(5).to_csv(index=False)

        prompt = f"""
You are a Senior Python Data Engineer. Your job is to translate a client's data-cleaning request and a dataset preview into a strict, crash-proof JSON configuration for a vectorized Pandas cleaning engine.

DATASET COLUMNS & SAMPLE VALUES:
{schema_summary}

TOP 5 ROWS (CSV):
{sample_csv}

CLIENT REQUEST:
"{client_instruction or 'Perform a complete standard cleanup: remove duplicate rows, standardize currency/numeric columns, standardize date columns to YYYY-MM-DD, and clean text formatting.'}"

CRITICAL RULES YOU MUST FOLLOW:
1. Return ONLY a valid JSON object matching the exact schema below. Do not include any markdown, comments, or extra text.
2. Only use EXACT column names present in DATASET COLUMNS above. Never invent column names when modifying existing columns.
3. Put phone numbers, zip/postal codes, tracking codes, and IDs with leading zeros into "preserve_zero_cols" (NEVER in "currency_cols").
4. Put monetary/price/amount/cost columns into "currency_cols" so currency symbols ($/Rs/USD) and accounting negatives "(500)" become pure floats.
5. Put actual calendar date columns into "date_cols" (do NOT put duration or pure clock-time columns like "14:30" into "date_cols").
6. Translate ANY specific client request into "custom_rules":
   - "replace_values": {{"exact_col": {{"old_val": "new_val"}}}}
   - "fill_missing": {{"exact_col": "default_value"}}
   - "combine_cols": [{{"new_col": "New_Name", "cols": ["Col1", "Col2"], "sep": " "}}]
   - "filter_queries": ["valid pandas df.query() expression using exact column names, e.g. price > 100 or country == 'USA'"]
   - "rename_cols": {{"old_col": "new_col"}}
   - "drop_cols": ["col_to_remove"]
   - "sort_by": {{"col": "exact_col", "ascending": true}}
   - "add_cols": {{"new_column_name": "constant_value"}}
   - "split_fill_col": [{{"new_col": "new_column_name", "first_half": "val1", "second_half": "val2"}}]
7. If a custom rule is not requested by the client, leave it empty ({{}} or []).

REQUIRED JSON OUTPUT SCHEMA:
{{
  "dedup_cols": [],
  "currency_cols": [],
  "date_cols": [],
  "title_case_cols": [],
  "preserve_zero_cols": [],
  "custom_rules": {{
    "replace_values": {{}},
    "fill_missing": {{}},
    "combine_cols": [],
    "filter_queries": [],
    "rename_cols": {{}},
    "drop_cols": [],
    "sort_by": {{}},
    "add_cols": {{}},
    "split_fill_col": []
  }}
}}
"""
        last_err = None
        for model_name in live_models:
            try:
                try:
                    cfg = types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.0,
                        thinking_config=types.ThinkingConfig(thinking_budget=0),
                    )
                except Exception:
                    cfg = types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.0,
                    )

                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=cfg,
                )
                raw_text = response.text.strip()
                match = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
                if not match:
                    raise ValueError(f"No valid JSON returned by {model_name}")

                self._cached_model = model_name
                print(f"[AI Planner] Fastest live model locked: {model_name}")
                return json.loads(match.group(0))
            except Exception as e:
                last_err = e
                continue

        raise RuntimeError(f"All live models failed. Last error: {last_err}")
