# -*- coding: utf-8 -*-
"""智能营养、推荐与搭配算法。

本模块只依赖 Python 标准库，输入是菜品字典（来自数据库），输出是可直接
序列化为 JSON 的字典。这样既能被 Flask 接口调用，也能单独写单元测试。

核心能力：
  1. 根据菜名推断分类、荤素、口味与营养值；
  2. 按热量/蛋白质/脂肪/碳水/纤维计算一份菜品的营养价值；
  3. 按“减脂、增肌、控糖、甜口、辣口、清淡、均衡”对菜品打分推荐；
  4. 自动搭配餐盘，以及生成每日 5 荤 5 素菜单。
"""
from __future__ import annotations

import hashlib
import math

GOALS = {
    "减脂": "优先低热量、高蛋白、高纤维，控制脂肪和精制碳水",
    "增肌": "优先高蛋白、适量碳水，保证能量供给",
    "控糖": "优先低碳水、低升糖、高纤维，减少甜饮和油炸",
    "甜口": "优先甜味、甜品与含糖饮品，满足想吃甜的需求",
    "辣口": "优先香辣、麻辣、宫保等辣味菜品",
    "清淡": "优先清蒸、白灼、清炒与汤品，少油少盐",
    "均衡": "综合营养评分、荤素比例与口味多样性",
}

TASTE_OPTIONS = ["甜", "辣", "清淡", "酸甜", "咸鲜"]

# 顺序很重要：先判断更具体的类别（如牛肉面先归为主食，而不是荤菜）
CATEGORY_RULES = [
    (("可乐", "果汁", "奶茶", "咖啡", "酸奶", "豆浆", "雪碧", "饮料", "冰镇"), "饮品", "饮品"),
    (("米饭", "面条", "牛肉面", "馒头", "包子", "饺子", "炒饭", "米粉", "杂粮饭", "南瓜粥", "粥", "饼"), "面食主食", "主食"),
    (("汤", "羹"), "汤品", "汤品"),
    (("凉拌", "拌菜", "泡菜", "拍黄瓜"), "清爽小菜", "小菜"),
    (("鸡胸", "鸡腿", "鸡丁", "鸡肉", "鸭", "牛肉", "猪肉", "羊肉", "排骨", "鱼片", "鲈鱼", "虾", "肉丝", "肉末", "香肠", "培根", "炒蛋", "蛋花"), "中式热菜", "荤菜"),
    (("西兰花", "土豆", "黄瓜", "番茄", "茄子", "豆角", "生菜", "菠菜", "白菜", "青菜", "胡萝卜", "蘑菇", "豆腐", "冬瓜", "苦瓜", "莲藕", "芹菜", "南瓜", "时蔬", "沙拉"), "中式热菜", "素菜"),
    (("鸡", "鸭", "牛", "猪", "羊", "鱼", "虾", "肉", "蛋"), "中式热菜", "荤菜"),
]

# 每 1 份（或每 100g）的基础营养值
NUTRITION_BASE = {
    "荤菜": dict(calories=235, protein=24, fat=13, carbs=4, fiber=0.8, sodium=520, vitamin=18, mineral=22),
    "素菜": dict(calories=95, protein=4, fat=3, carbs=13, fiber=3.2, sodium=260, vitamin=78, mineral=45),
    "主食": dict(calories=260, protein=7, fat=2, carbs=50, fiber=1.2, sodium=120, vitamin=8, mineral=16),
    "汤品": dict(calories=65, protein=4, fat=2, carbs=7, fiber=0.5, sodium=420, vitamin=16, mineral=12),
    "饮品": dict(calories=145, protein=1, fat=0.5, carbs=32, fiber=0.2, sodium=35, vitamin=12, mineral=5),
    "小菜": dict(calories=85, protein=3, fat=4, carbs=8, fiber=2.4, sodium=480, vitamin=42, mineral=28),
    "其他": dict(calories=150, protein=8, fat=6, carbs=18, fiber=1.5, sodium=350, vitamin=25, mineral=20),
}

NUTRITION_FIELDS = ("calories", "protein", "fat", "carbs", "fiber", "sodium", "vitamin", "mineral")


def _get(obj, key, default=None):
    """同时兼容 dict 和 sqlite3.Row。"""
    if isinstance(obj, dict):
        return obj.get(key, default)
    try:
        return obj[key]
    except (KeyError, IndexError):
        return default


def guess_category(name):
    """根据菜名推断分类名与荤素类型。"""
    text = str(name or "").strip()
    for keywords, category, dish_type in CATEGORY_RULES:
        if any(word in text for word in keywords):
            return category, dish_type
    return "中式热菜", "其他"


