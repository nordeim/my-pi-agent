---
name: anydoc-document-conversion
description: Convert Word, PowerPoint, Excel, OpenDocument, RTF, EPUB, CSV, and PDF files to GitHub-Flavored Markdown using the anydoc tool (Rust, local, millisecond conversions). Use when a task needs the text, tables, lists, or structure of an office document you cannot read directly. Covers sandbox installation (npx, npm, prebuilt GitHub-release binaries, pip), CLI recipes, Node and Python APIs, format detection, error handling, and scanned-PDF OCR.
license: MIT
metadata:
  author: z.ai
  upstream: https://github.com/firecrawl/anydoc
  anydoc-version-verified: "0.2.5"
---

# Convert documents to Markdown with anydoc

anydoc converts office documents into clean GitHub-Flavored Markdown (GFM): headings, bold/italic/strikethrough, inline code, links, nested and task lists, tables with merged cells, block quotes, footnotes, LaTeX math (`$...$`), and PowerPoint speaker notes. It is a single Rust binary with no runtime dependencies, converts locally (no network, no ML models), and runs in ~1 ms per document once loaded (~300 ms per CLI invocation including Node startup). One consistent output no matter which format goes in.

Supported input families: Word, PowerPoint, Excel, OpenDocument (text/spreadsheet/presentation), RTF, EPUB, CSV, PDF. Not supported: plain text, HTML, Markdown, images, `.fodt`/flat-XML ODF — anything else exits with code 1 (`unsupported`).

## When to use which entry point

| Situation | Use |
| --- | --- |
| One-off conversion, Node >= 20 available | CLI via `npx` |
| Repeated conversions, or scripting inside a Node project | `npm install @firecrawl/anydoc` + library API |
| Scripting inside a Python project | `pip install firecrawl-anydoc` |
| npm registry blocked but GitHub reachable, or exact binary control needed | Prebuilt `.node` binary from GitHub releases (below) |

## Installation

### Route 1 — zero install (fastest)

```bash
npx -y @firecrawl/anydoc report.docx
```

Downloads the platform binary on first run, then converts. Requires Node >= 20.

### Route 2 — npm install

```bash
npm install @firecrawl/anydoc          # project-local: use via npx anydoc / library import
npm install -g @firecrawl/anydoc       # global: permanent `anydoc` command
```

npm auto-installs the platform binary as an optional dependency (e.g. `@firecrawl/anydoc-linux-x64-gnu`). Verify with:

```bash
npx anydoc --version    # prints e.g. 0.2.5
```

If the binary package is missing (rare, e.g. unusual platform), fall back to Route 3.

### Route 3 — prebuilt binary from GitHub releases

Each release publishes native binaries named `anydoc.<target>.node`:

| Target file | Platform |
| --- | --- |
| `anydoc.linux-x64-gnu.node` | Linux x86_64, glibc (Debian/Ubuntu/RHEL/Alpine-with-glibc) |
| `anydoc.linux-x64-musl.node` | Linux x86_64, musl (Alpine, distroless) |
| `anydoc.linux-arm64-gnu.node` / `anydoc.linux-arm64-musl.node` | Linux aarch64 |
| `anydoc.darwin-x64.node` / `anydoc.darwin-arm64.node` | macOS Intel / Apple Silicon |
| `anydoc.win32-x64-msvc.node` | Windows x64 |

Download pattern (adjust version):

```bash
curl -sL -o anydoc.linux-x64-gnu.node \
  https://github.com/firecrawl/anydoc/releases/download/v0.2.5/anydoc.linux-x64-gnu.node
```

Pick gnu vs musl with: `ldd --version` — output mentioning `musl` means musl; anything else (e.g. `GNU libc`) means gnu.

The `.node` file is a Node native addon (NAPI). Three verified ways to use it:

**3a. `require()` it directly** — simplest, no npm package needed. Exposes the full core API (`toMarkdown`, `toMarkdownBytes`, `toDocument`, `formatFromBytes`, `formatFromExtension`, `formatFromPath`, plus enums). All conversion functions are async and never block the event loop.

```js
const anydoc = require('/abs/path/anydoc.linux-x64-gnu.node');
const md = await anydoc.toMarkdown('report.docx');
```

Limitation: this is the raw binding — the hosted-OCR fallback and the `cli.js` wrapper live in the npm package, not the binary.

