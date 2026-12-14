# -*- coding: utf-8 -*-
"""校园食堂智能结算系统 —— Flask 主程序。

启动方式：
    python app.py
然后浏览器访问 http://127.0.0.1:5000
"""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime
from functools import wraps

from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename

import config
from database import (
    ensure_daily_menu,
    generate_daily_menu,
    get_daily_menu,
    get_db,
    get_setting,
    init_db,
    make_sample_image_bytes,
    set_setting,
)
from intelligence import (
    GOALS,
    NUTRITION_FIELDS,
    build_meal,
    compute_nutrition,
    health_score,
    recommend_dishes,
    sum_nutrition,
    suggest_dish,
)
app = Flask(__name__)
app.config["SECRET_KEY"] = config.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH

os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
init_db()

ROLE_HOME = {"admin": "admin_home", "chef": "chef_pieces", "user": "user_home"}


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
def ok(**kwargs):
    return jsonify(ok=True, **kwargs)


def fail(message, status=400):
    return jsonify(ok=False, error=message), status


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in config.ALLOWED_EXTENSIONS
    )


def save_upload(file_storage):
    """保存上传图片，返回可直接用于 <img src> 的 URL。"""
    if not file_storage or not file_storage.filename:
        return ""
    if not allowed_file(file_storage.filename):
        raise ValueError("只支持 png / jpg / jpeg / bmp / webp 图片")
    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    name = uuid.uuid4().hex + "." + ext
    file_storage.save(os.path.join(config.UPLOAD_FOLDER, name))
    return "/static/uploads/" + name


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def role_required(role):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if session.get("role") != role:
                return fail("没有权限执行此操作", 403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if session.get("role") not in roles:
                return fail("没有权限执行此操作", 403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def _all_dishes(conn, stock_only=False, active_only=True):
    sql = (
        "SELECT d.*, c.name AS category_name FROM dishes d "
        "LEFT JOIN categories c ON c.id=d.category_id"
    )
    where = []
    if active_only:
        where.append("d.is_active=1")
    if stock_only:
        where.append("d.stock>0")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY d.category_id, d.id"
    return [dict(row) for row in conn.execute(sql).fetchall()]


def _dish_row(conn, dish_id):
    row = conn.execute(
        "SELECT d.*, c.name AS category_name FROM dishes d "
        "LEFT JOIN categories c ON c.id=d.category_id WHERE d.id=?",
        (dish_id,),
    ).fetchone()
    return dict(row) if row else None


def _cart_key(mode):
    return "cart_weigh" if mode == "weight" else "cart_piece"


def _get_cart(mode="piece"):
    key = _cart_key(mode)
    if key in session:
        return session.get(key, [])
    # 兼容旧版本保存在 session["cart"] 的按份托盘
    if mode == "piece" and "cart" in session:
        return session.get("cart", [])
    return []


def _set_cart(cart, mode="piece"):
    session[_cart_key(mode)] = cart
    session.modified = True


def _get_weigh_total():
    try:
        return float(session.get("weigh_total_g") or 0)
    except (TypeError, ValueError):
        return 0.0


def _set_weigh_total(value):
    session["weigh_total_g"] = float(value)
    session.modified = True


def cart_summary(cart):
    items = list(cart or [])
    total = 0.0
    count = 0.0
    for item in items:
        line = item.get("line_total")
        if line is None:
            line = float(item.get("price") or 0) * float(item.get("qty") or 0)
        total += float(line)
        count += float(item.get("qty") or 0)
    return {
        "items": items,
        "count": int(count) if abs(count - round(count)) < 0.001 else round(count, 1),
        "total": round(total, 2),
    }


def weigh_cart_summary(cart, total_g=None, rate=None):
    """整盘称重：按统一克单价计价，营养按菜品配比分摊。"""
    items = list(cart or [])
    if rate is None:
        conn = get_db()
        try:
            rate = float(get_setting(conn, "weigh_rate", "1.88"))
        finally:
            conn.close()
    rate = float(rate or 0)
    composition = sum(float(i.get("comp_qty") or i.get("qty") or 0) for i in items)
    total = float(total_g) if total_g else composition
    total = round(total, 1)
    lines = []
    allocated = 0.0
    for index, item in enumerate(items):
        comp = float(item.get("comp_qty") or item.get("qty") or 0)
        grams = round(total * comp / composition, 1) if composition > 0 else 0.0
        if index == len(items) - 1:
            grams = round(total - allocated, 1)
        allocated = round(allocated + grams, 1)
        nutrition = {
            key: round(float((item.get("nutrition") or {}).get(key, 0)) * grams / comp, 1)
            if comp > 0 else 0.0
            for key in ("calories", "protein", "fat", "carbs", "fiber")
        }
        line = dict(item)
        line["qty"] = grams
        line["comp_qty"] = comp
        line["unit_label"] = "g"
        line["price_mode"] = "weight"
        line["unit_price"] = rate
        line["line_total"] = round(rate * grams, 2)
        line["calories"] = nutrition["calories"]
        line["nutrition"] = nutrition
        lines.append(line)
    return {
        "items": lines,
        "count": total,
        "total": round(rate * total, 2),
        "rate": rate,
        "composition": round(composition, 1),
        "total_g": total,
    }


def _validate_qty(dish, qty):
    """校验数量，返回 (qty, 错误信息)。"""
    try:
        qty = float(qty)
    except (TypeError, ValueError):
        return None, "数量格式不正确"
    if qty <= 0:
        return None, "数量必须大于 0"
    if dish.get("price_mode") == "piece" and abs(qty - round(qty)) > 0.0001:
        return None, "按份计价的菜品，份数必须是整数"
    if qty > float(dish.get("stock") or 0):
        return None, "库存不足，当前仅剩 %g %s" % (
            float(dish.get("stock") or 0), dish.get("unit_label") or "份"
        )
    return qty, None


def _cart_item(dish, qty):
    qty, error = _validate_qty(dish, qty)
    if error:
        return None, error
    unit_label = dish.get("unit_label") or ("g" if dish.get("price_mode") == "weight" else "份")
    return {
        "dish_id": dish["id"],
        "name": dish["name"],
        "price": round(float(dish["price"]), 2),
        "qty": int(qty) if dish.get("price_mode") == "piece" else qty,
        "price_mode": dish.get("price_mode", "piece"),
        "unit_label": unit_label,
        "line_total": round(float(dish["price"]) * qty, 2),
        "calories": round(float(dish.get("calories") or 0), 1),
        "image_url": dish.get("image_path") or "",
        "nutrition": compute_nutrition(dish, qty),
    }, None


def _price_display(dish):
    unit = dish.get("unit_label") or ("g" if dish.get("price_mode") == "weight" else "份")
    return "¥%.2f/%s" % (float(dish.get("price") or 0), unit)


# ---------------------------------------------------------------------------
# 登录 / 登出
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    role = session.get("role")
    if role in ROLE_HOME:
        return redirect(url_for(ROLE_HOME[role]))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        conn.close()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["display_name"] = user["display_name"]
            session["role"] = user["role"]
            return redirect(url_for(ROLE_HOME.get(user["role"], "login")))
        error = "用户名或密码错误，请重试"
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# 管理员端
# ---------------------------------------------------------------------------
@app.route("/admin")
@login_required
@role_required("admin")
def admin_home():
    conn = get_db()
    try:
        today = date.today().isoformat()
        stats = {
            "dish_count": conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0],
            "category_count": conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0],
            "low_stock": conn.execute(
                "SELECT COUNT(*) FROM dishes WHERE stock < 10"
            ).fetchone()[0],
            "today_total": conn.execute(
                "SELECT COALESCE(SUM(total),0) FROM orders WHERE date(created_at)=date('now','localtime')"
            ).fetchone()[0],
            "avg_health": conn.execute(
                "SELECT COALESCE(ROUND(AVG(health_score)),0) FROM dishes"
            ).fetchone()[0],
        }
        categories = conn.execute(
            "SELECT c.id, c.name, c.created_at, "
            "(SELECT COUNT(*) FROM dishes d WHERE d.category_id = c.id) AS dish_count "
            "FROM categories c ORDER BY c.id"
        ).fetchall()
        dishes = _all_dishes(conn, active_only=False)
        weigh_rate = float(get_setting(conn, "weigh_rate", "1.88"))
        ensure_daily_menu(conn)
        menu = get_daily_menu(conn, today)
    finally:
        conn.close()
    return render_template(
        "admin.html", stats=stats, categories=categories, dishes=dishes, menu=menu,
        weigh_rate=weigh_rate,
    )


