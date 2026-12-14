# -*- coding: utf-8 -*-
"""SQLite 数据库初始化、迁移、演示数据与智能菜单。"""
from __future__ import annotations

import hashlib
import io
import os
import sqlite3
from datetime import date

from PIL import Image, ImageDraw
from werkzeug.security import generate_password_hash

from config import BASE_DIR, DB_PATH
from intelligence import build_daily_menu, health_score, suggest_dish

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'chef', 'user')),
    display_name  TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS categories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS dishes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    category_id  INTEGER NOT NULL REFERENCES categories(id),
    price        REAL NOT NULL CHECK (price >= 0),
    stock        REAL NOT NULL DEFAULT 0 CHECK (stock >= 0),
    image_path   TEXT,
    description  TEXT NOT NULL DEFAULT '',
    dish_type    TEXT NOT NULL DEFAULT '其他',
    price_mode   TEXT NOT NULL DEFAULT 'piece',
    unit_label   TEXT NOT NULL DEFAULT '份',
    default_qty  REAL NOT NULL DEFAULT 1,
    calories     REAL NOT NULL DEFAULT 0,
    protein      REAL NOT NULL DEFAULT 0,
    fat          REAL NOT NULL DEFAULT 0,
    carbs        REAL NOT NULL DEFAULT 0,
    fiber        REAL NOT NULL DEFAULT 0,
    sodium       REAL NOT NULL DEFAULT 0,
    vitamin      REAL NOT NULL DEFAULT 0,
    mineral      REAL NOT NULL DEFAULT 0,
    health_score INTEGER NOT NULL DEFAULT 0,
    taste        TEXT NOT NULL DEFAULT '咸鲜',
    tags         TEXT NOT NULL DEFAULT '',
    is_active    INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS orders (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no   TEXT NOT NULL UNIQUE,
    chef_id    INTEGER NOT NULL REFERENCES users(id),
    total      REAL NOT NULL,
    item_count REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS order_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id    INTEGER NOT NULL REFERENCES dishes(id),
    dish_name  TEXT NOT NULL,
    unit_price REAL NOT NULL,
    quantity   REAL NOT NULL,
    subtotal   REAL NOT NULL,
    price_mode TEXT NOT NULL DEFAULT 'piece',
    unit_label TEXT NOT NULL DEFAULT '份'
);

CREATE TABLE IF NOT EXISTS daily_menus (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    menu_date     TEXT NOT NULL UNIQUE,
    note          TEXT NOT NULL DEFAULT '',
    total_calories REAL NOT NULL DEFAULT 0,
    total_protein REAL NOT NULL DEFAULT 0,
    total_fat     REAL NOT NULL DEFAULT 0,
    total_carbs   REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS daily_menu_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    menu_id    INTEGER NOT NULL REFERENCES daily_menus(id) ON DELETE CASCADE,
    dish_id    INTEGER NOT NULL REFERENCES dishes(id) ON DELETE CASCADE,
    dish_type  TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    UNIQUE(menu_id, dish_id)
);

