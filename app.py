import streamlit as st
import sqlite3, json, re
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).with_name("memfind.db")

st.set_page_config(page_title="MemFind 2.0", page_icon="📦", layout="wide")

def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, aliases TEXT, color TEXT, urgency TEXT,
            zone TEXT, shelf TEXT, level TEXT, slot TEXT, batch TEXT,
            quantity INTEGER DEFAULT 0, updated_at TEXT
        )""")
        
        c.execute("""CREATE TABLE IF NOT EXISTS bom(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product TEXT NOT NULL,
            sku TEXT NOT NULL,
            qty_per_unit REAL NOT NULL,
            FOREIGN KEY(sku) REFERENCES materials(sku)
        )""")

        if c.execute("SELECT COUNT(*) FROM bom").fetchone()[0] == 0:
            c.executemany(
                "INSERT INTO bom(product, sku, qty_per_unit) VALUES(?,?,?)",
                [
                    ("连接器组件", "SKU-01", 1),
                    ("密封组件", "SKU-02", 1),
                    ("传感器组件", "SKU-03", 1)
                ]
            )

        c.execute("""CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT, content TEXT, created_at TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS orders(
            id TEXT PRIMARY KEY, product TEXT, quantity INTEGER, due TEXT, priority TEXT, status TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS equipment(
            id TEXT PRIMARY KEY, name TEXT, status TEXT, temperature REAL, vibration REAL, note TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS quality(
            batch TEXT PRIMARY KEY, inspected INTEGER, defects INTEGER, defect_type TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS materials(
            sku TEXT PRIMARY KEY, name TEXT, stock INTEGER, safety_stock INTEGER, lead_days INTEGER, supplier TEXT
        )""")
        count = c.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        if count == 0:
            rows = [
                ("红色急件箱","红盒,红色箱子,急件","红色","高","A区","03","2","05","B2026-011",12),
                ("蓝色连接器","蓝连接器,连接头","蓝色","普通","A区","01","1","02","B2026-008",240),
                ("耐高温密封圈","密封圈,高温圈","黑色","高","B区","02","3","01","B2026-014",60),
                ("温湿度传感器","温湿度模块,传感器","白色","普通","C区","04","1","06","B2026-006",35),
                ("电机驱动模块","驱动板,L298N","红色","高","B区","01","2","03","B2026-019",18),
            ]
            now = datetime.now().isoformat(timespec="seconds")
            c.executemany("""INSERT INTO items(name,aliases,color,urgency,zone,shelf,level,slot,batch,quantity,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""", [r+(now,) for r in rows])
        if c.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
            c.executemany("INSERT INTO orders VALUES(?,?,?,?,?,?)", [
                ("O-1001","连接器组件",120,"今天 17:00","高","待排产"),
                ("O-1002","密封组件",60,"明天 12:00","普通","待排产"),
                ("O-1003","传感器组件",30,"明天 18:00","高","待排产")])
        if c.execute("SELECT COUNT(*) FROM equipment").fetchone()[0] == 0:
            c.executemany("INSERT INTO equipment VALUES(?,?,?,?,?,?)", [
                ("M-01","注塑机1号","运行",62.0,2.1,"温度略高，建议观察"),
                ("M-02","装配线2号","待检修",78.5,6.8,"振动偏高，建议停机检查"),
                ("M-03","包装机3号","运行",48.0,1.4,"状态正常")])
        if c.execute("SELECT COUNT(*) FROM quality").fetchone()[0] == 0:
            c.executemany("INSERT INTO quality VALUES(?,?,?,?)", [
                ("B2026-011",100,4,"尺寸偏差"),
                ("B2026-014",80,1,"外观划痕"),
                ("B2026-019",120,9,"焊点异常")])
        if c.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 0:
            c.executemany("INSERT INTO materials VALUES(?,?,?,?,?,?)", [
                ("SKU-01","连接器",80,100,3,"华东电子"),
                ("SKU-02","密封圈",220,80,5,"精密橡塑"),
                ("SKU-03","传感器",12,30,7,"智感科技")])

def log(kind, content):
    with db() as c:
        c.execute("INSERT INTO events(event_type,content,created_at) VALUES(?,?,?)",
                  (kind, content, datetime.now().isoformat(timespec="seconds")))

def item_rows():
    with db() as c:
        return c.execute("SELECT * FROM items ORDER BY id DESC").fetchall()


def calculate_bom_requirements():
    """根据订单和BOM计算物料总需求"""

    with db() as c:
        orders = c.execute("""
            SELECT
                o.id AS order_id,
                o.product,
                o.quantity,
                o.priority,
                o.due,
                b.sku,
                b.qty_per_unit,
                m.name AS material_name,
                m.stock,
                m.safety_stock,
                m.lead_days,
                m.supplier
            FROM orders o
            JOIN bom b ON o.product = b.product
            JOIN materials m ON b.sku = m.sku
        """).fetchall()

    result = {}

    for r in orders:
        sku = r["sku"]
        required = r["quantity"] * r["qty_per_unit"]

        if sku not in result:
            result[sku] = {
                "sku": sku,
                "material": r["material_name"],
                "total_required": 0,
                "stock": r["stock"],
                "safety_stock": r["safety_stock"],
                "lead_days": r["lead_days"],
                "supplier": r["supplier"],
                "orders": []
            }

        result[sku]["total_required"] += required

        result[sku]["orders"].append({
            "order_id": r["order_id"],
            "quantity": r["quantity"],
            "required": required,
            "priority": r["priority"],
            "due": r["due"]
        })

    for item in result.values():
        item["shortage"] = max(
            0, item["total_required"] - item["stock"]
        )

        item["remaining_stock"] = max(
            0, item["stock"] - item["total_required"]
        )

        item["safety_gap"] = max(
            0, item["safety_stock"] - item["stock"]
        )

    return list(result.values())

def generate_dynamic_production_plan():
    """综合订单优先级、BOM物料库存和设备状态生成动态排产建议"""

    with db() as c:
        orders = c.execute("""
            SELECT id, product, quantity, due, priority, status
            FROM orders
        """).fetchall()

        bom_rows = c.execute("""
            SELECT product, sku, qty_per_unit
            FROM bom
        """).fetchall()

        materials = c.execute("""
            SELECT sku, name, stock, safety_stock,
                   lead_days, supplier
            FROM materials
        """).fetchall()

        equipment = c.execute("""
            SELECT id, name, status, temperature,
                   vibration, note
            FROM equipment
        """).fetchall()

    # 建立物料库存字典
    stock_map = {
        m["sku"]: {
            "name": m["name"],
            "stock": float(m["stock"] or 0),
            "safety_stock": float(m["safety_stock"] or 0),
            "lead_days": m["lead_days"],
            "supplier": m["supplier"]
        }
        for m in materials
    }

    # 建立产品BOM字典
    bom_map = {}

    for b in bom_rows:
        bom_map.setdefault(b["product"], []).append({
            "sku": b["sku"],
            "qty_per_unit": float(b["qty_per_unit"])
        })

        # 产品与生产设备关联关系（演示工艺配置）
    product_equipment = {
        "连接器组件": ["装配线2号"],
        "传感器组件": ["注塑机1号"],
        "密封组件": ["包装机3号"]
    }

    # 建立设备状态字典
    equipment_map = {
        str(e["name"]): e for e in equipment
    }

    # 识别不可用设备
    unavailable_equipment = {}

    abnormal_status = [
        "故障", "待检修", "停机", "维修中", "异常"
    ]

    for equipment_name in set(
        name
        for names in product_equipment.values()
        for name in names
    ):
        e = equipment_map.get(equipment_name)

        if e is None:
            unavailable_equipment[equipment_name] = "未找到设备状态记录"
            continue

        status = str(e["status"] or "")
        note = str(e["note"] or "")

        if any(word in status for word in abnormal_status):
            unavailable_equipment[equipment_name] = (
                f"设备状态异常：{status}"
            )
            
    # 订单优先级
    priority_map = {
        "高": 0,
        "紧急": 0,
        "普通": 1,
        "低": 2
    }

    def due_rank(value):
        value = str(value or "")
        if "今天" in value:
            return (0, value)
        if "明天" in value:
            return (1, value)
        return (2, value)

    sorted_orders = sorted(
        orders,
        key=lambda o: (
            priority_map.get(str(o["priority"]), 1),
            due_rank(o["due"])
        )
    )

    # 仅在内存中模拟分配，不修改真实库存
    remaining_stock = {
        sku: data["stock"]
        for sku, data in stock_map.items()
    }

    plan = []

    for order in sorted_orders:

        product = order["product"]
        quantity = float(order["quantity"] or 0)
        bom_items = bom_map.get(product, [])

        reasons = []
        requirements = []
        can_produce = True
             # 检查订单关联设备
        required_equipment = product_equipment.get(product, [])
        if not required_equipment:
            can_produce = False
            reasons.append("未配置产品生产设备")
        blocked_equipment = []
        for equipment_name in required_equipment:
            if equipment_name in unavailable_equipment:
                can_produce = False
                blocked_equipment.append(equipment_name)

                reasons.append(
                    f"{equipment_name}不可用："
                    f"{unavailable_equipment[equipment_name]}"
                )
        if not bom_items:
            can_produce = False
            reasons.append("未找到产品BOM关系")

        # 检查该订单所需的全部物料
        for b in bom_items:
            sku = b["sku"]
            required = quantity * b["qty_per_unit"]

            if sku not in stock_map:
                can_produce = False
                reasons.append(f"{sku}未建立库存记录")
                continue

            available = remaining_stock[sku]

            requirements.append({
                "sku": sku,
                "required": required
            })

            if available < required:
                can_produce = False
                shortage = required - available
                reasons.append(
                    f"{stock_map[sku]['name']}缺料{shortage:g}"
                )

        # 只有设备可用且全部物料充足才模拟预留
        if can_produce:
            for item in requirements:
                remaining_stock[item["sku"]] -= item["required"]
            status = "可排产"
            reason = "设备正常，订单BOM物料需求满足"
        else:
            status = "暂缓排产"
            reason = "；".join(reasons)

        plan.append({
            "订单编号": order["id"],
            "产品": product,
            "订单数量": quantity,
            "关联设备": "、".join(required_equipment),
            "设备检查": (
                "设备异常"
                if blocked_equipment
                else "设备正常"
            ),
            "优先级": order["priority"],
            "交付时间": order["due"],
            "排产建议": status,
            "决策原因": reason
        })

    # 设备风险识别
    equipment_alerts = []

    abnormal_words = ["故障", "待检修", "停机", "维修", "异常"]

    for e in equipment:
        status = str(e["status"] or "")
        note = str(e["note"] or "")

        if any(word in status + note for word in abnormal_words):
            equipment_alerts.append({
                "设备": e["name"],
                "设备状态": status,
                "温度": e["temperature"],
                "振动": e["vibration"],
                "风险说明": note or "设备状态异常，请人工检查"
            })

    return plan, equipment_alerts

def find_items(q):
    # 文本标准化
    def norm(s):
        return re.sub(r"[\s，。！？、：；,.!?]", "", str(s or "")).lower()

    qn = norm(q)
    rows = item_rows()
    scored = []

    # 用户表达与数据库字段的语义映射
    color_words = {
        "红色": ["红色", "红"],
        "蓝色": ["蓝色", "蓝"],
        "白色": ["白色", "白"],
        "黑色": ["黑色", "黑"]
    }

    urgency_words = {
        "高": ["急件", "紧急", "加急", "优先", "高优先级"],
        "普通": ["普通", "一般", "常规"]
    }

    # 判断用户是否提出了颜色条件
    target_color = None
    for color, words in color_words.items():
        if any(w in qn for w in words):
            target_color = color
            break

    # 判断用户是否提出了紧急程度条件
    target_urgency = None
    for urgency, words in urgency_words.items():
        if any(w in qn for w in words):
            target_urgency = urgency
            break

    for r in rows:
        def val(key):
            return str(r[key] or "") if key in r.keys() else ""

        name = norm(val("name"))
        aliases = [
            norm(x) for x in re.split(
                r"[,，、;/；]", val("aliases")
            ) if norm(x)
        ]

        color = norm(val("color"))
        urgency = norm(val("urgency"))

        score = 0

        # 1. 名称匹配：权重最高
        if name and name in qn:
            score += 10

        # 2. 别名匹配
        for alias in aliases:
            if alias and alias in qn:
                score += 8

        # 3. 颜色匹配
        if target_color:
            if color == norm(target_color):
                score += 5
            else:
                score -= 3

        # 4. 紧急程度匹配
        if target_urgency:
            if urgency == norm(target_urgency):
                score += 5
            else:
                score -= 3

        # 5. 区域匹配
        zone = norm(val("zone"))
        if zone and zone in qn:
            score += 3

        # 6. 批次匹配
        batch = norm(val("batch"))
        if batch and batch in qn:
            score += 6

        # 7. 货架号匹配
        shelf = norm(val("shelf"))
        if shelf and shelf in qn:
            score += 3

        if score > 0:
            scored.append((score, r))

    # 按匹配得分排序
    scored.sort(key=lambda x: x[0], reverse=True)

    return [r for score, r in scored]




def classify(q):
    ql = str(q or "").strip().lower()

    # 1. 质量检测：优先识别高特征词
    if any(x in ql for x in [
        "质量", "缺陷", "不良", "检测",
        "批次异常", "不良率", "抽检",
        "瑕疵", "质量异常"
    ]):
        return "质量检测Agent"

    # 2. 设备运维
    if any(x in ql for x in [
        "设备", "故障", "维修", "温度",
        "振动", "停机", "运维"
    ]):
        return "设备运维Agent"

    # 3. 智能排产
    if any(x in ql for x in [
        "排产", "订单", "交期", "产能",
        "生产计划", "插单"
    ]):
        return "智能排产Agent"

    # 4. 供应链优化
    if any(x in ql for x in [
        "库存", "采购", "供应商",
        "补货", "缺料", "安全库存"
    ]):
        return "供应链优化Agent"

    # 5. 空间记忆：只保留明确的寻址特征
    if any(x in ql for x in [
        "在哪", "位置", "库位", "货架",
        "红色", "蓝色", "物品", "物料",
        "寻址", "找一下", "帮我找",
        "存放位置", "存在哪里"
    ]):
        return "空间记忆Agent"

    return "Master Agent"



# -------------------- Multi-Agent Planner（Day 1） --------------------
# 只负责识别复杂请求涉及哪些业务Agent；本阶段不执行多个Agent。
AGENT_KEYWORDS = {
    "设备运维Agent": [
        "设备", "故障", "维修", "温度", "振动", "停机", "运维",
        "装配线", "注塑机", "包装机"
    ],
    "供应链优化Agent": [
        "库存", "采购", "供应商", "补货", "缺料", "安全库存",
        "原材料", "物料不足", "库存不足"
    ],
    "质量检测Agent": [
        "质量", "缺陷", "不良", "检测", "批次异常", "不良率",
        "抽检", "瑕疵", "质量异常"
    ],
    "智能排产Agent": [
        "排产", "订单", "交期", "产能", "生产计划", "插单",
        "紧急订单", "延期"
    ],
    "空间记忆Agent": [
        "在哪", "位置", "库位", "货架", "红色急件箱",
        "寻址", "帮我找", "存放位置", "存在哪里"
    ],
}

# 复杂任务中先检查设备与物料约束，再检查质量，最后形成排产建议。
AGENT_EXECUTION_ORDER = [
    "设备运维Agent",
    "供应链优化Agent",
    "质量检测Agent",
    "智能排产Agent",
    "空间记忆Agent",
]


def plan_agents(q):
    """根据用户请求识别涉及的业务Agent，返回去重后的有序列表。"""
    ql = str(q or "").strip().lower()
    if not ql:
        return []

    selected = []
    for agent in AGENT_EXECUTION_ORDER:
        keywords = AGENT_KEYWORDS[agent]
        if any(keyword.lower() in ql for keyword in keywords):
            selected.append(agent)

    # 兜底：沿用原有分类器，避免普通请求无法获得处理入口。
    if not selected:
        original_agent = classify(q)
        if original_agent in AGENT_KEYWORDS:
            selected = [original_agent]

    return selected


def detect_agents(q):
    """识别一句话中涉及的多个业务Agent"""

    agent_keywords = {
        "设备运维Agent": [
            "设备", "故障", "维修", "温度",
            "振动", "停机", "运维"
        ],
        "供应链优化Agent": [
            "库存", "采购", "供应商",
            "补货", "缺料", "安全库存",
            "原材料"
        ],
        "智能排产Agent": [
            "排产", "订单", "交期", "产能",
            "生产计划", "插单"
        ],
        "质量检测Agent": [
            "质量", "缺陷", "不良",
            "检测", "批次异常", "抽检"
        ],
        "空间记忆Agent": [
            "在哪", "位置", "库位", "货架",
            "红色", "蓝色", "寻址"
        ]
    }

    detected = []

    for agent, keywords in agent_keywords.items():
        if any(word in q for word in keywords):
            detected.append(agent)

    return detected



def run_agent(q, forced_agent=None):
    agent = forced_agent or classify(q)
    logs=[f"Master Agent：识别用户请求，初步分派至 {agent}。"]
   
    if agent == "空间记忆Agent":
        found = find_items(q)

        if not found:
            answer = (
                "暂时没有找到匹配物品。"
                "请补充物品名称、颜色、批次或大致区域。"
            )

        elif len(found) > 1:
            # 多个候选结果，不直接选择第一条
            candidates = found[:5]

            answer = "找到多个候选物品，请确认你要查找的是哪一个：\n"

            for i, r in enumerate(candidates, 1):
                answer += (
                    f"\n{i}. {r['name']}"
                    f"（批次：{r['batch']}）"
                    f"（颜色：{r['color']}）"
                )

            answer += (
                "\n\n请补充物品名称或批次，"
                "确认后再查询具体库位。"
            )

        else:
            # 唯一匹配，返回完整位置
            r = found[0]
            answer = (
                f"找到物品：{r['name']}\n"
                f"批次：{r['batch']}\n"
                f"位置：{r['zone']}区 / "
                f"{r['shelf']}号货架 / "
                f"第{r['level']}层 / "
                f"{r['slot']}号位\n"
                f"库存：{r['quantity']}"
            )

        logs += [
            "空间记忆Agent：对物品名称、别名、颜色、批次和库位字段进行检索。",
            "记忆库：读取SQLite结构化记录。"
        ]


    elif agent=="智能排产Agent":
        with db() as c: rows=c.execute("SELECT * FROM orders ORDER BY CASE priority WHEN '高' THEN 0 ELSE 1 END, due").fetchall()
        answer="模拟排产建议（演示数据）：\n"+ "\n".join([f"- {r['id']}｜{r['product']} × {r['quantity']}｜交期：{r['due']}｜优先级：{r['priority']}｜状态：{r['status']}" for r in rows])
        answer += "\n建议先处理高优先级且交期较近的订单；实际排程仍需接入工序节拍、设备日历和换线时间。"
        logs += ["排产Agent：按优先级与交期排序订单。","排产规则：当前为规则模拟，未连接真实MES。"]
    elif agent=="设备运维Agent":
        with db() as c: rows=c.execute("SELECT * FROM equipment ORDER BY vibration DESC").fetchall()
        answer="设备状态（演示数据）：\n"+ "\n".join([f"- {r['id']} {r['name']}：{r['status']}；温度 {r['temperature']}℃；振动 {r['vibration']}；备注：{r['note']}" for r in rows])
        answer += "\n建议优先复核 M-02 的振动异常；以上为模拟阈值提示，不构成真实设备诊断。"
        logs += ["设备运维Agent：读取设备状态与模拟传感指标。","运维规则：异常项按振动值排序，输出检查建议。"]
    elif agent=="质量检测Agent":
        with db() as c: rows=c.execute("SELECT * FROM quality ORDER BY defects DESC").fetchall()
        answer="质量检测记录（演示数据）：\n"+ "\n".join([f"- {r['batch']}：抽检 {r['inspected']} 件，不良 {r['defects']} 件，缺陷：{r['defect_type']}，不良率 {r['defects']/max(1,r['inspected'])*100:.1f}%" for r in rows])
        answer += "\n建议优先复核不良数量较高的批次，并关联供应商、工序和设备记录进行追溯。"
        logs += ["质量Agent：统计批次抽检与缺陷记录。","质量规则：按不良数量排序，计算模拟不良率。"]
    elif agent == "供应链优化Agent":
        with db() as c: rows=c.execute("SELECT * FROM materials ORDER BY stock*1.0/CASE WHEN safety_stock=0 THEN 1 ELSE safety_stock END ASC").fetchall()
        answer="库存与采购建议（演示数据）：\n"+ "\n".join([f"- {r['sku']} {r['name']}：库存 {r['stock']}，安全库存 {r['safety_stock']}，交期 {r['lead_days']}天，供应商：{r['supplier']}；"+("低于安全库存，建议评估补货" if r['stock']<r['safety_stock'] else "库存暂高于安全库存") for r in rows])
        answer += "\n采购量需结合未来订单需求和供应商最小起订量进一步计算。"
        logs += ["供应链Agent：检查库存与安全库存阈值。","供应链规则：识别低于安全库存的物料。"]
    else:
        answer = "暂时无法识别具体业务类型。请补充设备、订单、库存、质量或物品位置等关键词。"
        logs += ["Master Agent：未匹配到明确业务Agent，未调用业务模块。"]
    log(agent, q+" | "+answer[:500])
    return agent, answer, logs


def build_decision_summary():
    """综合设备、库存和订单数据，生成可解释的风险决策建议。"""

    with db() as c:
        equipment = c.execute(
            "SELECT * FROM equipment"
        ).fetchall()

        materials = c.execute(
            "SELECT * FROM materials"
        ).fetchall()

        orders = c.execute("""
            SELECT * FROM orders
            ORDER BY
            CASE priority WHEN '高' THEN 0 ELSE 1 END,
            due
        """).fetchall()

    lines = []
    lines.append("一、综合风险识别")

    # 1. 设备风险
    equipment_risks = [
        r for r in equipment
        if r["status"] != "运行"
        or r["vibration"] >= 5
        or r["temperature"] >= 75
    ]

    if equipment_risks:
        lines.append("【设备风险】")
        for r in equipment_risks:
            lines.append(
                f"- {r['id']} {r['name']}："
                f"状态={r['status']}，"
                f"温度={r['temperature']}℃，"
                f"振动={r['vibration']}"
            )
    else:
        lines.append("【设备风险】未发现明显异常")

    # 2. 物料风险
    material_risks = [
        r for r in materials
        if r["stock"] < r["safety_stock"]
    ]

    if material_risks:
        lines.append("【物料风险】")
        for r in material_risks:
            gap = r["safety_stock"] - r["stock"]
            lines.append(
                f"- {r['sku']} {r['name']}："
                f"库存不足，低于安全库存 {gap} 件，"
                f"供应商={r['supplier']}，"
                f"采购交期={r['lead_days']}天"
            )
    else:
        lines.append("【物料风险】库存均达到安全库存")

    # 3. 订单优先级
    lines.append("【订单优先级】")
    for r in orders:
        lines.append(
            f"- {r['id']} {r['product']} × {r['quantity']}："
            f"交期={r['due']}，"
            f"优先级={r['priority']}，"
            f"状态={r['status']}"
        )

    # 4. 综合决策建议
    lines.append("\n二、Master Agent综合决策")

    if equipment_risks:
        lines.append(
            "1. 设备：优先安排异常设备检查，"
            "确认维修完成前不建议将新任务分配给该设备。"
        )

    if material_risks:
        lines.append(
            "2. 供应链：对低于安全库存的物料启动补货评估，"
            "并核实供应商交期。"
        )

    high_orders = [
        r for r in orders
        if r["priority"] == "高"
    ]

    if high_orders:
        lines.append(
            "3. 排产：优先评估高优先级订单，"
            "同时核对设备和物料约束。"
        )

    lines.append(
        "4. 执行前置条件：需要进一步核实订单与物料的BOM关系、"
        "工艺路线、设备产能及维修时间，"
        "再形成可执行生产计划。"
    )

    lines.append(
        "\n说明：以上为基于SQLite演示数据的规则决策，"
        "物料安全库存缺口不等于订单实际需求量。"
    )

    return "\n".join(lines)


def dispatch_agents(q):
    """Master Agent规划后，按顺序调用各业务Agent并汇总结果。"""
    planned = plan_agents(q)

    if len(planned) < 2:
        return run_agent(q)

    combined_logs = [
        "Master Agent：识别到复杂制造任务。",
        f"Task Planner：拆解为 {len(planned)} 个子任务。",
    ]
    sections = []

    for index, agent_name in enumerate(planned, 1):
        combined_logs.append(
            f"Agent Dispatcher：正在调用第 {index}/{len(planned)} 个子任务：{agent_name}。"
        )
        actual_agent, result, agent_logs = run_agent(q, forced_agent=agent_name)
        sections.append(f"【{actual_agent}执行结果】\n{result}")
        combined_logs.extend(agent_logs)

    combined_logs.append("Master Agent：已收集全部子Agent结果并完成汇总。")
    decision_result = build_decision_summary()
    combined_logs.append(
    "Master Agent：综合设备、库存和订单结果，生成风险决策建议。"
)
    combined_answer = (
    "已完成多Agent协同分析。以下结果基于当前SQLite演示数据：\n\n"
    + "\n\n".join(sections)
    + "\n\n【综合决策报告】\n"
    + decision_result
)
    log("多Agent协同执行", q + " | 已调用：" + "、".join(planned))
    return "多Agent协同执行", combined_answer, combined_logs

test_q = "明天有一个紧急订单，但是装配设备出现故障，原材料库存也不足"

print("识别结果：", detect_agents(test_q))
init_db()


st.markdown("""
<style>
.block-container {padding-top: 1.5rem; max-width: 1400px;}
[data-testid="stMetric"] {background: #f6f8fb; padding: 14px; border-radius: 12px;}
.small-muted {color:#718096;font-size:0.85rem}
</style>
""", unsafe_allow_html=True)

st.title("📦 MemFind 2.0")
st.caption("面向柔性制造与仓储供应链的空间语义记忆 Agent｜可运行模拟原型")

with db() as c:
    item_n=c.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    order_n=c.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    equip_n=c.execute("SELECT COUNT(*) FROM equipment").fetchone()[0]
    low_n=c.execute("SELECT COUNT(*) FROM materials WHERE stock < safety_stock").fetchone()[0]

m1,m2,m3,m4=st.columns(4)
m1.metric("记忆物品",item_n)
m2.metric("待处理订单",order_n)
m3.metric("设备记录",equip_n)
m4.metric("低库存物料",low_n)

tabs=st.tabs(["智能体工作台","空间记忆库","制造业务看板","运行记录"])

with tabs[0]:
    st.subheader("用自然语言描述你的任务")
    st.write("示例：帮我找红色急件箱｜查看设备故障｜哪些物料低于安全库存？｜分析质量异常批次")
    if "history" not in st.session_state: st.session_state.history=[]
    q=st.chat_input("例如：帮我找红色急件箱，它在哪个货架？")
    if q:
        agent, answer, logs = dispatch_agents(q)
        st.session_state.history.append((q,agent,answer,logs))
    for q0,agent,answer,logs in reversed(st.session_state.history):
        with st.chat_message("user"): st.write(q0)
        with st.chat_message("assistant"):
            st.caption("调度结果："+agent)
            st.write(answer)
            with st.expander("查看Agent执行过程"):
                for x in logs: st.write("• "+x)
    st.info("当前版本使用可解释的规则路由与SQLite模拟数据；尚未接入真实大模型、MES、ERP或实体小车。")

with tabs[1]:
    st.subheader("空间语义记忆库")
    rows=item_rows()
    st.dataframe([dict(r) for r in rows], use_container_width=True, hide_index=True)
    st.markdown("#### 新增一条物品记忆")
    with st.form("add_item"):
        a,b,c1=st.columns(3)
        name=a.text_input("物品名称")
        aliases=b.text_input("别名（逗号分隔）")
        color=c1.text_input("颜色")
        d,e,f=st.columns(3)
        zone=d.text_input("区域", "A区")
        shelf=e.text_input("货架", "01")
        level=f.text_input("层", "1")
        g,h,i=st.columns(3)
        slot=g.text_input("货位", "01")
        batch=h.text_input("批次")
        qty=i.number_input("库存数量", min_value=0, value=1)
        urgency=st.selectbox("紧急程度",["普通","高"])
        submitted=st.form_submit_button("保存记忆")
        if submitted and name:
            with db() as conn:
                conn.execute("INSERT INTO items(name,aliases,color,urgency,zone,shelf,level,slot,batch,quantity,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                             (name,aliases,color,urgency,zone,shelf,level,slot,batch,int(qty),datetime.now().isoformat(timespec="seconds")))
            log("记忆写入",f"新增物品：{name}")
            st.success("已保存。刷新页面后可检索。")
    if st.button("恢复演示数据（清空后重置）"):
        if DB_PATH.exists(): DB_PATH.unlink()
        init_db()
        st.rerun()
    # ===== 设备故障联动测试 =====
st.subheader("设备故障模拟测试")

def set_demo_equipment_status(name, status, note):
    with db() as c:
        cursor = c.execute(
            """
            UPDATE equipment
            SET status = ?, note = ?
            WHERE name = ?
            """,
            (status, note, name)
        )

    if cursor.rowcount == 0:
        st.error(f"没有找到设备：{name}")
    else:
        st.success(f"{name}状态已修改为：{status}")


col1, col2, col3 = st.columns(3)
if st.button("恢复全部设备正常状态"):
    with db() as c:
        c.execute("""
            UPDATE equipment
            SET status = '运行',
                note = '设备状态正常'
        """)

    st.success("全部设备已恢复正常！")
    st.rerun()

with col1:
    if st.button("模拟装配线故障"):
        set_demo_equipment_status(
            "装配线2号",
            "待检修",
            "模拟故障：设备振动异常"
        )

with col2:
    if st.button("恢复装配线"):
        set_demo_equipment_status(
            "装配线2号",
            "运行",
            "设备维修完成，恢复运行"
        )

with col3:
    if st.button("模拟包装机故障"):
        set_demo_equipment_status(
            "包装机3号",
            "待检修",
            "模拟故障：设备异常停机"
        )
        st.success("包装机3号故障模拟成功！")
        st.return()

st.divider()

with tabs[2]:
    # ===== BOM模块测试 =====
    st.divider()
st.subheader("BOM物料需求计算测试")

if st.button("开始BOM测试"):

    bom_results = calculate_bom_requirements()

    if not bom_results:
        st.warning("没有查询到BOM数据，请检查订单和BOM关系。")

    else:
        st.success("BOM计算函数执行成功！")

        test_data = []

        for item in bom_results:
            test_data.append({
                "物料编号": item["sku"],
                "物料名称": item["material"],
                "订单需求": item["total_required"],
                "当前库存": item["stock"],
                "实际缺料": item["shortage"],
                "安全库存": item["safety_stock"],
                "安全库存缺口": item["safety_gap"]
            })

        st.dataframe(test_data, use_container_width=True)

        st.write("测试汇总")

        total_shortage = sum(
            x["shortage"] for x in bom_results
        )

        st.metric("实际缺料总量", total_shortage)

        st.success("BOM物料需求测试完成！")
    st.subheader("制造业务模拟数据")
    c1,c2=st.columns(2)
    with c1:
        st.markdown("**生产订单**")
        with db() as conn: st.dataframe([dict(x) for x in conn.execute("SELECT * FROM orders")], use_container_width=True, hide_index=True)
        st.markdown("**设备状态**")
        with db() as conn: st.dataframe([dict(x) for x in conn.execute("SELECT * FROM equipment")], use_container_width=True, hide_index=True)
    with c2:
        st.markdown("**质量批次**")
        with db() as conn: st.dataframe([dict(x) for x in conn.execute("SELECT * FROM quality")], use_container_width=True, hide_index=True)
        st.markdown("**库存与供应商**")
        with db() as conn: st.dataframe([dict(x) for x in conn.execute("SELECT * FROM materials")], use_container_width=True, hide_index=True)
    st.divider()

st.subheader("动态生产计划与综合决策")

st.write(
    "系统综合订单优先级、交付时间、"
    "BOM物料需求及设备状态，生成动态排产建议。"
)

if st.button("生成动态生产计划"):

    plan, equipment_alerts = generate_dynamic_production_plan()

    if plan:

        st.success("动态生产计划生成成功！")

        ready = sum(
            1 for x in plan if x["排产建议"] == "可排产"
        )

        hold = len(plan) - ready

        c1, c2, c3 = st.columns(3)

        c1.metric("订单总数", len(plan))
        c2.metric("建议排产", ready)
        c3.metric("暂缓排产", hold)

        st.write("### 订单排产建议")

        st.dataframe(
            plan,
            use_container_width=True,
            hide_index=True
        )

        st.write("### 设备风险预警")

        if equipment_alerts:

            st.warning("发现设备异常，需要优先检查。")

            st.dataframe(
                equipment_alerts,
                use_container_width=True,
                hide_index=True
            )

        else:
            st.success("当前未发现符合异常规则的设备。")

        st.info(
            "以上为基于SQLite演示数据的模拟排产建议。"
            "正式生产前仍需核实设备产能、工艺路线和物料供应情况。"
        )

    else:
        st.warning("当前没有可用于排产的订单数据。")
        
with tabs[3]:
    st.subheader("Agent运行记录")
    with db() as conn: ev=conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100").fetchall()
    if ev: st.dataframe([dict(x) for x in ev], use_container_width=True, hide_index=True)
    else: st.write("暂无运行记录。先在智能体工作台发起一次任务。")

st.divider()
st.caption("MemFind 2.0 Prototype · 演示数据仅用于功能验证，不代表真实工厂运行结果。")
