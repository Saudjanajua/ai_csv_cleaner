import os
import re
import time
import pandas as pd
import numpy as np
try:
    import ftfy
except ImportError:
    ftfy = None



class VectorizedCleaner:
    def __init__(self):
        self.stats = {}

    def clean_dataframe(
        self,
        df,
        dedup_cols=None,
        currency_cols=None,
        date_cols=None,
        title_case_cols=None,
        preserve_zero_cols=None,
        custom_rules=None,
    ):
        start_time = time.perf_counter()
        raw_rows = len(df)
        raw_cols = len(df.columns)

        # 1. Clean Column Headers (BOM, extra spaces, duplicate names)
        clean_headers = []
        seen = {}
        for col in df.columns:
            c = re.sub(r"\s+", " ", str(col).replace("\ufeff", "")).strip()
            if not c or c.lower().startswith("unnamed"):
                c = "Column"
            if c in seen:
                seen[c] += 1
                c = f"{c}_{seen[c]}"
            else:
                seen[c] = 0
            clean_headers.append(c)
        df.columns = clean_headers

        # 2. Drop 100% Blank Rows and Columns
        df = df.dropna(how="all").dropna(axis=1, how="all").copy()
        if ftfy is not None:
            df = df.map(lambda x: ftfy.fix_text(x.replace("\u00a0", " ")) if isinstance(x, str) else x)


        # 3. Remove Repeated Header Rows & Footer "Total" Rows
        first_col = df.columns[0]
        first_series = df[first_col].astype(str).str.strip()
        df = df[first_series.str.lower() != str(first_col).lower()]
        first_series = df[first_col].astype(str).str.strip()
        df = df[
            ~first_series.str.lower().str.startswith(
                ("total", "sub-total", "subtotal", "grand total")
            )
        ]

        # 4. Vectorized Text Whitespace & Newline Cleanup
        preserve_set = set(preserve_zero_cols or [])
        for col in df.columns:
            if df[col].dtype == "object" or str(df[col].dtype).startswith("string"):
                df[col] = (
                    df[col]
                    .astype(str)
                    .str.replace("\xa0", " ", regex=False)
                    .str.replace(r"\s+", " ", regex=True)
                    .str.strip()
                )
                df[col] = df[col].replace({"nan": np.nan, "None": np.nan, "": np.nan})

        # 5. Title Case Formatting
        for col in title_case_cols or []:
            if col in df.columns and col not in preserve_set:
                df[col] = df[col].dropna().str.title()

        # 6. Accounting Negatives (1,250) & Mixed Currency -> Pure Float
        for col in currency_cols or []:
            if col in df.columns and col not in preserve_set:
                s = df[col].astype(str).str.strip()
                s = s.str.replace(r"^\((.+)\)$", r"-\1", regex=True)
                s = s.str.replace(r"[^\d.\-]", "", regex=True)
                df[col] = pd.to_numeric(s, errors="coerce")

        # 7. Mixed Dates & Excel Serial Dates -> YYYY-MM-DD
        for col in date_cols or []:
            if col in df.columns and col not in preserve_set:
                s = df[col].astype(str).str.strip()
                num_dates = pd.to_numeric(s, errors="coerce")
                is_serial = num_dates.between(20000, 70000)

                parsed = pd.to_datetime(s, format="mixed", errors="coerce")
                if is_serial.any():
                    serial_parsed = pd.to_datetime(
                        num_dates[is_serial], unit="D", origin="1899-12-30", errors="coerce"
                    )
                    parsed.loc[is_serial] = serial_parsed

                df[col] = parsed.dt.strftime("%Y-%m-%d")

        # 8. Universal Custom Rules Engine (Client Specific Demands)
        if custom_rules:
            df = self.apply_custom_rules(df, custom_rules)

        
        # 9. Remove Duplicates (Multi-Sheet & Anti-Data-Loss Guard)
        before_dedup = len(df)
        valid_dedup = [c for c in (dedup_cols or []) if c in df.columns]
        if valid_dedup:
            if "Source_Sheet" in df.columns and "Source_Sheet" not in valid_dedup:
                valid_dedup = ["Source_Sheet"] + valid_dedup
            test_df = df.drop_duplicates(subset=valid_dedup, keep="first")
            if len(df) > 10 and len(test_df) < len(df) * 0.4:
                df = df.drop_duplicates(keep="first")
            else:
                df = test_df
        else:
            df = df.drop_duplicates(keep="first")
        duplicates_removed = before_dedup - len(df)


        df = df.reset_index(drop=True)
        elapsed = round(time.perf_counter() - start_time, 4)

        self.stats = {
            "raw_rows": raw_rows,
            "raw_cols": raw_cols,
            "clean_rows": len(df),
            "clean_cols": len(df.columns),
            "duplicates_removed": duplicates_removed,
            "execution_seconds": elapsed,
        }
        df = self._auto_cast_plain_numbers(df)

        return df
            

    def _auto_cast_plain_numbers(self, df):
        plain_num_pattern = r"^-?(?:0|[1-9]\d*)(?:\.\d+)?$"
        for col in df.columns:
            s = df[col]
            if not (pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)):
                continue
            non_null = s.dropna().astype(str).str.strip()
            if non_null.empty:
                continue
            if non_null.str.match(plain_num_pattern).all():
                df[col] = pd.to_numeric(non_null, errors="coerce").reindex(df.index)
        return df

    


    def apply_custom_rules(self, df, rules):
        # Rule A: Replace specific values in columns
        for col, mapping in rules.get("replace_values", {}).items():
            if col in df.columns:
                df[col] = df[col].astype(str).replace(mapping,regex=True)
                df[col] = df[col].replace({"nan": np.nan, "None": np.nan})

        # Rule B: Fill missing (NaN) values
        for col, fill_val in rules.get("fill_missing", {}).items():
            if col in df.columns:
                df[col] = df[col].fillna(fill_val)

        # Rule C: Combine multiple columns into one new column
        for item in rules.get("combine_cols", []):
            new_col = item.get("new_col")
            cols = [c for c in item.get("cols", []) if c in df.columns]
            sep = item.get("sep", " ")
            if new_col and cols:
                df[new_col] = df[cols].fillna("").astype(str).agg(sep.join, axis=1).str.strip()

        # Rule D: Filter rows using fast vectorized query expressions
        for expr in rules.get("filter_queries", []):
            try:
                safe_expr = expr
                for col in sorted(df.columns, key=len, reverse=True):
                    if col and f"`{col}`" not in safe_expr and col in safe_expr:
                        safe_expr = re.sub(re.escape(col), f"`{col}`", safe_expr)
                        df = df.query(safe_expr)
            except Exception as e:
                print(f"[Filter Warning] Skipped '{expr}': {e}")

        # Rule E: Rename columns
        if "rename_cols" in rules:
            df = df.rename(columns=rules["rename_cols"])

        # Rule F: Drop unwanted columns
        if "drop_cols" in rules:
            df = df.drop(columns=rules["drop_cols"], errors="ignore")

        # Rule G: Sort dataset
        sort_cfg = rules.get("sort_by")
        if sort_cfg and sort_cfg.get("col") in df.columns:
            df = df.sort_values(
                by=sort_cfg["col"], ascending=sort_cfg.get("ascending", True)
            )
        # Rule H: Add new constant columns (e.g. {"student_age": 20})
        for new_col, val in rules.get("add_cols", {}).items():
            df[new_col] = val

        # Rule I: Half/Fraction column fill (e.g. first half 'Yes', second half 'No')
        for item in rules.get("split_fill_col", []):
            col_name = item.get("new_col")
            first_val = item.get("first_half", "Yes")
            second_val = item.get("second_half", "No")
            if col_name:
                mid = len(df) // 2
                df[col_name] = [first_val] * mid + [second_val] * (len(df) - mid)


        return self._auto_cast_plain_numbers(df)



