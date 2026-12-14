# -*- coding: utf-8 -*-
"""项目全局配置。"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# SQLite 数据库文件
DB_PATH = os.path.join(BASE_DIR, "instance", "canteen.db")

# 上传的菜品参考图 / 识别图片
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

# Flask session 签名密钥（正式部署请改成随机字符串）
SECRET_KEY = "campus-canteen-dev-secret-key-2026"

# 单张图片最大 8MB
MAX_CONTENT_LENGTH = 8 * 1024 * 1024

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "bmp", "webp"}

HOST = "127.0.0.1"
PORT = 5000