**3b. Point the npm package at the binary with an env var.** Install the package without its optional binaries, then set `NAPI_RS_NATIVE_LIBRARY_PATH` to the absolute path of the `.node` file:

```bash
npm install @firecrawl/anydoc --omit=optional
NAPI_RS_NATIVE_LIBRARY_PATH=/abs/path/anydoc.linux-x64-gnu.node npx anydoc report.docx
```

Works for both the CLI and `require('@firecrawl/anydoc')`, including hosted OCR.

**3c. Drop the binary next to the loader.** The loader falls back to a local file named `anydoc.<target>.node` in the package root:

```bash
cp anydoc.linux-x64-gnu.node node_modules/@firecrawl/anydoc/anydoc.linux-x64-gnu.node
npx anydoc report.docx
```

The same works in a clone of the repo: copy the binary into the repo's `node/` directory and `node node/cli.js report.docx` is a fully working CLI with no npm install at all.

### Route 4 — Python

```bash
pip install firecrawl-anydoc
```

```python
import anydoc
markdown = anydoc.to_markdown("report.docx")
```

Wheels are published for CPython >= 3.10 (abi3) on Linux (glibc/musl), macOS, and Windows; the API mirrors Node, including hosted OCR (`ocr="hosted"`). The package installs as `firecrawl-anydoc` but imports as `anydoc`.

### Post-install verification

```bash
printf 'a,b\n1,2\n' | npx anydoc - --format csv
```

Expected: a two-row Markdown table on stdout. If this works, everything else will.

## Supported formats

The `--format` flag and library APIs accept these canonical names; the listed extensions are aliases that resolve to them:

| Canonical `--format` | Extensions | Family |
| --- | --- | --- |
| `doc` | `.doc` | Word 97-2003 |
| `docx` | `.docx`, `.docm` | Word OOXML |
| `ppt` | `.ppt`, `.pps`, `.pot` | PowerPoint 97-2003 |
| `pptx` | `.pptx`, `.pptm`, `.ppsx`, `.ppsm` | PowerPoint OOXML |
| `xlsx` | `.xlsx`, `.xlsm`, `.xlsb`, `.xls` | Excel (all eras incl. binary XLSB and legacy XLS) |
| `odt` | `.odt` | OpenDocument text |
| `ods` | `.ods` | OpenDocument spreadsheet |
| `odp` | `.odp` | OpenDocument presentation |
| `rtf` | `.rtf` | Rich Text Format |
| `epub` | `.epub` | EPUB ebooks |
| `csv` | `.csv` | CSV |
| `pdf` | `.pdf` | PDF (text-based) |

Format detection is content-based (PDF header, OLE stream names, ZIP mimetype, RTF open group) — a `.docx` renamed to `.bin` still converts. Only CSV carries no signature: a CSV with a missing/wrong extension needs `--format csv`, and CSV from stdin always needs it. `.txt`, `.html`, images, and other formats return `unsupported`.

## CLI recipes

```bash
npx anydoc report.docx                    # Markdown to stdout
npx anydoc slides.pptx -o slides.md       # write to a file
npx anydoc - --format csv < data.csv      # read stdin (CSV needs --format)
curl -s https://example.com/paper.pdf | npx anydoc -
npx anydoc mystery.dat --format docx      # override detection
npx anydoc scan.pdf --ocr hosted          # scanned PDF via Firecrawl Parse (see OCR)
npx anydoc --help                         # full option list
```

Options: `-o/--output <path>`, `-f/--format <name>` (canonical name or extension alias), `--ocr reject|hosted`, `--parse-mode auto|fast|ocr`, `--api-key <key>`, `--api-url <url>`, `-V/--version`, `-h/--help`.

One document per invocation; extra positional arguments are a usage error. Output is EPIPE-safe, so `anydoc big.xlsx | head` is fine.

Exit codes:

| Code | Meaning | Typical stderr (`anydoc: <message>`) |
| --- | --- | --- |
| 0 | success | — |
| 1 | could not read or convert | `io error: No such file or directory` / `document is encrypted` / `malformed document: ...` / `resource limit exceeded (...)` / `unsupported input: ...` |
| 2 | usage error | `unknown option '--bogus'`, `invalid format 'xlsx2'`, `missing input: ...` |
| 3 | PDF pages need OCR | `all 2 pages need OCR` — rerun with `--ocr hosted` |