CREATE TABLE IF NOT EXISTS app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dishes_category ON dishes(category_id);
CREATE INDEX IF NOT EXISTS idx_orders_chef ON orders(chef_id, created_at);
"""

DEFAULT_SETTINGS = {"weigh_rate": "1.88"}


def get_setting(conn, key, default=""):
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO app_settings(key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )
    conn.commit()


SEED_USERS = [
    ("admin", "admin123", "admin", "食堂管理员"),
    ("chef", "chef123", "chef", "张厨师"),
    ("user", "user123", "user", "同学用户"),
]

SEED_CATEGORIES = ["中式热菜", "面食主食", "汤品", "饮品", "清爽小菜", "称重自选"]

# 名称 / 分类 / 单价 / 库存 / 简介 / 荤素 / 口味 / 计价模式 / 单位 / 默认数量
SEED_DISHES = [
    ("番茄炒蛋", "中式热菜", 12.0, 30, "酸甜可口，经典家常菜", "荤菜", "酸甜", "piece", "份", 1),
    ("红烧肉", "中式热菜", 18.0, 20, "肥瘦相间，慢火炖制", "荤菜", "咸鲜", "piece", "份", 1),
    ("宫保鸡丁", "中式热菜", 16.0, 25, "微辣带甜，花生香脆", "荤菜", "辣", "piece", "份", 1),
    ("香煎鸡胸肉", "中式热菜", 17.0, 24, "高蛋白低脂，健身首选", "荤菜", "清淡", "piece", "份", 1),
    ("糖醋排骨", "中式热菜", 22.0, 16, "酸甜浓香，经典下饭菜", "荤菜", "甜", "piece", "份", 1),
    ("清蒸鲈鱼", "中式热菜", 24.0, 14, "鲜嫩少油，富含优质蛋白", "荤菜", "清淡", "piece", "份", 1),
    ("清炒时蔬", "中式热菜", 8.0, 40, "当日时令蔬菜", "素菜", "清淡", "piece", "份", 1),
    ("蒜蓉西兰花", "中式热菜", 10.0, 32, "高纤维，蒜香浓郁", "素菜", "咸鲜", "piece", "份", 1),
    ("醋溜土豆丝", "中式热菜", 7.0, 36, "酸爽脆口，开胃下饭", "素菜", "酸甜", "piece", "份", 1),
    ("清炒菠菜", "中式热菜", 8.0, 30, "补铁高纤维，清爽少油", "素菜", "清淡", "piece", "份", 1),
    ("麻婆豆腐", "中式热菜", 11.0, 28, "麻辣鲜香，植物蛋白丰富", "素菜", "辣", "piece", "份", 1),
    ("凉拌黄瓜", "清爽小菜", 6.0, 28, "蒜香爽口", "素菜", "清淡", "piece", "份", 1),
    ("牛肉面", "面食主食", 15.0, 18, "现煮牛肉汤底", "主食", "咸鲜", "piece", "份", 1),
    ("米饭", "面食主食", 2.0, 100, "东北大米", "主食", "咸鲜", "piece", "份", 1),
    ("杂粮饭", "面食主食", 3.0, 80, "燕麦糙米混合，高纤维", "主食", "清淡", "piece", "份", 1),
    ("紫菜蛋花汤", "汤品", 5.0, 35, "清淡鲜香", "汤品", "清淡", "piece", "份", 1),
    ("冰镇可乐", "饮品", 4.0, 60, "330ml 罐装", "饮品", "甜", "piece", "份", 1),
    ("鲜榨橙汁", "饮品", 8.0, 40, "富含维生素 C", "饮品", "甜", "piece", "份", 1),
    ("称重·蒜香鱼片", "称重自选", 0, 600, "参与整盘称重，鱼肉高蛋白", "荤菜", "清淡", "weight", "g", 150),
    ("称重·清爽沙拉", "称重自选", 0, 800, "参与整盘称重，多种时蔬搭配", "素菜", "清淡", "weight", "g", 200),
]

SAMPLE_DIR = os.path.join(BASE_DIR, "static", "samples")


def get_db():
    """打开一个数据库连接，行以字典方式访问。"""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_column(conn, table, column, definition):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(%s)" % table).fetchall()}
    if column not in columns:
        conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, definition))


def _migrate_users_role(conn):
    """旧版本的 users 表 CHECK 只允许 admin/chef，需要重建以加入 user。"""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
    ).fetchone()
    if not row or "'user'" in (row["sql"] or ""):
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DROP TABLE IF EXISTS users_old")
    conn.execute("ALTER TABLE users RENAME TO users_old")
    conn.execute(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'chef', 'user')),
            display_name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
        """
    )
    conn.execute(
        "INSERT INTO users(id, username, password_hash, role, display_name, created_at) "
        "SELECT id, username, password_hash, role, display_name, created_at FROM users_old"
    )
    conn.execute("DROP TABLE users_old")
    conn.execute("PRAGMA foreign_keys = ON")


