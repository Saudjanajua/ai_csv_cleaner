import os
import json
from smartloader import SmartLoader
from smartcleaner import VectorizedCleaner, QualityAuditor
from ai_planner import AIFormulaPlanner


class AutoDataProApp:
    def __init__(self, api_key=None):
        # Composition: Teeno pro engines ek hi master class ke andar
        self.loader = SmartLoader(preview_lines=30)
        self.planner = AIFormulaPlanner(api_key=api_key)
        self.cleaner = VectorizedCleaner()
        self.auditor = QualityAuditor()

    def process_file(
        self,
        input_path,
        output_path,
        client_instruction="",
        keep_preamble=False,
        merge_all_sheets=False,
        save_report=False,
    ):
        print(f"\n[1/4] Loading file: {input_path} ...")
        raw_df = self.loader.load_any_file(input_path, merge_all_sheets=merge_all_sheets)

        print("[2/4] Generating smart cleaning rules ...")
        plan = self.planner.generate_plan(raw_df, client_instruction=client_instruction)
        print("Active Rules:\n", json.dumps(plan, indent=2))

        print("[3/4] Running high-speed vectorized cleaning ...")
        clean_df = self.cleaner.clean_dataframe(
            raw_df,
            dedup_cols=plan.get("dedup_cols"),
            currency_cols=plan.get("currency_cols"),
            date_cols=plan.get("date_cols"),
            title_case_cols=plan.get("title_case_cols"),
            preserve_zero_cols=plan.get("preserve_zero_cols"),
            custom_rules=plan.get("custom_rules"),
        )

        print("[4/4] Running 100% mathematical verification & saving ...")
        base_name = os.path.splitext(os.path.basename(output_path))[0]
        report_file = os.path.join(os.path.dirname(output_path) or "output_files", f"{base_name}_Audit.txt")

        report_text, all_passed = self.auditor.verify_and_report(
            clean_df,
            self.cleaner.stats,
            file_name=os.path.basename(input_path),
            report_path=report_file,
            dedup_cols=plan.get("dedup_cols"),
            currency_cols=plan.get("currency_cols"),
            date_cols=plan.get("date_cols"),
            save_report=save_report,
        )

        self.loader.save_any_file(clean_df, output_path, keep_preamble=keep_preamble)

        print("\n" + report_text)
        print(f"[INTERNAL SPEED] Completed in {self.cleaner.stats['execution_seconds']}s")
        print(f"[SAVED] Clean file ready at: {output_path}")
        if save_report:
            print(f"[SAVED] Client verification summary at: {report_file}")

        return clean_df, all_passed


if __name__ == "__main__":
    print("====================================================")
    print("          AUTODATAPRO - CLIENT FILE ENGINE          ")
    print("====================================================")

    in_file = input("1. Enter input file path (e.g., bbb.csv): ").strip()
    out_file = input("2. Enter output file path (e.g., output_files/clean.xlsx): ").strip()
    instruction = input("3. Client special request (or press Enter for standard clean): ").strip()
    keep_hdr = input("4. Keep original top report headers? (y/n): ").strip().lower() == "y"
    all_sheets = input("5. Merge all Excel sheets if .xlsx? (y/n): ").strip().lower() == "y"
    want_report = input("6. Save Audit Report file for client? (y/n): ").strip().lower() == "y"

    app = AutoDataProApp()
    app.process_file(
        input_path=in_file,
        output_path=out_file,
        client_instruction=instruction,
        keep_preamble=keep_hdr,
        merge_all_sheets=all_sheets,
        save_report=want_report,
    )