class QualityAuditor:
    def verify_and_report(
        self,
        df,
        stats,
        file_name,
        report_path="output_files/Audit_Report.txt",
        dedup_cols=None,
        currency_cols=None,
        date_cols=None,
        save_report=False,
    ):
        checks = []

        valid_dedup = [c for c in (dedup_cols or []) if c in df.columns]
        dup_left = (
            int(df.duplicated(subset=valid_dedup).sum())
            if valid_dedup
            else int(df.duplicated().sum())
        )
        checks.append(("Duplicate Check", dup_left == 0, f"{dup_left} duplicates remaining"))

        blank_rows = int(df.isna().all(axis=1).sum())
        checks.append(("Blank Rows Check", blank_rows == 0, f"{blank_rows} blank rows remaining"))

        ws_errors = 0
        for col in df.columns:
            if df[col].dtype == "object" or str(df[col].dtype).startswith("string"):
                ws_errors += int(
                    df[col].dropna().astype(str).str.contains(r"^\s|\s$|\n", regex=True).sum()
                )
        checks.append(("Whitespace & Newline Check", ws_errors == 0, f"{ws_errors} unformatted strings"))

        for col in currency_cols or []:
            if col in df.columns:
                invalid_nums = int(df[col].isna().sum())
                checks.append((f"Numeric Column [{col}]", invalid_nums == 0, f"{invalid_nums} invalid/null numbers"))

        for col in date_cols or []:
            if col in df.columns:
                invalid_dates = int(df[col].isna().sum())
                checks.append((f"Date Column [{col}]", invalid_dates == 0, f"{invalid_dates} invalid/null dates"))

        all_passed = all(passed for _, passed, _ in checks)
        status = "VERIFIED & READY FOR CLIENT DELIVERY" if all_passed else "WARNING: REVIEW FLAGGED ROWS"

        lines = [
            "====================================================",
            "       AUTODATAPRO - QUALITY AUDIT CERTIFICATE",
            "====================================================",
            f"File Processed      : {file_name}",
            f"Total Raw Rows      : {stats['raw_rows']:,}",
            f"Final Clean Rows    : {stats['clean_rows']:,}",
            f"Duplicates Removed  : {stats['duplicates_removed']:,}",
            
            "--- POST-CLEAN MATHEMATICAL VERIFICATION (100% SCAN) ---",
        ]

        for name, passed, detail in checks:
            tag = "[PASS]" if passed else "[FAIL]"
            lines.append(f"{tag} {name:<26}: {detail}")

        lines.append("----------------------------------------------------")
        lines.append(f"STATUS: {status}")
        lines.append("====================================================")

        report_text = "\n".join(lines)
        if save_report:
            docx_out = os.path.splitext(report_path)[0] + ".docx"
            self.save_word_report(stats, checks, file_name, docx_path=docx_out)

        return report_text, all_passed

    def save_word_report(self, stats, checks, file_name, docx_path="output_files/Quality_Report.docx"):
        from docx import Document
        from docx.shared import Pt, RGBColor

        os.makedirs(os.path.dirname(docx_path) or ".", exist_ok=True)
        doc = Document()

        title = doc.add_heading("DATA CLEANING & QUALITY VERIFICATION REPORT", level=1)
        title.runs[0].font.color.rgb = RGBColor(15, 45, 90)

        doc.add_paragraph(f"Prepared for Client Delivery  |  Source File: {file_name}")

        doc.add_heading("1. Dataset Processing Summary", level=2)
        summary_data = [
            ("Source File Name", str(file_name)),
            ("Total Raw Rows Scanned", f"{stats['raw_rows']:,}"),
            ("Final Clean Rows Delivered", f"{stats['clean_rows']:,}"),
            ("Duplicate Records Removed", f"{stats['duplicates_removed']:,}"),
            ("Total Clean Columns", f"{stats['clean_cols']}"),
        ]
        table1 = doc.add_table(rows=1, cols=2)
        table1.style = "Light Grid Accent 1"
        hdr1 = table1.rows[0].cells
        hdr1[0].text = "Metric"
        hdr1[1].text = "Result"

        for metric, val in summary_data:
            row_cells = table1.add_row().cells
            row_cells[0].text = metric
            row_cells[1].text = val

        doc.add_heading("2. Post-Clean Quality Verification (100% Scan)", level=2)
        table2 = doc.add_table(rows=1, cols=3)
        table2.style = "Light Grid Accent 1"
        hdr2 = table2.rows[0].cells
        hdr2[0].text = "Quality Check"
        hdr2[1].text = "Status"
        hdr2[2].text = "Verification Detail"

        for name, passed, detail in checks:
            row_cells = table2.add_row().cells
            row_cells[0].text = name
            row_cells[1].text = "PASS" if passed else "REVIEW"
            row_cells[2].text = detail

        all_passed = all(passed for _, passed, _ in checks)
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(14)
        run = p.add_run(
            "FINAL STATUS: VERIFIED & READY FOR CLIENT DELIVERY"
            if all_passed
            else "FINAL STATUS: REVIEW FLAGGED ROWS"
        )
        run.bold = True
        run.font.size = Pt(12)
        run.font.color.rgb = RGBColor(0, 135, 68) if all_passed else RGBColor(200, 0, 0)

        doc.save(docx_path)
        return docx_path