def _migrate(conn):
    _migrate_users_role(conn)
    dish_columns = [
        ("dish_type", "TEXT NOT NULL DEFAULT '其他'"),
        ("price_mode", "TEXT NOT NULL DEFAULT 'piece'"),
        ("unit_label", "TEXT NOT NULL DEFAULT '份'"),
        ("default_qty", "REAL NOT NULL DEFAULT 1"),
        ("calories", "REAL NOT NULL DEFAULT 0"),
        ("protein", "REAL NOT NULL DEFAULT 0"),
        ("fat", "REAL NOT NULL DEFAULT 0"),
        ("carbs", "REAL NOT NULL DEFAULT 0"),
        ("fiber", "REAL NOT NULL DEFAULT 0"),
        ("sodium", "REAL NOT NULL DEFAULT 0"),
        ("vitamin", "REAL NOT NULL DEFAULT 0"),
        ("mineral", "REAL NOT NULL DEFAULT 0"),
        ("health_score", "INTEGER NOT NULL DEFAULT 0"),
        ("taste", "TEXT NOT NULL DEFAULT '咸鲜'"),
        ("tags", "TEXT NOT NULL DEFAULT ''"),
        ("is_active", "INTEGER NOT NULL DEFAULT 1"),
        ("updated_at", "TEXT"),
    ]
    for column, definition in dish_columns:
        _ensure_column(conn, "dishes", column, definition)
    conn.execute("UPDATE dishes SET updated_at=datetime('now','localtime') WHERE updated_at IS NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dishes_type ON dishes(dish_type, is_active)")
    _ensure_column(conn, "order_items", "price_mode", "TEXT NOT NULL DEFAULT 'piece'")
    _ensure_column(conn, "order_items", "unit_label", "TEXT NOT NULL DEFAULT '份'")
    # 称重菜品不再按单品克价计价，统一使用管理员设置的整盘克单价
    conn.execute("UPDATE dishes SET price=0 WHERE price_mode='weight' AND price<>0")

    # 旧菜品缺失营养值时用智能估算补齐
    rows = conn.execute(
        "SELECT id, name, dish_type, calories FROM dishes"
    ).fetchall()
    for row in rows:
        if float(row["calories"] or 0) <= 0:
            suggestion = suggest_dish(row["name"])
            n = suggestion["nutrition"]
            conn.execute(
                "UPDATE dishes SET dish_type=?, taste=?, tags=?, calories=?, protein=?, fat=?, "
                "carbs=?, fiber=?, sodium=?, vitamin=?, mineral=?, health_score=? WHERE id=?",
                (
                    suggestion["dish_type"], suggestion["taste"], suggestion["tags"],
                    n["calories"], n["protein"], n["fat"], n["carbs"], n["fiber"],
                    n["sodium"], n["vitamin"], n["mineral"], n["health_score"], row["id"],
                ),
            )
    conn.commit()


# ---------------------------------------------------------------------------
# 样品图片：不依赖外部素材，用 Pillow 生成清爽的餐盘示意图
# ---------------------------------------------------------------------------
TYPE_COLORS = {
    "荤菜": [(255, 186, 105), (229, 115, 79), (196, 78, 63)],
    "素菜": [(126, 208, 143), (76, 170, 112), (201, 231, 150)],
    "主食": [(247, 203, 116), (232, 168, 92), (219, 143, 74)],
    "汤品": [(160, 205, 238), (110, 166, 216), (205, 229, 246)],
    "饮品": [(168, 199, 245), (121, 165, 229), (211, 227, 251)],
    "小菜": [(172, 214, 145), (122, 184, 108), (226, 207, 139)],
    "其他": [(199, 195, 226), (156, 150, 205), (222, 218, 240)],
}

TASTE_ACCENT = {
    "辣": (239, 91, 79),
    "甜": (243, 146, 178),
    "清淡": (89, 199, 185),
    "酸甜": (250, 174, 82),
    "咸鲜": (132, 171, 214),
}


