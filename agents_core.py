from reportlab.platypus import Image as RLImage # 注意：要在文件顶部 import 这个，或者在这里 import

def create_official_pdf(client_name: str, client_attn: str, doc_no: str,
                        subject: str, items_json: str, note_text: str,
                        original_price: float, discount_amount: float,
                        doc_type: str = "INVOICE",
                        client_address: str = "") -> str:
    
    # ... (保留原有的中文检测、JSON 解析、文件名生成逻辑) ...
    try:
        items = json.loads(items_json) if isinstance(items_json, str) else items_json
        if not isinstance(items, list): items = [items]
    except: items = [{"title": "Works", "details": ["Completed"], "amount": original_price}]

    safe_client = "".join(c for c in client_name if c.isalnum() or c in (" ", "_")).rstrip()
    filename = f"/tmp/{doc_no}_{safe_client.replace(' ', '_')}.pdf"

    doc = SimpleDocTemplate(filename, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    story = []
    styles = getSampleStyleSheet()

    # 定义颜色
    NAVY_BLUE = colors.HexColor("#1A365D") # 深蓝
    LIGHT_GREY = colors.HexColor("#F3F4F6")

    # ================= 1. 模仿截图的顶部深蓝条 =================
    # 用表格模拟顶栏背景
    header_data = [[
        Paragraph("<b><font size=18 color='white'>CIVEXA CONSTRUCTION</font></b>", styles['Normal']),
        Paragraph("<font size=8 color='white'>CIDB Registered Contractor | Reg: 003666333-A<br/>48, Jalan Nuri 7/5, Kota Damansara, 47810 PJ<br/>Email: civexa2@gmail.com | Tel: 012-208 5595</font>", styles['Normal'])
    ]]
    header_table = Table(header_data, colWidths=[200, 300])
    header_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), NAVY_BLUE),
        ('TEXTCOLOR', (0,0), (-1,-1), colors.white),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 15),
        ('BOTTOMPADDING', (0,0), (-1,-1), 15),
        ('LEFTPADDING', (0,0), (-1,-1), 10),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 20))

    # ================= 2. 单据标题（深蓝底白字） =================
    title_data = [[Paragraph(f"<b><font size=14 color='white'>{doc_type}</font></b>", styles['Normal'])]]
    title_table = Table(title_data, colWidths=[500])
    title_table.setStyle(TableStyle([('BACKGROUND', (0,0), (-1,-1), NAVY_BLUE), ('TOPPADDING', (0,0), (-1,-1), 5), ('BOTTOMPADDING', (0,0), (-1,-1), 5), ('LEFTPADDING', (0,0), (-1,-1), 10)]))
    story.append(title_table)
    story.append(Spacer(1, 15))

    # ================= 3. 信息区 (BILL TO & INFO) =================
    # ... (保留原有的 meta_data 逻辑，稍微改一下字体颜色) ...
    bill_to_lines = ["<b>BILL TO:</b>", f"<b>{client_name}</b>"]
    if client_address: bill_to_lines.append(client_address)
    if client_attn and client_attn.strip().lower() != client_name.strip().lower():
        bill_to_lines.append(f"Attn: {client_attn}")
    
    inv_date = datetime.now()
    due_days = 14 if doc_type.upper() == "QUOTATION" else 7
    due_date = inv_date + timedelta(days=due_days)
    inv_str = _format_date_ordinal(inv_date)
    due_str = _format_date_ordinal(due_date)

    meta_left = "<br/>".join(bill_to_lines)
    meta_right = f"<b>{doc_type} INFORMATION:</b><br/>Number: <b>{doc_no}</b><br/>Date: {inv_str}<br/>{'Due Date: ' + due_str if doc_type.upper()=='INVOICE' else 'Valid Until: ' + due_str}"

    meta_data = [[Paragraph(meta_left, styles['Normal']), Paragraph(meta_right, ParagraphStyle('Right', parent=styles['Normal'], alignment=2))]]
    mt = Table(meta_data, colWidths=[250, 250])
    mt.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'TOP'), ('TOPPADDING', (0,0), (-1,-1), 5)]))
    story.append(mt)
    story.append(Spacer(1, 15))

    # ================= 4. SUBJECT =================
    story.append(Paragraph(f"<b>SUBJECT:</b> {subject}", ParagraphStyle('Subj', parent=styles['Normal'], fontName='Helvetica-Bold', textColor=NAVY_BLUE)))
    story.append(Spacer(1, 10))

    # ================= 5. 表格 (模仿截图：只有两列，金额在右下) =================
    # 截图里表格只有 NO. 和 DESCRIPTION，金额单独在右下。
    # 为了代码简单，我们保留 3 列，但把表头改成深蓝。
    header_style = ParagraphStyle("TH", parent=styles['Normal'], fontName='Helvetica-Bold', textColor=colors.white, alignment=1)
    rows = [[
        Paragraph("<b>NO.</b>", header_style),
        Paragraph("<b>DESCRIPTION OF WORKS COMPLETED</b>", header_style),
        Paragraph("<b>AMOUNT (RM)</b>", header_style)
    ]]
    
    total = 0
    for idx, item in enumerate(items, 1):
        title = item.get('title') or ''
        details = item.get('details') or []
        if isinstance(details, str): details = [details]
        amount = item.get('amount', 0)
        if not amount and len(items) == 1: amount = original_price
        total += amount
        
        desc_html = f"<b>{title}</b>"
        if details:
            desc_html += "<br/><font size=8 color='#555555'>" + "<br/>".join(f"- {line}" for line in details) + "</font>"
        
        rows.append([
            Paragraph(str(idx), styles['Normal']),
            Paragraph(desc_html, styles['Normal']),
            Paragraph(f"{amount:,.2f}", ParagraphStyle('Amt', parent=styles['Normal'], alignment=2))
        ])

    wt = Table(rows, colWidths=[30, 370, 100], repeatRows=1)
    wt.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), NAVY_BLUE), # 深蓝表头
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#E5E7EB")),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 8), ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor("#F9FAFB")]), # 斑马纹
    ]))
    story.append(wt)
    story.append(Spacer(1, 10))

    # Note
    if note_text:
        story.append(Paragraph(f"<i>Note: {note_text}</i>", ParagraphStyle('Note', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor("#666666"))))
        story.append(Spacer(1, 15))

    # ================= 6. 价格汇总 (模仿截图：右对齐，深蓝底总价) =================
    final_total = original_price if original_price > 0 else total
    calc_data = [
        [Paragraph("Original Price:", styles['Normal']), Paragraph(f"RM {final_total:,.2f}", ParagraphStyle('R', parent=styles['Normal'], alignment=2))],
    ]
    if discount_amount > 0:
        calc_data.append([Paragraph("Loyal Customer Discount:", styles['Normal']), Paragraph(f"- RM {discount_amount:,.2f}", ParagraphStyle('R', parent=styles['Normal'], alignment=2))])
    
    calc_data.append([Paragraph("SST (0%):", styles['Normal']), Paragraph("RM 0.00", ParagraphStyle('R', parent=styles['Normal'], alignment=2))])
    
    net_total = final_total - discount_amount
    # 总价行用深蓝背景
    calc_data.append([
        Paragraph("<b><font color='white'>TOTAL AMOUNT DUE:</font></b>", ParagraphStyle('T', parent=styles['Normal'])), 
        Paragraph(f"<b><font color='white'>RM {net_total:,.2f}</font></b>", ParagraphStyle('TR', parent=styles['Normal'], alignment=2))
    ])

    ct = Table(calc_data, colWidths=[350, 150])
    ct.setStyle(TableStyle([
        ('BACKGROUND', (0,-1), (-1,-1), NAVY_BLUE), # 最后一行深蓝
        ('TEXTCOLOR', (0,-1), (-1,-1), colors.white),
        ('LINEABOVE', (0,0), (-1,-2), 0.5, colors.HexColor("#CBD5E0")),
        ('TOPPADDING', (0,0), (-1,-1), 6), ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('ALIGN', (1,0), (1,-1), 'RIGHT'),
    ]))
    story.append(ct)
    story.append(Spacer(1, 20))

    # ================= 7. 付款说明 & 条款 =================
    # ... (保留原有的条款逻辑) ...
    story.append(Paragraph("<b>PAYMENT INSTRUCTIONS</b>", ParagraphStyle('PH', parent=styles['Normal'], fontName='Helvetica-Bold', textColor=NAVY_BLUE)))
    story.append(Paragraph(f"Due: {due_str} (Within 7 days)<br/>Bank: Maybank | A/C: CIVEXA CONSTRUCTION | No: 5142-0890-0031", styles['Normal']))
    story.append(Spacer(1, 15))
    
    story.append(Paragraph("<b>TERMS & CONDITIONS</b>", ParagraphStyle('TH', parent=styles['Normal'], fontName='Helvetica-Bold', textColor=NAVY_BLUE)))
    story.append(Paragraph("Payment due within 7 days. Late payment may result in work suspension. All works completed as per agreed specifications.", ParagraphStyle('T', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor("#666666"))))
    story.append(Spacer(1, 30))

    # ================= 8. 签名 & 盖章 (核心升级) =================
    sig_path = "signature.png"  # 确保这个文件在 GitHub 仓库根目录
    stamp_path = "stamp.png"    # 确保这个文件在 GitHub 仓库根目录
    
    # 尝试加载图片，如果找不到就显示文字
    sig_elements = []
    if os.path.exists(sig_path):
        sig_elements.append(RLImage(sig_path, width=120, height=60)) # 调整宽高
    else:
        sig_elements.append(Paragraph("____________________", styles['Normal']))
    
    sig_elements.append(Paragraph("<b>CIVEXA CONSTRUCTION</b>", styles['Normal']))
    sig_elements.append(Paragraph("Authorized Signature", ParagraphStyle('Sig', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor("#666666"))))

    # 如果有盖章，放在签名旁边或下面
    if os.path.exists(stamp_path):
        # 简单处理：放在签名下面
        sig_elements.append(Spacer(1, -40)) # 往上叠一点
        sig_elements.append(RLImage(stamp_path, width=80, height=80))

    sig_table = Table([[sig_elements]], colWidths=[200])
    sig_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'TOP'), ('ALIGN', (0,0), (-1,-1), 'LEFT')]))
    story.append(sig_table)

    # 页脚
    story.append(Spacer(1, 40))
    story.append(Paragraph("Thank You For Your Business! | CIVEXA CONSTRUCTION", ParagraphStyle('F', parent=styles['Normal'], fontSize=7, alignment=1, textColor=colors.HexColor("#999999"))))

    doc.build(story)
    return filename
