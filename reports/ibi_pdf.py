"""PDF Exporter for the 6-Step Integrated IBI Briefing (Cross-Platform Pure Python via fpdf2).

Generates clean Landscape A4 PDFs with styled STEP banners, alternating-row tables,
bullet lists, callout blocks, and page numbers — guaranteed portable across Windows,
Ubuntu GitHub Actions, and Streamlit Cloud without external font dependencies.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

from fpdf import FPDF
from fpdf.fonts import FontFace


_UNICODE_REPLACEMENTS = {
    "\u2014": "--",   # em dash
    "\u2013": "-",    # en dash
    "\u2192": "->",   # right arrow
    "\u2190": "<-",   # left arrow
    "\u00b7": "|",    # middle dot
    "\u2022": "*",    # bullet
    "\u20b9": "Rs ",  # rupee symbol
    "\u00d7": "x",    # multiplication sign
    "\u2026": "...",  # ellipsis
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u00a0": " ",
}


def _ascii_safe(text: str) -> str:
    """Normalize punctuation and strip unsupported emojis for built-in Helvetica Latin-1."""
    out = text
    for k, v in _UNICODE_REPLACEMENTS.items():
        out = out.replace(k, v)
    return out.encode("latin-1", errors="ignore").decode("latin-1")


def _strip_md_inline(text: str, keep_first_url: bool = False) -> tuple[str, Optional[str]]:
    """Convert `[label](url)` links and strip `**`/`*`/`\\`` markers cleanly."""
    first_url: Optional[str] = None

    def _repl(m: re.Match[str]) -> str:
        nonlocal first_url
        lbl = m.group(1)
        url = m.group(2)
        if first_url is None and keep_first_url:
            first_url = url
        return lbl

    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", _repl, text)
    cleaned = cleaned.replace("**", "").replace("`", "")
    cleaned = re.sub(r"(?<!\*)\*(?!\*)", "", cleaned)
    return _ascii_safe(cleaned).strip(), first_url


class _IBIPDF(FPDF):
    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 6, "Prudhvi Reddy -- Common Sense Strategy | 6-Step IBI Intelligence Briefing", align="L")
        self.ln(7)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 8, f"Research & Paper-First Only (No Automatic Orders) | Page {self.page_no()} of {{nb}}", align="C")


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if not s.startswith("|"):
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return all(bool(re.fullmatch(r":?-{3,}:?", c)) for c in cells if c != "")