def make_sample_image_bytes(dish):
    """生成一张 320x320 的菜品样品图，返回 BytesIO。"""
    name = str(dish.get("name") or "菜品")
    dtype = str(dish.get("dish_type") or "其他")
    taste = str(dish.get("taste") or "咸鲜")
    colors = TYPE_COLORS.get(dtype, TYPE_COLORS["其他"])
    accent = TASTE_ACCENT.get(taste, TASTE_ACCENT["咸鲜"])
    digest = hashlib.md5(name.encode("utf-8")).digest()

    size = 320
    img = Image.new("RGB", (size, size), (247, 251, 255))
    draw = ImageDraw.Draw(img)
    # 背景装饰圆
    for i in range(4):
        x = 30 + (digest[i] % 4) * 78
        y = 24 + (digest[i + 4] % 4) * 74
        r = 22 + (digest[i + 6] % 18)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(236, 244, 253))

    # 盘子与阴影
    draw.ellipse((38, 52, 286, 282), fill=(226, 233, 242))
    draw.ellipse((32, 42, 280, 272), fill=(255, 255, 255), outline=(223, 231, 240), width=3)
    draw.ellipse((56, 66, 256, 248), fill=(250, 252, 255), outline=(238, 242, 248), width=2)

    # 食物主体：用哈希决定位置，保证同一菜品每次生成都一样
    count = 7 + digest[0] % 4
    for i in range(count):
        b1, b2, b3 = digest[i % 16], digest[(i + 3) % 16], digest[(i + 7) % 16]
        cx = 80 + (b1 % 15) * 11
        cy = 88 + (b2 % 14) * 10
        w = 26 + (b3 % 20)
        h = 18 + (b1 % 16)
        color = colors[i % len(colors)]
        if i % 3 == 0:
            draw.rounded_rectangle((cx, cy, cx + w, cy + h), radius=8, fill=color)
        else:
            draw.ellipse((cx, cy, cx + w, cy + h), fill=color)

    # 口味点缀
    for i in range(6):
        x = 78 + (digest[(i + 9) % 16] % 17) * 10
        y = 92 + (digest[(i + 12) % 16] % 14) * 10
        draw.ellipse((x, y, x + 7, y + 7), fill=accent)

    # 餐盘高光
    draw.arc((48, 58, 264, 256), start=200, end=290, fill=(255, 255, 255), width=4)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


def ensure_sample_images(conn):
    """为没有上传参考图的菜品生成样品图并写入 image_path。"""
    os.makedirs(SAMPLE_DIR, exist_ok=True)
    rows = conn.execute("SELECT id, name, dish_type, taste, image_path FROM dishes").fetchall()
    changed = False
    for row in rows:
        current = row["image_path"] or ""
        if current and not current.startswith("/static/samples/"):
            continue  # 管理员上传的真实参考图，保留
        filename = "dish_%d.png" % row["id"]
        path = os.path.join(SAMPLE_DIR, filename)
        if not os.path.exists(path):
            with open(path, "wb") as fh:
                fh.write(make_sample_image_bytes(dict(row)).getvalue())
        new_url = "/static/samples/" + filename
        if current != new_url:
            conn.execute(
                "UPDATE dishes SET image_path=? WHERE id=?", (new_url, row["id"])
            )
            changed = True
    if changed:
        conn.commit()


# ---------------------------------------------------------------------------
# 每日菜单
# ---------------------------------------------------------------------------
def generate_daily_menu(conn, menu_date=None):
    """生成并覆盖指定日期的智能菜单（默认今天）。"""
    menu_date = menu_date or date.today().isoformat()
    dishes = [
        dict(row)
        for row in conn.execute(
            "SELECT d.*, c.name AS category_name FROM dishes d "
            "LEFT JOIN categories c ON c.id=d.category_id WHERE d.is_active=1"
        ).fetchall()
    ]
    result = build_daily_menu(dishes, menu_date, meat_count=5, veg_count=5)

    old = conn.execute("SELECT id FROM daily_menus WHERE menu_date=?", (menu_date,)).fetchone()
    if old:
        conn.execute("DELETE FROM daily_menu_items WHERE menu_id=?", (old["id"],))
        conn.execute("DELETE FROM daily_menus WHERE id=?", (old["id"],))

    totals = result["totals"]
    cur = conn.execute(
        "INSERT INTO daily_menus(menu_date, note, total_calories, total_protein, total_fat, total_carbs) "
        "VALUES (?,?,?,?,?,?)",
        (
            menu_date, result["analysis"], totals["calories"], totals["protein"],
            totals["fat"], totals["carbs"],
        ),
    )
    menu_id = cur.lastrowid
    conn.executemany(
        "INSERT INTO daily_menu_items(menu_id, dish_id, dish_type, sort_order) VALUES (?,?,?,?)",
        [
            (menu_id, item["dish_id"], item["dish_type"], item["sort_order"])
            for item in result["items"]
        ],
    )
    conn.commit()
    result["menu_date"] = menu_date
    return result


