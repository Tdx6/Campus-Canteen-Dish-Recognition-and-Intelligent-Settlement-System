# -*- coding: utf-8 -*-
"""新结算流程冒烟测试：venv/Scripts/python.exe test_smoke.py"""
import os

import app as web
from config import BASE_DIR
from database import generate_daily_menu, get_db, set_setting

admin = web.app.test_client()
chef = web.app.test_client()
user = web.app.test_client()

CREATED_ORDER_NOS = []
CREATED_DISH_IDS = []
CREATED_CATEGORY_IDS = []
CREATED_UPLOADS = []
CHECK = 0


def check(condition, label):
    global CHECK
    CHECK += 1
    if not condition:
        raise AssertionError("FAILED: " + label)
    print("  PASS -", label)


def login_all():
    for client, name, password in (
        (admin, "admin", "admin123"),
        (chef, "chef", "chef123"),
        (user, "user", "user123"),
    ):
        r = client.post(
            "/login", data={"username": name, "password": password}, follow_redirects=False
        )
        check(r.status_code == 302, "%s 登录成功" % name)


def cleanup():
    conn = get_db()
    try:
        for order_no in CREATED_ORDER_NOS:
            rows = conn.execute(
                "SELECT dish_id, quantity FROM order_items i "
                "JOIN orders o ON o.id=i.order_id WHERE o.order_no=?",
                (order_no,),
            ).fetchall()
            for row in rows:
                conn.execute(
                    "UPDATE dishes SET stock=stock+? WHERE id=?",
                    (row["quantity"], row["dish_id"]),
                )
            conn.execute("DELETE FROM order_items WHERE order_id=(SELECT id FROM orders WHERE order_no=?)", (order_no,))
            conn.execute("DELETE FROM orders WHERE order_no=?", (order_no,))
        for did in CREATED_DISH_IDS:
            conn.execute("DELETE FROM daily_menu_items WHERE dish_id=?", (did,))
            conn.execute("DELETE FROM order_items WHERE dish_id=?", (did,))
            conn.execute("DELETE FROM dishes WHERE id=?", (did,))
            sample = os.path.join(BASE_DIR, "static", "samples", "dish_%d.png" % did)
            if os.path.exists(sample):
                os.remove(sample)
        for cid in CREATED_CATEGORY_IDS:
            conn.execute("DELETE FROM categories WHERE id=?", (cid,))
        set_setting(conn, "weigh_rate", 1.88)
        conn.commit()
        generate_daily_menu(conn)
    finally:
        conn.close()
    for url in CREATED_UPLOADS:
        path = os.path.join(BASE_DIR, "static", url.replace("/static/", "", 1))
        if os.path.exists(path):
            os.remove(path)


