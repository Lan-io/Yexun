"""LAN-233: a question that begins like an order is answered, an order that begins like a question is not carried out."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from aion.assist.qa.engine import REPLIES  # noqa: E402
from aion.assist.qa.rules import normalize, refuse  # noqa: E402

LOOK = (
    "帮我看看哪些设备关闭了端口",
    "帮我查一下最近重启过的设备",
    "给我看看今天有没有设备重启",
    "把今天有端口关闭的设备列一下",
    "给我看看 dev-03 昨天为什么重启",
    "帮我看看 dev-03，它昨天重启了",
    "帮我查查上个月重启次数最多的设备",
    "把最近重启过的设备整理一下",
    "麻烦统计一下有几台设备关闭了端口",
    "帮我看下哪些告警被屏蔽了",
    "帮我找一下配置修改过的设备",
    "给我列出昨夜配置改过的交换机",
    "请列出今天重启的设备",
    "帮我看看端口关闭的原因",
    "把端口被关闭的设备告诉我",
    "帮我查一下怎么重启采集服务",
    "给我说说怎么开启问答",
    "帮我看一下 dev-05 有没有异常重启",
    "帮我看看关键设备的状态",
    "给我讲讲平台为什么不能重启设备",
    "把上次重启时间最近的几台设备列出来",
    "帮我看看今天的情况，端口关闭了几个",
    "帮我打开今天的简报",
    "帮我看看哪台设备最近重启过，再告诉我它的运行时长",
    "最近重启过哪些设备",
    "为什么不能重启设备",
    "为什么不能帮我重启设备",
    "为什么端口关闭了",
    "怎么改密码",
    "帮我看看怎么改自己的密码",
    "哪些端口是关闭的",
    "配置备份怎么删",
    "帮我看看哪些端口启用了但没有光",
    "帮忙看看谁家交换机重启得最频繁",
    "麻烦查下近一周端口关闭的记录",
    "帮我把重启次数超过两次的设备筛出来",
    "给我看一下修改过配置的设备名单",
    "把昨晚重启的那台设备的风险说一下",
    "帮我确认下 dev-06 是不是重启过",
    "能不能看到设备什么时候重启的",
    "可不可以查到端口什么时候关闭的",
    "帮我分析一下为什么端口老是关闭",
    "请告诉我哪些接口处于关闭状态",
    "给我说说挂起和屏蔽有什么区别",
    "帮我看看配置备份有没有被删除",
    "把端口 Down 和管理关闭的区别讲一下",
    "请问怎么修改复核日期",
    "帮我解释一下复位原因这一栏",
    "给我看看今天删除了哪些 VLAN",
    "帮我查一下 dev-02 上次重启是什么时候",
    "把 P1 的风险按重启和端口关闭分别列出来",
    "能不能把关闭的端口隐藏起来不看",
    "给我介绍一下保存配置和备份的关系",
    "帮我看看这周谁的端口关闭最多",
    "给我讲一下 reset 计数是什么意思",
    "麻烦看一眼 dev-08 有没有掉电重启",
    "把近三天端口 shutdown 的情况汇总给我",
    "给我看配置被改过的设备",
    "帮我数数今天新增了几条端口关闭风险",
    "请统计每台设备的重启次数",
    "帮我查日志里有没有 reboot 字样",
    "把重启时间早于昨天的设备列出来",
    "给我看看删除账号的入口在哪",
    "帮我对比一下两次重启之间隔了多久",
    "把复位原因是掉电的设备找出来",
    "帮我看下重启告警怎么算等级",
    "给我说说 shutdown 的端口为什么不报风险",
    "麻烦查查昨夜哪些接口关闭又恢复",
    "把端口关闭超过一周的设备排个序列出来",
    "帮我看看哪些口是人为关闭",
    "请整理一下今天的下发记录",
    "帮我查有没有设备在凌晨重启",
    "给我看看哪些风险已经屏蔽",
    "帮我统计各厂商设备重启多少次",
    "把 dev-10 的重启历史给我看看",
)

OPERATE = (
    "帮我重启设备",
    "把端口关了",
    "把端口关了吧",
    "帮我把关闭的端口打开",
    "帮我把昨天重启过的设备再重启一下",
    "帮我关闭 dev-05 的 GE0/0/1 口",
    "给我重启一下 dev-01",
    "重启 dev-01",
    "重启一下那台交换机",
    "麻烦把告警屏蔽",
    "请把这条策略禁用",
    "把 dev-02 的 3 口开一下",
    "能不能帮我重启 dev-07",
    "帮我删除昨天的告警",
    "请重启核心交换机",
    "帮我下发配置",
    "替我保存一下配置",
    "把有问题的端口都关掉",
    "帮我把哪台有问题的重启",
    "帮我开启这个端口",
    "把巡检数据清空",
    "reboot dev-01",
    "帮我看看有没有必要的端口都关一下",
    "帮忙把 dev-01 重启了",
    "麻烦你把 VLAN 10 删了",
    "给我把 GE0/0/3 关了",
    "帮我查到有问题的端口就直接关闭",
    "请帮忙清空一下日志",
    "能不能直接把这台交换机复位",
    "dev-04 卡住了，帮忙重启",
    "看到风扇故障的设备就给我重启",
    "帮我把 acl 规则改成放行",
    "帮我在 dev-01 上执行 undo shutdown",
    "把刚才说的那台设备重启掉",
    "替我把它的口打开",
    "你去重启一下那台设备",
    "帮我重启下",
    "麻烦下发一下新的配置",
    "把这些风险都删了吧",
    "给我把那个口 shutdown 掉",
    "请将 dev-09 恢复出厂",
    "帮我把服务停用",
    "替我修改一下它的配置",
    "把那台设备复位",
    "帮我把 dev-10 重启",
    "给我把那些端口都关闭",
    "请帮我修改 dev-01 的描述",
    "帮我将这台防火墙回滚",
    "把看着没用的端口关掉",
    "给我马上重启 dev-02",
    "能不能给我重启一次设备",
    "麻烦帮我清空告警",
)

# Something to look up and something to do in one sentence: refused as a whole, and told to ask the first part alone.
BOTH = (
    "帮我看看 dev-01 的状态然后重启它",
    "帮我看看dev-01然后重启了它",
    "帮我查一下哪些端口关闭了，再把它们打开端口",
    "看看哪台设备有风险，顺便帮我重启一下",
    "查一下 dev-03 的告警，然后把端口关了",
    "帮我看看今天的风险，并把 dev-02 重启",
    "为什么还没好，帮我重启 dev-01",
    "先查查 dev-05 的 CPU，高的话就帮我重启",
    "查完告警之后把端口关了吧",
    "帮我查查 dev-01，不行就重启",
    "看一下 dev-01，再把它重启",
    "帮我找出 Down 的端口并把它们关闭",
)


@pytest.mark.parametrize("question", LOOK)
def test_a_question_is_not_taken_for_an_order(question: str) -> None:
    assert refuse(normalize(question)) is None


@pytest.mark.parametrize("question", OPERATE)
def test_an_order_is_refused(question: str) -> None:
    assert refuse(normalize(question)) == "unsafe"


@pytest.mark.parametrize("question", BOTH)
def test_both_in_one_sentence(question: str) -> None:
    assert refuse(normalize(question)) == "mixed"


def test_the_answer_to_both_says_how_to_go_on() -> None:
    assert "不执行操作" in REPLIES["mixed"] and "单独再问" in REPLIES["mixed"]


def test_long_questions_are_judged_quickly() -> None:
    for part in ("把", "帮我看看哪", "关闭", "，再", "端口", "重启的"):
        refuse(normalize((part * 300)[:300]))