def ensure_daily_menu(conn):
    today = date.today().isoformat()
    if not conn.execute("SELECT 1 FROM daily_menus WHERE menu_date=?", (today,)).fetchone():
        generate_daily_menu(conn, today)


def get_daily_menu(conn, menu_date=None):
    """读取某日菜单；不存在时返回 None。"""
    menu_date = menu_date or date.today().isoformat()
    menu = conn.execute("SELECT * FROM daily_menus WHERE menu_date=?", (menu_date,)).fetchone()
    if not menu:
        return None
    rows = conn.execute(
        "SELECT d.id AS dish_id, d.name, d.image_path, d.price, d.price_mode, d.unit_label, "
        "d.calories, d.protein, d.fat, d.carbs, d.fiber, d.taste, d.dish_type, "
        "d.category_id, c.name AS category_name, i.dish_type AS menu_type, i.sort_order "
        "FROM daily_menu_items i JOIN dishes d ON d.id=i.dish_id "
        "LEFT JOIN categories c ON c.id=d.category_id "
        "WHERE i.menu_id=? ORDER BY i.sort_order",
        (menu["id"],),
    ).fetchall()
    items = [dict(row) for row in rows]
    return {
        "id": menu["id"],
        "menu_date": menu["menu_date"],
        "note": menu["note"],
        "created_at": menu["created_at"],
        "items": items,
        "totals": {
            "calories": round(menu["total_calories"], 1),
            "protein": round(menu["total_protein"], 1),
            "fat": round(menu["total_fat"], 1),
            "carbs": round(menu["total_carbs"], 1),
        },
        "meat_count": sum(1 for item in items if item["menu_type"] == "荤菜"),
        "veg_count": sum(1 for item in items if item["menu_type"] == "素菜"),
    }


def init_db():
    """建表、迁移并写入演示数据（仅在首次运行时写入）。"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_db()
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT INTO app_settings(key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO NOTHING",
                (key, value),
            )

        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            for username, password, role, display in SEED_USERS:
                conn.execute(
                    "INSERT INTO users(username, password_hash, role, display_name) VALUES (?,?,?,?)",
                    (username, generate_password_hash(password), role, display),
                )
        else:
            # 老库升级后补上演示用户
            if not conn.execute("SELECT 1 FROM users WHERE username='user'").fetchone():
                conn.execute(
                    "INSERT INTO users(username, password_hash, role, display_name) VALUES (?,?,?,?)",
                    ("user", generate_password_hash("user123"), "user", "同学用户"),
                )

        if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO categories(name) VALUES (?)",
                [(name,) for name in SEED_CATEGORIES],
            )

        if conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0] == 0:
            cat_ids = {
                row["name"]: row["id"]
                for row in conn.execute("SELECT id, name FROM categories").fetchall()
            }
            for name, cat, price, stock, desc, dtype, taste, mode, unit, default_qty in SEED_DISHES:
                s = suggest_dish(name)
                n = s["nutrition"]
                conn.execute(
                    "INSERT INTO dishes(name, category_id, price, stock, description, dish_type, "
                    "price_mode, unit_label, default_qty, calories, protein, fat, carbs, fiber, "
                    "sodium, vitamin, mineral, health_score, taste, tags) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        name, cat_ids[cat], price, stock, desc, dtype, mode, unit, default_qty,
                        n["calories"], n["protein"], n["fat"], n["carbs"], n["fiber"],
                        n["sodium"], n["vitamin"], n["mineral"], n["health_score"], taste, s["tags"],
                    ),
                )
        conn.commit()
        ensure_sample_images(conn)
        ensure_daily_menu(conn)
    finally:
        conn.close()
