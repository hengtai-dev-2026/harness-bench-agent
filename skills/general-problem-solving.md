# General problem-solving guide

General rules for any task type (math, images, documents, data, web):

1. **Read the question carefully** — identify exactly what is asked, the required
   answer format, and whether an output file is requested.
2. **Use Python via `bash` for computation**, never mental arithmetic for
   non-trivial values. Verify results by an independent method when possible.
3. **Images**: they are provided to you directly in the prompt and saved under
   `attachments/`. Read text/numbers carefully; for structured data use OCR-style
   inspection with Python (e.g. Pillow if installed) or zoom/crop via code.
4. **Files**: text attachments are inlined; binary files are under
   `attachments/`. Use `read_file` / `bash` to inspect, parse CSV/JSON/PDF/DOCX
   with Python standard library (or install a package with pip if needed).
5. **Web / search**: normal web fetching through the inherited proxy is allowed.
   Use `fetch_url` or `curl` via `bash`. Never call any third-party LLM API.
6. **Credentials**: never echo `--key` or any token into stdout, files, or trace.
7. **Efficiency**: batch independent tool calls into one response. Each model
   call is precious; think before emitting a tool block.
8. **Finish cleanly**: emit exactly one `<final>...</final>` block with a
   non-empty `answer` and `outputs: []` (or the list of requested files).
