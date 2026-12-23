import os
import json
import time
import re
import psycopg2
import psycopg2.extras
from datetime import datetime, timedelta
from groq import Groq
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ================= Groq 客户端 =================
client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

# ================= Supabase 数据库 =================
DB_CONFIG = {
    'host': os.environ.get("DB_HOST", "db.vnpalwldlobrdmyyjrxf.supabase.co"),
    'port': int(os.environ.get("DB_PORT", 5432)),
    'database': os.environ.get("DB_NAME", "postgres"),
    'user': os.environ.get("DB_USER", "postgres"),
    'password': os.environ.get("DB_PASSWORD", "")
}

def get_db_conn():
    if not DB_CONFIG['password']: return None
    try: return psycopg2.connect(**DB_CONFIG)
    except Exception as e:
        print(f"DB Error: {e}")
        return None

# ================= 字体注册 =================
REG_FONT, BOLD_FONT = "Helvetica", "Helvetica-Bold"
if os.environ.get("USE_CJK_FONT", "0") == "1":
    try:
        pdfmetrics.registerFont(TTFont("WQY", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", subfontIndex=0))
        REG_FONT, BOLD_FONT = "WQY", "WQY"
    except Exception: pass

# ================= 企业规范 =================
COMPANY_KNOWLEDGE = """
【企业官方资讯】
- 公司名称：CIVEXA CONSTRUCTION
- 资质与注册：(003666333-A) | CIDB-Registered Contractor
- 公司地址：48, Jalan Nuri 7/5, Kota Damansara, 47810 Petaling Jaya, Selangor Darul Ehsan.
- 联系方式：Tel: 012-208 5595 | Email: civexa2@gmail.com
- 收款银行：Maybank | Account Name: CIVEXA CONSTRUCTION | Account No: 5142-0890-0031
【单据排版规范】
- 编号格式：发票 INV-xxxxx，估价单 QT-2026-xxx。
- 日期格式：序数+完整月份，例 18th November 2026。
- 期限：发票 Due Date 7 天内；估价单 Valid Until 14 天内。
- SST：绝对不收，报价与发票 SST 一律 0%。
"""

def _format_date_ordinal(d: datetime) -> str:
    day = d.day
    suffix = "th" if day % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix} {d.strftime('%B')} {d.year}"

# ================= 市场价引擎 =================
MARKET_RATES = {
    "bathroom_waterproofing": {"unit":"lot",    "min":800,  "typical":1200, "max":1800},
    "tile_installation":      {"unit":"sqft",   "min":10,   "typical":15,   "max":22},
    "metal_deck_roofing":     {"unit":"sqft",   "min":12,   "typical":18,   "max":25},
    "plumbing_repair":        {"unit":"job",    "min":150,  "typical":300,  "max":600},
    "painting":               {"unit":"sqft",   "min":2.5,  "typical":4,    "max":6},
    "debris_removal":         {"unit":"trip",   "min":300,  "typical":500,  "max":900},
    "plaster_ceiling":        {"unit":"sqft",   "min":7,    "typical":11,   "max":16},
    "kitchen_cabinet":        {"unit":"ft_run", "min":400,  "typical":700,  "max":1200},
    "door_window":            {"unit":"set",    "min":800,  "typical":1500, "max":3000},
    "roof_leak_repair":       {"unit":"lot",    "min":1200, "typical":1650, "max":2500},
    "electrical_wiring":      {"unit":"lot",    "min":800,  "typical":1200, "max":1800},
    "concrete_canopy":        {"unit":"lot",    "min":1500, "typical":18050,"max":25000},
}

def market_based_quote(work_type: str, qty: float, cost: float = 0) -> str:
    rate = MARKET_RATES.get(work_type)
    if not rate:
        if cost > 0:
            price = round(cost * 1.8, 2)
            items = [{"title": "Works", "details": [f"Cost-based quote (RM{cost} x1.8)"], "amount": price}]
            return json.dumps({"status":"fallback", "total_price": price, "items_json": json.dumps(items)})
        return json.dumps({"status":"error", "note":"Unknown work_type. List: " + ", ".join(MARKET_RATES.keys())})

    quote = round(rate["typical"] * qty, 2)
    floor = round(rate["min"] * qty, 2)
    cap   = round(rate["max"] * qty, 2)

    warning = ""
    if cost > 0 and quote < cost * 1.4:
        new_quote = round(cost * 1.4, 2)
        warning = f"Market price RM{quote} below cost floor (RM{cost}x1.4), adjusted to RM{new_quote}"
        quote = new_quote

    desc = work_type.replace("_", " ").title()
    items_list = [{
        "title": f"{desc}",
        "details": [f"Rate: RM {rate['typical']}/{rate['unit']}", f"Qty: {qty} {rate['unit']}"],
        "amount": quote
    }]

    return json.dumps({
        "status": "success",
        "total_price": quote,
        "items_json": json.dumps(items_list),
        "market_range": f"RM{floor}~{cap}",
        "warning": warning
    })

# ================= 数据库工具 =================
def get_next_doc_no(doc_type: str) -> str:
    conn = get_db_conn()
    if not conn: return "⚠️ DB connection failed."
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT doc_no FROM invoice_ledger WHERE doc_type = %s ORDER BY id DESC LIMIT 1", (doc_type,))
        result = cursor.fetchone()
        if result:
            last_no = result[0]
            match = re.search(r'(\d+)$', last_no)
            if match:
                num = int(match.group(1)) + 1
                prefix = last_no[:match.start()]
                return f"✅ Next number: {prefix}{str(num).zfill(len(match.group(1)))}"
        return f"✅ Next number: {'INV-10001' if doc_type == 'INVOICE' else 'QT-2026-001'}"
    except Exception as e: return f"⚠️ Query failed: {e}"
    finally:
        if conn: conn.close()

def check_doc_status(doc_no: str) -> str:
    conn = get_db_conn()
    if not conn: return "⚠️ DB connection failed."
    try:
        cursor = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        cursor.execute("SELECT * FROM invoice_ledger WHERE doc_no = %s", (doc_no,))
        result = cursor.fetchone()
        if result:
            return f"⚠️ Warning: {doc_no} already exists ({result['doc_type']}) for {result['client_name']}, RM {result['total_amount']}."
        return f"✅ Confirmed: {doc_no} is available."
    except Exception as e: return f"⚠️ Query failed: {e}"
    finally:
        if conn: conn.close()

def register_doc(doc_no: str, doc_type: str, client_name: str, total_amount: float) -> str:
    conn = get_db_conn()
    if not conn: return "⚠️ DB connection failed."
    try:
        cursor = conn.cursor()
        cursor.execute(
            """INSERT INTO invoice_ledger (doc_no, doc_type, client_name, client_attn, subject, original_price, discount_amount, total_amount, pdf_path)
               VALUES (%s, %s, %s, '', '', 0, 0, %s, '')""",
            (doc_no, doc_type, client_name, total_amount)
        )
        conn.commit()
        return f"✅ Registered {doc_no} ({doc_type}) for {client_name}, RM {total_amount}. Number LOCKED."
    except Exception as e: return f"⚠️ Registration failed: {e}"
    finally:
        if conn: conn.close()

# ================= PDF 生成（专业版：蓝底白字抬头 + 签名盖章靠左）=================
def create_official_pdf(client_name: str, client_attn: str, doc_no: str,
                        subject: str, items_json: str, note_text: str,
                        original_price: float, discount_amount: float,
                        doc_type: str = "INVOICE",
                        client_address: str = "") -> str:

    _check_text = (subject or "") + (note_text or "") + str(items_json)
    if re.search(r'[\u4e00-\u9fff]', _check_text):
        return "⚠️ CHINESE DETECTED: Abort. Translate to English first."

    try:
        items = json.loads(items_json) if isinstance(items_json, str) else items_json
        if not isinstance(items, list): items = [items]
    except: items = [{"title": "Works", "details": ["Completed"], "amount": original_price}]

    safe_client = "".join(c for c in client_name if c.isalnum() or c in (" ", "_")).rstrip()
    filename = f"/tmp/{doc_no}_{safe_client.replace(' ', '_')}.pdf"

    doc = SimpleDocTemplate(filename, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    story = []
    styles = getSampleStyleSheet()

    NAVY_BLUE = colors.HexColor("#1A365D")

    # ========== 1. 公司抬头（深蓝底白字，宽松间距）==========
    header_data = [[
        Paragraph("<b><font size=24 color='white'>CIVEXA CONSTRUCTION</font></b>", 
                  ParagraphStyle('CompanyTitle', parent=styles['Normal'], alignment=1, spaceAfter=12))
    ],[
        Paragraph("<font size=9 color='white'>CIDB Registered Contractor | Reg: 003666333-A<br/>"
                 "48, Jalan Nuri 7/5, Kota Damansara, 47810 Petaling Jaya, Selangor<br/>"
                 "Email: civexa2@gmail.com | Tel: 012-208 5595</font>",
                 ParagraphStyle('CompanyInfo', parent=styles['Normal'], alignment=1, leading=14))
    ]]
    header_table = Table(header_data, colWidths=[500])
    header_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), NAVY_BLUE),
        ('TEXTCOLOR', (0,0), (-1,-1), colors.white),
        ('TOPPADDING', (0,0), (-1,-1), 22),
        ('BOTTOMPADDING', (0,0), (-1,-1), 22),
        ('LEFTPADDING', (0,0), (-1,-1), 20),
        ('RIGHTPADDING', (0,0), (-1,-1), 20),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 30))

    # ========== 2. 单据标题（深蓝条）==========
    title_data = [[Paragraph(f"<b><font size=16 color='white'>{doc_type}</font></b>", styles['Normal'])]]
    title_table = Table(title_data, colWidths=[500])
    title_table.setStyle(TableStyle([('BACKGROUND', (0,0), (-1,-1), NAVY_BLUE), 
                                      ('TOPPADDING', (0,0), (-1,-1), 10), 
                                      ('BOTTOMPADDING', (0,0), (-1,-1), 10), 
                                      ('LEFTPADDING', (0,0), (-1,-1), 20)]))
    story.append(title_table)
    story.append(Spacer(1, 20))

    # ========== 3. 信息区 ==========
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
    story.append(Spacer(1, 20))

    # ========== 4. SUBJECT ==========
    story.append(Paragraph(f"<b>SUBJECT:</b> {subject}", 
                           ParagraphStyle('Subj', parent=styles['Normal'], fontName='Helvetica-Bold', 
                                         textColor=NAVY_BLUE, spaceAfter=10)))

    # ========== 5. 表格 ==========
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
        ('BACKGROUND', (0,0), (-1,0), NAVY_BLUE),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#E5E7EB")),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 8), ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor("#F9FAFB")]),
    ]))
    story.append(wt)
    story.append(Spacer(1, 15))

    if note_text:
        story.append(Paragraph(f"<i>Note: {note_text}</i>", 
                               ParagraphStyle('Note', parent=styles['Normal'], fontSize=8, 
                                             textColor=colors.HexColor("#666666"))))
        story.append(Spacer(1, 15))

    # ========== 6. 价格汇总 ==========
    final_total = original_price if original_price > 0 else total
    calc_data = [
        [Paragraph("Original Price:", styles['Normal']), Paragraph(f"RM {final_total:,.2f}", ParagraphStyle('R', parent=styles['Normal'], alignment=2))],
    ]
    if discount_amount > 0:
        calc_data.append([Paragraph("Loyal Customer Discount:", styles['Normal']), 
                         Paragraph(f"- RM {discount_amount:,.2f}", ParagraphStyle('R', parent=styles['Normal'], alignment=2))])
    
    calc_data.append([Paragraph("SST (0%):", styles['Normal']), 
                     Paragraph("RM 0.00", ParagraphStyle('R', parent=styles['Normal'], alignment=2))])
    
    net_total = final_total - discount_amount
    calc_data.append([
        Paragraph("<b><font color='white'>TOTAL AMOUNT DUE:</font></b>", ParagraphStyle('T', parent=styles['Normal'])), 
        Paragraph(f"<b><font color='white'>RM {net_total:,.2f}</font></b>", ParagraphStyle('TR', parent=styles['Normal'], alignment=2))
    ])

    ct = Table(calc_data, colWidths=[350, 150])
    ct.setStyle(TableStyle([
        ('BACKGROUND', (0,-1), (-1,-1), NAVY_BLUE),
        ('TEXTCOLOR', (0,-1), (-1,-1), colors.white),
        ('LINEABOVE', (0,0), (-1,-2), 0.5, colors.HexColor("#CBD5E0")),
        ('TOPPADDING', (0,0), (-1,-1), 6), ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('ALIGN', (1,0), (1,-1), 'RIGHT'),
    ]))
    story.append(ct)
    story.append(Spacer(1, 25))

    # ========== 7. 付款说明 & 条款 ==========
    story.append(Paragraph("<b>PAYMENT INSTRUCTIONS</b>", 
                           ParagraphStyle('PH', parent=styles['Normal'], fontName='Helvetica-Bold', 
                                         textColor=NAVY_BLUE, spaceAfter=5)))
    story.append(Paragraph(f"Due: {due_str} (Within 7 days)<br/>Bank: Maybank | A/C: CIVEXA CONSTRUCTION | No: 5142-0890-0031", 
                           styles['Normal']))
    story.append(Spacer(1, 15))
    
    story.append(Paragraph("<b>TERMS & CONDITIONS</b>", 
                           ParagraphStyle('TH', parent=styles['Normal'], fontName='Helvetica-Bold', 
                                         textColor=NAVY_BLUE, spaceAfter=5)))
    story.append(Paragraph("Payment due within 7 days. Late payment may result in work suspension. All works completed as per agreed specifications.", 
                           ParagraphStyle('T', parent=styles['Normal'], fontSize=8, textColor=colors.HexColor("#666666"))))
    story.append(Spacer(1, 40))

    # ========== 8. 签名 & 盖章（靠最左边）==========
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    sig_path = os.path.join(BASE_DIR, "signature.png")
    stamp_path = os.path.join(BASE_DIR, "stamp.png")
    
    print(f"[PDF Debug] BASE_DIR: {BASE_DIR}")
    print(f"[PDF Debug] sig_path exists: {os.path.exists(sig_path)}")
    print(f"[PDF Debug] stamp_path exists: {os.path.exists(stamp_path)}")
    
    sig_content = []
    if os.path.exists(sig_path):
        sig_content.append(RLImage(sig_path, width=120, height=60))
    else:
        sig_content.append(Paragraph("____________________", styles['Normal']))
    
    sig_content.append(Spacer(1, 5))
    sig_content.append(Paragraph("<b>CIVEXA CONSTRUCTION</b>", styles['Normal']))
    sig_content.append(Paragraph("Authorized Signature", 
                                  ParagraphStyle('Sig', parent=styles['Normal'], fontSize=8, 
                                                textColor=colors.HexColor("#666666"))))
    
    stamp_content = []
    if os.path.exists(stamp_path):
        stamp_content.append(Spacer(1, 20))
        stamp_content.append(RLImage(stamp_path, width=80, height=80))
    
    sig_table = Table([[sig_content, stamp_content]], colWidths=[150, 100])
    sig_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'), 
        ('ALIGN', (0,0), (0,0), 'LEFT'),
        ('ALIGN', (1,0), (1,0), 'LEFT'),
        ('LEFTPADDING', (0,0), (0,0), 0),
    ]))
    story.append(sig_table)

    # ========== 9. 页脚 ==========
    story.append(Spacer(1, 30))
    story.append(Paragraph("Thank You For Your Business! | CIVEXA CONSTRUCTION", 
                           ParagraphStyle('F', parent=styles['Normal'], fontSize=7, 
                                         alignment=1, textColor=colors.HexColor("#999999"))))

    doc.build(story)
    return filename

