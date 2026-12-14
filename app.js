let selectedFile = null;
let cleanedCSVData = "";

const API_ROOT = ["https://", "generativelanguage.", "googleapis.", "com/v1beta/models"].join("");

const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("fileInput");
const selectBtn = document.getElementById("selectBtn");
const cleanBtn = document.getElementById("cleanBtn");
const downloadBtn = document.getElementById("downloadBtn");

selectBtn.addEventListener("click", (e) => { e.stopPropagation(); fileInput.click(); });
dropZone.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", (e) => { if (e.target.files.length > 0) handleFileSelect(e.target.files.item(0)); });
dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.classList.add("dragover"); });
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    if (e.dataTransfer.files.length > 0) handleFileSelect(e.dataTransfer.files.item(0));
});

function handleFileSelect(file) {
    if (!file) return;
    selectedFile = file;
    document.getElementById("fileLabel").innerText = "Selected: " + file.name + " (" + (file.size / 1024).toFixed(1) + " KB)";
}

function parseFullCSV(text) {
    const rows = new Array();
    let currentRow = new Array();
    let currentVal = "";
    let inQuotes = false;

    for (let i = 0; i < text.length; i++) {
        const ch = text.charAt(i);
        const next = text.charAt(i + 1);

        if (inQuotes) {
            if (ch === '"' && next === '"') {
                currentVal += '"';
                i++;
            } else if (ch === '"') {
                inQuotes = false;
            } else {
                currentVal += ch;
            }
        } else {
            if (ch === '"') {
                inQuotes = true;
            } else if (ch === ",") {
                currentRow.push(currentVal.trim());
                currentVal = "";
            } else if (ch === "\r" && next === "\n") {
                currentRow.push(currentVal.trim());
                if (currentRow.some(c => c !== "")) rows.push(currentRow);
                currentRow = new Array();
                currentVal = "";
                i++;
            } else if (ch === "\n" || ch === "\r") {
                currentRow.push(currentVal.trim());
                if (currentRow.some(c => c !== "")) rows.push(currentRow);
                currentRow = new Array();
                currentVal = "";
            } else {
                currentVal += ch;
            }
        }
    }
    if (currentVal !== "" || currentRow.length > 0) {
        currentRow.push(currentVal.trim());
        if (currentRow.some(c => c !== "")) rows.push(currentRow);
    }
    return rows;
}

