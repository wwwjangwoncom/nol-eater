from pathlib import Path

def web_spec(engine, node, tools, mirror=None):
    if engine not in {"html","css"}:raise ValueError("unsupported HTML/CSS engine")
    bin_name = "vscode-css-language-server" if engine == "css" else "vscode-html-language-server"
    entry = Path(tools) / "node_modules" / "vscode-langservers-extracted" / "bin" / bin_name
    return {
        "engine": engine,
        "argv": [str(node), str(entry), "--stdio"],
        "settings": {
            "html": {"validate": True, "customData": []},
            "css": {"validate": True, "customData": []},
        },
        "init_options": {"handledSchemas": [], "dataPaths": [], "provideFormatter": True},
        "language_ids": {".html": "html", ".htm": "html", ".css": "css"},
    }
