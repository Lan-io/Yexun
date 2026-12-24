"""The dot moon of the sign-in pages (LAN-250): a compact copy of the brand files, which stay the only source.

``docs/designs/assets/yexun-mark-hero.svg``, ``yexun-wordmark.svg`` and ``favicon.svg``; tests/test_demo_gate.py
compares every cell. The large mark is 467 cells: written out they are 61 KB, as letters 3 KB.
"""

from __future__ import annotations

# (stage of lighting up, "colour:cells ..."): a cell is a column and a row letter, 10 units apart.
_CELLS: tuple[tuple[str, str], ...] = (
    ("",
     "171717:iaaiakskisks 191919:jakagbecddcebgbmrmcoqodpppeqoqgrmr 181818:fbbfajbnrnfrnrjs 1a1a1a:hbfccfbhbisisjbkblrlcnqnf"
     "qnqhrirkrlr 1c1c1c:ibnbhcfdgdeedfrfdgchcicjckcldmpmdnpneooofpgpmpnphqiqjqkqlq 1d1d1d:jbmbfegeefffgfegfgggdhehfhghdieif"
     "igidjejfjgjhjdkekfkgkhkikrkdlelflglhliljlemfmgmhmimjmkmlmenfngnhninjnknlnmnnnonfogohoiojokolomonohpipjpkplp 1e1e1e:kbl"
     "bocqergrhrirjql 1b1b1b:gceddecgbjcmqmdopoepopgqmqjr 1f1f1f:ichdpdqkmmnmom 202020:jcncidhehfqfhghhhiijqjjkklllolpl 2121"
     "21:kclcmcjdieqgihiiqijjkkpkmlnl 222222:kdodjepeifigjhqhjikjpjlkmknkok 232323:ldndjfpfjgkipiljmjnjoj 242424:mdkeoekfkgp"
     "gkhphlimioi 252525:lemenelflglhohni 272727:mfnfmgng 262626:ofogmhnh"),
    ("0", "4d4d4d:ia 5e5e5e:hb 525252:hc"),
    ("1", "878787:fb 767676:gb 8f8f8f:fc 737373:gc 6a6a6a:gd 626262:ge"),
    ("2", "a3a3a3:ec acacac:ed 8e8e8e:fd 8a8a8a:fe 5e5e5e:gf"),
    ("3", "bebebe:dd cacaca:de afafaf:ee b1b1b1:ef 898989:ff 606060:gg"),
    ("4", "c6c6c6:ce d8d8d8:cf d2d2d2:df b4b4b4:eg 8b8b8b:fg 676767:gh"),
    ("5", "b7b7b7:bf c8c8c8:bg e4e4e4:cg d9d9d9:dg e1e1e1:dh bcbcbc:eh 929292:fh 757575:gi"),
    ("6", "d3d3d3:bh eaeaea:ch d8d8d8:bi ededed:ci ececec:di c6c6c6:ei 9e9e9e:fi"),
    ("7", "b1b1b1:ai b4b4b4:aj dadada:bj eeeeee:cj f8f8f8:dj d5d5d5:ej aeaeae:fj 878787:gj 606060:hj"),
    ("8", "b1b1b1:ak d8d8d8:bk ededed:ck f8f8f8:dk e7e7e7:ek c2c2c2:fk d3d3d3:bl"),
    ("9", "9d9d9d:gk eaeaea:cl f6f6f6:dl fcfcfc:el c8c8c8:bm e4e4e4:cm"),
    ("10", "797979:hk dadada:fl b7b7b7:glbn f2f2f2:dm f9f9f9:em d8d8d8:cn ebebeb:dn"),
    ("11", "585858:ik 969696:hl f3f3f3:fm d4d4d4:gm f5f5f5:en fafafa:fn c6c6c6:co dfdfdf:do ededed:eo cacaca:dp"),
    ("12", "b5b5b5:hm f2f2f2:gn f5f5f5:fo dfdfdf:ep ebebeb:fp c6c6c6:eq"),
    ("13", "777777:il d6d6d6:hn f9f9f9:go f2f2f2:gp d8d8d8:fq e4e4e4:gq b7b7b7:fr"),
    ("14", "999999:im bdbdbd:in f8f8f8:ho f6f6f6:hp eaeaea:hq c8c8c8:gr d3d3d3:hr"),
    ("15", "e1e1e1:io f8f8f8:ip ededed:iq d8d8d8:ir b1b1b1:is"),
    ("16", "5c5c5c:jl 808080:jm a7a7a7:jn cdcdcd:jo f1f1f1:jp eeeeee:jq ededed:kq dadada:jr d8d8d8:kr b4b4b4:js b1b1b1:ks"),
    ("17", "6c6c6c:km 949494:kn bcbcbc:ko e1e1e1:kp d5d5d5:lp eaeaea:lq d3d3d3:lr"),
    ("18", "868686:ln afafaf:lo cbcbcb:mp e4e4e4:mq c8c8c8:mr b7b7b7:nr"),
    ("19", "5c5c5c:lm 7d7d7d:mn a6a6a6:mo a1a1a1:no c3c3c3:np bbbbbb:op d8d8d8:nq c6c6c6:oq"),
    ("20", "797979:nn 9e9e9e:oo 9b9b9b:po afafaf:pp"),
    ("21", "797979:on 7c7c7c:pn 7d7d7d:qn 939393:qo"),
    ("22", "575757:pm 5f5f5f:qm 646464:rm 787878:rn"),
    ("23", "3d3d3d:sk 4b4b4b:rl"),
    ("lamp",
     "1f1e1e:kbri 26211e:lbrh 30231e:mb 39261e:nbrf 262321:kcqi 332722:lc 472d23:mcqg 593323:ncqf 613522:ocqe 2b2522:kd 3f2c"
     "24:ld 5c3626:mdpg 7d4026:ndpf 904626:odpe 7b3e24:pd 232222:je 2f2824:keoi 452f26:leoh 663a27:me 924728:ne 2d2724:kf 41"
     "2e26:lf 5f3828:mfng 7f4229:nf 924828:of 292624:kgmi 372b25:lg 4c3228:mg 673a27:og 31241f:rg 252424:khli 2d2725:lh 382c"
     "26:mh 422f27:nh 402d25:ph 342823:qh 2e2825:ni 2c2623:pi 242323:oj"),
)

