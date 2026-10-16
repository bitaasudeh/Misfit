# Quote check of the serverless survey rows (2026-10-16)

`check.py` fetches each serverless row's `evidence_url` and tests whether its `evidence_quote` appears
verbatim in the page text (case, whitespace, quote marks and line-break hyphens normalised; quotes with
"..." are split and each part must appear). 32 of 42 rows passed on the first run (`result.json`). The
other 10 failed only because a page did not download (bot block, paywall) or because of PDF formatting
(a space before a comma, "runtime-level" extracted as "runtimelevel"). They were re-checked against the
proper file (arXiv v1/v3 PDFs, the VTechWorks PDF, the Semantic Scholar abstract, the blog page with a
browser user agent) and all passed (`final.json`: 41 distinct keys, all true).
