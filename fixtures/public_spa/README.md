# Public SPA filings (test inputs for the SPA Reader)

Publicly filed agreements (SEC EDGAR exhibits and NSE/BSE disclosures), not GT client documents. Use them to
vet the SPA Reader on real-world drafting. No expected answers are recorded.

| File | Source | Notes |
|---|---|---|
| `SPA_DAX_Selectica.html` | SEC EDGAR exhibit 10.38 | web page |
| `SPA_Igate_Patni.html` | SEC EDGAR exhibit 2.1 | web page |
| `SPA_Logility_PietBuyck.htm` | SEC EDGAR exhibit 2.1 | web page |
| `SPA_PFSWeb_Dentsu_IndiaDocument.html` | SEC EDGAR exhibit 2.1 | web page |
| `Share-Subscription-and-Purchase-Agreement-Exe.pdf` | executed SSPA, published online | text PDF, 117 pages |
| `LLOYDSME_..._Outcome_of_Board_Meeting.pdf` | BSE/NSE Reg. 30 disclosure | board outcome, not an SPA itself |
| `3.-Share-Purchase-Agreement-July-30-2024-...pdf` | published online | **scanned**: read by OCR |
| `Share_subscription_and_purchase_agreement.pdf` | published online | **scanned**: read by OCR |


The web pages (`.htm`/`.html`) can be uploaded as they are. The two scanned PDFs need OCR
(`requirements-ocr.txt`, installed by `run.bat` / `run.sh`); the first read takes a few minutes, then it is cached.