def guess_taste(name):
    text = str(name or "").strip()
    if any(w in text for w in ("麻辣", "香辣", "辣子", "宫保", "水煮", "泡椒", "爆辣")):
        return "辣"
    if any(w in text for w in ("甜", "糖醋", "蜜", "可乐", "果汁", "奶茶", "蛋糕", "甜品")):
        return "甜"
    if any(w in text for w in ("酸", "番茄", "醋溜", "柠檬", "凉拌")):
        return "酸甜"
    if any(w in text for w in ("清蒸", "清炒", "白灼", "清淡", "紫菜", "冬瓜", "沙拉")):
        return "清淡"
    return "咸鲜"


def suggest_dish(name):
    """智能推断新菜品的分类、类型、口味、营养与简介。"""
    text = str(name or "").strip()
    category, dish_type = guess_category(text)
    taste = guess_taste(text)
    nutrition = dict(NUTRITION_BASE.get(dish_type, NUTRITION_BASE["其他"]))

    # 按烹饪方式和食材特征修正营养估算
    if any(w in text for w in ("鸡胸", "鸡脯")):
        nutrition["protein"] += 9
        nutrition["fat"] = max(1, nutrition["fat"] - 8)
        nutrition["calories"] -= 20
    if "牛" in text:
        nutrition["protein"] += 4
    if "豆腐" in text:
        nutrition["protein"] += 5
        nutrition["fat"] = max(1, nutrition["fat"] - 1)
    if any(w in text for w in ("红烧", "油炸", "炸", "糖醋", "肥", "五花", "干煸")):
        nutrition["calories"] += 70
        nutrition["fat"] += 8
        nutrition["carbs"] += 6
    if any(w in text for w in ("清蒸", "白灼", "清炒", "水煮", "凉拌")):
        nutrition["calories"] = max(40, nutrition["calories"] - 25)
        nutrition["fat"] = max(1, nutrition["fat"] - 4)
        nutrition["sodium"] = max(80, nutrition["sodium"] - 90)
    if taste == "甜":
        nutrition["carbs"] += 12
        nutrition["calories"] += 45
    if taste == "辣":
        nutrition["sodium"] += 120

    for key in NUTRITION_FIELDS:
        nutrition[key] = round(max(0.0, float(nutrition[key])), 1)
    nutrition["health_score"] = health_score(nutrition)

    tags = []
    if nutrition["protein"] >= 20:
        tags.append("高蛋白")
    if nutrition["fiber"] >= 3:
        tags.append("高纤维")
    if nutrition["calories"] <= 120:
        tags.append("低热量")
    if nutrition["fat"] <= 4:
        tags.append("低脂")
    if taste in ("甜", "辣", "清淡"):
        tags.append(taste + "口")

    desc = "智能识别为%s，口味%s，营养数据为系统估算值，管理员可手动修正。" % (dish_type, taste)
    return {
        "name": text,
        "category_name": category,
        "dish_type": dish_type,
        "taste": taste,
        "tags": "、".join(tags),
        "description": desc,
        "price_mode": "weight" if "称重" in text else "piece",
        "unit_label": "g" if "称重" in text else "份",
        "default_qty": 150 if "称重" in text else 1,
        "nutrition": nutrition,
        "confidence": min(98, 78 + len(text) * 3 + (5 if dish_type in ("荤菜", "素菜") else 0)),
    }


def health_score(nutrition):
    """把营养数据折算为 40~98 的健康分。"""
    n = {k: float(_get(nutrition, k, 0) or 0) for k in NUTRITION_FIELDS}
    score = (
        76
        + n["protein"] * 0.55
        + n["fiber"] * 3.2
        + n["vitamin"] * 0.09
        + n["mineral"] * 0.06
        - n["fat"] * 0.75
        - n["sodium"] / 110.0
        - max(0, n["calories"] - 260) * 0.045
    )
    return int(max(40, min(98, round(score))))


def compute_nutrition(dish, qty):
    """按实际数量计算营养总量。

    单件菜：营养字段表示每 1 份，数量即份数；
    称重菜：营养字段表示每 100g，数量是克数。
    """
    qty = float(qty or 0)
    if qty <= 0:
        qty = 0
    factor = qty / 100.0 if _get(dish, "price_mode", "piece") == "weight" else qty
    result = {}
    for key in NUTRITION_FIELDS:
        result[key] = round(float(_get(dish, key, 0) or 0) * factor, 1)
    result["health_score"] = int(_get(dish, "health_score", 0) or 0)
    result["basis"] = "按 %.1f g 计算" % qty if _get(dish, "price_mode", "piece") == "weight" else "按 %.0f 份计算" % qty
    return result


