import pymupdf

title = 'REQUEST FOR QUOTATION (RFQ)'
with open('temp_req.txt', encoding='utf-8') as f:
    text = f.read()

# Actually replace the budget properly
text = text.replace('$15.00', '$8.50').replace('$15,000', '$8,500')
text = text.replace('4. Compliance: All components must be RoHS compliant. Lead-based solders/finishes will result in immediate bid rejection.',
                    '4. Compliance: Vendor must hold ISO 9001, ISO 14001, RoHS, REACH, and Dodd-Frank Conflict Minerals certifications to be fully compliant.')

def create_pdf(filepath: str, title: str, content: str):
    doc = pymupdf.open()
    lines = content.strip().split('\n')
    lines_per_page = 40
    page_chunks = [lines[i:i + lines_per_page] for i in range(0, len(lines), lines_per_page)]
    
    for chunk_idx, chunk in enumerate(page_chunks):
        page = doc.new_page(width=612, height=792)
        y_offset = 50
        
        if chunk_idx == 0:
            page.insert_text(pymupdf.Point(50, y_offset), title, fontsize=16, fontname='hebo', color=(0.1, 0.2, 0.5))
            y_offset += 30
            page.draw_line(pymupdf.Point(50, y_offset), pymupdf.Point(562, y_offset), color=(0.3, 0.3, 0.3), width=1)
            y_offset += 20
        
        for line in chunk:
            stripped = line.strip()
            if stripped.isupper() and len(stripped) < 50:
                y_offset += 10
                page.insert_text(pymupdf.Point(50, y_offset), stripped, fontsize=11, fontname='hebo', color=(0.1, 0.1, 0.3))
                y_offset += 5
            elif ('Line' in stripped or '|' in stripped):
                page.insert_text(pymupdf.Point(50, y_offset), stripped, fontsize=9, fontname='cour', color=(0, 0, 0))
            else:
                page.insert_text(pymupdf.Point(50, y_offset), stripped, fontsize=9, fontname='helv', color=(0.1, 0.1, 0.1))
            
            y_offset += 13
    
    doc.save(filepath)
    doc.close()

create_pdf('data/requirements/Company_Requirements.pdf', title, text)
print('PDF Fixed!')
