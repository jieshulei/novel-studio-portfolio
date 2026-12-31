"""Build a static, self-contained Pages artifact from the reviewed offline snapshot."""
from pathlib import Path


def build():
    root = Path(__file__).resolve().parent
    html = (root / "index.html").read_text(encoding="utf8")
    marker = "<!--LOCAL-->"
    if html.count(marker) != 1 or '<meta name="local-api"' in html:
        raise ValueError("需要未连接本地服务的离线页面")
    meta = (
        '<meta name="static-demo" content="replay">'
        '<meta name="referrer" content="no-referrer">'
        '<meta http-equiv="Content-Security-Policy" content="'
        "default-src 'none'; connect-src 'none'; script-src 'unsafe-inline'; "
        "style-src 'unsafe-inline'; img-src data:; base-uri 'none'; object-src 'none'"
        '">'
    )
    target = root / "work" / "pages"
    target.mkdir(parents=True, exist_ok=True)
    (target / "index.html").write_bytes(html.replace(marker, meta).encode("utf8"))
    (target / ".nojekyll").write_bytes(b"")
    print("Static replay ready in workbench/work/pages")


if __name__ == "__main__":
    build()
