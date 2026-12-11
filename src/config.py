"""全局配置 —— 所有可调参数集中在此，便于 NAS 上运维时改环境变量即生效。"""

import os

try:  # python-dotenv 在镜像里已安装；缺失时静默降级
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").strip() or default)
    except (TypeError, ValueError):
        return default


# ---- 模型 ----
MODEL = os.getenv("MODEL", "MiniMax-M2.7")
BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.minimax.chat/v1")
API_KEY_ENVS = ("OPENAI_API_KEY", "MINIMAX_API_KEY")

# 推理模型思考过程消耗的额度预留
REASONING_HEADROOM = _int("REASONING_HEADROOM", 14000)
# 单次输出上限（实测 M 系列接受 16000）
MAX_OUTPUT_TOKENS = _int("MAX_OUTPUT_TOKENS", 16000)
TEMPERATURE = _float("TEMPERATURE", 0.85)
# 单次请求超时（秒）。长篇章节 + 思考过程可能需要数分钟
REQUEST_TIMEOUT = _int("REQUEST_TIMEOUT", 600)
MAX_RETRIES = _int("MAX_RETRIES", 2)

# ---- 上下文预算（按字符估算，中文 1 字≈1 token 量级）----
CTX_BIBLE = _int("CTX_BIBLE", 1800)          # 世界观 + 文风
CTX_CHARACTERS = _int("CTX_CHARACTERS", 1400)  # 角色卡
CTX_FORESHADOW = _int("CTX_FORESHADOW", 700)   # 未回收伏笔
CTX_SUMMARY = _int("CTX_SUMMARY", 1600)        # 滚动前情
CTX_PREV_CHAPTERS = _int("CTX_PREV_CHAPTERS", 2600)  # 最近章节原文
CTX_ASSETS = _int("CTX_ASSETS", 2400)         # 导入资产：故事记忆 / 关系 / 分级大纲 / 情节分析
PREV_CHAPTER_COUNT = _int("PREV_CHAPTER_COUNT", 2)

# ---- 数据库 ----
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/zhilinainovel.db")

# ---- 定时任务 ----
# 容器默认 UTC，用户脑子里的「九点」是北京时间；任务表统一存 UTC+TZ_OFFSET 的挂钟时间
TZ_OFFSET = _int("TZ_OFFSET", 8)
# 只让一个进程当调度器（compose 里给 api 置 1、web 置 0），避免同一任务被跑两遍
SCHEDULER_ENABLED = os.getenv("ENABLE_SCHEDULER", "0").strip().lower() in ("1", "true", "yes", "on")
SCHEDULER_TICK = _int("SCHEDULER_TICK", 30)      # 每隔多少秒扫一次「有任务到点没」
# 自动备份：默认保留最近 14 份
BACKUP_KEEP = _int("BACKUP_KEEP", 14)

# ---- 品牌 ----
BRAND_NAME = os.getenv("BRAND_NAME", "智林书坊")
BRAND_SUB = os.getenv("BRAND_SUB", "AI NOVEL STUDIO")

# ---- 其它 ----
APP_VERSION = "0.10.0"
