import fitz  # PyMuPDF
import re
import os

def extract_metadata(doc):
    """Extract title, authors, and abstract from first page"""
    try:
        text = doc[0].get_text()
        lines = text.split('\n')
        title = lines[0].strip() if lines else ""
        authors = lines[1].strip() if len(lines) > 1 else ""
        abstract = ""
        for i, line in enumerate(lines[:30]):
            if 'abstract' in line.lower():
                abstract = ' '.join(lines[i+1:i+6])
                break
        return title, authors, abstract
    except Exception as e:
        print(f"Error extracting metadata: {e}")
        return "", "", ""

def find_headers(text):
    """Find section headers in academic papers"""
    header_patterns = [
        r'\n((\d+(\.\d+){0,2}|[A-Z])[\.\)]?\s+[A-Z][^\n]{3,100})\n',
        r'\n(ABSTRACT|INTRODUCTION|CONCLUSION|REFERENCES|ACKNOWLEDG(EMENTS|MENT))\n',
    ]
    for pat in header_patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            yield m

def simple_sentence_split(text):
    """Improved regex-based sentence splitting"""
    # Split on sentence endings followed by whitespace and capital letter or quote
    # Also handle common abbreviations that shouldn't split
    text = re.sub(r'\b(Dr|Mr|Mrs|Ms|Prof|vs|etc|i\.e|e\.g)\.\s+', r'\1. ', text)
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z"\'])', text)
    return [s.strip() for s in sentences if s.strip()]

def sliding_window_chunks(text, window_size=1800, stride=900):
    """
    Split text into large, overlapping chunks using a sliding window approach.
    - window_size: size of each chunk in characters (e.g., 1800)
    - stride: overlap size in characters (e.g., 900)
    """
    # Collapse paragraphs into one block of text
    flat_text = "\n\n".join([p.strip() for p in text.split('\n\n') if len(p.strip()) > 0])
    chunks = []
    start = 0
    L = len(flat_text)
    while start < L:
        end = min(start + window_size, L)
        chunk = flat_text[start:end]
        if len(chunk.strip()) > 100:
            chunks.append(chunk.strip())
        if end == L:
            break
        start += stride
    return chunks


def extract_captions(text, label):
    """Extract figure/table captions with improved patterns"""
    patterns = [
        fr'({label}\s*\d+[:.\-]?\s*[^\n]{{10,200}})',  # Standard format
        fr'({label}\s*\d+\.\s*[A-Z][^\n]{{10,200}})',  # With period
    ]
    
    captions = []
    for pattern in patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        captions.extend(matches)
    
    # Remove duplicates while preserving order
    seen = set()
    unique_captions = []
    for cap in captions:
        if cap not in seen:
            seen.add(cap)
            unique_captions.append(cap)
    
    return unique_captions

def extract_chunks_with_figures(pdf_path, output_img_dir="figures"):
    """Main function to extract all content from PDF"""
    try:
        import fitz
        import os
        import re

        doc = fitz.open(pdf_path)
        os.makedirs(output_img_dir, exist_ok=True)

        sections, tables, figures = [], [], []
        meta_title, meta_authors, meta_abstract = extract_metadata(doc)

        # Pass 1: Extract and save all figure images
        figure_imgs = {}
        for page_num, page in enumerate(doc):
            images = page.get_images(full=True)
            for img_idx, img in enumerate(images):
                xref = img[0]
                try:
                    pix = fitz.Pixmap(doc, xref)
                    # Skip very small images (likely icons/logos)
                    if pix.width < 100 or pix.height < 100:
                        continue
                    # Convert CMYK to RGB if needed
                    if pix.n > 4:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    img_path = os.path.join(
                        output_img_dir, f"figure_page{page_num+1}_img{img_idx+1}.png"
                    )
                    pix.save(img_path)
                    figure_imgs[(page_num, img_idx)] = img_path
                    pix = None  # Free memory
                except Exception as e:
                    print(f"Skipping image on page {page_num+1}: {e}")

        # Pass 2: Block-based extraction only!
        for page_num, page in enumerate(doc):
            blocks = page.get_text("blocks")
            block_infos = []
            for idx, block in enumerate(blocks):
                x0, y0, x1, y1, txt, block_type = block[:6]
                block_infos.append({
                    'idx': idx,
                    'y0': y0,
                    'text': txt.strip(),
                    'type': block_type
                })

            # SECTION HEADERS
            headers = []
            for b in block_infos:
                if re.match(r'^((\d+(\.\d+){0,2}|[A-Z])[\.\)]?\s+[A-Z][^\n]{3,100})$|^(ABSTRACT|INTRODUCTION|CONCLUSION|REFERENCES|ACKNOWLEDGEMENTS?)$', b['text'], re.IGNORECASE):
                    headers.append(b['idx'])

            # SECTION EXTRACTION
            for i, head_idx in enumerate(headers):
                section_name = block_infos[head_idx]['text']
                start = head_idx + 1
                end = headers[i+1] if i+1 < len(headers) else len(block_infos)
                section_text = " ".join(block_infos[j]['text'] for j in range(start, end))
                if len(section_text.strip()) > 50:
                    for chunk in sliding_window_chunks(section_text):
                        sections.append({
                            "title": meta_title,
                            "authors": meta_authors,
                            "abstract": meta_abstract,
                            "section": section_name,
                            "body": chunk,
                            "page": page_num + 1
                        })

            # TABLE CAPTIONS by block
            for b in block_infos:
                if re.match(r'^Table\s+\d+', b['text'], re.IGNORECASE):
                    tables.append({"caption": b['text'], "page": page_num + 1})

            # FIGURE CAPTIONS by block, with basic img pairing
            figure_blocks = [b for b in block_infos if re.match(r'^Figure\s+\d+', b['text'], re.IGNORECASE)]
            for idx, b in enumerate(figure_blocks):
                img_path = figure_imgs.get((page_num, idx))
                figures.append({
                    "caption": b['text'],
                    "page": page_num + 1,
                    "img_path": img_path
                })

        doc.close()
        return sections, tables, figures

    except Exception as e:
        print(f"Error processing PDF: {e}")
        return [], [], []

# Alias for compatibility
extract_chunks = extract_chunks_with_figures

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python chunker.py <pdf_path>")
        sys.exit(1)
        
    pdf_path = sys.argv[1]
    sections, tables, figures = extract_chunks_with_figures(pdf_path)
    print(f"Extracted: {len(sections)} section chunks, {len(tables)} tables, {len(figures)} figures.")
    
    for fig in figures[:3]:  # Show first 3 figures
        print(f"Figure: {fig['caption'][:100]}..., Page {fig['page']}, Image: {fig['img_path']}")