Failures print exactly one `anydoc: <message>` line to stderr; the CLI never prompts.

For a large document, write to a file with `-o` and read only the parts you need instead of streaming everything into context:

```bash
npx anydoc huge-manual.docx -o manual.md && head -50 manual.md
```

Batch conversion with per-file error tolerance:

```bash
for f in inputs/*; do
  npx anydoc "$f" -o "out/${f##*/}.md" || echo "FAILED($?): $f" >> failures.txt
done
```

## Node library recipes

```bash
npm install @firecrawl/anydoc
```

```js
import { toMarkdown, toMarkdownBytes, toDocument,
         formatFromBytes, formatFromExtension, formatFromPath } from '@firecrawl/anydoc';

// From a file path (format detected from content, extension as fallback):
const markdown = await toMarkdown('report.docx');

// From bytes (format detected from content; CSV and mislabeled files need the name):
const fromBytes = await toMarkdownBytes(bytes);
const fromCsv   = await toMarkdownBytes(csvBytes, 'csv');

// Scanned PDFs: opt into hosted OCR (throws `hosted` error on failure):
const scanned = await toMarkdown('scan.pdf', { ocr: 'hosted' });

// Format helpers:
formatFromBytes(bytes);        // 'docx' | 'rtf' | ... | null (CSV -> null)
formatFromExtension('.ppsx');  // 'pptx'
formatFromPath('report.odt');  // 'odt'
```

Options object (accepted by `toMarkdown`/`toMarkdownBytes`): `ocr: 'reject' | 'hosted'` (default `reject`), `parseMode: 'auto' | 'fast' | 'ocr'` (default `auto`), `apiKey`, `apiUrl` — the last three only matter with `ocr: 'hosted'`; env fallbacks are `FIRECRAWL_API_KEY` and `FIRECRAWL_API_URL`.

Conversions run on the libuv thread pool — safe to call concurrently; the event loop is never blocked.

### Errors

A conversion rejects only when no complete Markdown could come out. The rejection is an `Error` with a machine-readable `code`:

| `error.code` | Meaning |
| --- | --- |
| `unsupported` | Unknown/unconvertible format |
| `needsOcr` | PDF has scanned/image-only pages; error also carries `pages` (1-indexed array) and `pageCount` |
| `malformed` | Structurally unusable file |
| `encrypted` | Password-protected document |
| `resourceLimit` | Crossed a safety limit (decompression size, nesting, node count) — protects against zip bombs |
| `missingPart` | A required package part is absent |
| `io` | File could not be read (`toMarkdown` from path only) |
| `hosted` | `ocr: 'hosted'` failed (network, bad key, out of credits) |

```js
try {
  return await toMarkdown(path);
} catch (error) {
  if (['encrypted', 'unsupported', 'malformed', 'resourceLimit', 'missingPart'].includes(error.code)) {
    unconverted.push({ path, reason: error.code });  // record and move on
    return null;
  }
  throw error;  // needsOcr and io usually deserve attention
}
```

### Embedded images and objects

Markdown cannot carry bytes, so an embedded image renders as its alt text. The bytes stay on the document model, tagged with media type and source part:

```js
const document = await toDocument(bytes);        // NOTE: unsupported for PDF
for (const asset of document.assets) {
  // asset.id, asset.mediaType (e.g. 'image/png'), asset.originPart, asset.data (Buffer)
  fs.writeFileSync(`asset-${asset.id}`, asset.data);
}
```

Images with an external URL render as ordinary Markdown images. `toDocument` is also the way to inspect structure (blocks, tables, lists, footnotes) rather than the rendered Markdown — it is unsupported for PDF, which converts straight to Markdown.

## Python recipes

```python
import anydoc

markdown = anydoc.to_markdown("report.docx")            # from path (sync; GIL released)
markdown = anydoc.to_markdown_bytes(data)               # from bytes, format detected
markdown = anydoc.to_markdown_bytes(csv_data, "csv")    # signature-less formats named
document = anydoc.to_document(data)                     # model + assets (not for PDF)

# Scanned PDFs: same hosted-OCR options as Node (ocr, parse_mode, api_key, api_url):
markdown = anydoc.to_markdown("scan.pdf", ocr="hosted", parse_mode="ocr")

anydoc.format_from_bytes(data)      # "docx" | None
anydoc.format_from_path("a.ppsx")   # "pptx"
```

