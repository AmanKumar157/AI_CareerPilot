"""Resume document parser supporting PDF, DOCX, and TXT files."""

import io
import re
from typing import Dict, Any, List, Optional


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract raw text from PDF bytes using PyMuPDF (fitz) or fallback."""
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        text_parts = []
        for page_idx in range(len(doc)):
            page = doc[page_idx]
            page_text = page.get_text("text")
            if page_text:
                text_parts.append(page_text)
        doc.close()
        return "\n\n".join(text_parts).strip()
    except Exception as e:
        # Fallback rudimentary extraction if fitz fails or is not available
        try:
            # Fallback simple string decoding for plain text embedded streams
            decoded = file_bytes.decode("utf-8", errors="ignore")
            # Filter ascii printable chars
            clean = re.sub(r"[^\x20-\x7E\n\r\t]", " ", decoded)
            return clean.strip()
        except Exception:
            return ""


def _extract_docx_via_zip(file_bytes: bytes) -> str:
    """Pure stdlib fallback to extract text from DOCX (zip/XML) when lxml DLLs are unavailable."""
    import zipfile
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("word/document.xml"))

    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body = root.find(f"{w_ns}body")
    if body is None:
        return ""

    lines: List[str] = []
    for child in body:
        tag = child.tag
        if tag == f"{w_ns}p":
            txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
            if txt:
                lines.append(txt)
        elif tag == f"{w_ns}tbl":
            for row in child.findall(f".//{w_ns}tr"):
                cells = []
                for cell in row.findall(f"./{w_ns}tc"):
                    cell_txt = " ".join(
                        "".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip()
                        for p in cell.findall(f".//{w_ns}p")
                    ).strip()
                    if cell_txt:
                        cells.append(cell_txt)
                if cells:
                    lines.append(" | ".join(cells))
    return "\n\n".join(lines).strip()


def extract_text_from_docx(file_bytes: bytes) -> str:
    """Extract raw text from DOCX bytes using python-docx or stdlib zip/XML fallback."""
    try:
        import docx
        doc = docx.Document(io.BytesIO(file_bytes))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    paragraphs.append(row_text)
        return "\n\n".join(paragraphs).strip()
    except Exception:
        try:
            text = _extract_docx_via_zip(file_bytes)
            if text:
                return text
        except Exception:
            pass
        return ""


def extract_text_from_bytes(file_bytes: bytes, filename: str) -> str:
    """Unified entry point to extract text from PDF, DOCX, or TXT."""
    filename_lower = filename.lower()
    if filename_lower.endswith(".pdf"):
        return extract_text_from_pdf(file_bytes)
    elif filename_lower.endswith(".docx"):
        return extract_text_from_docx(file_bytes)
    else:
        # Plain text
        return file_bytes.decode("utf-8", errors="ignore").strip()


def parse_resume_sections(raw_text: str) -> Dict[str, str]:
    """Segment raw resume text into standard sections (summary, experience, education, skills, projects)."""
    section_patterns = {
        "summary": r"(?:professional\s+summary|executive\s+summary|career\s+summary|career\s+objective|career\s+profile|personal\s+profile|summary|profile|about\s+me|objective)",
        "experience": r"(?:work\s+experience|professional\s+experience|relevant\s+experience|experience\s+&\s+projects|work\s+&\s+internship\s+experience|internship\s+experience|internships?|experience|employment\s+history|work\s+history|career\s+history|positions\s+of\s+responsibility)",
        "skills": r"(?:technical\s+skills|technical\s+&\s+soft\s+skills|core\s+competencies|skills\s+&\s+competencies|skills\s+&\s+expertise|key\s+skills|core\s+skills|areas\s+of\s+expertise|skills\s+summary|skills|competencies|technologies|tools)",
        "education": r"(?:education|academic\s+background|academics|academic\s+qualifications|qualifications)",
        "projects": r"(?:key\s+projects?|academic\s+projects?|personal\s+projects?|major\s+projects?|selected\s+projects?|projects?|open\s+source)",
        "certifications": r"(?:certifications?\s+&\s+licenses|certifications?|certificates?|licenses|courses|achievements|awards)"
    }

    # Build regex to split sections (allowing optional leading bullets/numbers/markdown symbols)
    combined_headings = "|".join(
        rf"(?P<{key}>^[ \t]*(?:[#*=-•\d.\s]{{0,5}})?{pattern}(?:\s*[:\-])?[ \t]*$)"
        for key, pattern in section_patterns.items()
    )
    heading_regex = re.compile(combined_headings, re.IGNORECASE | re.MULTILINE)

    matches = list(heading_regex.finditer(raw_text))
    if not matches:
        return {"general": raw_text.strip()}

    sections: Dict[str, str] = {}

    # Text before first section is header / contact info
    first_start = matches[0].start()
    if first_start > 0:
        sections["header"] = raw_text[:first_start].strip()

    for idx, match in enumerate(matches):
        matched_sec = None
        for key in section_patterns.keys():
            if match.group(key):
                matched_sec = key
                break
        if not matched_sec:
            continue

        start_pos = match.end()
        end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)
        content = raw_text[start_pos:end_pos].strip()
        if content:
            if matched_sec in sections:
                sections[matched_sec] = f"{sections[matched_sec]}\n{content}"
            else:
                sections[matched_sec] = content

    return sections


def inspect_pdf_layout(file_bytes: bytes) -> Dict[str, Any]:
    """Inspect PDF geometry using PyMuPDF to detect multi-column layouts, tables, images, and page count."""
    result: Dict[str, Any] = {
        "file_type": "pdf",
        "page_count": 1,
        "is_multi_column": False,
        "table_count": 0,
        "image_count": 0,
    }
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz

        doc = fitz.open(stream=file_bytes, filetype="pdf")
        result["page_count"] = max(len(doc), 1)
        table_count = 0
        image_count = 0
        multi_col = False

        for page_idx in range(len(doc)):
            page = doc[page_idx]
            page_width = float(page.rect.width or 612.0)
            mid_x = page_width * 0.48

            # Count images
            try:
                image_count += len(page.get_images())
            except Exception:
                pass

            # Detect tables
            try:
                if hasattr(page, "find_tables"):
                    tables = page.find_tables()
                    table_count += len(getattr(tables, "tables", []) or [])
            except Exception:
                pass

            # Detect two-column layout from text block coordinates
            try:
                blocks = page.get_text("blocks") or []
                left_blocks = []
                right_blocks = []
                for b in blocks:
                    # block tuple: (x0, y0, x1, y1, text, block_no, block_type)
                    if len(b) < 7 or b[6] != 0:
                        continue
                    text_val = str(b[4] or "").strip()
                    if len(text_val) < 20:
                        continue
                    x0, y0, x1, y1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
                    if x1 <= mid_x + 10:
                        left_blocks.append((y0, y1))
                    elif x0 >= mid_x - 10:
                        right_blocks.append((y0, y1))

                if len(left_blocks) >= 2 and len(right_blocks) >= 2:
                    # Confirm vertical overlap between left and right column blocks
                    overlaps = 0
                    for ly0, ly1 in left_blocks:
                        if any(min(ly1, ry1) - max(ly0, ry0) > 8 for ry0, ry1 in right_blocks):
                            overlaps += 1
                    if overlaps >= 2:
                        multi_col = True
            except Exception:
                pass

        doc.close()
        result["table_count"] = table_count
        result["image_count"] = image_count
        result["is_multi_column"] = multi_col
    except Exception:
        pass
    return result


def inspect_document_layout(
    file_bytes: Optional[bytes],
    filename: Optional[str],
    raw_text: str,
) -> Dict[str, Any]:
    """Inspect structural ATS parsability signals for PDF, DOCX, or plain-text resumes."""
    sections = parse_resume_sections(raw_text)
    words = raw_text.split()
    info: Dict[str, Any] = {
        "file_type": "text",
        "page_count": 1,
        "word_count": len(words),
        "is_multi_column": False,
        "table_count": 0,
        "image_count": 0,
        "detected_sections": [k for k in sections.keys() if k not in {"general", "header"}],
        "has_linkedin_or_github": bool(re.search(r"(?:linkedin\.com|github\.com|\blinkedin\b|\bgithub\b)", raw_text, re.I)),
    }

    if file_bytes and filename:
        lower = filename.lower()
        if lower.endswith(".pdf"):
            pdf_info = inspect_pdf_layout(file_bytes)
            info.update(pdf_info)
        elif lower.endswith(".docx"):
            info["file_type"] = "docx"
            try:
                import docx
                doc = docx.Document(io.BytesIO(file_bytes))
                info["table_count"] = len(doc.tables)
            except Exception:
                try:
                    import zipfile
                    import xml.etree.ElementTree as ET
                    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                        if "word/document.xml" in zf.namelist():
                            root = ET.fromstring(zf.read("word/document.xml"))
                            info["table_count"] = len(
                                root.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tbl")
                            )
                except Exception:
                    pass

    return info