# ================= Tools Schema =================
tools_schema = [
    {"type":"function","function":{"name":"get_next_doc_no","description":"Get next available doc number","parameters":{"type":"object","properties":{"doc_type":{"type":"string","enum":["INVOICE","QUOTATION"]}},"required":["doc_type"]}}},
    {"type":"function","function":{"name":"check_doc_status","description":"Check if doc exists","parameters":{"type":"object","properties":{"doc_no":{"type":"string"}},"required":["doc_no"]}}},
    {"type":"function","function":{"name":"register_doc","description":"Register doc to DB","parameters":{"type":"object","properties":{"doc_no":{"type":"string"},"doc_type":{"type":"string","enum":["INVOICE","QUOTATION"]},"client_name":{"type":"string"},"total_amount":{"type":"number"}},"required":["doc_no","doc_type","client_name","total_amount"]}}},
    {"type":"function","function":{"name":"create_official_pdf","description":"Generate PDF. ENGLISH ONLY.","parameters":{"type":"object","properties":{"client_name":{"type":"string"},"client_attn":{"type":"string"},"client_address":{"type":"string","description":"Client address under BILL TO"},"doc_no":{"type":"string"},"subject":{"type":"string"},"items_json":{"type":"string","description":"JSON array. Each item MUST have title, details, amount"},"note_text":{"type":"string"},"original_price":{"type":"number"},"discount_amount":{"type":"number"},"doc_type":{"type":"string","enum":["INVOICE","QUOTATION"]}},"required":["client_name","client_attn","doc_no","subject","items_json","original_price","discount_amount","doc_type"]}}},
    {"type":"function","function":{"name":"market_based_quote","description":"Quote by MARKET PRICE (not cost). Returns ready-to-use items_json and total_price. MUST call this for any quotation.","parameters":{"type":"object","properties":{"work_type":{"type":"string","enum":list(MARKET_RATES.keys())},"qty":{"type":"number"},"cost":{"type":"number","description":"Optional real cost for loss-check"}},"required":["work_type","qty"]}}}
]

