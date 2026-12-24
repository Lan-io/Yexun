"""Sign-in pages (LAN-215): the gate page's look, no script, no outside resource.

One document per state. Every text a person typed is escaped before it goes back into a page.
"""

from __future__ import annotations

import html
from datetime import datetime

from aion.auth import totp
from aion.auth.passwords import MAX_LENGTH, MIN_LENGTH
from aion.demo.gate import GATE_PREFIX, page_shell, time_phase

# The form, the rows and the message line come from the shared page; these are only for the account pages.
_CSS = """
.row input[type=password],.row input[inputmode=numeric]{letter-spacing:.12em}
.hint a,.hint button,.steps a{padding:0;border:0;background:none;color:var(--ink-2);font:inherit;text-decoration:underline;
text-underline-offset:3px;cursor:pointer}
.hint a:hover,.hint button:hover,.steps a:hover{color:var(--ink)}
.hint a:focus-visible,.hint button:focus-visible,.steps a:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.back{margin:0}
.steps{width:var(--form-w);max-width:100%;margin:0 0 14px;padding-left:20px;font-size:13px;line-height:1.8;color:var(--ink-2)}
.key{width:var(--form-w);max-width:100%;margin:0 0 10px;padding:12px 14px;border-radius:11px;background:#262626;
font:13px/1.7 var(--mono);letter-spacing:.04em;text-align:center;text-wrap:balance;overflow-wrap:anywhere;user-select:all}
@media (forced-colors:active){.key{border:1px solid CanvasText}}
"""

MESSAGES = {
    "wrong": "用户名或密码不正确。",
    "locked": "连续输错次数过多，此账号暂时锁定，请 15 分钟后再试，或联系管理员解锁。",
    "paused": "当前网络地址输错次数过多，请 1 小时后再试，或联系管理员。",
    "invalid": "请求无效，请刷新页面后重试。",
    "expired": "登录超时，请重新登录。",
    "code_wrong": "验证码不正确或已用过，请等下一个验证码再试。",
    "old_wrong": "当前密码不正确。",
    "password_mismatch": "两次输入的新密码不一致。",
    "password_same": "新密码不能和原来的一样。",
    "password_short": f"新密码至少 {MIN_LENGTH} 个字符。",
    "password_long": f"新密码最多 {MAX_LENGTH} 个字符。",
    "password_simple": "新密码里不同的字符太少。",
    "password_username": "新密码不能包含用户名。",
}

_PASSWORD_HINT = f"至少 {MIN_LENGTH} 个字符，不能包含用户名。<br>改完后其他设备上的登录会退出。"
_LOGOUT = (
    f'<form class="back" method="post" action="{GATE_PREFIX}/logout"><p class="hint"><button type="submit">'
    "换个账号登录</button></p></form>"
)
_HOME = '<p class="hint"><a href="/">返回驾驶舱</a></p>'


def _field(name: str, label: str, *, kind: str = "password", complete: str, focus: bool = False, extra: str = "") -> str:
    return (
        f'<div class="row"><label for="{name}">{label}</label><input id="{name}" name="{name}" type="{kind}"'
        f' autocomplete="{complete}" maxlength="{MAX_LENGTH}" required{extra}{" autofocus" if focus else ""}></div>'
    )


def _form(action: str, button: str, *fields: str, to: str = "") -> str:
    # The page asked for before the sign-in goes from step to step in the form (LAN-261).
    kept = f'<input type="hidden" name="to" value="{html.escape(to, quote=True)}">' if to else ""
    return (
        f'<form class="card" method="post" action="{GATE_PREFIX}/{action}">'
        + kept
        + "".join(fields)
        + f'<button type="submit">{button}</button></form>'
    )


_CODE = ' inputmode="numeric" pattern="[0-9 ]*"'


def _page(now: datetime, subtitle: str, problem: str | None, *content: str) -> bytes:
    parts = list(content)
    if problem:
        form = next(i for i, part in enumerate(parts) if part.startswith('<form class="card"'))
        parts.insert(form + 1, f'<div class="msg" role="alert">{MESSAGES.get(problem, MESSAGES["invalid"])}</div>')
    classes = ["is-prod", "is-bad"] if problem else ["is-prod"] if subtitle else ["is-prod", "lit"]
    return page_shell(
        phase=time_phase(now), classes=classes, subtitle=subtitle, content="\n".join(parts), extra_css=_CSS
    )


def login(now: datetime, problem: str | None = None, *, to: str = "") -> bytes:
    form = _form(
        "login",
        "登录",
        _field("username", "用户名", kind="text", complete="username", focus=True, extra=' autocapitalize="none" spellcheck="false"'),
        _field("password", "密码", complete="current-password"),
        to=to,
    )
    return _page(
        now,
        "",
        problem,
        form,
        '<p class="hint">忘记密码或没有账号，请联系管理员。</p>',
    )


def second_factor(now: datetime, problem: str | None = None, *, to: str = "") -> bytes:
    code = _field("code", "验证码", kind="text", complete="one-time-code", focus=True, extra=_CODE)
    form = _form("totp", "确认", code, to=to)
    hint = '<p class="hint">输入手机验证器里的 6 位验证码。<br>手机不在身边，请联系管理员重置。</p>'
    return _page(now, "双因素验证", problem, form, hint, _LOGOUT)


def forced_change(now: datetime, problem: str | None = None, *, to: str = "") -> bytes:
    form = _form(
        "password",
        "保存并进入",
        _field("new", "新密码", complete="new-password", focus=True),
        _field("repeat", "再输一次", complete="new-password"),
        to=to,
    )
    return _page(now, "首次登录，请先设置自己的密码", problem, form, f'<p class="hint">{_PASSWORD_HINT}</p>', _LOGOUT)


def change(now: datetime, problem: str | None = None) -> bytes:
    form = _form(
        "password",
        "保存",
        _field("old", "当前密码", complete="current-password", focus=True),
        _field("new", "新密码", complete="new-password"),
        _field("repeat", "再输一次", complete="new-password"),
    )
    return _page(now, "修改密码", problem, form, f'<p class="hint">{_PASSWORD_HINT}</p>', _HOME)


def password_elsewhere(now: datetime) -> bytes:
    hint = "你的账号用单位 AAA 平台的密码登录，请到 AAA 平台修改。"
    return _page(now, "修改密码", None, f'<p class="hint">{hint}</p>', _HOME)


def bind_totp(now: datetime, secret: str, username: str, problem: str | None = None) -> bytes:
    grouped = " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))
    link = html.escape(totp.uri(secret, username), quote=True)
    steps = (
        '<ol class="steps"><li>在手机验证器里手动输入密钥，类型选「基于时间」。</li>'
        f'<li>密钥在下面。用手机打开本页时，可以<a href="{link}">直接添加</a>。</li>'
        "<li>填登录密码和验证器显示的 6 位验证码。</li></ol>"
    )
    form = _form(
        "totp-setup",
        "开启双因素",
        _field("old", "登录密码", complete="current-password"),
        _field("code", "验证码", kind="text", complete="one-time-code", extra=_CODE),
    )
    return _page(now, "开启双因素", problem, steps, f'<div class="key">{grouped}</div>', form, _HOME)


def totp_is_on(now: datetime) -> bytes:
    return _page(now, "双因素已开启", None, '<p class="hint">换手机或要关闭时，请联系管理员重置。</p>', _HOME)