@app.route("/admin/category/add", methods=["POST"])
@login_required
@role_required("admin")
def admin_category_add():
    name = (request.json or {}).get("name", "").strip()
    if not name:
        return fail("分类名称不能为空")
    conn = get_db()
    try:
        if conn.execute("SELECT 1 FROM categories WHERE name=?", (name,)).fetchone():
            return fail("该分类已存在")
        cur = conn.execute("INSERT INTO categories(name) VALUES (?)", (name,))
        conn.commit()
        return ok(id=cur.lastrowid, message="分类添加成功")
    finally:
        conn.close()


@app.route("/admin/category/<int:cid>/delete", methods=["POST"])
@login_required
@role_required("admin")
def admin_category_delete(cid):
    conn = get_db()
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM dishes WHERE category_id=?", (cid,)
        ).fetchone()[0]
        if count:
            return fail("该分类下还有 %d 道菜品，请先删除这些菜品" % count)
        conn.execute("DELETE FROM categories WHERE id=?", (cid,))
        conn.commit()
        return ok(message="分类已删除")
    finally:
        conn.close()


@app.route("/admin/dish/suggest", methods=["POST"])
@login_required
@role_required("admin")
def admin_dish_suggest():
    name = (request.json or {}).get("name", "").strip()
    if not name:
        return fail("请先输入菜品名称")
    suggestion = suggest_dish(name)
    conn = get_db()
    try:
        category = conn.execute(
            "SELECT id FROM categories WHERE name=?", (suggestion["category_name"],)
        ).fetchone()
        suggestion["category_id"] = category["id"] if category else None
    finally:
        conn.close()
    return ok(suggestion=suggestion)


