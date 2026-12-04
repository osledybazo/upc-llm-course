"""Build the Week 2 reports: report_exN.md -> report_exN.html -> W2-ExN_Osledy_Bazo.pdf (headless Chrome).
Also builds W2-Ex2-3_Osledy_Bazo.pdf (Ex2 + Ex3, one page each) and W2-Final_Osledy_Bazo.pdf (report_final.md).
usage: python build.py            (all)   ·   python build.py 2 3 final   (only those)"""
import pathlib, subprocess, sys, markdown
here = pathlib.Path(__file__).parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
css = """@page{size:A4;margin:12mm 14mm}body{font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:9.2pt;line-height:1.35;color:#111;margin:0}
h1{font-size:15pt;margin:0 0 4px}p{margin:5px 0}pre{background:#f5f5f5;padding:5px 8px;border-radius:4px;white-space:pre-wrap;font-size:7.6pt;line-height:1.3;margin:4px 0}
code{font-family:Menlo,monospace;font-size:8pt}img{width:100%;border:1px solid #ccc;border-radius:4px;display:block;margin:3px 0 6px}
table{border-collapse:collapse;width:100%;margin:4px 0 6px;font-size:8.4pt}th,td{border:1px solid #ccc;padding:2px 6px;text-align:left;vertical-align:top}
th{background:#f0f0f0}.page{break-after:page}.page:last-child{break-after:auto}"""


def to_html(n: str) -> str:
    name = f"report_{n}.md" if n == "final" else f"report_ex{n}.md"
    return markdown.markdown((here / name).read_text(), extensions=["fenced_code", "sane_lists", "tables"])


def build(sections: list[str], stem: str, title: str) -> None:
    body = "".join(f"<div class='page'>{to_html(n)}</div>" for n in sections)
    html = here / f"{stem}.html"
    html.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title>"
                    f"<style>{css}</style></head><body>{body}</body></html>")
    pdf = here / f"{stem.replace('report_', 'W2-').replace('ex', 'Ex').replace('final', 'Final')}_Osledy_Bazo.pdf"
    subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html.as_uri()], check=True, capture_output=True)
    print(pdf.name)


wanted = sys.argv[1:] or ["1", "2", "3", "final"]
for n in wanted:
    if n == "final":
        build([n], "report_final", "W2 Final Project Report")
    else:
        build([n], f"report_ex{n}", f"W2 Ex{n} Report")
if {"2", "3"} <= set(wanted):
    build(["2", "3"], "report_ex2-3", "W2 Ex2 + Ex3 Report")