Errors are one `anydoc.ConvertError` subclass per variant — `UnsupportedError`, `NeedsOcrError` (carries `.pages`/`.page_count`), `MalformedError`, `EncryptedError`, `ResourceLimitError`, `MissingPartError`, `HostedError` (hosted OCR failed) — or `OSError` for unreadable files. Catch `anydoc.ConvertError` to handle every conversion failure at once; an invalid `format` argument raises `ValueError`.

## Scanned PDFs (OCR)

anydoc reads text-based PDFs locally but does no OCR. A PDF with scanned or image-only pages exits 3 / rejects with `needsOcr` naming the pages. Opting in sends the whole document to Firecrawl Parse (the only case where anything leaves the machine):

```bash
npx anydoc scan.pdf --ocr hosted                       # keyless works; FIRECRAWL_API_KEY for higher limits
npx anydoc scan.pdf --ocr hosted --parse-mode ocr      # force OCR on every page
```

```js
await toMarkdown('scan.pdf', { ocr: 'hosted', parseMode: 'fast' });
```

Failure rejects with `code: 'hosted'` (401 bad key, 402 out of credits, 429 rate limit — the message says which).

## Output behavior notes

- Spreadsheets render as Markdown tables; cell number formatting is preserved (percents `15.5%`, currency `$1,234.50`, dates `2026-03-15`, durations `26:30:15`, booleans `TRUE`).
- Presentations render each slide as its title text followed by its bullets; speaker notes become block quotes (`> ...`) after the slide content.
- Equations convert to LaTeX in `$...$` / `$$...$$` (from OMML, MathML, or RTF math).
- Lists keep the source's own numbering style (decimal, alpha, roman); task lists keep checkbox state.
- Headings get stable anchor ids when the document targets them; internal cross-references become links to those anchors.
- PDF strikethrough renders as HTML `<s>...</s>` rather than `~~` — valid in GFM, do not "fix" it.
- Footnotes and endnotes render as GFM footnotes.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `io error: No such file or directory` | bad path | check the path; exit 1 |
| `unsupported input: unrecognized file content and extension` | not a supported format (txt/html/image), or a CSV whose extension is missing/wrong | add `--format csv` for CSV; otherwise the file is genuinely unsupported |
| exit 3 / `needsOcr` / `all N pages need OCR` | scanned or image-only PDF | `--ocr hosted` (needs network to api.firecrawl.dev) or another OCR tool |
| `document is encrypted` | password-protected | remove the password first; anydoc cannot decrypt |
| `resource limit exceeded (max_entry_bytes)` | decompression-bomb protection tripped | file is hostile or has an enormous XML part; treat as unconvertible |
| `Cannot find native binding. npm has a bug related to optional dependencies...` | platform optional dependency not installed | retry install after removing `node_modules` and `package-lock.json`, or use Route 3b (`NAPI_RS_NATIVE_LIBRARY_PATH`) / 3c (drop the `.node` file in the package root) |
| `invalid format 'xlsb'` | `--format` takes canonical names | use `--format xlsx` (extension aliases like `.xlsb` resolve automatically from filenames) |
| `one document per invocation: unexpected second input` | two paths passed | one file per CLI call; loop in shell for batches |
| npm warns `EBADENGINE` on install | package.json `engines` requires Node >= 20 | upgrade Node, or use the Python wheel route |

## Constraints to remember

1. Node >= 20 for the npm/npx/CLI routes (Python and direct-`require` routes unaffected).
2. One document per CLI invocation.
3. CSV has no content signature: needs `.csv` extension or `--format csv` (always from stdin).
4. `toDocument` is unsupported for PDF — use `toMarkdownBytes`.
5. Embedded image bytes never appear in the Markdown; fetch them from `document.assets`.
6. OCR only via the hosted Firecrawl Parse service; the whole file is uploaded when opted in.
7. Converting is local and offline except for `--ocr hosted`.
8. Exit 3 is not a crash — it means "rerun with `--ocr hosted`" or accept that the document is scanned.

Verified against anydoc 0.2.5 (npm `@firecrawl/anydoc`, GitHub release binaries, PyPI `firecrawl-anydoc`) on Debian 13 x86_64 glibc, Node 24. Upstream: https://github.com/firecrawl/anydoc (MIT).