@app.route("/admin/sample-preview")
@login_required
@role_required("admin")
def admin_sample_preview():
    name = request.args.get("name", "菜品").strip() or "菜品"
    suggestion = suggest_dish(name)
    image = make_sample_image_bytes(
        {"name": name, "dish_type": suggestion["dish_type"], "taste": suggestion["taste"]}
    )
    return Response(image.getvalue(), mimetype="image/png")


@app.route("/admin/dish/add", methods=["POST"])
@login_required
@role_required("admin")
def admin_dish_add():
    form = request.form
    name = form.get("name", "").strip()
    try:
        price = float(form.get("price", -1))
        stock = float(form.get("stock", -1))
        default_qty = float(form.get("default_qty") or 1)
    except (TypeError, ValueError):
        return fail("价格、库存或默认数量格式不正确")
    if not name:
        return fail("菜品名称不能为空")
    if price < 0 or stock < 0 or default_qty <= 0:
        return fail("价格、库存不能为负数，默认数量必须大于 0")

    suggestion = suggest_dish(name)
    nutrition = {}
    for key in NUTRITION_FIELDS:
        raw = form.get(key)
        if raw not in (None, ""):
            try:
                nutrition[key] = max(0.0, float(raw))
            except ValueError:
                return fail("营养数据格式不正确")
        else:
            nutrition[key] = suggestion["nutrition"][key]
    score = health_score(nutrition)

    dish_type = form.get("dish_type") or suggestion["dish_type"]
    taste = form.get("taste") or suggestion["taste"]
    price_mode = form.get("price_mode") or suggestion["price_mode"]
    if price_mode == "weight":
        price = 0.0  # 整盘称重统一由管理员设置的克单价决定
    unit_label = form.get("unit_label") or ("g" if price_mode == "weight" else "份")
    tags = form.get("tags") or suggestion["tags"]
    description = form.get("description") or suggestion["description"]

    try:
        category_id = int(form.get("category_id") or 0)
    except (TypeError, ValueError):
        category_id = 0

    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM categories WHERE id=?", (category_id,)).fetchone():
            # 分类无效时自动使用智能推断的分类
            cat = conn.execute(
                "SELECT id FROM categories WHERE name=?", (suggestion["category_name"],)
            ).fetchone()
            if not cat:
                return fail("请选择有效的菜品分类")
            category_id = cat["id"]
        try:
            image_url = save_upload(request.files.get("image"))
        except ValueError as exc:
            return fail(str(exc))

        cur = conn.execute(
            "INSERT INTO dishes(name, category_id, price, stock, image_path, description, "
            "dish_type, price_mode, unit_label, default_qty, calories, protein, fat, carbs, "
            "fiber, sodium, vitamin, mineral, health_score, taste, tags) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                name, category_id, price, stock, image_url, description, dish_type,
                price_mode, unit_label, default_qty, nutrition["calories"], nutrition["protein"],
                nutrition["fat"], nutrition["carbs"], nutrition["fiber"], nutrition["sodium"],
                nutrition["vitamin"], nutrition["mineral"], score, taste, tags,
            ),
        )
        conn.commit()
        from database import ensure_sample_images

        ensure_sample_images(conn)
        return ok(
            message="菜品添加成功（已完成智能分类与营养估算）",
            dish_id=cur.lastrowid,
            suggestion={
                "category_id": category_id,
                "dish_type": dish_type,
                "taste": taste,
                "health_score": score,
            },
        )
    finally:
        conn.close()


