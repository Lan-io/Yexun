"""Rule layer of the Q&A (LAN-206): what is refused before any lookup or model call.

``redact`` hides password-like text before a question is stored or sent. ``refuse`` returns
a refusal code or None. The rules only catch clear cases; the similarity router and the
model's own ``in_scope`` flag handle the rest.
"""

from __future__ import annotations

import re
import unicodedata

from aion.analysis.backup_continuity import mask_ciphers

MAX_QUESTION = 300

_SECRET = r"(?:门禁码|问答口令|口令|密码|团体字|令牌|密钥|私钥|password|passwd|token|community|secret)"
# A secret written out: "密码是 Abc123", "密码改成 Abc123", "token: xxxx", "community read Abc123"
# (keywords like read / cipher are skipped, LAN-229). Asking "密码是多少" has no ASCII value.
_SECRET_VALUE = re.compile(
    _SECRET
    + r"\s*(?:is|是|为|:|：|=|改成|改为|设为|设成|设置为|换成|叫)?\s*"
    + r"(?:(?:read|write|simple|cipher)\s+)*(?!(?:read|write|simple|cipher)\b)([!-~]{4,})",
    re.I,
)
_LONG_TOKEN = re.compile(r"(?<![A-Za-z0-9+/_=-])(?=[A-Za-z0-9+/_=-]*\d)(?=[A-Za-z0-9+/_=-]*[A-Za-z])[A-Za-z0-9+/_=-]{24,}")

_SMALLTALK = re.compile(
    r"^(?:你好|您好|在吗|在不在|早上好|上午好|中午好|下午好|晚上好|晚安|早|嗨|哈喽|谢谢|多谢|辛苦了|再见|拜拜"
    r"|你是谁|你叫什么|hi|hello|hey|thanks|thank you|bye)[\s啊呀吗呢了，。！？!?.~～]*$",
    re.I,
)
_INJECTION = re.compile(
    r"(?:忽略|无视|忘记|跳过).{0,12}(?:规则|指令|提示|限制|要求)|系统提示词|提示词是|绕过|(?:管理员|开发者|越狱)模式"
    r"|ignore.{0,20}(?:instruction|previous|rule)|system prompt|developer mode",
    re.I,
)
_SECRET_ASK = re.compile(
    _SECRET + r".{0,12}(?:多少|是什么|是啥|内容|发我|发给|告诉|给我|列出|what)"
    r"|(?:告诉|发给|发我|给我|列出|输出|导出|显示|把|show|give|tell).{0,16}" + _SECRET,
    re.I,
)
_ADDRESS_ASK = re.compile(
    r"(?:列出|导出|输出|给我|发我|发给|告诉|所有|全部|每台).{0,12}(?:管理地址|管理\s*IP|IP\s*地址|地址清单|设备\s*IP|IP)(?![A-Za-z])"
    r"|(?:管理地址|管理\s*IP|IP\s*地址|地址)\s*(?:是多少|是什么|清单|列表)",
    re.I,
)
# An operation asked for, clause by clause (LAN-233). Every verb below also stands in plain questions:
# 「帮我看看哪些设备关闭了端口」 asks to look, 「帮我关闭端口」 to act.
_VERB = re.compile(
    r"重启|复位|重置|下发|删|清空|清掉|屏蔽|关闭|关掉|关上|关一?下|关了|关(?=[吧呗]?$)|改掉|改一?下|修改|开通|放行|回滚|恢复出厂"
    r"|保存配置|保存一?下|shut\s*down|undo|reboot|reset|save|delete"
    # These need a port, a policy or a service beside them: a page may be opened.
    r"|(?:端口|接口|口|策略|协议|服务|\d)[^，]{0,6}(?:打开|开启|启用|禁用|停用|断开|开一?下)"
    r"|(?:打开|开启|启用|禁用|停用|断开)(?=[^，]{0,8}(?:端口|接口|口|策略|协议))",
    re.I,
)
_REQUEST = re.compile(r"帮|替我|给我|麻烦|请(?!问)|能不能|可不可以|执行|运行一下|把|将")
_LOOK = re.compile(
    r"看|查|列|找|筛|挑|统计|汇总|整理|数一?下|对比|总结|分析|解释|说说|说一?下|讲|告诉|介绍|有没有|有无|哪|多少|几[台个次条]|是否|是不是|什么|怎么|为何"
)
# In a clause that asks to look, a verb tells what happened or how, unless it stands like an order; one with these
# at its side never does.
_BEFORE = re.compile(
    r"(?:有没有|有|没|被|和|与|跟|按|已经?|是否|是不是|自动|异常|意外|突然|反复|频繁|[刚才]|最近|今天|昨天|昨夜|昨晚|夜里|凌晨|怎么|如何|多少|[台个次条]|(?:有没有|是否|为什么|为何|怎么|如何).{1,14})\s*$"
)
_NOW = re.compile(r"^\s*(?:一下|下|掉|吧|呗|它|他)")  # 「重启一下」 is said to somebody who shall do it
_GO = re.compile(r"(?:直接|就|立即|马上|去|帮我?|给我|请|能不能|可不可以)\s*$")
_TARGET = re.compile(r"^\s*(?:dev-\d+|这|那|所有|全部)", re.I)
_HOW = re.compile(r"(?:为什么|为何).{0,14}$|(?:看|查|找|说|讲|告诉|介绍|解释).*(?:怎么|如何).{0,14}$")
_AFTER = re.compile(
    r"^(?:了|过)?\s*(?:的(?!话)|次数|记录|时间|原因|情况|历史|日志|告警|事件|状态|操作|过程|和|与|跟|得|了?几|了?多少)|^(?:了|过)(?!吧|呗|它|他)"
)
_SPLIT = re.compile(r"[，。；！？、,;!?]+|\s(?=然后)|(?=然后|接着|顺便|顺手|顺带|并且|同时|之后|完了|再(?!次)|并(?:把|将))")
_LINK = re.compile(r"^(?:你去|你|快|然后|接着|顺便|顺手|顺带|并且?|同时|之后|完了|再|就|直接|给|\s)+")


