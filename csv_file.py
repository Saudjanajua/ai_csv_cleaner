import os
from fastapi import FastAPI, UploadFile, File, Form, HTTPException

from fastapi.responses import FileResponse

from google import genai

class AICSVCleaner:
    def __init__(self):
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY environment variable is missing!")
        self.client = genai.Client(api_key=api_key)
        self.active_models = self._discover_live_models()

    def _discover_live_models(self) -> list[str]:
        """Google ke servers se khud is waqt ke active Gemini models dhoondhta hai"""
        discovered = []
        for m in self.client.models.list():
            name = m.name.replace("models/", "")
            actions = getattr(m, "supported_actions", []) or []
            # Sirf text/CSV generate karne wale Gemini models chunein
            if "gemini" in name and "generateContent" in actions:
                if not any(skip in name for skip in ["embedding", "imagen", "veo", "tts", "audio"]):
                    discovered.append(name)

        # Priority order: Pro -> Flash -> Lite (bina kisi hardcoded version ke!)
        def priority_score(model_name: str) -> int:
            if "pro" in model_name:
                return 1
            if "flash" in model_name and "lite" not in model_name:
                return 2
            if "lite" in model_name:
                return 3
            return 4

        discovered.sort(key=priority_score)
        return discovered

    def clean(self, raw_csv: str, custom_rule: str = "") -> dict:
        # Agar list khali ho toh dubara Google se refresh karein
        if not self.active_models:
            self.active_models = self._discover_live_models()

        rules = custom_rule.strip() if custom_rule.strip() else """
        1. Remove duplicate and near-duplicate rows.
        2. Fill missing numeric cells with 0 and missing text cells with NIL.
        3. Fix obvious spelling errors, extra spaces, and broken formatting.
        """

        prompt = f"""
        You are an automated CSV Data Cleaning Engine.
        Apply these rules strictly to the CSV data below:
        {rules}

        OUTPUT FORMAT: Return ONLY valid raw CSV text. Do NOT add markdown (```) or explanations.

        CSV DATA:
        {raw_csv}
        """

        last_error = ""
        for model_name in self.active_models:
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                )
                return {
                    "status": "success",
                    "model_used": model_name,
                    "cleaned_csv": response.text.strip(),
                }
            except Exception as e:
                last_error = str(e)
                print(f"[Auto-Switch] {model_name} skipped ({e}) -> trying next live model...")
                continue

        # Proper HTTP 503 error (fake 200 OK nahi!)
        raise HTTPException(status_code=503, detail=f"All live models failed: {last_error}")

app = FastAPI(title="Saud's Self-Healing AI CSV Cleaner")
cleaner = AICSVCleaner()
@app.get("/")
def home():
    return FileResponse("index.html")





@app.post("/ai-clean")
async def ai_clean_endpoint(
    file: UploadFile = File(...),
    custom_rule: str | None = Form(default="")
):
    raw_bytes = await file.read()
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raw_text = raw_bytes.decode("latin-1")

    return cleaner.clean(raw_text, custom_rule or "")