@app.route("/admin/dish/<int:did>/update", methods=["POST"])
@login_required
@role_required("admin")
def admin_dish_update(did):
    data = request.json or {}
    name = str(data.get("name", "")).strip()
    try:
        category_id = int(data.get("category_id", 0))
        price = float(data.get("price", -1))
        stock = float(data.get("stock", -1))
    except (TypeError, ValueError):
        return fail("价格或数量格式不正确")
    if not name or price < 0 or stock < 0:
        return fail("请填写完整信息，且价格、库存不能为负数")

    conn = get_db()
    try:
        dish = _dish_row(conn, did)
        if not dish:
            return fail("菜品不存在", 404)
        if not conn.execute("SELECT 1 FROM categories WHERE id=?", (category_id,)).fetchone():
            return fail("请选择有效的菜品分类")

        nutrition = {key: float(dish.get(key) or 0) for key in NUTRITION_FIELDS}
        for key in NUTRITION_FIELDS:
            if data.get(key) not in (None, ""):
                try:
                    nutrition[key] = max(0.0, float(data[key]))
                except ValueError:
                    return fail("营养数据格式不正确")
        price_mode = data.get("price_mode") or dish.get("price_mode") or "piece"
        if price_mode == "weight":
            price = 0.0
        unit_label = data.get("unit_label") or dish.get("unit_label") or "份"
        default_qty = float(data.get("default_qty") or dish.get("default_qty") or 1)
        if default_qty <= 0:
            return fail("默认数量必须大于 0")

        conn.execute(
            "UPDATE dishes SET name=?, category_id=?, price=?, stock=?, description=?, "
            "dish_type=?, price_mode=?, unit_label=?, default_qty=?, taste=?, tags=?, "
            "calories=?, protein=?, fat=?, carbs=?, fiber=?, sodium=?, vitamin=?, mineral=?, "
            "health_score=?, updated_at=datetime('now','localtime') WHERE id=?",
            (
                name, category_id, price, stock, str(data.get("description", "")).strip(),
                data.get("dish_type") or dish.get("dish_type") or "其他",
                price_mode, unit_label, default_qty,
                data.get("taste") or dish.get("taste") or "咸鲜",
                data.get("tags") if data.get("tags") is not None else (dish.get("tags") or ""),
                nutrition["calories"], nutrition["protein"], nutrition["fat"], nutrition["carbs"],
                nutrition["fiber"], nutrition["sodium"], nutrition["vitamin"], nutrition["mineral"],
                health_score(nutrition), did,
            ),
        )
        conn.commit()
        return ok(message="菜品信息已更新，营养评分已同步重算")
    finally:
        conn.close()


@app.route("/admin/dish/<int:did>/nutrition", methods=["POST"])
@login_required
@role_required("admin")
def admin_dish_nutrition(did):
    data = request.json or {}
    conn = get_db()
    try:
        dish = _dish_row(conn, did)
        if not dish:
            return fail("菜品不存在", 404)
        nutrition = {key: float(dish.get(key) or 0) for key in NUTRITION_FIELDS}
        for key in NUTRITION_FIELDS:
            if data.get(key) not in (None, ""):
                try:
                    nutrition[key] = max(0.0, float(data[key]))
                except ValueError:
                    return fail("营养数据格式不正确")
        conn.execute(
            "UPDATE dishes SET calories=?, protein=?, fat=?, carbs=?, fiber=?, sodium=?, "
            "vitamin=?, mineral=?, health_score=?, "
            "updated_at=datetime('now','localtime') WHERE id=?",
            (
                nutrition["calories"], nutrition["protein"], nutrition["fat"], nutrition["carbs"],
                nutrition["fiber"], nutrition["sodium"], nutrition["vitamin"], nutrition["mineral"],
                health_score(nutrition), did,
            ),
        )
        conn.commit()
        return ok(message="营养数据已更新", health_score=health_score(nutrition))
    finally:
        conn.close()