def sum_nutrition(lines):
    """把多道菜的营养数据相加。"""
    totals = {key: 0.0 for key in NUTRITION_FIELDS}
    for line in lines:
        nutrition = line.get("nutrition", line) if isinstance(line, dict) else {}
        for key in NUTRITION_FIELDS:
            totals[key] += float(nutrition.get(key, 0) or 0)
    totals = {key: round(value, 1) for key, value in totals.items()}
    scores = [int(line.get("nutrition", line).get("health_score", 0) or 0)
              for line in lines if isinstance(line, dict) and line.get("nutrition", line).get("health_score")]
    totals["health_score"] = int(round(sum(scores) / len(scores))) if scores else 0
    return totals


def _goal_score(dish, goal):
    """返回 (得分, 推荐理由列表)。"""
    c = float(_get(dish, "calories", 0) or 0)
    p = float(_get(dish, "protein", 0) or 0)
    f = float(_get(dish, "fat", 0) or 0)
    carb = float(_get(dish, "carbs", 0) or 0)
    fiber = float(_get(dish, "fiber", 0) or 0)
    sodium = float(_get(dish, "sodium", 0) or 0)
    taste = str(_get(dish, "taste", "") or "")
    score = float(_get(dish, "health_score", 70) or 70)
    reasons = []

    if goal == "减脂":
        score += p * 1.3 - c * 0.09 - f * 0.85 + fiber * 2.6
        if p >= 18:
            reasons.append("高蛋白")
        if c <= 130:
            reasons.append("低热量")
        if f <= 5:
            reasons.append("低脂肪")
    elif goal == "增肌":
        score += p * 2.1 + carb * 0.18 + c * 0.025 - f * 0.25
        if p >= 20:
            reasons.append("蛋白质充足")
        if carb >= 30:
            reasons.append("补充糖原")
    elif goal == "控糖":
        score += -carb * 0.9 - c * 0.05 + fiber * 2.8 + p * 0.5
        if carb <= 15:
            reasons.append("低碳水")
        if fiber >= 3:
            reasons.append("高纤维")
    elif goal == "甜口":
        score += 34 if taste == "甜" else -12
        if taste == "甜":
            reasons.append("甜味满足")
    elif goal == "辣口":
        score += 34 if taste == "辣" else -12
        if taste == "辣":
            reasons.append("香辣开胃")
    elif goal == "清淡":
        score += 20 if taste in ("清淡", "酸甜") else -6
        score += -f * 0.8 - sodium / 140.0
        if taste == "清淡":
            reasons.append("少油清淡")
    else:
        score += 0.2 * (p + fiber) - 0.1 * f

    # 用菜品 id 做稳定微调，避免同分并列时顺序呆板
    did = int(_get(dish, "id", 0) or 0)
    score += ((did * 37) % 9) / 10.0
    return round(score, 2), reasons


def recommend_dishes(dishes, goal="均衡", taste="", limit=6):
    """按目标和口味推荐菜品，返回带匹配度和理由的列表。"""
    goal = goal if goal in GOALS else "均衡"
    ranked = []
    for dish in dishes:
        if float(_get(dish, "stock", 0) or 0) <= 0:
            continue
        score, reasons = _goal_score(dish, goal)
        dish_taste = str(_get(dish, "taste", "") or "")
        if taste and taste != "不限":
            if dish_taste == taste:
                score += 18
                if "符合口味" not in reasons:
                    reasons.append("符合%s口味" % taste)
            else:
                score -= 10
        ranked.append({
            "dish": dish,
            "score": round(max(20, min(99, score)), 1),
            "reasons": reasons[:2],
        })
    ranked.sort(key=lambda item: item["score"], reverse=True)
    result = []
    for item in ranked[:limit]:
        dish = item["dish"]
        result.append({
            "id": dish["id"],
            "name": dish["name"],
            "image_url": _get(dish, "image_path", "") or "",
            "category_name": _get(dish, "category_name", ""),
            "dish_type": _get(dish, "dish_type", ""),
            "taste": _get(dish, "taste", ""),
            "price": round(float(_get(dish, "price", 0) or 0), 2),
            "price_mode": _get(dish, "price_mode", "piece"),
            "unit_label": _get(dish, "unit_label", "份"),
            "calories": _get(dish, "calories", 0),
            "protein": _get(dish, "protein", 0),
            "fat": _get(dish, "fat", 0),
            "match": item["score"],
            "reason": " · ".join(item["reasons"]) or "综合营养均衡",
        })
    return result


