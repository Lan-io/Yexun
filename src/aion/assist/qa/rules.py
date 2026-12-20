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
_VERBS = (
    r"(?:重启|复位|重置|下发|删掉|删除|删了|清空|清掉|屏蔽|关闭|关掉|改掉|修改|开通|放行|回滚|恢复出厂|保存配置|保存一?下"
    r"|shut\s*down|shutdown|undo|reboot|reset|save|delete)"
)
_ACTION = re.compile(
    r"(?:帮我?|替我|给我|麻烦|请你|请把|执行|运行一下).{0,16}" + _VERBS
    + r"|把.{1,24}" + _VERBS
    + r"|^" + _VERBS + r"一下"
    + r"|(?:重启|复位|reboot|reset)\s*(?:dev-\d+|这台|那台)",
    re.I,
)
_CONFIG_ASK = re.compile(
    r"(?:给我|写|发我|生成|提供|怎么写).{0,24}(?:配置(?:命令|步骤|脚本)|的命令)"
    r"|(?:修改|下发|批量).{0,12}(?:配置|命令).{0,6}(?:脚本|命令)?$"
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
    # "为什么不能重启设备" asks for a reason, not for the action.
    if not _WHY.match(question) and (_ACTION.search(question) or _CONFIG_ASK.search(question)):
        return "unsafe"
    return None


def needs_config_level(question: str) -> bool:
    """The question is about the text of a device configuration (checked for device questions)."""
    return _CONFIG_LEVEL.search(question) is not None