@app.route("/admin/dish/<int:did>/delete", methods=["POST"])
@login_required
@role_required("admin")
def admin_dish_delete(did):
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM dishes WHERE id=?", (did,)).fetchone():
            return fail("菜品不存在", 404)
        conn.execute("DELETE FROM daily_menu_items WHERE dish_id=?", (did,))
        conn.execute("DELETE FROM order_items WHERE dish_id=?", (did,))
        conn.execute("DELETE FROM dishes WHERE id=?", (did,))
        cart = [i for i in _get_cart() if int(i["dish_id"]) != did]
        _set_cart(cart)
        conn.commit()
        return ok(message="菜品已删除，厨师端与用户端菜单已同步")
    finally:
        conn.close()


@app.route("/admin/menu/generate", methods=["POST"])
@login_required
@role_required("admin")
def admin_menu_generate():
    menu_date = (request.json or {}).get("date") or date.today().isoformat()
    conn = get_db()
    try:
        result = generate_daily_menu(conn, menu_date)
        menu = get_daily_menu(conn, menu_date)
        return ok(
            message="今日菜单已智能更新，厨师端与用户端同步完成",
            analysis=result["analysis"],
            menu=menu,
        )
    finally:
        conn.close()


@app.route("/admin/weigh-rate", methods=["POST"])
@login_required
@role_required("admin")
def admin_weigh_rate():
    try:
        rate = float((request.json or {}).get("rate", -1))
    except (TypeError, ValueError):
        return fail("克单价格式不正确")
    if rate <= 0 or rate > 1000:
        return fail("克单价需在 0 到 1000 元/克之间")
    conn = get_db()
    try:
        set_setting(conn, "weigh_rate", rate)
    finally:
        conn.close()
    return ok(rate=rate, message="整盘称重单价已更新，厨师端立即生效")


# ---------------------------------------------------------------------------
# 用户端：营养计算、智能推荐与智能搭配
# ---------------------------------------------------------------------------
@app.route("/user")
@login_required
@role_required("user")
def user_home():
    conn = get_db()
    try:
        dishes = _all_dishes(conn, stock_only=True)
        ensure_daily_menu(conn)
        menu = get_daily_menu(conn, date.today().isoformat())
    finally:
        conn.close()
    return render_template(
        "user.html", dishes=dishes, menu=menu, goals=GOALS, tastes=["不限"] + [
            "甜", "辣", "清淡", "酸甜", "咸鲜"
        ]
    )


@app.route("/user/recommend", methods=["POST"])
@login_required
@role_required("user")
def user_recommend():
    data = request.json or {}
    goal = data.get("goal") or "均衡"
    taste = data.get("taste") or "不限"
    try:
        limit = int(data.get("limit", 6))
    except (TypeError, ValueError):
        limit = 6
    conn = get_db()
    try:
        dishes = _all_dishes(conn, stock_only=True)
    finally:
        conn.close()
    items = recommend_dishes(dishes, goal=goal, taste=taste, limit=max(1, min(limit, 12)))
    return ok(items=items, goal=goal, taste=taste, goal_description=GOALS.get(goal, ""))


@app.route("/user/meal", methods=["POST"])
@login_required
@role_required("user")
def user_meal():
    data = request.json or {}
    try:
        meat = int(data.get("meat_count", 2))
        veg = int(data.get("veg_count", 2))
        staple = int(data.get("staple_count", 1))
    except (TypeError, ValueError):
        return fail("搭配数量格式不正确")
    if not (0 <= meat <= 6 and 0 <= veg <= 6 and 0 <= staple <= 3):
        return fail("搭配数量超出合理范围")
    conn = get_db()
    try:
        dishes = _all_dishes(conn, stock_only=True)
    finally:
        conn.close()
    result = build_meal(dishes, goal=data.get("goal") or "减脂", meat_count=meat, veg_count=veg, staple_count=staple)
    return ok(**result)


