# ✨ SaudCSV AI — Self-Healing AI CSV Cleaner

An intelligent, privacy-first full-stack web application that cleans, transforms, and sanitizes messy CSV datasets using natural-language instructions.

### 🌐 Live Demo
👉 **[Try SaudCSV AI Live Here](https://huggingface.co/spaces/saudjanjua/saud-ai-csv-cleaner
)**

---

### 🚀 Key Features
* **Self-Discovering AI Engine:** Dynamically queries Google's live Gemini API models (`client.models.list` / REST) and ranks fastest active models automatically—zero hardcoded model versions.
* **Dynamic AI Logic Generation:** Converts plain-English user instructions (e.g., *"replace COUNT with DOLLARS(millions) in unit"* or *"remove 1st column"*) into real-time row transformation logic.
* **High-Speed Chunked Processing:** Processes 20,000+ rows smoothly in non-blocking chunks without freezing the browser.
* **100% Privacy-First Architecture:** All files are processed in memory (RAM/Client-Side)—no user data or API keys are ever saved on a server or database.
* **Microsoft Excel Ready:** Full RFC-4180 CSV parser with UTF-8 BOM (`\uFEFF`) export so downloaded files open cleanly in Excel without column shifting.

---

### 🛠️ Tech Stack
* **Backend:** Python, FastAPI, Uvicorn, Google GenAI SDK
* **Frontend:** HTML5, CSS3, Vanilla JavaScript (Chunked Async Engine)
* **Deployment:** Hugging Face Spaces & GitHub

---

### 👨‍💻 Author
**Saud Janjua** — [GitHub Profile](https://github.com)