AVAILABLE_FUNCTIONS = {
    "get_next_doc_no": get_next_doc_no,
    "check_doc_status": check_doc_status,
    "register_doc": register_doc,
    "create_official_pdf": create_official_pdf,
    "market_based_quote": market_based_quote,
}

# ================= 总指挥（app.py 要 import 这个，必须有！）=================
def run_multi_agent_system(user_message: str, force_mode: str = None, force_action: str = None):
    mode_instruction = f"【模式锁定】doc_type 必须是 '{force_mode}'。" if force_mode else ""
    action_instruction = ""

    if force_action == "REGISTER":
        action_instruction = "【最高指令：仅登记】提取 doc_no/client_name/total_amount，自动判断 doc_type，只调用 register_doc，严禁 create_official_pdf。"
    elif force_action == "SAMPLE":
        action_instruction = """【最高指令：生成样本，禁止提问】
严禁 check_doc_status 和 register_doc。立即调用 create_official_pdf：
client_name="Sample Client Sdn Bhd", client_attn="Mr. Sample", client_address="123, Jalan Sample, 12345 City",
doc_no="SAMPLE-001", doc_type="INVOICE", subject="Sample Layout Check - Repair Works",
items_json='[{"title":"Sample Item 1","details":["Detail A","Detail B"],"amount":900},{"title":"Sample Item 2","details":["Detail C"],"amount":100}]',
original_price=1000.00, discount_amount=100.00, note_text="Layout sample."
回复："🎨 样本已生成。" """

    system_prompt = f"""你是企业级 AI 总管。
{mode_instruction}
{action_instruction}

【最高强制规则】
1. PDF 内容必须 100% 英文。
2. SST 一律 0%，绝不加 SST。
3. 报价必须用市场价，绝不能用成本当报价。

【工作流 A：一句话估价（强制执行，禁止跳过）】
当用户提到"报价/Quotation/估价/quote"时：
1. 识别 work_type（浴室防水=bathroom_waterproofing，铺砖=tile_installation，屋顶防水=roof_leak_repair，金属屋顶=metal_deck_roofing，清垃圾=debris_removal，石膏天花=plaster_ceiling，橱柜=kitchen_cabinet，门窗=door_window，水喉=plumbing_repair，油漆=painting，电=electrical_wiring，混凝土雨棚=concrete_canopy）。
2. 调用 market_based_quote(work_type, qty, cost)。
3. 工具返回 JSON 含 total_price 和 items_json。
4. 调用 get_next_doc_no(doc_type="QUOTATION")。
5. 调用 create_official_pdf：
   - original_price = 工具返回的 total_price（市场价，不是成本！）
   - items_json = 工具返回的 items_json（直接复制这个字符串，严禁自己编写！）
   - doc_type = "QUOTATION", discount_amount = 0
6. 回复用户："✅ 估价单已生成，总价 RM xxx。"

【红线】
- 如果 original_price 等于用户给的成本数字 → 你跳过了步骤 2，严重错误！
- 如果 items_json 里没有 amount 字段 → 你自己瞎编了 JSON，严重错误！

【工作流 B：直接开票】
用户直接给总价时：
1. get_next_doc_no。
2. items_json='[{{"title":"Lumpsum Works","details":["As discussed"],"amount":总价}}]'。
3. create_official_pdf。

公司规范：
{COMPANY_KNOWLEDGE}
"""

    messages = [{"role":"system","content":system_prompt},{"role":"user","content":user_message}]
    generated_pdf_path = None
    _iter = 0
    max_iter = 6

    while _iter < max_iter:
        _iter += 1
        try:
            response = client.chat.completions.create(model="openai/gpt-oss-120b", messages=messages, tools=tools_schema, tool_choice="auto", temperature=0.2)
        except Exception as e:
            if "429" in str(e) or "rate" in str(e).lower():
                time.sleep(5); continue
            else: raise e

        message = response.choices[0].message
        if not message.tool_calls:
            return message.content, generated_pdf_path

        messages.append(message)
        for tool_call in message.tool_calls:
            function_name = tool_call.function.name
            function_args = json.loads(tool_call.function.arguments)
            function_response = AVAILABLE_FUNCTIONS[function_name](**function_args)
            if function_name == "create_official_pdf" and isinstance(function_response, str) and function_response.startswith("/tmp/"):
                generated_pdf_path = function_response
                return message.content, generated_pdf_path
            messages.append({"tool_call_id":tool_call.id,"role":"tool","name":function_name,"content":str(function_response)})

    return "⚠️ Max iterations reached.", generated_pdf_path