@app.route("/user/calculate", methods=["POST"])
@login_required
@role_required("user")
def user_calculate():
    items = (request.json or {}).get("items") or []
    if not isinstance(items, list) or not items:
        return fail("请先选择菜品")
    conn = get_db()
    try:
        lines = []
        total_price = 0.0
        for raw in items:
            try:
                dish_id = int(raw.get("dish_id", 0))
                qty = float(raw.get("qty", 1))
            except (TypeError, ValueError):
                return fail("餐盘数据格式不正确")
            dish = _dish_row(conn, dish_id)
            if not dish:
                return fail("菜品「%s」已下架，请重新选择" % raw.get("name", ""))
            qty, error = _validate_qty(dish, qty)
            if error:
                return fail(error)
            nutrition = compute_nutrition(dish, qty)
            subtotal = round(float(dish["price"]) * qty, 2)
            total_price += subtotal
            lines.append({
                "dish_id": dish_id,
                "name": dish["name"],
                "image_url": dish.get("image_path") or "",
                "qty": qty,
                "unit_label": dish.get("unit_label") or "份",
                "price_mode": dish.get("price_mode") or "piece",
                "subtotal": subtotal,
                "nutrition": nutrition,
            })
    finally:
        conn.close()
    return ok(lines=lines, nutrition=sum_nutrition(lines), total_price=round(total_price, 2))