def main():
    print("1) 三角色登录、权限与新页面导航")
    check(admin.get("/login").status_code == 200, "登录页可访问")
    login_all()
    r = admin.post("/login", data={"username": "admin", "password": "admin123"})
    check(r.status_code == 302 and "/admin" in r.headers["Location"], "管理员跳转到管理后台")
    r = chef.post("/login", data={"username": "chef", "password": "chef123"})
    check(r.status_code == 302 and r.headers["Location"].endswith("/chef/pieces"), "厨师登录后直接进入单件结算页")
    check(chef.get("/admin").status_code == 403, "厨师访问管理后台被拒绝")
    check(user.get("/admin").status_code == 403, "用户访问管理后台被拒绝")
    check(user.get("/chef/pieces").status_code == 403, "用户访问厨师结算台被拒绝")
    check(admin.get("/user").status_code == 403, "管理员访问用户端被拒绝")
    check(chef.post("/user/recommend", json={}).status_code == 403, "厨师调用推荐接口被拒绝")

    for path, marker in (
        ("/chef", None),
        ("/chef/menu", "荤素合理搭配 · 每日更新"),
        ("/chef/pieces", "点击菜品图片或名称即可加入托盘"),
        ("/chef/weight", "称整盘，不称单道菜"),
        ("/chef/orders", "我的结算记录"),
    ):
        resp = chef.get(path)
        check(resp.status_code == (302 if marker is None else 200), "%s 页面状态正确" % path)
        if marker:
            check(marker in resp.get_data(as_text=True), "%s 页面内容正确" % path)

    pieces_html = chef.get("/chef/pieces").get_data(as_text=True)
    check('href="/chef/pieces" class="active"' in pieces_html, "单件结算页侧栏高亮正确")
    check("拍照识别" not in pieces_html, "拍照识别入口已删除")
    check('data-add=' in pieces_html and 'dish-image-btn' in pieces_html and 'dish-name-btn' in pieces_html,
          "菜品图片与名称均可点击加菜")
    check(chef.post("/chef/recognize").status_code == 404, "图片识别接口已移除")

    print("2) 智能建菜与整盘称重定价")
    suggest = admin.post("/admin/dish/suggest", json={"name": "称重·香辣牛肉"}).get_json()
    check(suggest["ok"] and suggest["suggestion"]["dish_type"] == "荤菜", "菜名推断为荤菜")
    check(suggest["suggestion"]["taste"] == "辣" and suggest["suggestion"]["price_mode"] == "weight",
          "推断出辣味与参与称重")
    preview = admin.get("/admin/sample-preview?name=香辣牛肉")
    check(preview.status_code == 200 and preview.mimetype == "image/png", "自动生成样品图片")

    r = admin.post("/admin/weigh-rate", json={"rate": 2.0})
    check(r.get_json()["ok"] and r.get_json()["rate"] == 2.0, "管理员设置整盘克单价")
    check(chef.get("/api/catalog").get_json()["weigh_rate"] == 2.0, "克单价同步到厨师端")
    check(not admin.post("/admin/weigh-rate", json={"rate": -1}).get_json()["ok"], "非法克单价被拒绝")

    r = admin.post("/admin/category/add", json={"name": "测试套餐"})
    check(r.get_json()["ok"], "新增测试分类")
    cat_id = r.get_json()["id"]
    CREATED_CATEGORY_IDS.append(cat_id)

    r = admin.post(
        "/admin/dish/add",
        data={
            "name": "测试鸡腿饭", "category_id": str(cat_id), "price": "19.9", "stock": "5",
            "description": "测试单件菜", "dish_type": "荤菜", "price_mode": "piece",
            "unit_label": "份", "default_qty": "1", "taste": "咸鲜",
        },
        content_type="multipart/form-data",
    )
    check(r.get_json()["ok"], "添加按份计价菜品")
    dish_id = r.get_json()["dish_id"]
    CREATED_DISH_IDS.append(dish_id)

    r = admin.post(
        "/admin/dish/add",
        data={
            "name": "称重·测试牛肉", "category_id": str(cat_id), "price": "9.9", "stock": "300",
            "description": "测试称重菜", "dish_type": "荤菜", "price_mode": "weight",
            "unit_label": "g", "default_qty": "100",
        },
        content_type="multipart/form-data",
    )
    check(r.get_json()["ok"], "添加参与整盘称重的菜品")
    weight_id = r.get_json()["dish_id"]
    CREATED_DISH_IDS.append(weight_id)

    conn = get_db()
    d1 = conn.execute("SELECT * FROM dishes WHERE id=?", (dish_id,)).fetchone()
    d2 = conn.execute("SELECT * FROM dishes WHERE id=?", (weight_id,)).fetchone()
    conn.close()
    check(d1["health_score"] > 0 and d1["calories"] > 0, "营养与评分已入库")
    check(d2["price"] == 0 and d2["unit_label"] == "g", "称重菜价格由整盘克单价决定")
    check(bool(d1["image_path"]) and os.path.exists(
        os.path.join(BASE_DIR, "static", d1["image_path"].replace("/static/", "", 1))
    ), "未上传图片时生成样品图")

    print("3) 营养计算、智能推荐与搭配")
    r = admin.post(
        "/admin/dish/%d/nutrition" % dish_id,
        json={"calories": 100, "protein": 20, "fat": 3, "carbs": 5, "fiber": 1},
    )
    check(r.get_json()["ok"] and r.get_json()["health_score"] > 0, "管理员修正营养数据并重算评分")
    data = user.post("/user/calculate", json={"items": [{"dish_id": dish_id, "qty": 2}]}).get_json()
    check(data["ok"] and data["nutrition"]["calories"] == 200, "用户按份数计算热量")
    check(data["nutrition"]["protein"] == 40 and data["total_price"] == 39.8, "蛋白质与金额按份数翻倍")
    items = user.post("/user/recommend", json={"goal": "甜口"}).get_json()["items"]
    check(len(items) > 0 and all(i["match"] > 0 and i["reason"] for i in items), "甜口推荐含匹配度与理由")
    items = user.post("/user/recommend", json={"goal": "辣口", "taste": "辣"}).get_json()["items"]
    check(items[0]["taste"] == "辣", "辣口偏好优先推荐辣味菜")
    meal = user.post("/user/meal", json={"goal": "减脂", "meat_count": 2, "veg_count": 2, "staple_count": 1}).get_json()
    check(len(meal["items"]) == 5 and meal["totals"]["protein"] > 0, "减脂餐搭配与营养汇总生成")
    meal = user.post("/user/meal", json={"goal": "控糖", "meat_count": 0, "veg_count": 3, "staple_count": 0}).get_json()
    check(len(meal["items"]) == 3, "轻食搭配数量可调")

    print("4) 每日 5 荤 5 素菜单与同步")
    data = admin.post("/admin/menu/generate", json={}).get_json()
    check(data["ok"] and data["menu"]["meat_count"] == 5, "今日菜单包含 5 道荤菜")
    check(data["menu"]["veg_count"] == 5 and len(data["menu"]["items"]) == 10, "今日菜单 5 荤 5 素共 10 道")
    html = chef.get("/chef/menu").get_data(as_text=True)
    check("供应菜单" in html and "荤素合理搭配" in html, "菜单同步到厨师端菜单页")
    check("今日食堂菜单" in user.get("/user").get_data(as_text=True), "菜单同步到用户端")
    catalog = chef.get("/api/catalog").get_json()
    check(catalog["ok"] and len(catalog["dishes"]) >= 20 and catalog["menu"]["menu_date"], "实时菜品接口返回菜单与菜品")

    print("5) 按份结算：点击加菜、份数调整与结算")
    r = chef.post("/chef/cart/add", json={"dish_id": dish_id, "qty": 2, "mode": "piece"}).get_json()
    check(r["ok"] and r["total"] == 39.8, "按份计价两份共 39.8 元")
    check(not chef.post("/chef/cart/add", json={"dish_id": dish_id, "qty": 99, "mode": "piece"}).get_json()["ok"],
          "超出库存拦截")
    r = chef.post("/chef/cart/update", json={"dish_id": dish_id, "qty": 1, "mode": "piece"}).get_json()
    check(r["ok"] and r["total"] == 19.9, "修改份数后金额更新")
    check(chef.post("/chef/cart/add", json={"dish_id": weight_id, "qty": 100, "mode": "piece"}).get_json()["ok"] is False,
          "按份页面不能加入称重菜")
    data = chef.post("/chef/checkout", json={"mode": "piece"}).get_json()
    CREATED_ORDER_NOS.append(data["order_no"])
    check(data["ok"] and data["total"] == 19.9, "按份结算生成订单")
    conn = get_db()
    item = conn.execute(
        "SELECT * FROM order_items WHERE order_id=(SELECT id FROM orders WHERE order_no=?)",
        (data["order_no"],),
    ).fetchone()
    after = conn.execute("SELECT stock FROM dishes WHERE id=?", (dish_id,)).fetchone()
    conn.close()
    check(item is not None and item["price_mode"] == "piece", "订单记录按份计价方式")
    check(after["stock"] == 4, "按份结算后库存扣减")

    print("6) 整盘称重：整体重量 × 统一克单价")
    salad_id = next(d["id"] for d in catalog["dishes"] if d["name"] == "称重·清爽沙拉")
    r = chef.post("/chef/cart/add", json={"dish_id": weight_id, "qty": 150, "mode": "weight"}).get_json()
    check(r["ok"] and r["composition"] == 150 and r["total"] == 300, "加入配比并按当前克单价试算")
    r = chef.post("/chef/cart/add", json={"dish_id": salad_id, "qty": 350, "mode": "weight"}).get_json()
    check(r["ok"] and r["composition"] == 500, "两种菜品配比累加")
    r = chef.post("/chef/weigh/set", json={"total_g": 800}).get_json()
    check(r["ok"] and r["total_g"] == 800 and r["total"] == 1600, "整盘 800g 按 2 元/克计算 1600 元")
    allocated = [i["qty"] for i in r["items"]]
    check(sum(allocated) == 800 and allocated[0] == 240, "整盘重量按配比分摊到各菜品")
    check(r["items"][0]["nutrition"]["calories"] > 0, "营养按分摊重量重新计算")
    check(not chef.post("/chef/weigh/set", json={"total_g": -5}).get_json()["ok"], "非法重量被拒绝")
    data = chef.post("/chef/checkout", json={"mode": "weight"}).get_json()
    CREATED_ORDER_NOS.append(data["order_no"])
    check(data["ok"] and data["total"] == 1600 and data["count"] == 800, "整盘称重结算成功")
    conn = get_db()
    rows = conn.execute(
        "SELECT dish_name, unit_price, quantity, subtotal, price_mode FROM order_items "
        "WHERE order_id=(SELECT id FROM orders WHERE order_no=?)",
        (data["order_no"],),
    ).fetchall()
    conn.close()
    check(len(rows) == 2 and all(r["unit_price"] == 2.0 and r["price_mode"] == "weight" for r in rows),
          "订单明细统一记录克单价与称重方式")
    check(abs(sum(r["quantity"] for r in rows) - 800) < 0.01, "订单明细重量合计等于整盘重量")

    print("7) 删除同步与测试清理")
    check(admin.post("/admin/dish/%d/delete" % dish_id, json={}).get_json()["ok"], "删除按份菜品")
    check(admin.post("/admin/dish/%d/delete" % weight_id, json={}).get_json()["ok"], "删除称重菜品")
    names = [d["name"] for d in user.get("/api/catalog").get_json()["dishes"]]
    check("测试鸡腿饭" not in names and "称重·测试牛肉" not in names, "用户端实时看到删除结果")
    cleanup()
    print("\n全部 %d 项冒烟测试通过。" % CHECK)


if __name__ == "__main__":
    try:
        main()
    finally:
        cleanup()
