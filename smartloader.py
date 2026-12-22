import os
import pandas as pd


class SmartLoader:
    def __init__(self, preview_lines=30):
        self.preview_lines = preview_lines
        self.delimiters = [",", ";", "\t", "|"]
        self.last_preamble = []
        self.last_sep = ","

    def __repr__(self):
        return f"SmartLoader(preview_lines={self.preview_lines})"

    def load_any_file(self, file_path, merge_all_sheets=False):
        file_path = str(file_path).strip().lstrip("& ").strip("'\"")
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File nahi mili: {file_path}")

        self.last_preamble = []
        ext = os.path.splitext(file_path)[1].lower()

        if ext in [".csv", ".tsv", ".txt", ""]:
            df = self._load_delimited(file_path)
        elif ext in [".xlsx", ".xls"]:
            df = self._load_excel(file_path, merge_all_sheets=merge_all_sheets)
        elif ext == ".json":
            df = pd.read_json(file_path, dtype=str)
        elif ext == ".parquet":
            df = pd.read_parquet(file_path, engine="pyarrow")
        elif ext == ".docx":
            df = self._load_docx(file_path)
        else:
            raise ValueError(f"Unsupported file format: {ext}")

        return self._make_unique_columns(df)

    def _make_unique_columns(self, df):
        seen = {}
        new_cols = []
        for col in df.columns:
            clean_col = str(col).replace("\u00a0", " ")
            base = " ".join(clean_col.split()) or "Column"

            if base not in seen:
                seen[base] = 1
                new_cols.append(base)
            else:
                seen[base] += 1
                new_cols.append(f"{base}_{seen[base]}")
        df.columns = new_cols
        return df


    def _detect_encoding(self, file_path):
        for enc in ["utf-8-sig", "utf-8", "cp1252", "latin1"]:
            try:
                with open(file_path, "r", encoding=enc) as f:
                    f.read(4096)
                return enc
            except UnicodeDecodeError:
                continue
        return "latin1"

    def _load_delimited(self, file_path):
        enc = self._detect_encoding(file_path)

        with open(file_path, "r", encoding=enc, errors="ignore") as f:
            lines = [f.readline() for _ in range(self.preview_lines)]

        first_chunk = "".join(lines[:5]).lower()
        if "<!doctype html" in first_chunk or "<html" in first_chunk:
            raise ValueError("Yeh file CSV/Excel dataset nahi balke ek HTML webpage hai! Client se asli data file maangein.")

        best_sep, skiprows = ",", 0
        best_score = -1

        for d in self.delimiters:
            for i in range(len(lines) - 1):
                line = lines[i]
                next_line = lines[i + 1]
                if not line.strip() or not next_line.strip():
                    continue
                c1 = line.count(d)
                c2 = next_line.count(d)
                if c1 >= 1 and c2 >= c1:
                    if c1 > best_score:
                        best_score = c1
                        best_sep = d
                        skiprows = i
                    break



        self.last_preamble = [line.rstrip("\r\n") for line in lines[:skiprows]]
        self.last_sep = best_sep

        try:
            return pd.read_csv(
                file_path,
                skiprows=skiprows,
                sep=best_sep,
                encoding=enc,
                dtype=str,
                engine="pyarrow",
            )
        except Exception:
            return pd.read_csv(
                file_path,
                skiprows=skiprows,
                sep=best_sep,
                encoding=enc,
                dtype=str,
                on_bad_lines="skip",
            )

    def _find_excel_header_row(self, raw_preview):
            best_row = 0
            best_count = 0
            for idx in range(min(20, len(raw_preview))):
                row_vals = raw_preview.iloc[idx].dropna()
                non_empty = [str(v).strip() for v in row_vals if str(v).strip() != ""]
                if len(non_empty) > best_count:
                    best_count = len(non_empty)
                    best_row = idx

            preamble = []
            for idx in range(best_row):
                row_vals = [str(v).strip() for v in raw_preview.iloc[idx].dropna() if str(v).strip() != ""]
                if row_vals:
                    preamble.append(" | ".join(row_vals))

            return best_row, best_count, preamble

    def _load_excel(self, file_path, merge_all_sheets=False):
        excel_obj = pd.ExcelFile(file_path)
        sheet_names = excel_obj.sheet_names

        if not merge_all_sheets:
            preview = pd.read_excel(excel_obj, sheet_name=sheet_names[0], header=None, nrows=100, dtype=str)
            hdr_row, _, preamble = self._find_excel_header_row(preview)
            self.last_preamble = preamble
            return pd.read_excel(excel_obj, sheet_name=sheet_names[0], skiprows=hdr_row, dtype=str)

        # Pehle har sheet ka real size (100 rows tak) scan karein
        sheet_meta = []
        for s_name in sheet_names:
            preview = pd.read_excel(excel_obj, sheet_name=s_name, header=None, nrows=100, dtype=str)
            # Completely khali rows hata kar real row count ginen
            non_blank_rows = preview.dropna(how="all")
            hdr_row, col_cnt, _ = self._find_excel_header_row(preview)
            sheet_meta.append((s_name, hdr_row, col_cnt, len(non_blank_rows)))

        max_cols = max((m[2] for m in sheet_meta), default=0)
        max_rows = max((m[3] for m in sheet_meta), default=0)

        frames = []
        for s_name, hdr_row, col_cnt, real_rows in sheet_meta:
            # Cover/Index sheet skip karein (kam columns YA bohot kam rows wali summary sheet)
            if max_cols >= 3 and col_cnt < max(2, max_cols // 2):
                continue
            if max_rows >= 15 and real_rows < max(8, max_rows // 5):
                continue
            if real_rows <= hdr_row + 1:
                continue

            
            df_sheet = pd.read_excel(excel_obj, sheet_name=s_name, skiprows=hdr_row, dtype=str)
            dummy_cnt = sum(
                1 for c in df_sheet.columns
                if str(c).lower().startswith(("unnamed:", "column"))
            )
            if len(df_sheet.columns) > 0 and dummy_cnt > len(df_sheet.columns) // 3:
                continue

            
            df_sheet = df_sheet.dropna(how="all")
            df_sheet.insert(0, "Source_Sheet", s_name)
            frames.append(df_sheet)


        if not frames:
            return pd.read_excel(excel_obj, sheet_name=sheet_names[0], dtype=str)

        return pd.concat(frames, ignore_index=True)


    def _load_docx(self, file_path):
        from docx import Document

        doc = Document(file_path)
        if not doc.tables:
            raise ValueError("Word file mein koi table nahi mila!")

        all_tables = []
        for table in doc.tables:
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            if len(rows) > 1:
                all_tables.append(pd.DataFrame(rows[1:], columns=rows[0]))

        return pd.concat(all_tables, ignore_index=True)

    def save_any_file(self, df, output_path, keep_preamble=False):
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        ext = os.path.splitext(output_path)[1].lower()

        if ext == ".csv":
            with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
                if keep_preamble and self.last_preamble:
                    for line in self.last_preamble:
                        f.write(line + "\n")
                df.to_csv(f, index=False, sep=self.last_sep)

        elif ext in [".xlsx", ".xls"]:
            with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
                start_row = (
                    len(self.last_preamble)
                    if (keep_preamble and self.last_preamble)
                    else 0
                )
                df.to_excel(writer, index=False, startrow=start_row)

                if keep_preamble and self.last_preamble:
                    sheet = writer.sheets["Sheet1"]
                    for idx, text in enumerate(self.last_preamble, start=1):
                        sheet.cell(row=idx, column=1, value=text)

        elif ext == ".json":
            df.to_json(output_path, orient="records", indent=2)

        elif ext == ".parquet":
            df.to_parquet(output_path, engine="pyarrow", index=False)

        else:
            raise ValueError(f"Unsupported output format: {ext}")


if __name__ == "__main__":
    import time

    start = time.perf_counter()
    loader = SmartLoader()
    df = loader.load_any_file("bbb.csv")
    loader.save_any_file(df, "output_files/final_clean.xlsx", keep_preamble=True)

    elapsed = round(time.perf_counter() - start, 4)
    print(df)
    print(f"\nSmartLoader finished in {elapsed} seconds!")



            

















































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































































