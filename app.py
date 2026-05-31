import os
import re
import sqlite3
from datetime import datetime
from flask import Flask, request, jsonify, render_template, send_from_directory
from werkzeug.utils import secure_filename
import pytesseract
from PIL import Image
import fitz  # PyMuPDF

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
DB_PATH = 'invoices.db'

pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute('''
            CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_num TEXT UNIQUE,
                region TEXT,
                billing_date TEXT,
                upload_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                image_path TEXT,
                is_lotteried BOOLEAN DEFAULT 0,
                prize_amount REAL DEFAULT 0.0
            )
        ''')
        c.execute("PRAGMA table_info(invoices)")
        columns = [col[1] for col in c.fetchall()]
        if 'is_waiting' not in columns:
            c.execute("ALTER TABLE invoices ADD COLUMN is_waiting BOOLEAN DEFAULT 0")
        conn.commit()

init_db()

# ============================================================
# 完整省码映射表（含全部34个省级行政区）
# 纸质发票：12位，第2-3位为省码；10位，第1-2位为省码
# 数电发票：20位，第3-4位为省码
# ============================================================
PROV_MAP = {
    '11': '北京',
    '12': '天津',
    '13': '河北',
    '14': '山西',
    '15': '内蒙古',
    '21': '辽宁',
    '22': '吉林',
    '23': '黑龙江',
    '31': '上海',
    '32': '江苏',
    '33': '浙江',
    '34': '安徽',
    '35': '福建',
    '36': '江西',
    '37': '山东',
    '41': '河南',
    '42': '湖北',
    '43': '湖南',
    '44': '广东',
    '45': '广西',
    '46': '海南',
    '50': '重庆',
    '51': '四川',
    '52': '贵州',
    '53': '云南',
    '54': '西藏',
    '61': '陕西',
    '62': '甘肃',
    '63': '青海',
    '64': '宁夏',
    '65': '新疆',
    '71': '台湾',
    '81': '香港',
    '82': '澳门',
}

def get_region(inv_num):
    """
    根据发票号码识别省份（去掉市码逻辑）
    - 20位数电发票：第3-4位为省码
    - 12位纸质发票：第2-3位为省码
    - 10位纸质发票：第1-2位为省码
    """
    if not inv_num or inv_num == "未识别":
        return "未知"

    inv_num = inv_num.strip()

    if len(inv_num) == 20:
        # 数电发票：第3-4位（index 2:4）为省码
        prov_code = inv_num[2:4]
        prov = PROV_MAP.get(prov_code)
        return f"{prov}（数电票）" if prov else f"数电票（省码:{prov_code}）"

    elif len(inv_num) == 12:
        # 12位纸质发票：第2-3位（index 1:3）为省码
        prov_code = inv_num[1:3]
        prov = PROV_MAP.get(prov_code)
        return prov if prov else f"未知（省码:{prov_code}）"

    elif len(inv_num) == 10:
        # 10位纸质发票：第1-2位（index 0:2）为省码
        prov_code = inv_num[0:2]
        prov = PROV_MAP.get(prov_code)
        return prov if prov else f"未知（省码:{prov_code}）"

    else:
        return "未知地区"


def extract_info(file_path, filename):
    """从文件中提取发票号码和开票日期"""
    text = ""
    if filename.lower().endswith('.pdf'):
        try:
            with fitz.open(file_path) as doc:
                for page in doc:
                    page_text = page.get_text()
                    if page_text.strip():
                        text += page_text
                    else:
                        pix = page.get_pixmap()
                        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        try:
                            text += pytesseract.image_to_string(img, lang='chi_sim')
                        except:
                            pass
        except Exception as e:
            print(f"PDF读取错误: {e}")
    else:
        try:
            img = Image.open(file_path)
            text = pytesseract.image_to_string(img, lang='chi_sim')
        except Exception as e:
            print("OCR Error:", e)

    # 按位数优先级匹配发票号码：20位 > 12位 > 10位
    inv_20 = re.search(r'\b\d{20}\b', text)
    inv_12 = re.search(r'\b\d{12}\b', text)
    inv_10 = re.search(r'\b\d{10}\b', text)

    if inv_20:
        invoice_num = inv_20.group()
    elif inv_12:
        invoice_num = inv_12.group()
    elif inv_10:
        invoice_num = inv_10.group()
    else:
        invoice_num = "未识别"

    date_match = re.search(
        r'(\d{4})\s*[年-]\s*(\d{1,2})\s*[月-]\s*(\d{1,2})', text
    )
    date_str = (
        f"{date_match.group(1)}-"
        f"{date_match.group(2).zfill(2)}-"
        f"{date_match.group(3).zfill(2)}"
        if date_match else "未识别"
    )

    return invoice_num, date_str


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