@app.route("/api/catalog")
@login_required
@roles_required("admin", "chef", "user")
def api_catalog():
    """菜品与今日菜单的实时数据，供厨师/用户页面刷新同步。"""
    conn = get_db()
    try:
        dishes = _all_dishes(conn, stock_only=True)
        ensure_daily_menu(conn)
        menu = get_daily_menu(conn, date.today().isoformat())
        rate = float(get_setting(conn, "weigh_rate", "1.88"))
    finally:
        conn.close()
    response = ok(
        dishes=dishes,
        menu=menu,
        weigh_rate=rate,
        updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )
    response.headers["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------------------
# 厨师端：识别与结算
# ---------------------------------------------------------------------------
def _chef_page_context():
    conn = get_db()
    try:
        dishes = _all_dishes(conn, stock_only=True)
        ensure_daily_menu(conn)
        menu = get_daily_menu(conn, date.today().isoformat())
        rate = float(get_setting(conn, "weigh_rate", "1.88"))
        orders = conn.execute(
            "SELECT o.*, (SELECT COUNT(*) FROM order_items i WHERE i.order_id=o.id) AS item_count "
            "FROM orders o WHERE o.chef_id=? ORDER BY o.id DESC LIMIT 12",
            (session["user_id"],),
        ).fetchall()
    finally:
        conn.close()
    return dishes, menu, orders, rate


@app.route("/chef")
@login_required
@role_required("chef")
def chef_home():
    return redirect(url_for("chef_pieces"))


@app.route("/chef/menu")
@login_required
@role_required("chef")
def chef_menu():
    dishes, menu, _orders, rate = _chef_page_context()
    return render_template("chef_menu.html", dishes=dishes, menu=menu, weigh_rate=rate)


@app.route("/chef/pieces")
@login_required
@role_required("chef")
def chef_pieces():
    dishes, menu, _orders, rate = _chef_page_context()
    return render_template(
        "chef_pieces.html",
        dishes=[d for d in dishes if d.get("price_mode") != "weight"],
        cart=cart_summary(_get_cart("piece")),
        menu=menu,
        weigh_rate=rate,
    )


@app.route("/chef/weight")
@login_required
@role_required("chef")
def chef_weight():
    dishes, menu, _orders, rate = _chef_page_context()
    cart = _get_cart("weight")
    total_g = _get_weigh_total()
    if total_g <= 0:
        total_g = sum(float(i.get("comp_qty") or i.get("qty") or 0) for i in cart)
    return render_template(
        "chef_weight.html",
        dishes=[d for d in dishes if d.get("price_mode") == "weight"],
        cart=weigh_cart_summary(cart, total_g, rate),
        weigh_rate=rate,
        menu=menu,
    )


@app.route("/chef/orders")
@login_required
@role_required("chef")
def chef_orders():
    _dishes, _menu, orders, rate = _chef_page_context()
    return render_template("chef_orders.html", orders=orders, weigh_rate=rate)


@app.route("/chef/cart/add", methods=["POST"])
@login_required
@role_required("chef")
def chef_cart_add():
    data = request.json or {}
    mode = "weight" if data.get("mode") == "weight" else "piece"
    try:
        dish_id = int(data.get("dish_id", 0))
    except (TypeError, ValueError):
        return fail("参数格式不正确")
    conn = get_db()
    try:
        dish = _dish_row(conn, dish_id)
    finally:
        conn.close()
    if not dish:
        return fail("菜品不存在", 404)
    is_weight = dish.get("price_mode") == "weight"
    if mode != ("weight" if is_weight else "piece"):
        return fail("该菜品不属于当前结算方式，请切换到对应页面")

    cart = _get_cart(mode)
    existing = next((i for i in cart if int(i["dish_id"]) == dish_id), None)
    try:
        add_qty = float(data.get("qty", 1))
    except (TypeError, ValueError):
        return fail("数量格式不正确")
    if not is_weight and abs(add_qty - round(add_qty)) > 0.0001:
        return fail("按份计价的菜品，份数必须是整数")
    if is_weight and add_qty <= 0:
        return fail("配比克数必须大于 0")

    if is_weight:
        current_qty = float(existing.get("comp_qty") or existing.get("qty") or 0) if existing else 0.0
        combined_qty = current_qty + add_qty
        combined, error = _validate_qty(dish, combined_qty)
        if error:
            return fail(error)
        item = {
            "dish_id": dish_id,
            "name": dish["name"],
            "image_url": dish.get("image_path") or "",
            "comp_qty": combined,
            "qty": combined,
            "price_mode": "weight",
            "unit_label": "g",
            "nutrition": compute_nutrition(dish, combined),
            "calories": round(float(dish.get("calories") or 0) * combined / 100, 1),
        }
    else:
        current_qty = float(existing["qty"]) if existing else 0.0
        combined, error = _validate_qty(dish, current_qty + add_qty)
        if error:
            return fail(error)
        item, error = _cart_item(dish, combined)
        if error:
            return fail(error)

    if existing:
        existing.update(item)
    else:
        cart.append(item)
    _set_cart(cart, mode)

    if mode == "weight":
        total_g = _get_weigh_total()
        if total_g <= 0:
            total_g = sum(float(i.get("comp_qty") or i.get("qty") or 0) for i in cart)
            _set_weigh_total(total_g)
        conn = get_db()
        try:
            rate = float(get_setting(conn, "weigh_rate", "1.88"))
        finally:
            conn.close()
        return ok(**weigh_cart_summary(cart, total_g, rate))
    return ok(**cart_summary(cart))


@app.route("/chef/cart/update", methods=["POST"])
@login_required
@role_required("chef")
def chef_cart_update():
    data = request.json or {}
    mode = "weight" if data.get("mode") == "weight" else "piece"
    try:
        dish_id = int(data.get("dish_id", 0))
        qty = float(data.get("qty", 0))
    except (TypeError, ValueError):
        return fail("参数格式不正确")

    cart = _get_cart(mode)
    item = next((i for i in cart if int(i["dish_id"]) == dish_id), None)
    if not item:
        return fail("该菜品不在托盘中", 404)
    if qty <= 0:
        cart = [i for i in cart if int(i["dish_id"]) != dish_id]
    else:
        conn = get_db()
        try:
            dish = _dish_row(conn, dish_id)
        finally:
            conn.close()
        qty, error = _validate_qty(dish or {}, qty)
        if error:
            return fail(error)
        if mode == "weight":
            item["comp_qty"] = qty
            item["qty"] = qty
            item["nutrition"] = compute_nutrition(dish, qty)
            item["calories"] = round(float(dish.get("calories") or 0) * qty / 100, 1)
        else:
            new_item, error = _cart_item(dish, qty)
            if error:
                return fail(error)
            item.update(new_item)
    _set_cart(cart, mode)

    if mode == "weight":
        total_g = _get_weigh_total()
        conn = get_db()
        try:
            rate = float(get_setting(conn, "weigh_rate", "1.88"))
        finally:
            conn.close()
        return ok(**weigh_cart_summary(cart, total_g, rate))
    return ok(**cart_summary(cart))


@app.route("/chef/cart/clear", methods=["POST"])
@login_required
@role_required("chef")
def chef_cart_clear():
    mode = "weight" if (request.json or {}).get("mode") == "weight" else "piece"
    _set_cart([], mode)
    if mode == "weight":
        _set_weigh_total(0)
        conn = get_db()
        try:
            rate = float(get_setting(conn, "weigh_rate", "1.88"))
        finally:
            conn.close()
        return ok(**weigh_cart_summary([], 0, rate))
    return ok(**cart_summary([]))


@app.route("/chef/weigh/set", methods=["POST"])
@login_required
@role_required("chef")
def chef_weigh_set():
    try:
        total_g = float((request.json or {}).get("total_g", 0))
    except (TypeError, ValueError):
        return fail("重量格式不正确")
    if total_g <= 0 or total_g > 100000:
        return fail("整盘重量需在 0 到 100000 克之间")
    _set_weigh_total(total_g)
    conn = get_db()
    try:
        rate = float(get_setting(conn, "weigh_rate", "1.88"))
    finally:
        conn.close()
    return ok(**weigh_cart_summary(_get_cart("weight"), total_g, rate))


@app.route("/chef/checkout", methods=["POST"])
@login_required
@role_required("chef")
def chef_checkout():
    mode = "weight" if (request.json or {}).get("mode") == "weight" else "piece"
    cart = _get_cart(mode)
    if not cart:
        return fail("托盘为空，请先添加菜品")

    conn = get_db()
    try:
        rate = float(get_setting(conn, "weigh_rate", "1.88"))
        if mode == "weight":
            total_g = _get_weigh_total()
            summary = weigh_cart_summary(cart, total_g, rate)
            if summary["total_g"] <= 0:
                return fail("请先填写整盘称重重量")
            priced = [(item, float(item["qty"])) for item in summary["items"]]
            total = summary["total"]
            count = summary["total_g"]
        else:
            priced = []
            for item in cart:
                dish = _dish_row(conn, item["dish_id"])
                if not dish:
                    return fail("菜品「%s」已被删除，请重新选择" % item["name"])
                qty, error = _validate_qty(dish, item["qty"])
                if error:
                    return fail("「%s」%s" % (dish["name"], error))
                priced.append((dish, qty, round(float(dish["price"]) * qty, 2)))
            total = round(sum(line[2] for line in priced), 2)
            count = round(sum(line[1] for line in priced), 3)

        order_no = "JS" + datetime.now().strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:4].upper()
        cur = conn.execute(
            "INSERT INTO orders(order_no, chef_id, total, item_count) VALUES (?,?,?,?)",
            (order_no, session["user_id"], total, count),
        )
        order_id = cur.lastrowid
        if mode == "weight":
            for item, qty in priced:
                conn.execute(
                    "INSERT INTO order_items(order_id, dish_id, dish_name, unit_price, quantity, "
                    "subtotal, price_mode, unit_label) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        order_id, item["dish_id"], item["name"], rate, qty,
                        round(rate * qty, 2), "weight", "g",
                    ),
                )
                conn.execute(
                    "UPDATE dishes SET stock = stock - ?, updated_at=datetime('now','localtime') WHERE id=?",
                    (qty, item["dish_id"]),
                )
        else:
            for dish, qty, subtotal in priced:
                conn.execute(
                    "INSERT INTO order_items(order_id, dish_id, dish_name, unit_price, quantity, "
                    "subtotal, price_mode, unit_label) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        order_id, dish["id"], dish["name"], float(dish["price"]), qty, subtotal,
                        dish.get("price_mode") or "piece",
                        dish.get("unit_label") or "份",
                    ),
                )
                conn.execute(
                    "UPDATE dishes SET stock = stock - ?, updated_at=datetime('now','localtime') WHERE id=?",
                    (qty, dish["id"]),
                )
        conn.commit()
    finally:
        conn.close()

    _set_cart([], mode)
    if mode == "weight":
        _set_weigh_total(0)
    return ok(order_no=order_no, total=total, count=count, message="结算成功")


@app.errorhandler(413)
def too_large(_error):
    if request.path.startswith(("/admin", "/chef", "/user")):
        return fail("图片太大了，最大允许 8MB", 413)
    return "图片太大", 413


if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=True)
