#!/usr/bin/env python3
"""Package a Trunk build at /scrupulous/ for GitHub Pages.

Usage:
    python3 tools/package_scrupulous_web.py /path/to/scrupulous-studio-web/dist \
        --worker-dist /path/to/scrupulous-studio-web-pdf-worker/dist

GitHub rejects ordinary Git files above 100 MiB, so the generated WASM file is
split into 32 MiB pieces and reassembled by the page's small browser loader.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path


SITE_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = SITE_ROOT / "scrupulous"
WASM_CHUNK_BYTES = 32 * 1024 * 1024


def split_wasm(source: Path, output: Path) -> list[str]:
    names: list[str] = []
    with source.open("rb") as input_file:
        index = 0
        while chunk := input_file.read(WASM_CHUNK_BYTES):
            name = f"scrupulous-wasm-{index:03}.part"
            (output / name).write_bytes(chunk)
            names.append(name)
            index += 1
    return names


def loader_script(js_name: str, part_names: list[str], wasm_size: int) -> str:
    parts = [f"/scrupulous/{name}" for name in part_names]
    return f"""<script type="module">
import init, * as bindings from "/scrupulous/{js_name}";

const wasmParts = {json.dumps(parts)};
const expectedWasmBytes = {wasm_size};
const status = document.getElementById("scrupulous-load-status");

try {{
    const wasmBytes = new Uint8Array(expectedWasmBytes);
    let offset = 0;

    for (let index = 0; index < wasmParts.length; index += 1) {{
        if (status) {{
            status.textContent = `Downloading Scrupulous app files (${{index + 1}}/${{wasmParts.length}})…`;
        }}
        const response = await fetch(wasmParts[index]);
        if (!response.ok) {{
            throw new Error(`Could not load app file ${{index + 1}}: HTTP ${{response.status}}`);
        }}
        const chunk = new Uint8Array(await response.arrayBuffer());
        if (offset + chunk.byteLength > expectedWasmBytes) {{
            throw new Error("App files are larger than expected.");
        }}
        wasmBytes.set(chunk, offset);
        offset += chunk.byteLength;
    }}

    if (offset !== expectedWasmBytes) {{
        throw new Error(`App files are incomplete (${{offset}} of ${{expectedWasmBytes}} bytes).`);
    }}
    if (status) status.textContent = "Starting Scrupulous…";

    const wasm = await init({{ module_or_path: wasmBytes }});
    window.wasmBindings = bindings;
    dispatchEvent(new CustomEvent("TrunkApplicationStarted", {{ detail: {{ wasm }} }}));
    document.getElementById("scrupulous-loading")?.remove();
}} catch (error) {{
    console.error("Could not initialize Scrupulous:", error);
    if (status) {{
        status.textContent = "Scrupulous could not load. Refresh the page to try again.";
        status.classList.add("scrupulous-load-error");
    }}
}}
</script>"""


def package(dist: Path, worker_dist: Path) -> None:
    dist = dist.resolve()
    worker_dist = worker_dist.resolve()
    index_path = dist / "index.html"
    wasm_files = [
        path
        for path in dist.glob("*_bg.wasm")
        if not path.name.startswith("scrupulous-studio-web-pdf-worker")
    ]
    js_files = [
        path
        for path in dist.glob("*.js")
        if path.name != "pdf-import-worker.js"
        and not path.name.startswith("scrupulous-studio-web-pdf-worker")
    ]
    if not index_path.is_file() or len(wasm_files) != 1 or len(js_files) != 1:
        raise SystemExit(f"Expected index.html, one JS file, and one *_bg.wasm in {dist}")
    worker_wasm_files = list(worker_dist.glob("*_bg.wasm"))
    worker_js_files = list(worker_dist.glob("*.js"))
    if (
        not (worker_dist / "index.html").is_file()
        or len(worker_wasm_files) != 1
        or len(worker_js_files) != 1
    ):
        raise SystemExit(
            f"Expected index.html, one JS file, and one *_bg.wasm in {worker_dist}"
        )

    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True)

    for item in dist.iterdir():
        if item.name.startswith(".") or item.name in {"index.html", wasm_files[0].name}:
            continue
        if item.is_file():
            shutil.copy2(item, OUTPUT_DIR / item.name)

    for item in worker_dist.iterdir():
        if item.name.startswith(".") or item.name == "index.html":
            continue
        if item.is_file():
            shutil.copy2(item, OUTPUT_DIR / item.name)

    wasm = wasm_files[0]
    part_names = split_wasm(wasm, OUTPUT_DIR)
    page = index_path.read_text(encoding="utf-8")
    worker_entry_path = OUTPUT_DIR / "pdf-import-worker.js"
    if not worker_entry_path.is_file():
        raise SystemExit("The web build did not copy pdf-import-worker.js")
    worker_entry = worker_entry_path.read_text(encoding="utf-8")
    expected_worker_files = {worker_js_files[0].name, worker_wasm_files[0].name}
    copied_worker_files = {item.name for item in OUTPUT_DIR.iterdir()}
    if not expected_worker_files.issubset(copied_worker_files):
        raise SystemExit("The PDF worker JavaScript or WASM file was not copied")
    if "__PDF_IMPORT_WORKER_" in worker_entry:
        raise SystemExit("The PDF worker bootstrap still has an unresolved asset name")
    script_pattern = re.compile(r'<script type="module">.*?</script>', re.DOTALL)
    if not script_pattern.search(page):
        raise SystemExit("Trunk index.html did not contain its expected module bootstrap")
    page = script_pattern.sub(loader_script(js_files[0].name, part_names, wasm.stat().st_size), page, count=1)
    page = re.sub(
        r'<link rel="(?:preload|modulepreload)" href="[^\"]*scrupulous-studio-web[^\"]*(?:\.js|_bg\.wasm)"[^>]*>',
        "",
        page,
    )
    loading_css = """
      #scrupulous-loading {
        position: fixed; z-index: 10; left: 50%; top: 50%; transform: translate(-50%, -50%);
        max-width: min(34rem, calc(100vw - 40px)); padding: 18px 22px; border-radius: 12px;
        background: #27272a; color: #f4f4f5; font: 15px/1.5 system-ui, sans-serif;
        box-shadow: 0 8px 36px rgba(0, 0, 0, .35);
      }
      #scrupulous-loading.scrupulous-load-error { color: #fecaca; }
"""
    page = page.replace("</style>", f"{loading_css}\n    </style>", 1)
    page = page.replace(
        "</body>",
        '<div id="scrupulous-loading" role="status" aria-live="polite">'
        '<span id="scrupulous-load-status">Preparing the browser app… The first load downloads about 123 MiB.</span>'
        "</div>\n  </body>",
        1,
    )
    page = "\n".join(line.rstrip() for line in page.splitlines()) + "\n"
    (OUTPUT_DIR / "index.html").write_text(page, encoding="utf-8")

    print(f"Packaged {wasm.stat().st_size:,} WASM bytes into {len(part_names)} chunks at {OUTPUT_DIR}")
    for name in part_names:
        print(f"  {name}: {(OUTPUT_DIR / name).stat().st_size:,} bytes")
    print(f"Packaged PDF worker: {worker_js_files[0].name} and {worker_wasm_files[0].name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="Trunk dist directory")
    parser.add_argument(
        "--worker-dist", type=Path, required=True, help="Trunk PDF worker dist directory"
    )
    args = parser.parse_args()
    package(args.dist, args.worker_dist)


if __name__ == "__main__":
    main()