_DEFS = (
    '<defs><radialGradient id="yxh-l"><stop offset="0" stop-color="#ffe6cf"/><stop offset=".35" stop-color="#ffa06a"/>'
    '<stop offset=".78" stop-color="#ff6a2b"/><stop offset="1" stop-color="#e9500f"/></radialGradient>'
    '<radialGradient id="yxh-g"><stop offset="0" stop-color="#ff6a2b" stop-opacity=".5"/>'
    '<stop offset=".25" stop-color="#ff6a2b" stop-opacity=".24"/><stop offset=".55" stop-color="#ff6a2b" stop-opacity=".07"/>'
    '<stop offset="1" stop-color="#ff6a2b" stop-opacity="0"/></radialGradient></defs>'
)
_HALO = '<circle class="yx-lamp halo" cx="210" cy="110" r="95" fill="url(#yxh-g)"/>'
_LAMP = '<rect x="205" y="105" width="10" height="10" rx="2" fill="url(#yxh-l)"/>'


def _group(stage: str, coded: str) -> str:
    """One group of cells. A cell is 8 wide with corners of 1.6: a square of 4.8 with a round line of 3.2 around it."""
    paths: list[str] = []
    for part in coded.split():
        colour, cells = part.split(":")
        at = [(66 + 10 * (ord(cells[i]) - 97), 66 + 10 * (ord(cells[i + 1]) - 97)) for i in range(0, len(cells), 2)]
        path = "".join(f"M{x + 1.6:g} {y + 1.6:g}h4.8v4.8h-4.8z" for x, y in at)
        paths.append(f'<path fill="#{colour}" stroke="#{colour}" d="{path}"/>')
    if stage == "lamp":
        paths.append(_LAMP)
    name = {"": "", "lamp": ' class="yx-lamp"'}.get(stage, f' class="yx-s yx-s{stage}"')
    return f"<g{name}>{''.join(paths)}</g>"


HERO_SVG = (
    '<svg class="mk" viewBox="60 60 200 200" aria-hidden="true" focusable="false">'
    + _DEFS
    + _HALO
    + '<g stroke-width="3.2" stroke-linejoin="round">'
    + "".join(_group(stage, coded) for stage, coded in _CELLS)
    + "</g></svg>"
)

# docs/designs/assets/yexun-mark-hero.css: from the upper tip along the left and the bottom to the right tip, then
# the lamp. Only the start is written, so without the animation the finished mark is there at once.
LIGHT_UP_CSS = (
    "@media (prefers-reduced-motion:no-preference){.lit .yx-s{animation:yx-on .42s cubic-bezier(.2,.7,.3,1) both}"
    + "".join(f".lit .yx-s{n}{{animation-delay:{120 + 62 * n}ms}}" for n in range(24))
    + ".lit .yx-lamp{animation:yx-on .7s ease-out 1700ms both}}@keyframes yx-on{from{opacity:0}}"
)