def _rank_type(dishes, dish_type, goal, seed=0):
    ranked = []
    for dish in dishes:
        if _get(dish, "dish_type", "") != dish_type:
            continue
        if float(_get(dish, "stock", 0) or 0) <= 0:
            continue
        score, _ = _goal_score(dish, goal)
        # 每日轮换：日期参与打分，让不同日期的菜单有变化但可复现
        score += ((int(_get(dish, "id", 0) or 0) * seed) % 13) / 10.0
        ranked.append((score, dish))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [dish for _, dish in ranked]


def build_meal(dishes, goal="减脂", meat_count=2, veg_count=2, staple_count=1):
    """按目标生成一份 smart meal（用户餐盘）。"""
    goal = goal if goal in GOALS else "均衡"
    picked = []
    used = set()
    for dtype, count in (("荤菜", meat_count), ("素菜", veg_count), ("主食", staple_count)):
        for dish in _rank_type(dishes, dtype, goal)[:count]:
            if dish["id"] in used:
                continue
            used.add(dish["id"])
            nutrition = compute_nutrition(dish, 1)
            picked.append({
                "id": dish["id"],
                "name": dish["name"],
                "dish_type": dtype,
                "image_url": _get(dish, "image_path", "") or "",
                "price": round(float(_get(dish, "price", 0) or 0), 2),
                "nutrition": nutrition,
            })
    totals = sum_nutrition([{"nutrition": item["nutrition"]} for item in picked])
    if goal == "减脂":
        analysis = "这份搭配控制总热量在 %.0f kcal 左右，蛋白质 %.0fg、脂肪 %.0fg，适合减脂期作为一餐。" % (
            totals["calories"], totals["protein"], totals["fat"])
    elif goal == "增肌":
        analysis = "这份搭配提供 %.0fg 蛋白质和 %.0f kcal 能量，碳水可帮助训练后恢复。" % (
            totals["protein"], totals["calories"])
    else:
        analysis = "荤素与主食按 %.0f / %.0f / %.0f 搭配，总热量约 %.0f kcal，蛋白质 %.0fg。" % (
            meat_count, veg_count, staple_count, totals["calories"], totals["protein"])
    return {"items": picked, "totals": totals, "analysis": analysis, "goal": goal}


def build_daily_menu(dishes, menu_date, meat_count=5, veg_count=5):
    """生成某一天的 5 荤 5 素菜单，并做蛋白质/脂肪/热量校正。"""
    seed = int(str(menu_date).replace("-", "")) or 20260101
    meats = _rank_type(dishes, "荤菜", "均衡", seed)[:meat_count]
    veggies = _rank_type(dishes, "素菜", "均衡", seed * 3 + 7)[:veg_count]

    shortage = []
    if len(meats) < meat_count:
        shortage.append("荤菜仅找到 %d 道" % len(meats))
    if len(veggies) < veg_count:
        shortage.append("素菜仅找到 %d 道" % len(veggies))

    chosen = meats + veggies

    def totals_of(items):
        return sum_nutrition([{"nutrition": compute_nutrition(d, 1)} for d in items])

    # 简单而可解释的校正：蛋白质不足就换入高蛋白荤菜，脂肪过高就换入低脂荤菜
    unused_meat = [d for d in dishes if _get(d, "dish_type", "") == "荤菜" and d not in meats]
    for _ in range(3):
        totals = totals_of(chosen)
        if totals["protein"] < 90 and unused_meat:
            donor = max(unused_meat, key=lambda d: float(_get(d, "protein", 0) or 0))
            weakest = min(meats, key=lambda d: float(_get(d, "protein", 0) or 0))
            meats[meats.index(weakest)] = donor
            unused_meat.remove(donor)
        elif totals["fat"] > 80 and unused_meat:
            donor = min(unused_meat, key=lambda d: float(_get(d, "fat", 0) or 0))
            richest = max(meats, key=lambda d: float(_get(d, "fat", 0) or 0))
            meats[meats.index(richest)] = donor
            unused_meat.remove(donor)
        else:
            break
    chosen = meats + veggies
    totals = totals_of(chosen)

    if shortage:
        analysis = "今日菜单：" + "，".join(shortage) + "，已按现有菜品生成。"
    else:
        analysis = (
            "今日菜单按 5 荤 5 素智能搭配：总热量约 %.0f kcal，蛋白质 %.0fg，脂肪 %.0fg，碳水 %.0fg。"
            "算法优先选择高蛋白低脂荤菜与高纤维素菜，并按日期轮换避免每天重复。"
        ) % (totals["calories"], totals["protein"], totals["fat"], totals["carbs"])

    items = []
    for idx, dish in enumerate(chosen):
        items.append({
            "dish_id": dish["id"],
            "dish_type": _get(dish, "dish_type", ""),
            "sort_order": idx,
        })
    return {"items": items, "totals": totals, "analysis": analysis, "shortage": shortage}