function formatCSVCell(val) {
    const str = String(val === undefined || val === null ? "" : val).replace(/\r?\n/g, " ");
    if (str.includes(",") || str.includes('"')) {
        return '"' + str.replace(/"/g, '""') + '"';
    }
    return str;
}

async function discoverFastestModels(apiKey) {
    const url = API_ROOT + "?key=" + encodeURIComponent(apiKey);
    const res = await fetch(url);
    if (!res.ok) throw new Error("Invalid API Key or network error");
    const data = await res.json();
    const rawList = data.models ? data.models : new Array();
    const models = rawList
        .filter(m => (m.supportedGenerationMethods ? m.supportedGenerationMethods : new Array()).includes("generateContent") && m.name.includes("gemini"))
        .map(m => m.name.replace("models/", ""))
        .filter(n => !["embedding", "imagen", "veo", "tts", "audio", "image", "pro"].some(s => n.includes(s)));

    models.sort((a, b) => {
        const score = n => n.includes("lite") ? 1 : (n.includes("flash") ? 2 : 3);
        return score(a) - score(b);
    });
    return models;
}

async function runDynamicAICleaner(rawCsv, transformFn, removeDupes) {
    const allRows = parseFullCSV(rawCsv);
    if (allRows.length === 0) return { csv: "", originalCount: 0, finalCount: 0 };

    let headers = allRows.at(0).slice();
    while (headers.length > 1 && headers.at(headers.length - 1).trim() === "") {
        headers.pop();
    }

    // Transform headers once using rowIndex = 0
    const updatedHeaders = transformFn(headers.slice(), headers, 0);
    const finalHeaders = Array.isArray(updatedHeaders) ? updatedHeaders : headers;

    const firstHeaderLower = (finalHeaders.at(0) || "").toLowerCase();
    const ignoreFirstColForDupes = ["index", "id", "sr", "s.no", "sno"].includes(firstHeaderLower);

    const seen = new Set();
    const resultLines = new Array();
    resultLines.push(finalHeaders.map(formatCSVCell).join(","));

    const CHUNK_SIZE = 15000;
    for (let start = 1; start < allRows.length; start += CHUNK_SIZE) {
        const end = Math.min(start + CHUNK_SIZE, allRows.length);
        for (let i = start; i < end; i++) {
            let row = allRows.at(i).slice(0, headers.length);
            while (row.length < headers.length) row.push("");

            // Run AI-generated custom logic on this row!
            const transformed = transformFn(row, headers, i);
            if (!transformed || !Array.isArray(transformed)) continue;

            if (removeDupes) {
                const dupeSlice = ignoreFirstColForDupes && transformed.length > 1 ? transformed.slice(1) : transformed;
                const dupeKey = dupeSlice.join("|").toLowerCase();
                if (seen.has(dupeKey)) continue;
                seen.add(dupeKey);
            }

            resultLines.push(transformed.map(formatCSVCell).join(","));
        }
        cleanBtn.innerText = "Processing row " + Math.min(end, allRows.length - 1) + " of " + (allRows.length - 1) + "...";
        await new Promise(r => setTimeout(r, 0));
    }

    return {
        csv: resultLines.join("\n"),
        originalCount: allRows.length - 1,
        finalCount: resultLines.length - 1
    };
}

cleanBtn.addEventListener("click", async () => {
    const apiKey = document.getElementById("apiKeyInput").value.trim();
    if (!apiKey) { alert("Please paste your Gemini API Key first!"); return; }
    if (!selectedFile) { alert("Please select or drop a .csv file first!"); return; }

    cleanBtn.disabled = true;
    cleanBtn.innerText = "AI writing custom logic...";

    try {
        const sampleSlice = await selectedFile.slice(0, 2500).text();
        const sampleLines = sampleSlice.split(/\r?\n/).slice(0, 5).join("\n");
        const userRule = document.getElementById("customRule").value.trim();

        const prompt = "You are a JavaScript CSV Data Engineer. Write the BODY of a JavaScript function `(row, headers, rowIndex) => ...` that implements the user's exact request on a single CSV row array.\n" +
            "Rules:\n" +
            "- `row` is an array of strings for the current row (when `rowIndex === 0`, `row` is the header row itself!).\n" +
            "- `headers` is the original array of column names.\n" +
            "- Return the modified `row` array, OR return `null` to delete/filter out that row.\n" +
            "- If user wants to delete a column, remove that index from `row` for ALL rows including `rowIndex === 0`.\n" +
            "- If user instruction is empty, fill empty/NA/null cells with 'NIL'.\n" +
            "- Return ONLY valid raw JavaScript code for the function body (no markdown, no function wrapper).\n\n" +
            "User instruction: \"" + (userRule || "Remove duplicates and fill empty values with NIL") + "\"\n" +
            "Sample CSV:\n" + sampleLines;

        const fastModels = await discoverFastestModels(apiKey);
        let transformFn = (row, headers, rowIndex) => {
            if (rowIndex === 0) return row;
            return row.map(c => (c === "" || c.toLowerCase() === "na" || c.toLowerCase() === "null") ? "NIL" : c);
        };
        let usedModel = "Default Cleaner";

        for (const modelName of fastModels) {
            try {
                const genUrl = API_ROOT + "/" + modelName + ":generateContent?key=" + encodeURIComponent(apiKey);
                const res = await fetch(genUrl, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] })
                });
                if (!res.ok) continue;
                const data = await res.json();
                let codeBody = data.candidates.at(0).content.parts.at(0).text.trim();
                codeBody = codeBody.replace(/^```javascript\s*/i, "").replace(/^```js\s*/i, "").replace(/^```\s*/i, "").replace(/```$/g, "").trim();

                const candidateFn = new Function("row", "headers", "rowIndex", codeBody);
                // Dry-run test on sample header to verify zero syntax/runtime errors
                const sampleHeaders = sampleLines.split(/\r?\n/).at(0).split(",");
                candidateFn(sampleHeaders.slice(), sampleHeaders, 0);

                transformFn = candidateFn;
                usedModel = modelName + " (Dynamic AI Logic)";
                break;
            } catch (e) { continue; }
        }

        const fullCsvText = await selectedFile.text();
        const removeDupes = !userRule.toLowerCase().includes("keep duplicate");
        const outcome = await runDynamicAICleaner(fullCsvText, transformFn, removeDupes);
        cleanedCSVData = outcome.csv;

        const removedDupes = outcome.originalCount - outcome.finalCount;
        document.getElementById("modelBadge").innerText = "Powered by " + usedModel + " • Removed " + removedDupes + " duplicates";
        renderTable(cleanedCSVData, outcome.finalCount);
        document.getElementById("output-panel").style.display = "block";
        document.getElementById("output-panel").scrollIntoView({ behavior: "smooth" });
          } catch (err) {
        alert("Error: " + err.message);
    } finally {
        cleanBtn.disabled = false;
        cleanBtn.innerText = "Clean CSV Now";
    }
});

function renderTable(csvText, totalRows) {
    const container = document.getElementById("tableContainer");
    container.innerHTML = "";
    const lines = csvText.split(/\r?\n/);
    const previewLines = new Array();
    for (let i = 0; i < lines.length && previewLines.length < 26; i++) {
        if (lines.at(i).trim()) previewLines.push(lines.at(i));
    }

    const info = document.createElement("div");
    info.style.padding = "8px 14px";
    info.style.background = "#f1f5f9";
    info.style.fontSize = "13px";
    info.style.fontWeight = "bold";
    info.textContent = "Showing first " + Math.max(0, previewLines.length - 1) + " of " + totalRows + " cleaned rows (Click Download for 100% Excel-ready file)";
    container.appendChild(info);

    const pre = document.createElement("pre");
    pre.style.padding = "14px";
    pre.style.fontFamily = "Consolas, monospace";
    pre.style.fontSize = "13px";
    pre.style.overflowX = "auto";
    pre.style.whiteSpace = "pre";
    pre.textContent = previewLines.join("\n");
    container.appendChild(pre);
}

downloadBtn.addEventListener("click", () => {
    const blob = new Blob(["\uFEFF" + cleanedCSVData], { type: "text/csv;charset=utf-8;" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "cleaned_" + (selectedFile ? selectedFile.name : "data.csv");
    a.click();
});