WORDMARK_PATHS = (
    "M35.2 21.3H54.8V26.7H32.6ZM31.9 30.7Q34.6 36.7 39.0 41.8Q43.4 46.9 49.3 50.7Q55.2 54.5 62.3 56.4"
    "Q61.6 57.1 60.8 58.0Q60.0 59.0 59.3 60.0Q58.6 61.0 58.2 61.8Q50.9 59.3 45.0 55.1Q39.1 50.8 34.6 45.0"
    "Q30.0 39.2 27.0 32.3ZM35.8 31.2 39.5 28.3Q41.3 29.7 43.4 31.6Q45.4 33.5 46.5 34.9L42.6 38.2Q41.6 36.7 39.6 34.8"
    "Q37.7 32.8 35.8 31.2ZM3.7 9.1H60.5V14.7H3.7ZM17.8 14.5 23.6 16.3Q21.5 21.2 18.7 25.9Q15.8 30.7 12.5 34.8"
    "Q9.2 38.8 5.8 41.9Q5.3 41.3 4.5 40.4Q3.7 39.6 2.8 38.7Q2.0 37.8 1.3 37.2Q4.7 34.6 7.7 30.9Q10.8 27.3 13.4 23.1"
    "Q15.9 18.9 17.8 14.5ZM35.5 14.5 41.5 16.1Q39.7 20.7 36.9 25.2Q34.2 29.8 30.9 34.0Q27.6 38.1 23.7 41.2"
    "Q23.2 40.6 22.5 39.8Q21.8 39.0 21.0 38.3Q20.2 37.5 19.5 37.0Q23.1 34.2 26.2 30.5Q29.3 26.7 31.7 22.5"
    "Q34.1 18.4 35.5 14.5ZM53.1 21.3H54.2L55.3 21.1L59.1 22.9Q57.0 30.8 53.6 37.0Q50.1 43.3 45.5 48.0"
    "Q40.9 52.7 35.4 56.2Q29.9 59.6 23.8 61.7Q23.5 60.9 22.8 60.0Q22.1 59.0 21.4 58.1Q20.6 57.2 20.0 56.7"
    "Q27.9 54.1 34.6 49.7Q41.2 45.2 46.0 38.4Q50.8 31.7 53.1 22.5ZM11.8 28.7 17.5 23.0 17.8 23.1V61.7H11.8Z"
    "M27.1 3.7 32.7 1.8Q33.9 3.6 35.2 6.0Q36.5 8.3 37.2 9.9L31.2 12.1Q30.7 10.4 29.5 8.1Q28.3 5.7 27.1 3.7Z",
    "M16.3 25.5V49.3H10.2V31.2H2.6V25.5ZM3.4 6.0 8.2 2.9Q10.0 4.6 12.0 6.7Q13.9 8.7 15.6 10.7Q17.3 12.6 18.3 14.3"
    "L13.1 17.7Q12.2 16.1 10.6 14.1Q9.0 12.0 7.1 9.9Q5.2 7.8 3.4 6.0ZM26.8 3.5 32.8 5.0Q31.7 8.6 30.3 12.1"
    "Q29.0 15.6 27.6 19.0Q26.1 22.5 24.7 25.7Q26.8 29.4 28.7 33.5Q30.7 37.6 32.3 41.4Q33.9 45.2 34.7 48.0L28.7 50.4"
    "Q28.0 47.2 26.4 43.1Q24.9 39.0 22.9 34.5Q20.9 30.0 18.7 25.7Q20.3 22.1 21.8 18.1Q23.4 14.0 24.7 10.2"
    "Q26.0 6.4 26.8 3.5ZM39.7 3.5 45.7 5.1Q44.5 8.6 43.0 12.1Q41.5 15.6 40.0 19.0Q38.4 22.4 36.9 25.6"
    "Q39.1 29.3 41.2 33.3Q43.3 37.4 45.1 41.2Q46.8 44.9 47.7 47.7L41.8 50.2Q41.0 47.0 39.3 42.9Q37.6 38.8 35.4 34.3"
    "Q33.2 29.9 30.8 25.7Q32.5 22.1 34.2 18.0Q36.0 14.0 37.4 10.2Q38.9 6.4 39.7 3.5ZM52.9 3.5 58.9 5.1"
    "Q57.6 8.7 56.0 12.2Q54.4 15.7 52.7 19.1Q50.9 22.5 49.3 25.7Q51.6 29.3 53.9 33.3Q56.2 37.4 58.1 41.2"
    "Q60.0 44.9 61.0 47.7L55.0 50.3Q54.0 47.2 52.2 43.0Q50.4 38.9 48.0 34.4Q45.7 29.9 43.1 25.7Q45.0 22.1 46.9 18.0"
    "Q48.8 14.0 50.4 10.2Q52.0 6.4 52.9 3.5ZM13.4 47.0Q14.5 47.0 15.5 47.6Q16.5 48.2 17.8 49.2Q19.1 50.1 20.9 51.2"
    "Q24.1 53.2 28.4 53.8Q32.8 54.3 38.2 54.3Q41.0 54.3 44.2 54.2Q47.3 54.1 50.5 53.9Q53.7 53.8 56.6 53.5"
    "Q59.5 53.2 62.0 52.9Q61.6 53.8 61.2 55.0Q60.7 56.2 60.4 57.4Q60.1 58.6 60.0 59.5Q58.4 59.6 55.7 59.7"
    "Q52.9 59.8 49.7 60.0Q46.5 60.1 43.5 60.2Q40.4 60.2 38.0 60.2Q31.8 60.2 27.5 59.5Q23.2 58.8 19.7 56.6"
    "Q17.5 55.4 16.0 54.0Q14.4 52.7 13.2 52.7Q12.4 52.7 11.1 54.0Q9.9 55.2 8.4 57.1Q7.0 59.0 5.7 61.1L1.4 55.3"
    "Q4.6 51.6 7.8 49.3Q10.9 47.0 13.4 47.0Z",
)
WORDMARK_SVG = (
    '<svg class="wm" viewBox="0 0 134 64" aria-hidden="true" focusable="false"><g fill="currentColor">'
    f'<path d="{WORDMARK_PATHS[0]}"/><path transform="translate(70)" d="{WORDMARK_PATHS[1]}"/></g></svg>'
)

FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><title>夜巡</title><style>'
    '@media (prefers-color-scheme:light){.d{display:none}.l{display:inline}}</style><g class="d">'
    '<path fill="#f4f4f3" d="M5 0h1v1h-1zM3 1h1v1h-1zM4 1h1v1h-1zM5 1h1v1h-1zM2 2h1v1h-1zM3 2h1v1h-1zM4 2h1v1h-1z'
    'M1 3h1v1h-1zM2 3h1v1h-1zM3 3h1v1h-1zM4 3h1v1h-1zM1 4h1v1h-1zM2 4h1v1h-1zM3 4h1v1h-1zM4 4h1v1h-1zM0 5h1v1h-1z'
    'M1 5h1v1h-1zM2 5h1v1h-1zM3 5h1v1h-1zM0 6h1v1h-1zM1 6h1v1h-1zM2 6h1v1h-1zM3 6h1v1h-1zM4 6h1v1h-1zM0 7h1v1h-1z'
    'M1 7h1v1h-1zM2 7h1v1h-1zM3 7h1v1h-1zM4 7h1v1h-1zM0 8h1v1h-1zM1 8h1v1h-1zM2 8h1v1h-1zM3 8h1v1h-1zM4 8h1v1h-1z'
    'M0 9h1v1h-1zM1 9h1v1h-1zM2 9h1v1h-1zM3 9h1v1h-1zM4 9h1v1h-1zM5 9h1v1h-1zM0 10h1v1h-1zM1 10h1v1h-1zM2 10h1v1h-1z'
    'M3 10h1v1h-1zM4 10h1v1h-1zM5 10h1v1h-1zM6 10h1v1h-1zM15 10h1v1h-1zM1 11h1v1h-1zM2 11h1v1h-1zM3 11h1v1h-1z'
    'M4 11h1v1h-1zM5 11h1v1h-1zM6 11h1v1h-1zM7 11h1v1h-1zM8 11h1v1h-1zM13 11h1v1h-1zM14 11h1v1h-1zM1 12h1v1h-1z'
    'M2 12h1v1h-1zM3 12h1v1h-1zM4 12h1v1h-1zM5 12h1v1h-1zM6 12h1v1h-1zM7 12h1v1h-1zM8 12h1v1h-1zM9 12h1v1h-1z'
    'M10 12h1v1h-1zM11 12h1v1h-1zM12 12h1v1h-1zM13 12h1v1h-1zM14 12h1v1h-1zM2 13h1v1h-1zM3 13h1v1h-1zM4 13h1v1h-1z'
    'M5 13h1v1h-1zM6 13h1v1h-1zM7 13h1v1h-1zM8 13h1v1h-1zM9 13h1v1h-1zM10 13h1v1h-1zM11 13h1v1h-1zM12 13h1v1h-1z'
    'M13 13h1v1h-1zM3 14h1v1h-1zM4 14h1v1h-1zM5 14h1v1h-1zM6 14h1v1h-1zM7 14h1v1h-1zM8 14h1v1h-1zM9 14h1v1h-1z'
    'M10 14h1v1h-1zM11 14h1v1h-1zM12 14h1v1h-1zM5 15h1v1h-1zM6 15h1v1h-1zM7 15h1v1h-1zM8 15h1v1h-1zM9 15h1v1h-1z'
    'M10 15h1v1h-1z"/><path fill="#9b9b9b" d="M6 0h1v1h-1zM4 5h1v1h-1zM5 8h1v1h-1zM7 10h1v1h-1zM9 11h1v1h-1z'
    'M10 11h1v1h-1zM12 11h1v1h-1z"/><path fill="#515151" d="M5 2h1v1h-1zM6 9h1v1h-1zM14 10h1v1h-1zM11 11h1v1h-1z"/>'
    '<path fill="#ff6a2b" d="M10 2h4v4h-4z"/></g><g class="l" display="none"><path fill="#15171b" d="M5 0h1v1h-1z'
    'M3 1h1v1h-1zM4 1h1v1h-1zM5 1h1v1h-1zM2 2h1v1h-1zM3 2h1v1h-1zM4 2h1v1h-1zM1 3h1v1h-1zM2 3h1v1h-1zM3 3h1v1h-1z'
    'M4 3h1v1h-1zM1 4h1v1h-1zM2 4h1v1h-1zM3 4h1v1h-1zM4 4h1v1h-1zM0 5h1v1h-1zM1 5h1v1h-1zM2 5h1v1h-1zM3 5h1v1h-1z'
    'M0 6h1v1h-1zM1 6h1v1h-1zM2 6h1v1h-1zM3 6h1v1h-1zM4 6h1v1h-1zM0 7h1v1h-1zM1 7h1v1h-1zM2 7h1v1h-1zM3 7h1v1h-1z'
    'M4 7h1v1h-1zM0 8h1v1h-1zM1 8h1v1h-1zM2 8h1v1h-1zM3 8h1v1h-1zM4 8h1v1h-1zM0 9h1v1h-1zM1 9h1v1h-1zM2 9h1v1h-1z'
    'M3 9h1v1h-1zM4 9h1v1h-1zM5 9h1v1h-1zM0 10h1v1h-1zM1 10h1v1h-1zM2 10h1v1h-1zM3 10h1v1h-1zM4 10h1v1h-1z'
    'M5 10h1v1h-1zM6 10h1v1h-1zM15 10h1v1h-1zM1 11h1v1h-1zM2 11h1v1h-1zM3 11h1v1h-1zM4 11h1v1h-1zM5 11h1v1h-1z'
    'M6 11h1v1h-1zM7 11h1v1h-1zM8 11h1v1h-1zM13 11h1v1h-1zM14 11h1v1h-1zM1 12h1v1h-1zM2 12h1v1h-1zM3 12h1v1h-1z'
    'M4 12h1v1h-1zM5 12h1v1h-1zM6 12h1v1h-1zM7 12h1v1h-1zM8 12h1v1h-1zM9 12h1v1h-1zM10 12h1v1h-1zM11 12h1v1h-1z'
    'M12 12h1v1h-1zM13 12h1v1h-1zM14 12h1v1h-1zM2 13h1v1h-1zM3 13h1v1h-1zM4 13h1v1h-1zM5 13h1v1h-1zM6 13h1v1h-1z'
    'M7 13h1v1h-1zM8 13h1v1h-1zM9 13h1v1h-1zM10 13h1v1h-1zM11 13h1v1h-1zM12 13h1v1h-1zM13 13h1v1h-1zM3 14h1v1h-1z'
    'M4 14h1v1h-1zM5 14h1v1h-1zM6 14h1v1h-1zM7 14h1v1h-1zM8 14h1v1h-1zM9 14h1v1h-1zM10 14h1v1h-1zM11 14h1v1h-1z'
    'M12 14h1v1h-1zM5 15h1v1h-1zM6 15h1v1h-1zM7 15h1v1h-1zM8 15h1v1h-1zM9 15h1v1h-1zM10 15h1v1h-1z"/>'
    '<path fill="#6e6f72" d="M6 0h1v1h-1zM4 5h1v1h-1zM5 8h1v1h-1zM7 10h1v1h-1zM9 11h1v1h-1zM10 11h1v1h-1z'
    'M12 11h1v1h-1z"/><path fill="#b9b9bb" d="M5 2h1v1h-1zM6 9h1v1h-1zM14 10h1v1h-1zM11 11h1v1h-1z"/>'
    '<path fill="#e4551b" d="M10 2h4v4h-4z"/></g></svg>'
)
