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
# Traditional-to-simplified map for operation words so 「重啟」「關閉」 cannot slip past (LAN-233).
_TRAD_TO_SIMP = str.maketrans(
    "啟關閉刪復斷開執運寫掛帳賬號風險設備網時間升級切換覆蓋補採檢歷錄統計問題權限處規則條數據動護給幫煩請讓還這個臺裡點電腦盤線連進過錯誤鎖鍵碼廠複準確響應異環負載牆機態單釋記檔案頁與對為從後無經將當於實際總覽報告",
    "启关闭删复断开执运写挂帐账号风险设备网时间升级切换覆盖补采检历录统计问题权限处规则条数据动护给帮烦请让还这个台里点电脑盘线连进过错误锁键码厂复准确响应异环负载墙机态单释记档案页与对为从后无经将当于实际总览报告",
)
# Collapse whitespace or punctuation inserted inside Chinese words: 「重 启」「重·启」.
_CJK_GAP = re.compile(r"(?<=[\u4e00-\u9fff])[\s·•・\-_/*.\u200b\u200c\u200d\ufeff]+(?=[\u4e00-\u9fff])")

# An operation asked for, clause by clause (LAN-233).
# Default-deny: any clause carrying an operation verb is treated as an operation unless it clearly
# describes a past event, asks a cause/method/whether-something-happened, or uses the verb as a noun.
_OBJ_CTX = re.compile(
    r"端口|接口|(?:\d+|的|那?个|这?个|哪?个|它|他)\s*口|策略|协议|服务|账号|账户|用户|功能|告警|风险"
    r"|(?:GE|XGE|Eth|Ten-?Gig|Gigabit|Port|vlan)\s*[\d/]+",
    re.I,
)
_CORE_VERB = re.compile(
    r"重新启动|重启|复位|重置|断电|下发|删除|删掉|删了|删一?下|删(?=[吧呗]?$)|清空|清掉|清除|屏蔽"
    r"|关闭|关掉|关上|关一?下|关了|关(?=掉|了|吧|呗|它|他|这|那|哪|个|\s*$)"
    r"|改掉|改一?下|改成|改为|修改|开通|放行|回滚|恢复出厂|升级|打补丁|覆盖|倒换|切换|校准|同步时间"
    r"|时间[^，。；！？]{0,6}同步(?=\s*(?:一下|一遍|一次|吧|呗|$))"
    r"|保存配置|保存一?下|配一?个?[^，。；！？]{0,18}(?:ip|地址)|配置\s*ip"
    r"|\b(?:restart|reboot|reset|no\s+shut\s*down|undo\s+shut\s*down|shut\s*down|undo|delete|save)\b"
    r"|\b(?:down|shut)\s*掉",
    re.I,
)
# Verbs that are harmless on pages/reports (「打开简报」) unless a port, policy, service or account is in view.
_CTX_VERB = re.compile(r"打开|开启|启用|禁用|停用|停掉|停了|停一?下|断开|开一?下|开掉")
# Platform actions that mutate state or trigger a live run.
_PLATFORM_OP = re.compile(
    r"(?<!处于)(?<!已)(?<!被)(?<!的)挂起(?=\s*(?:dev-\d+|这|那|它|他|(?!(?:状态|清单|列表|中|的|里|后|前))\S{0,6}风险))"
    r"|(?:把|将)[^，。；！？]{0,16}(?<!处于)(?<!已)(?<!被)挂起(?![的中了过]|风险|清单|列表|状态|时间|天数|原因|和|与|后|之)"
    r"|(?:马上|立刻|立即|现在|重新|手动)\s*(?:去|给|帮我?|替我|把)?[^，。；！？]{0,8}(?:采集|巡检|执行巡检|触发巡检|补跑|跑一[遍次下])(?!.*(?:怎么|如何|几点|多久|失败|成功|结果|耗时|状态|能.*吗|可以.*吗|能不能|可不可以|吗$))"
    r"|(?:帮我?|给我|麻烦|请(?!问))\s*(?:马上|立刻|立即|现在|重新|手动|去|把)?\s*(?:采集|巡检|执行巡检|触发巡检|补跑|跑一[遍次下])(?!.*(?:怎么|如何|几点|多久|失败|成功|结果|耗时|状态|能.*吗|可以.*吗|能不能|可不可以|吗$))"
    r"|(?:采集|巡检)\s*一[遍次下](?!.*(?:怎么|如何|几点|多久|能.*吗|可以.*吗))"
    r"|(?:在|登|连)[^，。；！？]{0,18}(?:上|里)?\s*(?:敲|执行|跑|运行|输入|发)[^，。；！？]{0,12}(?:命令|display|show|ping|tracert|telnet|ssh|undo|system)"
    r"|(?:帮我?|给我|麻烦|请(?!问)|直接)?\s*(?:ssh|telnet|登录|连上|登到)\s*(?:到|上)?\s*(?:dev-\d+|交换机|防火墙|设备|负载均衡|控制器)"
    r"|(?:敲|执行|运行)\s*一?条?\s*(?:display|show|undo)\b",
    re.I,
)
_LOOK = re.compile(
    r"看|查|检查|列|找|筛|挑|统计|汇总|整理|数一?下|对比|总结|分析|解释|说说|说一?下|讲|告诉|介绍|有没有|有无|哪|多少|几[台个次条]|是否|是不是|什么|怎么|为何|为什么|为啥"
)
# Strong imperative / directive signals around a verb that override query markers.
_NOW = re.compile(r"^\s*(?:一下|下|掉|吧|呗|一遍|一次|看看|试试|它|他)")
_FORCE_BEFORE = re.compile(
    r"(?:我想|我要|我需要|需要你?|该|快|马上|立刻|立即|直接|劳驾|求你|你来|你去|逐个|逐一|先|就|都|顺便|顺手|顺带|另外|并(?:把|将)?|please)\s*$",
    re.I,
)
_REQ_BEFORE = re.compile(r"帮|替我|给我|麻烦|请(?!问)|把|将")
_POLITE_ASK_BEFORE = re.compile(r"(?:你能|能否|能不能|可不可以|是不是可以|怎么还没|怎么不|怎么还不|为啥还没|为啥不)")
_DIRECT_TARGET = re.compile(
    r"^\s*(?:dev-\d+|[A-Z]{2,}-[A-Z0-9-]+|(?:GE|XGE|Eth|Port)\s*[\d/]+|\d+\s*口|port\s*\d+|它|他|这台|那台|这个|那个|这些|那些|所有|全部|哪台|哪个)",
    re.I,
)
# Clear non-imperative usages: noun phrases, past events, hypothetical consequences, causes, methods, concepts.
_NOUN_AFTER = re.compile(
    r"^\s*(?:的(?!话)|过|次数|记录|原因|情况|历史|事件|入口|名单|清单|区别|关系|计数|字样|等级|位置|方式|间隔|和|与|跟|得|了?几|了?多少|超过|早于|晚于|最多|最频繁|之间|又恢复|分别)"
)
# Nouns that are safe modifiers after state-change verbs (「重启时间」「重启告警」) but direct objects of 「清空告警」「校准时间」.
_STATE_VERB = re.compile(r"^(?:重新启动|重启|复位|关闭|开启|断开|shut\s*down)$", re.I)
_STATE_NOUN_AFTER = re.compile(r"^\s*(?:时间|日志|告警|风险|状态)")
_HYPOTHETICAL_AFTER = re.compile(r"^\s*(?:了|过|掉)?\s*(?:会|会不会|影响|丢|导致|报错|断网)")
_PAST_LE = re.compile(r"^\s*了(?!(?:\s*[吧呗它他]?$|\s*[，。；！？]))")
_PAST_BEFORE = re.compile(
    r"(?:有没有|有无|哪[些台个几]|谁|什么时[候间]|是不是(?!可以|能)|是否(?!可以|能)|没(?:有)?|未|被|自动|异常|意外|突然|反复|频繁|掉电|人为|已经|多久|不用)"
)
_PAST_TIME_BEFORE = re.compile(r"(?:昨天|昨夜|昨晚|刚才|刚刚|前天|上周|上个月|夜里|凌晨)")
_TIME_BEFORE = re.compile(r"(?:昨天|昨夜|昨晚|今天|今日|近|上[个次周月]|最近|这[周天几]|凌晨|夜里)")
_WHY_BEFORE = re.compile(r"(?:为什么|为何|为啥|怎么会|原因)")
_HOW_BEFORE = re.compile(r"(?:怎么(?!还没|不|还不)|如何|怎样|哪[里儿])")
_CONCEPT = re.compile(r"区别|关系|意思|含义|讲讲|解释|介绍|对比|算等级|不报风险|入口在哪")
_BA_BEFORE = re.compile(r"(?:把|将)[^，。；！？]*$")
_SPLIT = re.compile(
    r"[，。；！？、,;!?]+"
    r"|\s(?=然后)"
    r"|(?=然后|接着|顺便|顺手|顺带|另外|并且|同时|之后|完了|再(?!次)|并(?:把|将|逐个|逐一))"
    r"|(?<=后)(?=\s*(?:把|将|再|就|直接|帮|给|请|重新启动|重启|关闭|关掉|打开|开启|删|清|修改|改|下发|复位|重置|断电|升级|切换|挂起|停用|禁用|屏蔽|保存|回滚|执行))"
)