def _split_table_row(line: str) -> List[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_ibi_briefing_pdf_bytes(markdown_text: str) -> bytes:
    """Render 6-Step IBI Briefing Markdown text into Landscape A4 PDF bytes."""
    pdf = _IBIPDF(orientation="L", unit="mm", format="A4")
    pdf.alias_nb_pages()
    pdf.set_margins(10, 10, 10)
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    lines = markdown_text.splitlines()
    i = 0
    n = len(lines)

    headings_style = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=(15, 23, 43))

    while i < n:
        raw = lines[i]
        s = raw.strip()
        pdf.set_x(pdf.l_margin)

        if not s:
            pdf.ln(2)
            i += 1
            continue

        if s == "---":
            y = pdf.get_y() + 1
            pdf.set_draw_color(203, 213, 225)
            pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
            pdf.ln(4)
            i += 1
            continue

        # H1 Title
        if s.startswith("# "):
            txt, _ = _strip_md_inline(s[2:])
            pdf.set_font("Helvetica", "B", 15)
            pdf.set_text_color(15, 23, 43)
            pdf.multi_cell(pdf.epw, 7, txt)
            pdf.ln(1)
            i += 1
            continue

        # H2 STEP Banner
        if s.startswith("## "):
            txt, _ = _strip_md_inline(s[3:])
            pdf.ln(2)
            pdf.set_fill_color(239, 246, 255)
            pdf.set_text_color(20, 71, 230)
            pdf.set_font("Helvetica", "B", 11.5)
            pdf.multi_cell(pdf.epw, 7.5, f"  {txt}", fill=True)
            pdf.set_text_color(15, 23, 43)
            pdf.ln(1.5)
            i += 1
            continue

        # H3 Subheading
        if s.startswith("### "):
            txt, _ = _strip_md_inline(s[4:])
            pdf.ln(1.5)
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(30, 41, 59)
            pdf.multi_cell(pdf.epw, 6, txt)
            pdf.ln(0.5)
            i += 1
            continue

        # Markdown Table Block
        if s.startswith("|") and (i + 1 < n) and _is_table_sep(lines[i + 1]):
            header_cells = [_strip_md_inline(c)[0] for c in _split_table_row(s)]
            i += 2  # skip header + separator
            data_rows: List[List[tuple[str, Optional[str]]]] = []
            while i < n and lines[i].strip().startswith("|"):
                row_cells = _split_table_row(lines[i])
                # Pad or trim to match header width
                while len(row_cells) < len(header_cells):
                    row_cells.append("")
                row_cells = row_cells[: len(header_cells)]
                parsed_row = [_strip_md_inline(c, keep_first_url=True) for c in row_cells]
                data_rows.append(parsed_row)
                i += 1

            col_cnt = max(len(header_cells), 1)
            font_sz = 7.0 if col_cnt >= 9 else (7.5 if col_cnt >= 6 else 8.0)
            pdf.set_font("Helvetica", "", font_sz)
            pdf.set_text_color(15, 23, 43)

            # Give Stock / description / reason columns proportionally wider space
            weights: List[float] = []
            for h_lbl in header_cells:
                hl = h_lbl.lower()
                if any(k in hl for k in ("what we found", "assessment", "reason", "catalyst", "what i want", "warning", "interpretation", "note", "evidence")):
                    weights.append(3.2)
                elif any(k in hl for k in ("stock", "value area", "htf", "sector")):
                    weights.append(1.8)
                else:
                    weights.append(1.0)

            with pdf.table(
                width=pdf.epw,
                col_widths=weights,
                headings_style=headings_style,
                line_height=4.4,
                padding=(1.2, 1.5, 1.2, 1.5),
                borders_layout="HORIZONTAL_LINES",
                cell_fill_color=(248, 250, 252),
                cell_fill_mode="ROWS",
            ) as table:
                hdr_row = table.row()
                for h_lbl in header_cells:
                    hdr_row.cell(h_lbl)
                for r_vals in data_rows:
                    trow = table.row()
                    for c_txt, c_url in r_vals:
                        if c_url:
                            trow.cell(c_txt, link=c_url)
                        else:
                            trow.cell(c_txt)
            pdf.set_x(pdf.l_margin)
            pdf.ln(2.5)
            continue

        # Blockquote callout
        if s.startswith("> "):
            txt, _ = _strip_md_inline(s[2:])
            pdf.set_fill_color(255, 251, 235)
            pdf.set_text_color(146, 64, 14)
            pdf.set_font("Helvetica", "I", 8.5)
            pdf.multi_cell(pdf.epw, 5, f"Note: {txt}", fill=True)
            pdf.set_text_color(15, 23, 43)
            pdf.ln(1.5)
            i += 1
            continue

        # Bullet or numbered line
        if s.startswith("- ") or re.match(r"^\d+\.\s+", s):
            txt, _ = _strip_md_inline(s)
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_text_color(30, 41, 59)
            pdf.set_x(pdf.l_margin + 3)
            pdf.multi_cell(pdf.epw - 3, 4.8, txt)
            i += 1
            continue

        # Normal paragraph / bold metadata line
        txt, _ = _strip_md_inline(s)
        is_meta = s.startswith("**")
        pdf.set_font("Helvetica", "B" if is_meta else "", 8.8)
        pdf.set_text_color(30, 41, 59)
        pdf.multi_cell(pdf.epw, 5, txt)
        i += 1

    return bytes(pdf.output())


def write_ibi_briefing_pdf(markdown_text: str, out_path: Path) -> Path:
    """Write the rendered 6-Step IBI Briefing PDF to `out_path`."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_bytes = render_ibi_briefing_pdf_bytes(markdown_text)
    out_path.write_bytes(pdf_bytes)
    return out_path