@app.route('/api/upload', methods=['POST'])
def upload():
    file = request.files.get('file')
    if not file:
        return jsonify({"error": "No file"}), 400

    filename = (
        secure_filename(file.filename)
        or f"paste_{datetime.now().strftime('%Y%m%d%H%M%S')}.png"
    )
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)

    inv_num, date_str = extract_info(filepath, filename)
    region = get_region(inv_num)

    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute(
            "SELECT id, image_path FROM invoices WHERE invoice_num=?",
            (inv_num,)
        )
        row = c.fetchone()

        if row:
            inv_id, old_image = row[0], row[1]
            # 清理旧图片
            if old_image and old_image != filename:
                old_img_path = os.path.join(
                    app.config['UPLOAD_FOLDER'], old_image
                )
                if os.path.exists(old_img_path):
                    try:
                        os.remove(old_img_path)
                    except:
                        pass

            c.execute(
                "UPDATE invoices SET region=?, billing_date=?, image_path=? WHERE id=?",
                (region, date_str, filename, inv_id)
            )
            conn.commit()
            return jsonify({
                "status": "success",
                "msg": "已合并历史记录",
                "merged": True
            })
        else:
            c.execute(
                "INSERT INTO invoices (invoice_num, region, billing_date, image_path) "
                "VALUES (?, ?, ?, ?)",
                (inv_num, region, date_str, filename)
            )
            conn.commit()
            return jsonify({"status": "success", "msg": "上传成功"})


@app.route('/api/invoices', methods=['GET'])
def get_invoices():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT * FROM invoices ORDER BY upload_time DESC")
        return jsonify([dict(ix) for ix in c.fetchall()])


@app.route('/api/invoices/<int:inv_id>', methods=['PUT'])
def update_invoice(inv_id):
    data = request.json
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE invoices SET invoice_num=?, region=?, billing_date=?, is_waiting=? WHERE id=?",
            (
                data.get('invoice_num'),
                data.get('region'),
                data.get('billing_date'),
                data.get('is_waiting', 0),
                inv_id
            )
        )
        conn.commit()
    return jsonify({"status": "ok"})


@app.route('/api/invoices/<int:inv_id>/lottery', methods=['POST'])
def mark_lottery(inv_id):
    prize = request.json.get('prize', 0)
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE invoices SET is_lotteried=1, prize_amount=? WHERE id=?",
            (prize, inv_id)
        )
        conn.commit()
    return jsonify({"status": "ok"})


@app.route('/api/invoices/<int:inv_id>/append', methods=['POST'])
def append_lottery(inv_id):
    extra_prize = request.json.get('prize', 0)
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE invoices SET prize_amount = prize_amount + ? WHERE id=?",
            (extra_prize, inv_id)
        )
        conn.commit()
    return jsonify({"status": "ok"})


@app.route('/api/invoices/<int:inv_id>', methods=['DELETE'])
def delete_invoice(inv_id):
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute("SELECT image_path FROM invoices WHERE id=?", (inv_id,))
        row = c.fetchone()
        if row and row[0]:
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], row[0])
            if os.path.exists(file_path):
                os.remove(file_path)
        c.execute("DELETE FROM invoices WHERE id=?", (inv_id,))
        conn.commit()
    return jsonify({"status": "ok"})


@app.route('/api/batch', methods=['POST'])
def batch_import():
    items = request.json.get('items', [])
    count = 0
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        for item in items:
            num = item.get('num', '').strip()
            prize = float(item.get('prize', 0))
            if not num:
                continue

            region = get_region(num)

            c.execute(
                "SELECT id, is_lotteried FROM invoices WHERE invoice_num=?",
                (num,)
            )
            row = c.fetchone()

            if row:
                inv_id, is_lotteried = row[0], row[1]
                if not is_lotteried:
                    c.execute(
                        "UPDATE invoices SET is_lotteried=1, prize_amount=?, "
                        "region = CASE WHEN region='未知' OR region='批量导入' "
                        "THEN ? ELSE region END WHERE id=?",
                        (prize, region, inv_id)
                    )
                else:
                    # 已是已抽奖状态，仅补充地区，不重复累加金额
                    c.execute(
                        "UPDATE invoices SET region = CASE WHEN region='未知' "
                        "OR region='批量导入' THEN ? ELSE region END WHERE id=?",
                        (region, inv_id)
                    )
            else:
                c.execute(
                    "INSERT INTO invoices "
                    "(invoice_num, region, billing_date, is_lotteried, prize_amount) "
                    "VALUES (?, ?, ?, 1, ?)",
                    (num, region, "未知", prize)
                )
            count += 1
        conn.commit()
    return jsonify({"status": "ok", "count": count})


if __name__ == '__main__':
    app.run(debug=True, port=5000)