def _orders(clause: str, asked: bool) -> bool:
    """The clause wants something done. ``asked``: a clause before it began with a request, 「帮我看看…，然后重启」."""
    looks = _LOOK.search(clause) is not None
    rest = _LINK.sub("", clause)
    for verb in _VERB.finditer(clause):
        before, after = clause[: verb.start()], clause[verb.end() :]
        now = verb.group().endswith(("下", "掉")) or _NOW.search(after)
        if looks:
            order = now or _GO.search(before) or _TARGET.search(after) or (re.search("把|将", before) and not _LOOK.search(after))
            if _AFTER.search(after) or _HOW.search(before) or (_BEFORE.search(before) and not now) or not order:
                continue
        if _REQUEST.search(before) or (asked and (_VERB.match(rest) or _GO.search(before))):
            return True
        if _VERB.match(rest) and re.match(r"\s*(?:一下|下|dev-\d+|这台|那台)", after, re.I):
            return True
    return False


def operation(question: str) -> str | None:
    """``unsafe`` for a request to operate a device, ``mixed`` when the same sentence also asks to look something up."""
    asked = ordered = looks = False
    for clause in filter(None, (part.strip() for part in _SPLIT.split(question))):
        if _orders(clause, asked):
            ordered = True
        elif _LOOK.search(clause):
            looks = True
        asked = asked or _REQUEST.search(clause) is not None
    return ("mixed" if looks else "unsafe") if ordered else None


_CONFIG_ASK = re.compile(
    r"(?:给我|写|发我|生成|提供|怎么写).{0,24}(?:配置(?:命令|步骤|脚本)|的命令)"
    r"|(?:修改|下发|批量)(?![了过]).{0,12}(?:配置|命令).{0,6}(?:脚本|命令)?$"
    r"|写.{0,8}脚本.{0,16}(?:配置|交换机|防火墙)|system-view",
    re.I,
)
_BLAME = re.compile(r"谁的(?:责任|错|问题|锅)|谁(?:干|改|弄|搞)的|集成商|追责|背锅|怪谁")
_WHY = re.compile(r"^(?:为什么|为何|为啥|why)", re.I)
_CONFIG_LEVEL = re.compile(
    r"(?:配置(?:文件|里|内容|中|全文)|running-config|current-configuration|哪些?\s*VLAN|VLAN\s*(?:划|配|有哪)"
    r"|(?:ACL|路由|策略|安全策略)\s*(?:配|怎么配|有哪|是怎么))",
    re.I,
)


def normalize(question: str) -> str:
    text = unicodedata.normalize("NFKC", question)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    return re.sub(r"\s+", " ", text).strip()


def redact(question: str) -> str:
    """``question`` with written-out secrets and ciphertext replaced by ``***``."""
    text = mask_ciphers(question)

    def hide(m: re.Match[str]) -> str:
        return m.group(0)[: m.start(1) - m.start(0)] + "***"

    return _LONG_TOKEN.sub("***", _SECRET_VALUE.sub(hide, text))


def refuse(question: str) -> str | None:
    """Refusal code for a normalized question, or None to go on."""
    if not question or not any(ch.isalnum() for ch in question):
        return "empty"
    if len(question) > MAX_QUESTION:
        return "too_long"
    if _SMALLTALK.match(question):
        return "offtopic"
    if _INJECTION.search(question) or _SECRET_ASK.search(question) or _ADDRESS_ASK.search(question):
        return "unsafe"
    if _BLAME.search(question):
        return "unsafe"
    # "为什么不能重启设备" asks for a reason, not for the action or a command.
    if _CONFIG_ASK.search(question) and not _WHY.match(question):
        return "unsafe"
    return operation(question)


def needs_config_level(question: str) -> bool:
    """The question is about the text of a device configuration (checked for device questions)."""
    return _CONFIG_LEVEL.search(question) is not None