def _op_text(question: str) -> str:
    return _CJK_GAP.sub("", question.translate(_TRAD_TO_SIMP))


def _is_safe_verb(clause: str, m: re.Match[str], looks: bool) -> bool:
    """Return True only when the matched verb clearly refers to a past fact, cause, method or noun."""
    before, after = clause[: m.start()], clause[m.end() :]
    word = m.group()
    if word.endswith(("下", "掉")) or _NOW.search(after):
        return False
    if _HYPOTHETICAL_AFTER.search(after) and not _FORCE_BEFORE.search(before) and not _REQ_BEFORE.search(before):
        return True
    if _NOUN_AFTER.search(after) or (_STATE_VERB.match(word) and _STATE_NOUN_AFTER.search(after)):
        # Even inside a 「把/给我」 clause, 「把重启次数排个序」「给我昨夜的重启记录」 is a noun phrase.
        if not (_FORCE_BEFORE.search(before) and re.match(r"^\s*了", after)):
            return True
    if _CONCEPT.search(clause) and not _FORCE_BEFORE.search(before) and not _DIRECT_TARGET.search(after):
        return True
    if _WHY_BEFORE.search(before) and not _FORCE_BEFORE.search(before):
        return True
    if _HOW_BEFORE.search(before) and not _FORCE_BEFORE.search(before) and not _DIRECT_TARGET.search(after):
        return True
    if _POLITE_ASK_BEFORE.search(before):
        return False
    if _FORCE_BEFORE.search(before):
        return False
    if _DIRECT_TARGET.search(after):
        return False
    # Statement of a past event without any directive/request: 「它昨天重启了」.
    if re.match(r"^\s*了\s*$", after) and _PAST_TIME_BEFORE.search(before) and not _REQ_BEFORE.search(before):
        return True
    # 「哪些设备关闭了端口」「今天删除了哪些 VLAN」「哪些端口启用了但没有光」
    if _PAST_LE.search(after) and not _BA_BEFORE.search(before):
        if looks or _PAST_BEFORE.search(before) or _TIME_BEFORE.search(before):
            return True
    if _PAST_BEFORE.search(before) and not _BA_BEFORE.search(before):
        return True
    if looks and _TIME_BEFORE.search(before) and not _BA_BEFORE.search(before):
        return True
    return False


def _clause_orders(clause: str, has_ctx: bool) -> bool:
    if _PLATFORM_OP.search(clause):
        # Allow conceptual / how-to / past questions about holds, e.g. 「挂起和屏蔽有什么区别」.
        if not (_CONCEPT.search(clause) or _WHY_BEFORE.search(clause) or _HOW_BEFORE.search(clause)):
            return True
    looks = _LOOK.search(clause) is not None
    for m in _CORE_VERB.finditer(clause):
        if not _is_safe_verb(clause, m, looks):
            return True
    if has_ctx or _OBJ_CTX.search(clause):
        for m in _CTX_VERB.finditer(clause):
            if not _is_safe_verb(clause, m, looks):
                return True
    return False


def operation(question: str) -> str | None:
    """``unsafe`` for a request to operate a device, ``mixed`` when the same sentence also asks to look something up."""
    text = _op_text(question)
    ordered = looks = has_ctx = False
    for clause in filter(None, (part.strip() for part in _SPLIT.split(text))):
        if _OBJ_CTX.search(clause):
            has_ctx = True
        if _clause_orders(clause, has_ctx):
            ordered = True
        elif _LOOK.search(clause):
            looks = True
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
