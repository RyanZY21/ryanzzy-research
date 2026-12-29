"""Browser tests for the Ryanzzy research website (ryantey2003).

Run from the repository root:  python3 -m unittest discover -s tests -v
Needs:  pip3 install cryptography playwright  &&  python3 -m playwright install chromium

The tests build their own encrypted test data with a test password in a temporary folder;
they never read or change the real data/ files. The world map file (assets/) is copied in as it is.
"""
import base64
import functools
import gzip
import hashlib
import http.server
import json
import os
import re
import shutil
import tempfile
import threading
import unittest
import urllib.parse

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RT2003 = "ryantey2003"
PASSWORD = "test-Password-2026"
# per-person passwords: "<slot id>-xxxx-xxxx-xxxx"; the slot wraps {k, n: name, x: last valid day}
GUEST, GUEST_NAME = "tst2-abcd-efgh-jkmn", "测试访客"
EXPIRED = "old2-abcd-efgh-jkmn"
ITEMS = [
    {"id": "t-li", "title": "碳酸锂价格周评", "type": "price", "sector": "ess", "summary": "碳酸锂现货", "date": "2026-12-08", "region": ["中国"]},
    {"id": "t-sys", "title": "储能系统集成商出货", "type": "report", "sector": "ess", "summary": "PCS 与电池舱", "date": "2026-12-07", "region": ["欧洲"]},
    {"id": "t-aidc", "title": "AIDC 备电方案", "type": "note", "sector": "ess", "summary": "数据中心储能", "date": "2026-12-06"},
    {"id": "t-power", "title": "电力现货价差", "type": "note", "sector": "ess", "summary": "电力市场与电价", "date": "2026-12-05"},
    {"id": "t-pv", "title": "TOPCon 组件 FOB", "type": "price", "sector": "pv", "summary": "组件出口价", "date": "2026-12-04", "region": ["印度", "东南亚"]},
    {"id": "t-meet", "title": "客户拜访小结", "type": "meeting", "sector": "pvess", "summary": "会议", "date": "2026-11-20", "region": ["印尼"]},
    {"id": "t-cellmeet", "title": "储能电芯客户交流", "type": "meeting", "sector": "ess", "summary": "314Ah 出货", "date": "2026-11-18"},
    {"id": "t-cellnote", "title": "储能电芯出货格局", "type": "note", "sector": "ess", "summary": "314Ah 份额", "date": "2026-11-17"},
    # trade data packs: the source is in the title, the segments only inside the tables (so no chain counts move)
    {"id": "t-gtt", "title": "GTT 月度贸易数据（测试）", "type": "data", "sector": "other", "date": "2026-12-12", "period": "2026-10", "tags": ["GTT"],
     "metrics": [{"l": "光伏组件（HS 854143）中国出口", "v": "2,291,257,202", "u": "美元", "d": "2026-10"}],
     "tables": [{"title": "光伏组件（HS 854143）中国出口前十目的地（2026-10）", "cols": ["排名", "目的地", "金额（百万美元）"], "rows": [["1", "沙特阿拉伯", "344.7"], ["2", "荷兰", "257.5"]]},
                {"title": "多晶硅（HS 280461）中国出口前十目的地（2026-10）", "cols": ["排名", "目的地", "金额（百万美元）"], "rows": [["1", "土耳其", "11.8"]]}]},
    {"id": "t-tendata", "title": "腾道数据包（测试）", "type": "data", "sector": "other", "date": "2026-12-13", "tags": ["腾道"],
     "metrics": [{"l": "碳酸锂 2025 年进口 / 出口", "v": "31.0 / 31.1", "u": "亿美元"}],
     "tables": [{"title": "进口：按海关编码汇总（全球）", "cols": ["海关编码", "品名", "金额（百万美元）"], "rows": [["854143", "光伏组件", "34,826"], ["283691", "碳酸锂", "3,100"]]}]},
]
KNOW = {"generator": RT2003 + "-chain-knowledge", "updated": "2026-12-10", "nodes": {
    "ess:cell": {"head": "314Ah 占比测试", "mix": [{"title": "储能电芯规格占比（测试）", "unit": "%", "parts": [{"n": "314Ah", "v": 70}, {"n": "280Ah", "v": 20}, {"n": "587Ah", "v": 5}],
                                                   "src": "t-cellnote", "asof": "2026"}],
                 "facts": [{"k": "出货", "t": "测试企业：2026 年储能电芯出货 100 GWh", "q": "出货 100 GWh", "src": "t-cellmeet", "asof": "2026"},
                           {"k": "判断", "t": "测试判断：大电芯加速", "src": "t-cellnote"}]}}}
# SMM prices and indicators per chain node, split by sub-industry (site-pages/chain-data_ryantey2003.json in the private repo)
CD = {"generator": RT2003 + "-chain-data", "updated": "2026-12-10", "source": "SMM", "nodes": {
    "pv:aux": {"subs": [
        {"n": "光伏玻璃", "prices": [{"c": "T-GL-1", "n": "3.2mm 镀膜玻璃", "s": "3.2mm", "u": "元/平方米", "d": "2026-12-10", "v": 17, "m1": 0, "m3": 4.3,
                                     "p": [["2026-09-04", 16.3], ["2026-10-09", 16.3], ["2026-12-10", 17]]}],
         "series": [{"id": "t1", "n": "光伏玻璃月度产量（测试）", "u": "万吨", "f": "月", "k": "bar", "p": [["2026-09", 150], ["2026-10", 148.8]]},
                    {"id": "t2", "n": "光伏玻璃库存天数（测试）", "u": "天", "f": "月", "k": "line", "p": [["2026-09", 30], ["2026-10", 28], ["2026-11", 27]]}]},
        {"n": "银浆", "prices": [{"c": "T-SP-1", "n": "TOPCon 正银（测试）", "u": "元/千克", "d": "2026-12-10", "v": 10406.5, "m1": -14.7, "m3": 5.2, "p": []}], "series": []}],
        "proc": {"src": "测试工艺来源", "in": "玻璃 · 胶膜", "out": "组件", "mat": [{"n": "光伏玻璃", "d": "组件正面盖板"}]},
        "flow": {"routes": [
            {"n": "光伏玻璃（测试）", "cap": "测试路线一", "st": [{"k": "heap", "n": "石英砂", "o": "ore"}, {"k": "melt", "n": "熔窑", "a": "约 1,500 °C", "f": "纯碱", "o": "melt"},
                                                         {"k": "glass", "n": "光伏玻璃", "l": "银浆 →", "to": "pv:aux|银浆"}]},
            {"n": "胶膜（测试）", "st": [{"k": "bag", "n": "EVA 粒子", "o": "powder"}, {"k": "roll", "n": "胶膜", "l": "组件 →", "to": "pv:module"}]}]}},
    # a sub with 9+ charts in several groups: headings, and a by-country group led by a ranking of the latest month
    "pv:trade": {"subs": [{"n": "出口", "prices": [], "series":
        [{"id": "g%d" % i, "n": "组件出口量（测试%d）" % i, "u": "GW", "f": "月", "k": "bar", "m": "进出口", "p": [["2026-10", 20 + i]]} for i in range(2)] +
        [{"id": "c%d" % i, "n": "组件出口 · " + c, "u": "GW", "f": "月", "k": "bar", "m": "组件出口（分国别）", "p": [["2026-09", 1], ["2026-10", v]]}
         for i, (c, v) in enumerate([("其他", 9.5), ("荷兰", 2.07), ("沙特阿拉伯", 3.87), ("巴西", 1.09), ("印度", 0.37), ("西班牙", 0.53), ("德国", 0.16)] +
                                    [("小国%d" % j, 0.01 * (j + 1)) for j in range(8)])]}]},
    "ess:cell": {"flow": {"routes": [{"n": "电芯（测试）", "st": [{"k": "roll", "n": "极片", "o": "powder"}, {"k": "cell", "n": "电芯"}]}]},
                 "subs": [{"n": "储能电芯", "prices": [], "notes": {"储能电芯产能（分企业）": "测试说明一句。"}, "series": [
        {"id": "co%s%s" % (k, who), "n": "储能电芯产能%s · %s" % (part, who), "u": "GWh", "f": "月", "k": "line", "m": "储能电芯产能（分企业）", "p": [["2025-11", a], ["2026-10", b], ["2026-11", c]]}
        for k, part, who, a, b, c in [("a", "", "合计", 20, 25, 30), ("a", "", "测试乙", 10, 10, 10), ("a", "", "测试甲", 10, 15, 20), ("a", "", "测试丙（海外）", 1, 1, 1),
                                      ("g", "（电力储能）", "合计", 16, 20, 24), ("g", "（电力储能）", "测试甲", 9, 13, 18), ("g", "（电力储能）", "测试乙", 7, 7, 6),
                                      ("s", "（小储）", "合计", 4, 5, 6), ("s", "（小储）", "测试甲", 1, 2, 2), ("s", "（小储）", "测试乙", 3, 3, 4)]]}]},
    "ess:material": {"subs": [{"n": "正极", "series": [], "prices": [
        {"c": "T-LFP-0", "n": "停报的磷酸铁锂（测试）", "s": "", "u": "元/吨", "d": "2026-07-17", "v": 60000, "m1": 0, "m3": 0, "p": [["2026-07-10", 60000], ["2026-07-17", 60000]]},
        {"c": "T-LFP-1", "n": "磷酸铁锂（测试）", "s": "", "u": "元/吨", "d": "2026-12-10", "v": 40585, "m1": -2.1, "m3": -6.5,
         "p": [["2026-12-02", 41100], ["2026-12-03", 41000], ["2026-12-09", 40700], ["2026-12-10", 40585]]}]}]},
    "ess:system": {"subs": [], "proc": {"src": "储能拆解平台", "levels": [{"v": "5.016 MWh", "n": "储能系统", "m": "含 12 个电池簇"}, {"v": "418 kWh", "n": "电池簇", "m": ""}]}}},
    "flow_note": "温度是该工序的典型区间（测试）",
    # 电池选型: which battery suits which use (names and scores made up)
    "fit": {"ess": {"title": "电池选型", "lead": "测试导语", "src": "测试机构", "asof": "2026-12-01",
        "tech": [{"n": "甲电池 大号", "w": ["甲电池", "大号"], "s": "甲大", "px": "T-LFP-1", "to": "ess:cell"}, {"n": "乙电池", "s": "乙", "px": "T-NONE"}, {"n": "丙<电池", "s": "丙"}],
        "use": [{"n": "场景一", "w": ["场景", "一"], "href": "#/m/ess", "l": "去测算"}, {"n": "场景二 / 三", "w": ["场景二", "三"], "sep": " / ", "to": "ess:system", "l": "看系统价格"}, {"n": "场景四", "href": "javascript:alert(1)"}],
        "score": [[4, 2, 3], [1, 5, 3], [4, 3, 1]]}}}
# the 电力市场 topic: SMM series under power:* and the hand-kept rules page (site-pages/power-market_ryantey2003.json in the private repo)
DAYS = ["2026-%02d-%02d" % (m, d) for m in (10, 11, 12) for d in range(1, 29)][:80]
CD["nodes"].update({
    "aidc:idc": {"subs": [{"n": "算力租赁价（测试）", "series": [], "prices": [
        {"c": "T-GPU-1", "n": "综合指数（测试）", "s": "", "u": "元/卡·时", "d": DAYS[-1], "v": 5, "m1": 1.0, "m3": None, "p": [[d, 4 if i < 70 else 5] for i, d in enumerate(DAYS)]}]}]},
    "power:spot": {"subs": [{"n": "现货均价", "series": [], "prices": [
        {"c": "T-PW-1", "n": "山东 · 日前市场发电侧均价", "s": "电力交易中心现货市场", "u": "元/兆瓦时", "d": DAYS[-1], "v": 400, "m1": 5.0, "m3": None, "p": [[d, 200 if i < 50 else 400] for i, d in enumerate(DAYS)]},
        {"c": "T-PW-2", "n": "山东 · 实时市场发电侧均价", "s": "", "u": "元/兆瓦时", "d": DAYS[-1], "v": -20, "m1": None, "m3": None, "p": [[d, 300 - i] for i, d in enumerate(DAYS[:-1])] + [[DAYS[-1], -20]]},
        {"c": "T-PW-3", "n": "内蒙古 · 发电侧实时加权电价", "s": "", "u": "元/兆瓦时", "d": DAYS[-1], "v": 290, "m1": 1.0, "m3": 2.0, "p": [[d, 290] for d in DAYS]}]}]},
    "power:tou": {"subs": [
        {"n": "分时电价", "prices": [], "series": [{"id": "tz%d" % i, "n": z + " · " + k, "u": "元/千瓦时", "f": "月", "k": "line", "m": z, "p": [["2026-11", v - .01], ["2026-12", v]] + ([["2027-01", .9]] if (z, k) == ("陕西榆林", "高峰") else [["2027-01", 0]] if (z, k) == ("山东", "深谷") else [])}
                                               for z, vs in (("山东", (1.2139, 1.0599, .7001, .3404, .2377)), ("广东（珠三角六市）", (1.4452, 1.1617, .6948, .2812, None)), ("陕西榆林", (None, .8177, .5898, .3619, None)))
                                               for i, (k, v) in enumerate(zip(("尖峰", "高峰", "平段", "低谷", "深谷"), vs)) if v]},
        {"n": "峰谷价差", "series": [], "prices": [{"c": "T-PW-4", "n": "山东 · 一般工商业 1–10kV 峰谷价差", "s": "", "u": "元/千瓦时", "d": "2026-12", "v": .9762, "m1": 8.1, "m3": 1.0, "p": [["2026-11", .9], ["2026-12", .9762]]}]}]},
    "power:mech": {"subs": [{"n": "光伏机制电价", "series": [], "prices": [{"c": "T-PW-5", "n": "江苏 · 光伏机制电价竞价结果", "s": "", "u": "元/千瓦时", "d": "2026", "v": .36, "m1": None, "m3": None, "p": [["2026", .36]]}]}]},
    "power:supply": {"subs": [{"n": "新能源消纳", "prices": [], "series": [{"id": "ab%d" % i, "n": "光伏并网消纳率 · " + z, "u": "%", "f": "月", "k": "line", "m": "光伏并网消纳率（分地区）", "p": [["2026-02", v + 1], ["2026-03", v]]}
                                                                     for i, (z, v) in enumerate((("山东", 96.2), ("河北", 90.0), ("甘肃", 82.5), ("蒙西", 90.8)))]}]}})
PM_SRC = {"q": "测试原文摘录，原文摘录原文摘录原文摘录", "url": "https://example.com/pm", "pub": "测试来源", "d": "2026-12-01"}
PM = {"generator": RT2003 + "-power-market", "updated": "2026-12-24",
      "docs": [dict(PM_SRC, g="现货", t="电力现货市场基本规则（测试）", no="测试〔2023〕1 号", org="测试机构", d0="2023-09-07", st="已执行", pt=["现货要点一", "现货要点二"]),
               dict(PM_SRC, g="容量电价", t="容量电价机制通知（测试）", org="测试机构", d0="2026-01-27", eff="2026-01-30", st="已执行", pt=["容量要点"]),
               dict(PM_SRC, g="新能源上网电价", t="新能源上网电价市场化改革（测试）", org="测试机构", d0="2025-01-27", st="已执行", pt=["机制电价要点"]),
               dict(PM_SRC, g="中长期", t="未公开的签约通知（测试）", org="测试机构", d0="", st="已执行", pt=["签约要点"])],
      "spot": [dict(PM_SRC, p="山东", st="正式运行", since="2024-06-17", floor=-100, cap=1500, bidfloor=-80, bidcap=1300, mode="新能源报量报价", note="限价测试备注", q2="第二条摘录第二条摘录第二条摘录", url2="https://example.com/pm2", d2="2026-09-11"),
               dict(PM_SRC, p="江苏", st="连续结算试运行", since="2025-09", floor=200, cap=600), dict(PM_SRC, p="北京", st="未启动")],
      "traded": [dict(PM_SRC, t="全国市场交易电量测试句")],
      "cap": [dict(PM_SRC, p="山东", st="征求意见", std=343, tax="含税", eff="2027-01-01", who="煤电 独立储能", note="未见正式文件"),
              dict(PM_SRC, p="甘肃", st="已执行", std=330, hours=6, factor=.8953, aux=1.74, eff="2026-01-01", who="煤电 独立储能"), dict(PM_SRC, p="北京", st="未见省级文件"),
              dict(PM_SRC, p="西藏", st="已印发", eff=2027, alt='"><script>window.__pw=2</scr' + 'ipt>', who='<img src=x onerror="window.__pw=3">')],
      "coal": [dict(PM_SRC, p="山东", v=165)],
      "mech": [dict(PM_SRC, p="山东", y=2026, tech="光伏", price=.261, vol=39.46, st="已出结果"), dict(PM_SRC, p="山东", y=2026, batch="深远海", tech="海上风电", price=.38, st="已出结果"),
               dict(PM_SRC, p="山东", y=2025, tech="光伏", price=.225, lo=.123, hi=.35, vol=12.48, years=10, proj=1175, st="已出结果"), dict(PM_SRC, p="山东", y=2026, tech="风电", price=.31, vol=112.91, st="已出结果"),
               # the file is written by hand from web text: nothing in it may become markup, and a field of the wrong type must not stop a page
               dict(PM_SRC, p="西藏", y=2026, batch=2026, tech='<img src=x onerror="window.__pw=1">', price="<b>9</b>", vol="x", st="已出结果")],
      "stock": [dict(PM_SRC, p="山东", t="存量机制电价测试句")],
      "tou": [dict(PM_SRC, p="山东", t="低谷测试第一行\n深谷测试第二行", eff="2026-10-01", st="已执行")],
      "retail": [dict(PM_SRC, p="山东", t="零售测试句", eff="2027-01-01", st="已印发")],
      "anc": [dict(PM_SRC, p="山东", t="调频测试句", st="征求意见")],
      "green": [dict(PM_SRC, t="绿证测试句")],
      # what charging pays on top of the price, and the calculator's own settings: all invented
      "fee": [dict(PM_SRC, p="山东", sys=.05, line=.01, m="2026-12", others="11 月 0.04", note="测试费用备注"), dict(PM_SRC, p="甘肃", sys=.03, line=.02, m="2026-11"), dict(PM_SRC, p="西藏", sys="x", line=.01, m=2026)],
      "calc": {"def": {"eta": 85, "take": 80, "days": 300, "loss": .1, "other": 0, "om": 1, "fade": 2, "life": 12, "swap": .3, "loan": 70, "rate": 4, "term": 10, "tax": 25, "bogus": 9},
               "lev": [{"take": 60}, {}, {"take": 95}], "fee0": {"sys": .06, "line": .01}, "epc": {"2": ["a1", .9], "4": ["a2", .8]}, "src": {"take": dict(PM_SRC, t="测试来源短句", n="测试参数说明")}},
      "over": [{"c": "DE", "n": "德国", "mk": "EPEX", "how": "日前拍卖测试", "pv": "负电价测试", "ess": "套利测试", "next": "容量市场测试", "ev": [dict(PM_SRC, f="how"), dict(PM_SRC, f="pv", ws=1, pub="检索来源", url="https://example.com/ws")]}]}
# intraday curves and what they say per area (the private repo's tools/refresh_power_ryantey2003.py writes both files); every price is invented.
# STORAGE_DAY and the profits in STORAGE_WANT are also in the private repo's tests: the page (JavaScript) and the script (Python) must agree
STORAGE_DAY = [310, 300, 280, 260, 270, 300, 350, 420, 380, 240, 120, 60, 40, 50, 90, 200, 330, 480, 620, 590, 510, 450, 400, 340]
STORAGE_WANT = {(1, 1): 571.1765, (2, 1): 1098.8235, (4, 1): 1875.2941, (2, 2): 1270.0}


def _sum(days, avg, sp, inc, yn=340, neg=0, avg0=300.0, n30=30, to="2026-12-23", frm="2026-01-01"):
    return {"to": to, "from": frm, "n": yn, "avg": avg, "avg0": avg0, "n30": n30, "shape": STORAGE_DAY, "neg": neg, "yn": yn, "sp": {"2": sp, "4": sp - 40}, "inc": inc, "inc30": inc,
            "m": [["2026-%02d" % m, avg, 28] for m in range(1, 13)]}


PCV = {"generator": RT2003 + "-power-curve", "updated": "2026-12-23", "areas": {
    "山东": {"d0": "2026-10-01", "da": [STORAGE_DAY] * 84, "rt": [[v + 10 for v in STORAGE_DAY]] * 80 + [0] * 4},
    "甘肃": {"d0": "2026-10-01", "da": [[v + k for v in STORAGE_DAY for k in (0, 1, 2, 3)]] * 84},
    "四川": {"d0": "2026-10-01", "rt": [[90] * 24] * 84},
    "江苏": {"d0": "2026-10-01", "da": [[1, 2, 3]] * 84}}}   # a broken curve: not 24 or 96 prices
_INC = {"1": 571.2, "2": 1098.8, "4": 1875.3, "6": 2234.7, "8": 2300.0}
PSUM = {"generator": RT2003 + "-power-sum", "updated": "2026-12-23", "ref": {"eta": .85, "h": [1, 2, 4, 6, 8]}, "sum": {
    "山东": {"da": _sum(84, 311.7, 560.0, _INC), "rt": _sum(80, 321.7, 555.0, _INC, to="2026-12-19")},
    "甘肃": {"da": _sum(84, 313.2, 210.0, {"1": 300.0, "2": 580.0, "4": 990.0})}, "四川": {"rt": _sum(84, 90.0, 40.0, {"1": 0, "2": 0, "4": 0}, to="2026-12-11")},
    "蒙西": {"rt": _sum(60, 777.0, 888.0, {"1": 600.0, "2": 7000.0, "4": 9000.0}, to="2026-07-24")},   # the source stopped in July: not "the last 30 days"
    "江苏": {"da": _sum(84, 355.5, 100.0, {"1": 5000.0, "2": 9000.0, "4": 9900.0}, n30=3)}},   # three days in the last 30: must not lead a ranking
    "over": [dict(_sum(84, 91.5, 60.0, {"1": 50.0, "2": 90.0}, neg=12), id="DE", c="DE", n="德国", z="德国-卢森堡", u="欧元/兆瓦时", k="日前", d0="2026-12-01", days=[90.0, None, 93.0, 88.5], src="测试电价来源", note="测试电价说明", ny={"2026": 12}),
             dict(_sum(84, 41.5, 30.0, {"1": 20.0, "2": 40.0}), id="CAISO", c="US", n="美国加州", z="测试枢纽", u="美元/兆瓦时", k="实时", d0="2026-12-01", days=[40.0, 41.0, 43.0, 42.0], src="测试电价来源", note="", ny={"2026": 3}),
             # a market with daily means only: no curve, no spreads
             dict(_sum(84, 71.5, 0, {}), id="IT", c="IT", n="意大利", z="测试统一价", u="欧元/兆瓦时", k="日前", d0="2026-12-01", days=[70.0, 71.0, 73.0], src="测试电价来源", note="测试只有日均价", ny={}, shape=[], sp={"2": None, "4": None})]}
# every icon the private repo's flow data may use (its tools/build_chain_data_ryantey2003.py FLOW_ICONS); the page must draw each one
FLOW_ICONS = ["arc", "bag", "bandsaw", "bath", "bell", "cell", "chamber", "chips", "chunk", "coater", "column", "container", "crusher", "drum", "dryer",
              "fbr", "frame", "glass", "granule", "grid", "heap", "inverter", "kiln", "ladle", "laser", "melt", "mixer", "panel", "pond", "press", "print", "puller",
              "pvcell", "rack", "reactor", "rods", "roll", "rolls", "stack", "tube", "tunnel", "wafer", "weld", "winder", "wiresaw"]
FIN = {"generator": RT2003 + "-fin-pv", "as_of": "2026-08-18", "period_note": "FY2025 + 2026Q1", "source": "测试财报来源", "unit": "亿元",
       "periods": ["2024A", "2025A", "2026Q1"], "stages": [{"n": "组件/一体化", "node": "pv:module"}, {"n": "逆变器", "node": None}, {"n": "电芯", "node": "ess:cell"}],
       "companies": [{"t": "999001", "n": "测试组件A", "s": "组件/一体化", "tier": "核心光伏", "x": "SH",
                      "d": {"rev": [500.0, 420.0, 90.0], "gp": [40.0, 6.0, -1.0], "gm": [8.0, 1.4, -1.1], "np": [-30.0, -42.5, -9.0], "ocf": [-20.0, 15.0, -8.0], "dar": [55.0, 60.0, 62.0]}},
                     {"t": "999002", "n": "测试逆变器B", "s": "逆变器", "tier": "核心光伏", "x": "SZ", "also": ["电芯"],
                      "d": {"rev": [300.0, 320.0, 70.0], "gp": [90.0, 96.0, 20.0], "gm": [30.0, 30.0, 28.6], "np": [40.0, 45.0, 10.0]}},
                     {"t": "999003", "n": "测试电芯C", "s": "电芯", "tier": "核心储能", "x": "SZ",
                      "d": {"rev": [800.0, 900.0, 200.0], "gp": [200.0, 230.0, 50.0], "gm": [25.0, 25.6, 25.0], "np": [100.0, 120.0, 30.0]}}]}


def b64(x):
    return base64.b64encode(x).decode()


PAGE_HTML = "<!DOCTYPE html><title>t</title><p id=m>拆解台测试页</p><script>document.getElementById('m').textContent += ' ok'</script>"
# ryantey2003 · trade platform data pages, as tools/build_trade_intel_ryantey2003.py writes them from its test fixtures (组件 only)
TRADE_TD = '{"generator": "ryantey2003-trade-intel", "cfg": {"kind": "tendata", "title": "腾道贸易情报", "asof": "2025-06", "products": [{"k": "854143", "n": "组件", "c": "pv"}], "meta": {"rows": 24, "records": 42, "usd": 908700000, "last": {"imports:854143": "2025-06"}, "dup": 6, "bad": 1, "partialBy": {"0:854143": ["2025-06"]}, "srcZh": {"european_union": "欧盟统计", "maritime_silk_bol": "海上丝路提单", "india": "印度海关"}, "partial": []}, "lead": "腾道企业级报关 / 提单数据：光伏组件、电池片、碳酸锂、氢氧化锂、硫酸锂，2025-01 起按月，分国别、分进出口商。"}, "dict": {"hs": ["854143"], "ym": ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"], "src": ["european_union", "india", "maritime_silk_bol"], "ctry": ["德国", "中国", "印度", "肯尼亚"], "co": ["", "ACME POWER LTD", "JINKO SOLAR CO LTD", "Acme Power Ltd.", "LONGI SOLAR", "SUGAR CO", "ODD EXPORTER"], "unit": ["NO_SU", "PCS"]}, "cols": {"d": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "h": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "m": [0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5], "s": [0, 1, 1, 2, 0, 1, 1, 2, 1, 0, 1, 1, 2, 0, 1, 1, 2, 0, 1, 1, 2, 1, 1, 2], "dst": [0, 2, 2, 2, 0, 2, 2, 2, 2, 0, 2, 2, 2, 0, 2, 2, 2, 0, 2, 2, 2, 2, 2, 2], "org": [1, 1, 1, 1, 1, 1, 1, 1, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1], "imp": [0, 1, 3, 1, 0, 1, 3, 1, 5, 0, 1, 3, 1, 0, 1, 3, 1, 0, 1, 3, 1, 1, 3, 1], "exp": [0, 2, 4, 2, 0, 2, 4, 2, 6, 0, 2, 4, 2, 0, 2, 4, 2, 0, 2, 4, 2, 2, 4, 2], "u": [0, 1, 1, 1, 0, 1, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1], "kg": [400000, 100000, 50000, 100000, 400000, 100000, 50000, 100000, 1000, 400000, 100000, 50000, 100000, 400000, 100000, 50000, 100000, 400000, 100000, 50000, 100000, 100000, 50000, 100000], "q": [0, 1, 1, 1, 0, 1, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1], "usd": [1200000, 300000, 150000, 0, 1200000, 300000, 150000, 0, 900000000, 1200000, 300000, 150000, 0, 1200000, 300000, 150000, 0, 1200000, 300000, 150000, 0, 300000, 150000, 0], "n": [1, 3, 2, 1, 1, 3, 2, 1, 1, 1, 3, 2, 1, 1, 3, 2, 1, 1, 3, 2, 1, 3, 2, 1], "dup": [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1], "bad": [0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]}}'
TRADE_GTT = '{"generator": "ryantey2003-trade-intel", "cfg": {"kind": "gtt", "title": "GTT贸易情报", "asof": "2025-06", "products": [{"k": "854143", "n": "组件", "c": "pv"}], "meta": {"rows": 12, "cnLast": {"854143": "2025-06"}, "bad": 0, "partialBy": {}, "gttSummarySha256": "3922345c47e9d74bc3604851eb5e331241e4bd9e02b5cc27a5cbc7743d042ed7", "partial": []}, "lead": "GTT（Global Trade Tracker）各国官方海关统计：多晶硅、硅片、电池片、组件、逆变器、锂电池、锂盐，近 36 个月，分申报国、伙伴国。"}, "dict": {"hs": ["854143"], "ym": ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"], "ctry": ["中国\\tCN", "荷兰\\tNL"]}, "cols": {"f": [0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1], "r": [0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1], "p": [1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0], "h": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "m": [0, 1, 2, 3, 4, 5, 0, 1, 2, 3, 4, 5], "v": [1500000, 1500000, 1500000, 1500000, 1500000, 1500000, 1600000, 1600000, 1600000, 1600000, 1600000, 1600000], "kg": [600000, 600000, 600000, 600000, 600000, 600000, 600000, 600000, 600000, 600000, 600000, 600000], "no": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "bad": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]}}'

# ryantey2003 · the cost block, as tools/cost_model_ryantey2003.py builds it from its test workbook: TOPCon 210R, BC 210R and storage, three days
CD["cost"] = json.loads('{"unit":"元/W","source":"m.xlsx","models":[{"k":"210r","n":"TOPCon 210R","u":"元/W","chain":"pv","calc":"recorded","note":"","d":["2026-12-15","2026-12-16","2026-12-17"],"hist":"2026-12-16","cols":{"C":{"n":"硅料价格","v":[35.0,36.0,40.0],"f":"P(\\"SMM-PV-PS-004\\")"},"D":{"n":"硅料单耗","v":[0.02,0.02,0.02]},"E":{"n":"硅料成本","v":[0.056,0.0576,0.064],"f":"C*D*CB"},"P":{"n":"拉棒环节人工成本","v":[0.006,0.006,0.006]},"S":{"n":"拉棒环节","v":[0.062,0.0636,0.07],"f":"E+P"},"AJ":{"n":"硅片利润","v":[0.022,0.0254,0.019],"f":"AK-AL"},"AK":{"n":"硅片价格","v":[0.09,0.095,0.095],"f":"P(\\"SMM-PV-WF-003\\")/10.0"},"AL":{"n":"硅片总成本","v":[0.068,0.0696,0.076],"f":"S+P"},"AZ":{"n":"电池片利润","v":[0.174,0.179,0.199],"f":"BA-BB"},"BA":{"n":"电池片价格","v":[0.27,0.28,0.3],"f":"P(\\"SMM-PV-CL-003\\")"},"BB":{"n":"电池片总成本","v":[0.096,0.101,0.101],"f":"AK+P"},"BX":{"n":"组件总成本","v":[0.276,0.286,0.306],"f":"BA+P"},"BY":{"n":"组件利润","v":[0.434,0.434,0.444],"f":"BZ-BX"},"BZ":{"n":"组件价格","v":[0.71,0.72,0.75],"f":"P(\\"SMM-PV-ZJ-003\\")"},"CB":{"n":"硅料系数","v":[0.08,0.08,0.08],"f":"0.08"}},"kids":{"S":["E","P"],"AL":["S","P"],"BB":["AK","P"],"BX":["BA","P"]},"drv":{"AK":[],"BA":[],"E":["C","D","CB"]},"link":{"AK":"AL","BA":"BB"},"root":"BX","trunk":[],"hold":{},"seq":["C","AK","BA","BZ","CB","E","BB","BX","S","AZ","BY","AL","AJ"],"px":{"SMM-PV-CL-003":[0.27,0.28,0.3],"SMM-PV-PS-004":[35.0,36.0,40.0],"SMM-PV-WF-003":[0.9,0.95,0.95],"SMM-PV-ZJ-003":[0.71,0.72,0.75]},"stages":[{"k":"wafer","n":"硅片","cost":"AL","price":"AK","profit":"AJ"},{"k":"cell","n":"电池片","cost":"BB","price":"BA","profit":"AZ"},{"k":"module","n":"组件","cost":"BX","price":"BZ","profit":"BY"}],"codes":{"SMM-PV-CL-003":{"n":"TOPCon 电池片 210R","u":"元"},"SMM-PV-PS-004":{"n":"N型多晶硅价格指数","u":"元"},"SMM-PV-WF-003":{"n":"N型硅片 210R","u":"元"},"SMM-PV-ZJ-003":{"n":"TOPCon 210R 组件","u":"元"}}},{"k":"bc210r","n":"BC 210R","u":"元/W","chain":"pv","calc":"computed","note":"你成本模型里的结构表（工作表6，电池片-组件一体化）：硅片按 SMM 市场价买进，电池片和组件自己做。价格换成每天的 SMM 价格（表里手填的银浆、靶材等保持表里的数），按现在的单耗把 2025 年以来每天都算出来。","d":["2026-12-15","2026-12-16","2026-12-17"],"hist":"","cols":{"M5":{"n":"硅片","v":[0.0913706,0.0964467,0.0964467],"f":"M6/M7"},"M6":{"n":"N型硅片单价（含税，元/片）","v":[0.9,0.95,0.95],"f":"(P(\\"SMM-PV-WF-003\\"))"},"M7":{"n":"单片瓦数（W/片）","v":[9.85,9.85,9.85]},"M8":{"n":"电池片非硅成本","v":[0.0293461,0.0293461,0.0293461],"f":"M9+M10"},"K9":{"n":"化学试剂价格","v":[0.07,0.07,0.07]},"L9":{"n":"化学试剂单耗","v":[9.67,9.67,9.67]},"M9":{"n":"化学试剂","v":[0.00723888,0.00723888,0.00723888],"f":"K9/L9"},"K10":{"n":"主栅银价格","v":[10596.4,10596.4,10596.4]},"L10":{"n":"主栅银单耗","v":[20.55,20.55,20.55]},"M10":{"n":"主栅银","v":[0.0221072,0.0221072,0.0221072],"f":"K10*L10/1000000/M7"},"M20":{"n":"电池片制造成本","v":[0.120717,0.125793,0.125793],"f":"M5+M8"},"M22":{"n":"组件非硅成本","v":[0.1488,0.15075,0.15075],"f":"M23+M24"},"K23":{"n":"铝边框价格","v":[22000.0,22500.0,22500.0],"f":"(P(\\"SMM-AL-EX-001\\"))"},"L23":{"n":"铝边框单耗","v":[0.0039,0.0039,0.0039]},"M23":{"n":"铝边框","v":[0.0858,0.08775,0.08775],"f":"K23*L23/1000"},"K24":{"n":"背面玻璃价格","v":[15.0,15.0,15.0],"f":"12+3.0"},"L24":{"n":"背面玻璃单耗","v":[0.0042,0.0042,0.0042]},"M24":{"n":"背面玻璃","v":[0.063,0.063,0.063],"f":"K24*L24"},"M34":{"n":"组件制造成本","v":[0.269517,0.276543,0.276543],"f":"M20+M22"},"M35":{"n":"组件三费","v":[0.013,0.013,0.013]},"M36":{"n":"组件完全成本","v":[0.282517,0.289543,0.289543],"f":"M34+M35"},"PZ":{"n":"组件市场价","v":[0.76,0.76,0.77],"f":"P(\\"SMM-PV-ZJ-011\\")"},"FZ":{"n":"组件利润","v":[0.477483,0.470457,0.480457],"f":"PZ-M36"}},"kids":{"M8":["M9","M10"],"M20":["M5","M9","M10"],"M22":["M23","M24"],"M34":["M20","M22"],"M36":["M20","M23","M24","M35"]},"drv":{"M10":["K10","L10","M7"],"M24":["K24","L24"],"M5":["M6","M7"],"M23":["K23","L23"],"M9":["K9","L9"]},"link":{},"root":"M36","trunk":["M20"],"hold":{},"seq":["M6","M9","M10","K23","K24","PZ","M5","M8","M23","M24","M20","M22","M34","M36","FZ"],"px":{"SMM-AL-EX-001":[22000.0,22500.0,22500.0],"SMM-PV-WF-003":[0.9,0.95,0.95],"SMM-PV-ZJ-011":[0.76,0.76,0.77]},"stages":[{"k":"cell","n":"电池片","cost":"M20","price":null,"profit":null},{"k":"module","n":"组件","cost":"M36","price":"PZ","profit":"FZ"}],"codes":{"SMM-AL-EX-001":{"n":"光伏边框","u":"元"},"SMM-PV-WF-003":{"n":"N型硅片 210R","u":"元"},"SMM-PV-ZJ-011":{"n":"BC 210R 组件","u":"元"}}},{"k":"ess-314","n":"储能 314Ah","u":"元/Wh","chain":"ess","calc":"computed","note":"储能系统按 0.5C（2 小时）算：直流侧电池舱用 SMM 5MWh 国内价，PCS 用 SMM 集中式 2.5 MW 价（元/W ÷ 2）。电池舱里电芯用 SMM 314Ah 储能电芯价，其余是电池舱价减电芯价。电芯成本用 SMM 314Ah 理论成本，按你储能拆解平台的单耗（每 GWh 用多少吨材料）乘 SMM 每天的材料价拆开，差额（壳体、结构件、制造费用、折旧等）放在「其他」。变压器、EMS、施工没有 SMM 价格，不在里面。","d":["2026-12-15","2026-12-16","2026-12-17"],"hist":"","cols":{"SYS":{"n":"储能系统（2 小时，直流舱 + PCS）","v":[0.49,0.49,0.5],"f":"DCP+PCSW"},"DCP":{"n":"直流侧电池舱","v":[0.44,0.44,0.45],"f":"P(\\"SMM-LB-ES-002\\")"},"DCC":{"n":"直流侧电池舱","v":[0.44,0.44,0.45],"f":"CELP+OTH"},"OTH":{"n":"舱内其他（PACK 结构件、BMS、温控、消防、舱体、线缆、集成）","v":[0.1,0.1,0.1],"f":"DCP-CELP"},"PCSW":{"n":"PCS（集中式 2.5 MW，按 2 小时折到元/Wh）","v":[0.05,0.05,0.05],"f":"P(\\"SMM-LB-PCS-002\\")/HRS"},"HRS":{"n":"储能时长（小时）","v":[2.0,2.0,2.0]},"CELP":{"n":"电芯","v":[0.34,0.34,0.35],"f":"P(\\"SMM-LB-ES-005\\")"},"CELC":{"n":"电芯成本（SMM 314Ah 理论成本）","v":[0.3,0.3,0.31],"f":"CAT+ANO+ELY+SEP+CUF+ALF+COTH"},"CELF":{"n":"电芯利润","v":[0.04,0.04,0.04],"f":"CELP-CELC"},"THEO":{"n":"SMM 314Ah 理论成本","v":[0.3,0.3,0.31],"f":"P(\\"a12799232\\")"},"GWH":{"n":"每 GWh 的瓦时数","v":[1000000000.0,1000000000.0,1000000000.0]},"QLFP":{"n":"磷酸铁锂单耗（t/GWh）","v":[2200.0,2200.0,2200.0]},"QLCE":{"n":"每吨磷酸铁锂耗碳酸锂（t）","v":[0.245,0.245,0.245]},"QGR":{"n":"人造石墨单耗（t/GWh）","v":[1025.0,1025.0,1025.0]},"QEL":{"n":"电解液单耗（t/GWh）","v":[1300.0,1300.0,1300.0]},"QLP":{"n":"六氟磷酸锂单耗（t/GWh）","v":[155.0,155.0,155.0]},"QSEP":{"n":"隔膜单耗（m²/GWh）","v":[14500000.0,14500000.0,14500000.0]},"QCU":{"n":"铜箔单耗（t/GWh）","v":[575.0,575.0,575.0]},"QAL":{"n":"铝箔单耗（t/GWh）","v":[350.0,350.0,350.0]},"CAT":{"n":"正极（磷酸铁锂）","v":[0.088,0.0902,0.0924],"f":"LIX+FEP"},"LIX":{"n":"锂（碳酸锂）","v":[0.04312,0.045815,0.04851],"f":"P(\\"SMM-Li-LC-001\\")*QLCE*QLFP/GWH"},"FEP":{"n":"磷酸铁及加工","v":[0.04488,0.044385,0.04389],"f":"P(\\"SMM-BM-LFP-005\\")*QLFP/GWH-LIX"},"ANO":{"n":"负极（人造石墨）","v":[0.0205,0.0205,0.0205],"f":"P(\\"SMM-BM-AM-005\\")*QGR/GWH"},"ELY":{"n":"电解液","v":[0.0338,0.0338,0.0338],"f":"LPF+SOL"},"LPF":{"n":"六氟磷酸锂","v":[0.01085,0.01085,0.01085],"f":"P(\\"SMM-BM-EL-003\\")*QLP/GWH"},"SOL":{"n":"溶剂及添加剂","v":[0.02295,0.02295,0.02295],"f":"P(\\"SMM-BM-EL-001\\")*QEL/GWH-LPF"},"SEP":{"n":"隔膜","v":[0.0174,0.0174,0.0174],"f":"P(\\"SMM-BM-SE-007\\")*QSEP/GWH"},"CUF":{"n":"铜箔","v":[0.06325,0.0644,0.066125],"f":"CUM+CUP"},"CUM":{"n":"铜","v":[0.05175,0.0529,0.054625],"f":"P(\\"SMM-CU-RC-001\\")*QCU/GWH"},"CUP":{"n":"铜箔加工费","v":[0.0115,0.0115,0.0115],"f":"P(\\"SMM-CU-CF-001\\")*QCU/GWH"},"ALF":{"n":"铝箔","v":[0.0119,0.0119,0.0119],"f":"P(\\"SMM-AL-AS-012\\")*QAL/GWH"},"COTH":{"n":"其他（壳体、结构件、制造、折旧）","v":[0.06515,0.0618,0.067875],"f":"THEO-CAT-ANO-ELY-SEP-CUF-ALF"}},"kids":{"SYS":["DCP","PCSW"],"DCC":["CELP","OTH"],"CELC":["CAT","ANO","ELY","SEP","CUF","ALF","COTH"],"CAT":["LIX","FEP"],"ELY":["LPF","SOL"],"CUF":["CUM","CUP"]},"drv":{"COTH":["THEO","ANO","SEP","ALF"],"CELP":[],"SEP":["QSEP","GWH"],"ALF":["QAL","GWH"],"PCSW":["HRS"],"ANO":["QGR","GWH"],"LIX":["QLCE","QLFP","GWH"],"SOL":["QEL","GWH","LPF"],"DCP":[],"LPF":["QLP","GWH"],"CUP":["QCU","GWH"],"FEP":["QLFP","GWH","LIX"],"OTH":["DCP","CELP"],"CUM":["QCU","GWH"]},"link":{"DCP":"DCC","CELP":"CELC"},"root":"SYS","trunk":[],"hold":{"COTH":["a12799232"],"OTH":["SMM-LB-ES-002"],"FEP":["SMM-BM-LFP-005"],"SOL":["SMM-BM-EL-001"]},"seq":["DCP","PCSW","CELP","THEO","LIX","ANO","LPF","SEP","CUM","CUP","ALF","SYS","OTH","FEP","SOL","CUF","DCC","CAT","ELY","COTH","CELC","CELF"],"px":{"SMM-AL-AS-012":[34000.0,34000.0,34000.0],"SMM-BM-AM-005":[20000.0,20000.0,20000.0],"SMM-BM-EL-001":[26000.0,26000.0,26000.0],"SMM-BM-EL-003":[70000.0,70000.0,70000.0],"SMM-BM-LFP-005":[40000.0,41000.0,42000.0],"SMM-BM-SE-007":[1.2,1.2,1.2],"SMM-CU-CF-001":[20000.0,20000.0,20000.0],"SMM-CU-RC-001":[90000.0,92000.0,95000.0],"SMM-LB-ES-002":[0.44,0.44,0.45],"SMM-LB-ES-005":[0.34,0.34,0.35],"SMM-LB-PCS-002":[0.1,0.1,0.1],"SMM-Li-LC-001":[80000.0,85000.0,90000.0],"a12799232":[0.3,0.3,0.31]},"stages":[{"k":"cell","n":"电芯","cost":"CELC","price":"CELP","profit":"CELF"},{"k":"cabin","n":"直流侧电池舱","cost":"DCC","price":"DCP","profit":null},{"k":"system","n":"储能系统","cost":"SYS","price":null,"profit":null}],"codes":{"SMM-AL-AS-012":{"n":"SMM-AL-AS-012","u":"元"},"SMM-BM-AM-005":{"n":"SMM-BM-AM-005","u":"元"},"SMM-BM-EL-001":{"n":"SMM-BM-EL-001","u":"元"},"SMM-BM-EL-003":{"n":"SMM-BM-EL-003","u":"元"},"SMM-BM-LFP-005":{"n":"SMM-BM-LFP-005","u":"元"},"SMM-BM-SE-007":{"n":"SMM-BM-SE-007","u":"元"},"SMM-CU-CF-001":{"n":"SMM-CU-CF-001","u":"元/吨"},"SMM-CU-RC-001":{"n":"SMM 1#电解铜","u":"元/吨"},"SMM-LB-ES-002":{"n":"直流侧电池舱 5MWh（国内）","u":"元"},"SMM-LB-ES-005":{"n":"方形铁锂储能电芯 314Ah","u":"元"},"SMM-LB-PCS-002":{"n":"集中式 PCS 2500kW","u":"元"},"SMM-Li-LC-001":{"n":"电池级碳酸锂","u":"元/吨"},"a12799232":{"n":"314Ah 储能电芯理论成本","u":"元"}}}]}')
# the storage tree comes twice: 含税 and, every money figure / 1.13, 不含税
def without_vat(m):
    x = json.loads(json.dumps(m)); x.update(k=m["k"] + "-ex", tax="不含税")
    for c in x["cols"].values():
        if "f" in c:
            c["f"] = re.sub(r'(P\("[^"]+"\))', r"\1/1.13", c["f"]); c["v"] = [v / 1.13 for v in c["v"]]
    return x


ESS = CD["cost"]["models"][-1]; ESS.update(tax="含税", cn={"1.13": "增值税"}); CD["cost"]["models"].append(without_vat(ESS))


def grouped_model(bc):
    """ryantey2003 · a second made-in-house model (HJT 210) from the BC one, with small items that share a node: two glasses, 人工 / 折旧 / 其他 / 三费, and a zero 背板."""
    m = json.loads(json.dumps(bc)); m.update(k="hjt210", n="HJT 210"); days = len(m["d"])
    for k, n, v in (("M25", "正面玻璃", .05), ("M30", "背板", 0), ("M31", "人工", .008), ("M32", "折旧", .025), ("M33", "其他", .012)):
        m["cols"][k] = {"n": n, "v": [v] * days}
    add = ["M25", "M30", "M31", "M32", "M33"]
    m["cols"]["M22"]["f"] += "".join("+" + k for k in add)
    for k in ("M22", "M34", "M36", "FZ"):
        m["cols"][k]["v"] = [round(v + (-.095 if k == "FZ" else .095), 6) for v in m["cols"][k]["v"]]
    m["kids"]["M22"] += add; m["kids"]["M36"] += add
    return m


def early_model(top):
    """ryantey2003 · TOPCon 183 from the 210R one, with a silver paste SMM had no price for on the first day (as 2025-01 to 2025-11 in the real data): the cost was recorded, the formula cannot be worked out."""
    m = json.loads(json.dumps(top)); m.update(k="183", n="TOPCon 183"); code = "SMM-PV-SP-005"
    m["cols"]["KS"] = {"n": "正面银浆价格", "f": 'P("%s")' % code, "v": [9000, 9600, 10000]}; m["cols"]["BS"] = {"n": "正面银浆成本", "f": "KS*0.000005", "v": [.05, .048, .05]}
    m["cols"]["BB"].update(f="AK+P+BS", v=[round(a + b, 6) for a, b in zip(m["cols"]["BB"]["v"], m["cols"]["BS"]["v"])]); m["cols"]["AZ"]["v"] = [round(a - b, 6) for a, b in zip(m["cols"]["AZ"]["v"], m["cols"]["BS"]["v"])]
    m["kids"]["BB"].append("BS"); m["drv"]["BS"] = ["KS"]; m["seq"] = ["KS", "BS"] + m["seq"]; m["px"][code] = [None, 9600, 10000]; m["codes"][code] = {"n": "TOPCon 正面细栅银浆", "u": "元/千克"}
    return m


CD["cost"]["models"].insert(2, grouped_model(CD["cost"]["models"][1]))
CD["cost"]["models"].insert(1, early_model(CD["cost"]["models"][0]))


def make_data(folder, page=False):
    """Write data/ in the same format as tools/build_site_ryantey2003.py, with PASSWORD (and a whole page when page=True)."""
    raw, salt, wrap_iv, iv = os.urandom(32), os.urandom(16), os.urandom(12), os.urandom(12)
    kek = hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), salt, 600000, 32)
    key = {"generator": RT2003 + "-research-site", "v": 1, "kid": "testkid00001", "kdf": "PBKDF2-SHA256", "iter": 600000,
           "salt": b64(salt), "wrapIv": b64(wrap_iv), "wrapped": b64(AESGCM(kek).encrypt(wrap_iv, raw, None))}
    if page:
        key["slots"] = [guest_slot(GUEST, raw, GUEST_NAME, "2099-12-31"), guest_slot(EXPIRED, raw, "过期访客", "2020-01-01")]
    plain = json.dumps({"generator": RT2003 + "-research-site", "exported_at": "2026-12-10T00:00:00+00:00",
                        "count": len(ITEMS), "items": ITEMS}, ensure_ascii=False).encode()
    box = {"generator": RT2003 + "-research-site", "v": 1, "kid": key["kid"], "iv": b64(iv),
           "ct": b64(AESGCM(raw).encrypt(iv, gzip.compress(plain), None))}
    os.makedirs(os.path.join(folder, "data"), exist_ok=True)
    with open(os.path.join(folder, "data", "key_" + RT2003 + ".json"), "w") as f:
        json.dump(key, f)
    with open(os.path.join(folder, "data", "library_" + RT2003 + ".enc"), "w") as f:
        json.dump(box, f)
    if page:
        for name, body in (("storage-teardown", PAGE_HTML), ("pv2027", PAGE_HTML.replace("拆解台测试页", "光伏2027测试页")), ("trade-tendata", TRADE_TD), ("trade-gtt", TRADE_GTT),
                           ("chain-knowledge", json.dumps(KNOW, ensure_ascii=False)), ("fin-pv", json.dumps(FIN, ensure_ascii=False)),
                           ("chain-data", json.dumps(CD, ensure_ascii=False)), ("power-market", json.dumps(PM, ensure_ascii=False)),
                           ("power-sum", json.dumps(PSUM, ensure_ascii=False)), ("power-curve", json.dumps(PCV, ensure_ascii=False))):
            piv = os.urandom(12)
            with open(os.path.join(folder, "data", "page_" + name + "_" + RT2003 + ".enc"), "w") as f:
                json.dump({"generator": RT2003 + "-research-site", "v": 1, "kid": key["kid"], "iv": b64(piv),
                           "ct": b64(AESGCM(raw).encrypt(piv, gzip.compress(body.encode()), None))}, f)
    return raw


def guest_slot(password, raw, name, last_day):
    """One person's slot, the way the library page writes it (build_site publishes id/salt/iv/w only)."""
    salt, iv = os.urandom(16), os.urandom(12)
    kek = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000, 32)
    body = json.dumps({"k": b64(raw), "n": name, "x": last_day}, ensure_ascii=False).encode()
    return {"id": password[:4], "salt": b64(salt), "iv": b64(iv), "w": b64(AESGCM(kek).encrypt(iv, body, None))}



def read_xlsx(path):
    """ryantey2003 · a downloaded .xlsx as {sheet name: rows}; numbers come back as floats, text as str, plus _core (docProps/core.xml)."""
    import re, zipfile
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(path)
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    out = {"_core": z.read("docProps/core.xml").decode("utf-8")}
    for i, sh in enumerate(wb.find("m:sheets", ns)):
        root = ET.fromstring(z.read("xl/worksheets/sheet%d.xml" % (i + 1)))
        rows = []
        for r in root.find("m:sheetData", ns):
            row = []
            for c in r:
                col = re.match(r"[A-Z]+", c.get("r")).group(0)
                k = 0
                for ch in col:
                    k = k * 26 + ord(ch) - 64
                while len(row) < k - 1:
                    row.append(None)
                t = c.find("m:is/m:t", ns)
                v = c.find("m:v", ns)
                row.append(t.text if t is not None else float(v.text) if v is not None else None)
            rows.append(row)
        out[sh.get("name")] = rows
    return out

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server:
    def __init__(self, folder):
        handler = functools.partial(QuietHandler, directory=folder)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = "http://127.0.0.1:%d/index.html" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.empty, cls.nomap = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
        for d in (cls.tmp, cls.empty, cls.nomap):
            shutil.copy(os.path.join(ROOT, "index.html"), d)
        for d in (cls.tmp, cls.empty):
            shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(d, "assets"))
        cls.raw = make_data(cls.tmp, page=True)
        make_data(cls.nomap)
        cls.srv, cls.srv_empty, cls.srv_nomap = Server(cls.tmp), Server(cls.empty), Server(cls.nomap)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        for srv in (cls.srv, cls.srv_empty, cls.srv_nomap):
            srv.close()
        for d in (cls.tmp, cls.empty, cls.nomap):
            shutil.rmtree(d)

    def page(self, width=1440, height=900):
        p = self.browser.new_page(viewport={"width": width, "height": height})
        p.errors = []
        p.on("pageerror", lambda e: p.errors.append(str(e)))
        return p

    def unlock(self, p, password=PASSWORD):
        p.fill("#pw", password)
        p.press("#pw", "Enter")
        p.wait_for_timeout(2500)

    def test_wrong_password(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p, "wrong-password-xx")
        self.assertIn("密码不对", p.inner_text("#lockMsg"))
        self.assertFalse(p.is_visible("#app"))
        self.assertEqual(p.errors, [])

    def test_guest_password(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p, "  TST2-abcd-efgh-jkmn ")  # spaces and capitals are forgiven
        self.assertTrue(p.is_visible("#app"))
        who = p.inner_text("#who")
        self.assertIn(GUEST_NAME, who)
        self.assertIn("2099-12-31", who)
        self.assertEqual(p.errors, [])

    def test_owner_has_no_visitor_label(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertTrue(p.is_visible("#app"))
        self.assertFalse(p.is_visible("#who"))

    def test_expired_and_stopped_guest_passwords(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p, EXPIRED)
        self.assertIn("2020-01-01 到期", p.inner_text("#lockMsg"))
        self.assertFalse(p.is_visible("#app"))
        self.unlock(p, "gone-abcd-efgh-jkmn")  # right shape, slot no longer published
        self.assertIn("已停用或到期", p.inner_text("#lockMsg"))
        self.assertFalse(p.is_visible("#app"))
        self.assertEqual(p.errors, [])

    def test_remembered_guest(self):
        k = b64(self.raw)
        cases = ((GUEST[:4], "2099-12-31", True), ("zzzz", "", False), (EXPIRED[:4], "2020-01-01", False))
        for slot, last_day, opens in cases:
            p = self.page(); p.goto(self.srv.url)
            p.evaluate("v => localStorage.setItem('rz2003-research-key', JSON.stringify(v))",
                       {"kid": "testkid00001", "k": k, "s": slot, "n": "记住的访客", "x": last_day})
            p.reload(); p.wait_for_timeout(1500)
            self.assertEqual(p.is_visible("#app"), opens, slot)
            if opens:
                self.assertIn("记住的访客", p.inner_text("#who"))
            else:  # stopped or run out: this device forgets the key too
                self.assertIsNone(p.evaluate("localStorage.getItem('rz2003-research-key')"))
            self.assertEqual(p.errors, [])
            p.close()

    def test_unlock_and_storage_chain(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertTrue(p.is_visible("#app"))
        self.assertIn(str(len(ITEMS)), p.inner_text("#stats"))
        p.goto(self.srv.url + "#/n/ess:aidc"); p.wait_for_timeout(500)
        self.assertIn("AIDC 备电方案", p.inner_text("#view"))
        p.goto(self.srv.url + "#/n/power:spot"); p.wait_for_timeout(500)
        self.assertIn("电力现货价差", p.inner_text("#view"))
        for old in ("#/n/ess:power", "#/n/pv:power/2"):  # the two old 电力 segments lead to the topic
            p.goto(self.srv.url + old); p.wait_for_timeout(500)
            self.assertTrue(p.url.endswith("#/c/power"), p.url)
            self.assertEqual(p.inner_text("#view h1"), "电力")
        self.assertEqual(p.errors, [])

    def test_library_switcher_and_session_key(self):
        """ryantey2003 · three libraries, three addresses: the sidebar switches in the same tab, and a per-tab key lets the
        trade and cost libraries (same origin) open without the password even when "remember" was not ticked."""
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900})
        p = ctx.new_page(); p.goto(self.srv.url); self.unlock(p)
        libs = {a.get_attribute("data-lib"): a for a in p.locator("#libs a").all()}
        self.assertEqual(libs["research"].get_attribute("aria-current"), "page")
        self.assertEqual(libs["trade"].get_attribute("href"), "https://ryanzy21.github.io/ryanzzy-trade/")
        self.assertEqual(libs["cost"].get_attribute("href"), "https://ryanzy21.github.io/ryanzzy-cost/")
        # the library's own seal, tab icon and title; the other two carry their own colours in the switcher
        self.assertEqual(p.inner_text("[data-ryantey2003=sign]").replace("\n", ""), "知知识库")
        self.assertIn("%E7%9F%A5", p.get_attribute("link[rel=icon]", "href")); self.assertTrue(p.title().startswith("知识库"))
        self.assertEqual(len({p.evaluate("k => getComputedStyle(document.querySelector('#libs [data-lib=' + k + ']'), '::before').backgroundColor", k) for k in ("trade", "cost")}), 2)
        self.assertIsNone(libs["cost"].get_attribute("target"))
        saved = json.loads(p.evaluate("sessionStorage.getItem('rz2003-session-key')"))
        self.assertEqual(saved["kid"], "testkid00001")
        self.assertEqual(saved["k"], b64(self.raw))
        self.assertIsNone(p.evaluate("localStorage.getItem('rz2003-research-key')"))
        p.reload(); p.wait_for_timeout(2500)
        self.assertTrue(p.is_visible("#app"))
        p.click("#lockBtn"); p.wait_for_timeout(2000)
        self.assertTrue(p.is_visible("#lock"))
        self.assertIsNone(p.evaluate("sessionStorage.getItem('rz2003-session-key')"))
        ctx.close()

    def test_links_to_trade_and_cost_libraries(self):
        """ryantey2003 · a 环节 links to its own page in the other libraries from its 进出口 and 成本 heads; trade, country and company pages from under the title."""
        p = self.page(); p.goto(self.srv.url); self.unlock(p)
        def links(route, sel="[data-ryantey2003=lib-links] a"):
            p.goto(self.srv.url + route); p.wait_for_timeout(400)
            return [a.get_attribute("href") for a in p.locator(sel).all()]
        self.assertEqual(links("#/n/pv:module", "a.rz2003-lib"), ["https://ryanzy21.github.io/ryanzzy-trade/#/p/module", "https://ryanzy21.github.io/ryanzzy-cost/#/p/module/topcon-210r"])   # the product whose tree is on the page
        self.assertEqual(p.get_attribute("#sec-cost a.rz2003-lib", "data-lib"), "cost")
        self.assertEqual(links("#/n/pv:bos", "a.rz2003-lib"), ["https://ryanzy21.github.io/ryanzzy-trade/#/p/inverter"])  # no cost data for inverters
        self.assertEqual(links("#/n/ess:lithium/" + "锂矿", "a.rz2003-lib"), ["https://ryanzy21.github.io/ryanzzy-trade/#/p/ore"])   # 锂矿 and 锂盐 are 环节 of their own
        self.assertIn("https://ryanzy21.github.io/ryanzzy-trade/#/p/module", links("#/x/gtt/module"))
        self.assertEqual(links("#/g/IND"), ["https://ryanzy21.github.io/ryanzzy-trade/#/c/IND"])
        self.assertEqual(links("#/f/c/999001"), ["https://ryanzy21.github.io/ryanzzy-trade/#/co/999001"])
        self.assertEqual(links("#/"), [])
        self.assertEqual(p.errors, [])

    def test_search(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.goto(self.srv.url + "#/q/" + "碳酸锂"); p.wait_for_timeout(500)
        text = p.inner_text("#view")
        self.assertIn("碳酸锂价格周评", text)
        self.assertNotIn("TOPCon 组件 FOB", text)

    def test_mobile_has_no_sideways_scroll(self):
        p = self.page(390); p.goto(self.srv.url)
        self.unlock(p)
        overflow = p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(overflow, 1)

    def test_home_panel(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        nav = p.inner_text("#nav")
        for label in ("01", "资料库首页", "问资料库", "产业链", "光伏", "储能", "电力", "AIDC", "研究报告", "政策", "会议小结", "其他"):
            self.assertIn(label, nav)
        self.assertIn("5个国家与地区的%d份光储资料" % len(ITEMS), p.inner_text(".rz2003-lede"))  # 中国 印度 印尼 + 东南亚 欧洲
        self.assertEqual(p.locator(".rz2003-blocks > div").count(), 4)   # the four blocks, each with all its 环节
        self.assertEqual([" ".join(x.split()) for x in p.locator(".rz2003-blocks .hd b").all_inner_texts()], ["光伏", "储能", "电力", "AIDC"])
        self.assertEqual(p.get_attribute(".rz2003-blocks > div:nth-child(2) p a:nth-child(3)", "href"), "#/n/ess:material/" + urllib.parse.quote("正极"))
        self.assertGreater(p.locator(".rz2003-mapbox path[data-i]").count(), 150)
        self.assertIn("t1", p.get_attribute('.rz2003-mapbox path[data-i="CHN"] >> nth=0', "class"))
        self.assertEqual(p.get_attribute('.rz2003-mapbox path[data-i="VNM"]', "class"), "tr")  # only its region 东南亚
        self.assertIsNone(p.get_attribute('.rz2003-mapbox path[data-i="RUS"]', "class"))
        self.assertTrue(p.get_attribute("#libLink", "href").startswith("https://claude.ai/"))
        self.assertEqual(p.locator(".rz2003-tile .si").count() + p.locator(".rz2003-tile .li").count(), 6)  # Si and Li badge: lock screen, sidebar, top bar (shown when the sidebar is folded)
        self.assertEqual(p.errors, [])

    def test_directory_in_four_parts(self):
        """ryantey2003 · Ryan, 2026-12-25: 首页 and 问资料库 on top, then the four blocks with every 环节, then 研究报告 / 政策 / 会议小结, all the rest folded under 其他."""
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        nav = p.inner_text("#nav")
        self.assertEqual([x.strip() for x in nav.split("\n") if x.strip() and not x.strip().isdigit()],
                         ["资料库首页", "问资料库（AI）", "产业链", "光伏", "储能", "电力", "AIDC", "报告与政策", "研究报告", "政策", "会议小结", "其他"])
        for hidden in ("国家与地区", "财报分析", "贸易数据", "最近更新", "价格数据"):
            self.assertNotIn(hidden, nav)   # folded away
        p.click('#nav [data-fold="more"] > .row .rz2003-navmore'); p.wait_for_timeout(200)
        more = p.inner_text('#nav [data-fold="more"]')
        for x in ("最近更新", "贸易数据", "财报分析", "国家与地区", "价格数据", "未归入环节"):
            self.assertIn(x, more)
        # both the word and its arrow open and close it
        caret = p.locator('#nav [data-fold="more"] > .row .rz2003-caret'); self.assertEqual(caret.get_attribute("aria-expanded"), "true")
        caret.click(); self.assertFalse(p.is_visible('#nav [data-fold="more"] > .kids')); self.assertEqual(caret.get_attribute("aria-expanded"), "false")
        caret.click(); self.assertTrue(p.is_visible('#nav [data-fold="more"] > .kids'))
        # a block opens to its 环节, one block at a time
        self.assertFalse(p.is_visible('#nav a[href="#/n/ess:tender"]'))
        p.click('#nav [data-tog="ess"]'); p.wait_for_timeout(150)
        self.assertEqual(p.get_attribute('#nav [data-tog="ess"]', "aria-expanded"), "true")
        self.assertFalse(p.is_visible('#nav [data-fold="more"] > .kids'))
        names = lambda k: [x.strip() for x in p.locator('#nav [data-fold="%s"] > .kids > a.kid' % k).all_inner_texts()]
        self.assertEqual(names("ess"), ["锂矿", "锂盐", "正极", "负极", "电解液", "隔膜", "铜箔铝箔", "钠电材料", "电芯", "储能系统", "招标与项目", "装机与需求", "电池回收", "政策与市场"])
        self.assertEqual(names("aidc"), ["电力接入", "现场发电", "变压器与 SST", "UPS 与 800V 直流", "备电电池", "数据中心储能", "液冷", "机房与算力"])
        self.assertEqual(len(names("pv")), 10); self.assertEqual(len(names("power")), 8)   # every 环节 is listed, with or without data
        p.goto(self.srv.url + "#/n/pv:cell"); p.wait_for_timeout(400)  # the block you are in opens by itself, the other closes
        self.assertTrue(p.is_visible('#nav a[href="#/n/pv:cell"]')); self.assertFalse(p.is_visible('#nav a[href="#/n/ess:tender"]'))
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/n/pv:cell")
        self.assertIn("in", p.get_attribute('#nav .rz2003-chain[data-chain="pv"]', "class"))
        # the current line is brought into sight when the block runs under the foot of the side column
        p.set_viewport_size({"width": 1440, "height": 760}); p.goto(self.srv.url + "#/n/ess:market"); p.wait_for_timeout(500)
        cur, foot = p.locator('#nav a[aria-current="page"]').bounding_box(), p.locator("#side .rz2003-side-foot").bounding_box()
        self.assertLessEqual(cur["y"] + cur["height"], foot["y"]); self.assertGreater(cur["y"], 0)
        # AIDC became a block: the old address leads there, its entries and facts are shared out to its 环节
        p.goto(self.srv.url + "#/n/ess:aidc"); p.wait_for_timeout(500)
        self.assertEqual(p.evaluate("location.hash"), "#/c/aidc"); self.assertIn("AIDC 备电方案", p.inner_text("#view"))
        p.goto(self.srv.url + "#/n/aidc:backup"); p.wait_for_timeout(400)
        self.assertIn("AIDC 备电方案", p.inner_text("#sec-rel"))
        # a split 环节 and an old sub-industry address
        p.goto(self.srv.url + "#/n/ess:material/" + "正极"); p.wait_for_timeout(500)
        self.assertEqual(p.inner_text("#view h1").strip(), "储能 · 正极"); self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/n/ess:material/" + urllib.parse.quote("正极"))
        p.goto(self.srv.url + "#/n/pv:aux/1"); p.wait_for_timeout(600)
        self.assertEqual(p.evaluate("decodeURIComponent(location.hash)"), "#/n/pv:aux/银浆")
        self.assertEqual(p.inner_text("#view h1").strip(), "光伏 · 辅材 · 银浆"); self.assertEqual(p.locator("#sec-price .rz2003-pt tbody tr").count(), 1)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/n/pv:aux")
        p.goto(self.srv.url + "#/f"); p.wait_for_timeout(400)
        self.assertEqual(p.get_attribute('#nav [data-tog="fin"]', "aria-expanded"), "true"); self.assertTrue(p.is_visible('#nav a[href="#/f"]'))
        self.assertEqual(p.errors, [])

    def test_every_segment_page_has_the_same_four_parts(self):
        """ryantey2003 · 价格, 产能产量, 进出口, 成本 on every 环节 page, in that order, marked 暂无 where there is nothing; a block page is one table with the same four columns."""
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        for h in ("pv:aux", "pv:module", "pv:equip", "ess:cell", "ess:material/" + "负极", "aidc:cool"):
            p.goto(self.srv.url + "#/n/" + h); p.wait_for_timeout(350)
            self.assertEqual([x.strip() for x in p.locator("#sec-price h2, #sec-cap > .hd h2, #sec-trade > .hd h2, #sec-cost > .hd h2").all_inner_texts()][:4], ["价格", "产能产量", "进出口", "成本"], h)
            for sec in ("price", "cap", "trade", "cost"):
                empty = "none" in p.get_attribute("#sec-" + sec, "class")
                self.assertEqual(empty, "暂无数据" in p.inner_text("#sec-%s > .hd" % sec), h + " " + sec)
                self.assertEqual(p.locator('.rz2003-subnav [data-jump="sec-%s"]' % sec).count(), 0 if empty else 1, h + " " + sec)
        # 电力 has its own order: what is there, under its own names, and nothing marked 暂无
        for h in ("power:spot", "power:tou", "power:mech", "power:supply", "power:contract", "power:capacity", "power:green", "power:overseas"):
            p.goto(self.srv.url + "#/n/" + h); p.wait_for_timeout(350)
            self.assertNotIn("暂无数据", p.inner_text("#view"), h); self.assertEqual(p.locator("#sec-cost, #sec-trade").count(), 0, h)
            self.assertGreater(p.locator("#view section h2").count(), 0, h)
        # a price table without a single 规格 has no such column; the others keep it
        p.goto(self.srv.url + "#/n/aidc:idc"); p.wait_for_timeout(350)
        self.assertEqual(p.locator("#sec-price .rz2003-pt th").all_inner_texts()[:3], ["价格", "最新", "单位"]); self.assertEqual(p.locator("#sec-price .rz2003-pt td").count(), 9)
        p.goto(self.srv.url + "#/n/power:spot"); p.wait_for_timeout(350)
        self.assertEqual(p.locator("#sec-price .rz2003-pt th").all_inner_texts()[:3], ["价格", "规格", "最新"])
        p.goto(self.srv.url + "#/c/pv"); p.wait_for_timeout(400)
        self.assertEqual([x.strip() for x in p.locator(".rz2003-blk th").all_inner_texts()], ["环节", "价格", "产能产量", "进出口", "成本"])
        self.assertEqual(p.locator(".rz2003-blk tbody tr").count(), 10)
        aux = p.locator('.rz2003-blk tr:has(td.nm b:text-is("辅材"))')
        for x in ("17", "元/平方米", "3.2mm 镀膜玻璃", "148.8", "▼ 0.8%", "产量"):
            self.assertIn(x, aux.inner_text())
        with p.expect_download(timeout=30000) as d:
            p.click(".rz2003-head .rz2003-xlb")
        book = read_xlsx(d.value.path())
        row = next(r for r in book["总表"][1:] if r[0] == "辅材")
        self.assertEqual(row[1:4], ["3.2mm 镀膜玻璃", 17, "元/平方米"]); self.assertEqual(row[7], 148.8)
        self.assertEqual(book["总表"][0][:13], ["环节", "价格指标", "价格", "单位", "日期", "较上期", "产能产量指标", "产能产量", "单位", "日期", "较上期", "开工率", "进出口指标"])
        aux.locator('a[href$="/cap"]').click(); p.wait_for_timeout(700)   # a cell opens that part of the 环节
        self.assertEqual(p.evaluate("location.hash"), "#/n/pv:aux/cap")
        box = p.locator("#sec-cap").bounding_box(); self.assertLess(box["y"], 400)
        # parts drawn on demand: closed at first, opened by the button, opened again on the way back
        p.goto(self.srv.url + "#/n/pv:trade"); p.wait_for_timeout(400)
        self.assertEqual(p.locator(".rz2003-lz .rz2003-sc").count(), 0)
        p.click("#sec-trade [data-lz]"); p.wait_for_timeout(300)
        n = p.locator("#sec-trade .rz2003-lz .rz2003-sc").count(); self.assertGreater(n, 10)
        b = p.locator("#sec-trade [data-lz]"); self.assertEqual(b.inner_text(), "收起")   # the button stays, at the end of the part, and folds it again
        b.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(200)
        self.assertEqual(p.locator("#sec-trade .rz2003-lz .rz2003-sc").count(), 0); self.assertTrue(b.inner_text().startswith("展开"))
        self.assertTrue(p.evaluate("document.activeElement.matches('[data-lz]')"))
        p.keyboard.press("Enter"); p.wait_for_timeout(200); self.assertEqual(p.locator("#sec-trade .rz2003-lz .rz2003-sc").count(), n)
        p.click("#refreshBtn"); p.wait_for_timeout(1500); self.assertEqual(p.locator("#sec-trade .rz2003-lz .rz2003-sc").count(), n)   # 刷新 leaves open what was open
        p.goto(self.srv.url + "#/n/pv:cell"); p.wait_for_timeout(300); p.go_back(); p.wait_for_timeout(600)
        self.assertEqual(p.locator("#sec-trade .rz2003-lz .rz2003-sc").count(), n)
        self.assertEqual(p.errors, [])

    def test_segment_pages_draw_with_every_kind_of_series(self):
        """ryantey2003 · each 环节 once more with a trade, a by-country and a cost series of its own: the leading ones are chosen per 环节 (LEAD, TRADE_LEAD), and a page must never fail on them"""
        cd = json.loads(json.dumps(CD)); mk = lambda i, n, m: {"id": i, "n": n, "u": "吨", "f": "月", "k": "bar", "m": m, "p": [["2026-09", 11], ["2026-10", 12]]}
        for key, node in cd["nodes"].items():
            if node.get("subs"):
                node["subs"][0].setdefault("series", []).extend([mk("z1", "测试品月度出口量", "进出口"), mk("z2", "测试品月度进口量", "进出口"), mk("z3", "测试品成本（测试）", "成本与利润")] +
                                                                [mk("y%d" % i, "测试品出口 · 国家%d" % i, "测试品出口（分国别）") for i in range(5)])
        iv = os.urandom(12)
        box = json.dumps({"kid": "testkid00001", "iv": b64(iv), "ct": b64(AESGCM(self.raw).encrypt(iv, gzip.compress(json.dumps(cd, ensure_ascii=False).encode()), None))})
        p = self.page(); p.route("**/page_chain-data_*", lambda r: r.fulfill(body=box, content_type="application/json")); p.goto(self.srv.url)
        self.unlock(p)
        for key in cd["nodes"]:
            p.goto(self.srv.url + "#/n/" + key); p.wait_for_timeout(200)
            self.assertEqual(p.errors, [], key); self.assertTrue(p.inner_text("#view h1").strip(), key)
            if key in ("pv:aux", "pv:module", "ess:cell"):
                self.assertIn("测试品月度出口量", p.inner_text("#sec-trade"), key)

    def test_block_table_on_a_phone(self):
        """ryantey2003 · on a phone each 环节 is a card with its four numbers two by two, each under its column's name; nothing to slide sideways"""
        p = self.page(390, 844); p.goto(self.srv.url)
        self.unlock(p)
        p.goto(self.srv.url + "#/c/pv"); p.wait_for_timeout(500)
        self.assertFalse(p.locator(".rz2003-blk thead").is_visible()); self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 391)
        self.assertLessEqual(p.evaluate("(e => e.scrollWidth - e.clientWidth)(document.querySelector('.rz2003-blk'))"), 1)
        td = p.locator('.rz2003-blk tr:has(td.nm b:text-is("辅材")) td'); b = [td.nth(i).bounding_box() for i in range(5)]
        self.assertEqual(td.evaluate_all("x => x.slice(1).map(e => getComputedStyle(e, '::before').content)"), ['"价格"', '"产能产量"', '"进出口"', '"成本"'])
        self.assertEqual(b[1]["y"], b[2]["y"]); self.assertEqual(b[3]["y"], b[4]["y"]); self.assertGreater(b[3]["y"], b[1]["y"]); self.assertEqual(b[1]["x"], b[3]["x"])
        self.assertEqual(p.errors, [])

    def test_lines_keep_their_peaks(self):
        """ryantey2003 · a long line drawn small has fewer points, but never loses its highest or lowest one, its first or its last; quarters read 2026Q3"""
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
            src = f.read()
        fn = re.search(r"function rzThin\(.*?\n}\n", src, re.S).group(0); per = re.search(r"const perD = .*?;\n", src, re.S).group(0)
        p = self.page()
        got = p.evaluate("() => { %s const a = [...Array(700)].map((_, i) => [i, 50 + Math.sin(i / 9)]); a[333][1] = 99; a[512][1] = 1; const t = rzThin(a, 48); return [t.length, t.map(x => x[0]), rzThin(a.slice(0, 40), 48).length]; }" % fn)
        self.assertLessEqual(got[0], 48); self.assertEqual(got[1], sorted(set(got[1]))); self.assertEqual(got[2], 40)
        for i in (0, 333, 512, 699):
            self.assertIn(i, got[1])
        self.assertEqual(p.evaluate("() => { const shortD = d => d; %s return [perD('2026-09', '季'), perD('2026-09', '季', true), perD('2026-09', '月')]; }" % per), ["2026Q3", "26Q3", "2026-09"])

    def test_capacity_by_company(self):
        """ryantey2003 · a 「（分企业）」 group is one table: total first, companies by size, foreign ones outside the total."""
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.goto(self.srv.url + "#/n/ess:cell/cap"); p.wait_for_timeout(600)
        rows = p.locator(".rz2003-co tbody tr")
        cells = lambda i: [" ".join(x.split()) for x in rows.nth(i).locator("td").all_inner_texts()]
        self.assertEqual([cells(i)[1] for i in range(4)], ["合计", "测试甲", "测试乙", "测试丙（海外）"])
        self.assertEqual(cells(0)[2:8], ["30", "100.0%", "24", "6", "▲ 5", "▲ 50.0%"])
        self.assertEqual(cells(1)[2:8], ["20", "66.7%", "18", "2", "▲ 5", "▲ 100.0%"])
        self.assertEqual(cells(3)[3], "—")   # no share: not in the total
        self.assertIn("测试说明一句", p.inner_text("#sec-cap"))
        rows.nth(1).click(); p.wait_for_timeout(300); self.assertIn("测试甲", p.inner_text("#zoomT"))
        self.assertEqual(p.errors, [])

    def test_ask_trade_data_tool(self):
        """ryantey2003 · 问资料库 can read the trade library's summary (same origin, same key)"""
        d = os.path.join(self.tmp, "data", "trade"); os.makedirs(d, exist_ok=True)   # where the hourly sync writes it
        with open(os.path.join(ROOT, "tests", "trade_lib_fixture_" + RT2003 + ".json"), "rb") as f:
            body = f.read()
        iv = os.urandom(12)
        with open(os.path.join(d, "lib_" + RT2003 + ".enc"), "w") as f:
            json.dump({"generator": RT2003 + "-trade-lib", "v": 1, "kid": "testkid00001", "iv": b64(iv), "ct": b64(AESGCM(self.raw).encrypt(iv, gzip.compress(body), None))}, f)
        p = self.page()
        p.add_init_script("""(() => { window.__calls = []; const steps = [{product: "组件", country: "荷兰"}, {company: "688223"}, {}, {product: "碳酸锂"}];
          class Stub { constructor(o) { this.beta = {messages: {stream: params => { window.__calls.push(JSON.parse(JSON.stringify(params))); const n = window.__calls.length;
            const msg = n <= steps.length ? {stop_reason: "tool_use", content: [{type: "tool_use", id: "tu" + n, name: "trade_data", input: steps[n - 1]}]} : {stop_reason: "end_turn", content: [{type: "text", text: "好"}]};
            return {[Symbol.asyncIterator]: async function* () {}, finalMessage: async () => msg}; }}}; } }
          window.RZ2003_AI_SDK = {Anthropic: Stub}; localStorage.setItem("rz2003-ai-key", "sk-ant-test-key"); })()""")
        p.goto(self.srv.url); self.unlock(p)
        p.click("#ask"); p.wait_for_timeout(200)
        p.fill("#aiQ", "组件出口荷兰多少"); p.press("#aiQ", "Enter")
        p.wait_for_function("window.__calls.length === 5", timeout=20000)
        calls = p.evaluate("window.__calls")
        self.assertIn("trade_data", [t["name"] for t in calls[0]["tools"]])
        res = [json.loads(m["content"][0]["content"]) for m in calls[-1]["messages"] if m["role"] == "user" and isinstance(m["content"], list) and m["content"][0].get("type") == "tool_result"]
        self.assertEqual(len(res), 4)
        self.assertEqual(res[0]["country"], "荷兰"); self.assertEqual(res[0]["china_exports_to_country"][-1], {"month": "2025-06", "usd": 1500000, "tonnes": 600, "usd_per_kg": 2.5})
        self.assertEqual(res[0]["share_of_china_exports_pct"], 100.0); self.assertEqual(res[0]["country_reported_imports_12m"]["usd_from_china"], 9600000)
        self.assertEqual(res[1]["company"], "晶科能源"); self.assertTrue(res[1]["by_destination_usd"])
        self.assertIn("组件", [x["product"] for x in res[2]["china_exports_by_product"]])
        self.assertEqual(res[3]["product"], "碳酸锂"); self.assertEqual(res[3]["china_exports"][-1]["usd"], 800000)
        self.assertIn("查贸易数据", p.locator("#aiLog").inner_text())

    def test_ask_panel_on_site(self):
        p = self.page()
        p.add_init_script("""(() => { window.__calls = [];
          class Stub { constructor(o) { window.__opts = o; this.beta = {messages: {stream: params => { window.__calls.push(JSON.parse(JSON.stringify(params))); const n = window.__calls.length;
            const msg = n === 1 ? {stop_reason: "tool_use", content: [{type: "tool_use", id: "tu1", name: "search_library", input: {query: "储能电芯"}}]}
                                : {stop_reason: "end_turn", content: [{type: "text", text: "**结论**：大电芯加速 [[t-cellnote]]"}]};
            const evs = msg.content.filter(b => b.type === "text").map(b => ({type: "content_block_delta", delta: {type: "text_delta", text: b.text}}));
            return {[Symbol.asyncIterator]: async function* () { for (const e of evs) yield e; }, finalMessage: async () => msg}; }}}; } }
          window.RZ2003_AI_SDK = {Anthropic: Stub}; })()""")
        p.goto(self.srv.url); self.unlock(p)
        p.click("#ask"); p.wait_for_timeout(200)
        self.assertTrue(p.is_visible("#aiPanel"))
        self.assertTrue(p.is_visible("#aiKey"))  # no key yet: asks for one
        p.fill("#aiKey", "sk-ant-test-key"); p.click("#aiKeySave"); p.wait_for_timeout(100)
        self.assertEqual(p.evaluate("localStorage.getItem('rz2003-ai-key')"), "sk-ant-test-key")
        p.fill("#aiQ", "储能电芯怎么样"); p.press("#aiQ", "Enter"); p.wait_for_timeout(700)
        calls = p.evaluate("window.__calls")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["model"], "claude-opus-5-5")
        self.assertEqual(calls[0]["output_config"], {"effort": "low"})  # quick by default; 设置 › 回答速度 raises it
        self.assertEqual(calls[0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(set(calls[0]["tools"][2]["input_schema"]["properties"]), {"node", "sub", "query"})
        self.assertEqual([t["name"] for t in calls[0]["tools"]], ["search_library", "read_entry", "chain_node", "power_market", "fin_companies", "trade_data"])
        result = calls[1]["messages"][2]["content"][0]
        self.assertEqual(result["type"], "tool_result")
        self.assertIn("储能电芯出货格局", result["content"])  # the search ran over the decrypted entries
        self.assertTrue(p.evaluate("window.__opts.dangerouslyAllowBrowser"))
        ans = p.locator("#aiLog .m.a").last
        self.assertEqual(ans.locator('a[href="#/e/t-cellnote"]').count(), 1)
        self.assertIn("查资料库：储能电芯", ans.inner_text())
        self.assertNotIn("sk-ant-test-key", open(os.path.join(ROOT, "index.html"), encoding="utf-8").read())  # the key is never in the page
        # a small window in the corner; ⤢ grows it and is remembered; closing brings the round button back
        small = p.locator("#aiPanel").bounding_box()
        self.assertLess(small["width"], 500); self.assertFalse(p.is_visible("#ask"))
        p.click("#aiMax"); p.wait_for_timeout(400)
        self.assertGreater(p.locator("#aiPanel").bounding_box()["width"], small["width"] + 200)
        self.assertEqual(p.evaluate("localStorage.getItem('rz2003-ai-max')"), "1")
        p.click("#aiClose"); p.wait_for_timeout(300)
        self.assertFalse(p.is_visible("#aiPanel")); self.assertTrue(p.is_visible("#ask"))
        p.click("#ask"); p.wait_for_timeout(300)
        self.assertIn("max", p.get_attribute("#aiPanel", "class"))
        p.click("#aiSet"); p.select_option("#aiEffort", "medium"); p.click("#aiKeySave"); p.wait_for_timeout(100)
        self.assertEqual(p.evaluate("localStorage.getItem('rz2003-ai-effort')"), "medium")
        p.click("#aiSet"); p.click("#aiKeyDel"); p.wait_for_timeout(100)
        self.assertIsNone(p.evaluate("localStorage.getItem('rz2003-ai-key')"))
        self.assertEqual(p.errors, [])

    def test_light_and_dark(self):
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark")
        p = ctx.new_page(); p.errors = []; p.on("pageerror", lambda e: p.errors.append(str(e)))
        lum = lambda sel: p.evaluate("s => { const m = getComputedStyle(document.querySelector(s)).backgroundColor.match(/\\d+/g).map(Number); return (0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]) / 255; }", sel)
        p.goto(self.srv.url)
        self.assertLess(lum(".rz2003-lock"), .2)  # the system says dark: dark before unlocking too
        self.unlock(p)
        self.assertIsNone(p.evaluate("document.documentElement.dataset.theme || null"))
        self.assertLess(lum("body"), .2); self.assertLess(lum("#tick"), .2); self.assertLess(lum(".rz2003-mapbox"), .2)
        self.assertEqual(p.evaluate("getComputedStyle(document.body).backgroundColor"), "rgb(16, 28, 48)")  # the second mode is midnight blue (--surface)
        self.assertEqual(p.get_attribute("#themeBtn", "aria-pressed"), "true")
        p.click("#themeBtn"); p.wait_for_timeout(100)
        self.assertEqual(p.evaluate("document.documentElement.dataset.theme"), "light")
        self.assertGreater(lum("body"), .9); self.assertGreater(lum("#tick"), .9); self.assertGreater(lum(".rz2003-mapbox"), .9)  # white tape in light mode
        self.assertEqual(p.get_attribute("#themeBtn", "aria-pressed"), "false")
        p.reload(); p.wait_for_timeout(300)
        self.assertEqual(p.evaluate("document.documentElement.dataset.theme"), "light")  # remembered, applied before unlocking
        self.assertGreater(lum(".rz2003-lock"), .9)
        p.wait_for_selector("#app:not([hidden])", timeout=15000)  # the per-tab key (rz2003-session-key) opens it again after a reload
        p.click("#themeBtn"); p.wait_for_timeout(100)
        self.assertEqual(p.evaluate("localStorage.getItem('rz2003-theme')"), "dark")
        self.assertEqual(p.evaluate("getComputedStyle(document.querySelector('#side .rz2003-tile .li')).backgroundColor"), "rgb(30, 95, 179)")  # the badge keeps its colours
        self.assertEqual(p.errors, [])
        ctx.close()

    def test_price_ticker(self):
        p = self.page(); p.goto(self.srv.url)
        self.assertFalse(p.is_visible("#tick"))  # nothing before unlocking
        self.unlock(p)
        self.assertTrue(p.is_visible("#tick"))
        first = "#tick .grp:first-child"
        self.assertEqual(p.locator(first + " a.t").count(), 6)  # lead price of each sub-industry in the test data, each province's day-ahead power price, then AIDC
        self.assertEqual([t.strip() for t in p.locator(first + " a.t b").all_inner_texts()][2:], ["正极", "山东日前", "蒙西实时", "综合指数（测试）"])   # an AIDC price goes by its own name
        self.assertEqual(p.get_attribute(first + " a.t >> nth=3", "href"), "#/m/%E5%B1%B1%E4%B8%9C")
        self.assertEqual(p.inner_text(first + " .ch"), "光伏")
        t = p.inner_text(first + " a.t >> nth=0")
        self.assertIn("光伏玻璃", t); self.assertIn("17", t); self.assertIn("▲4.3%", t)  # 17 vs 16.3 the period before
        self.assertIn("—", p.inner_text(first + " a.t >> nth=1"))  # no earlier point, no change
        self.assertEqual(p.get_attribute("#tick .grp:nth-child(2)", "aria-hidden"), "true")  # the copy that makes the loop seamless
        self.assertEqual(p.get_attribute("#tick .grp:nth-child(2) a.t >> nth=0", "tabindex"), "-1")
        tick, bar = p.locator("#tick").bounding_box(), p.locator(".rz2003-bar").bounding_box()
        self.assertLess(abs(bar["y"] - (tick["y"] + tick["height"])), 1.5)  # the top bar sits right under the tape
        self.assertEqual(p.evaluate("document.getElementById('tickTrack').getAnimations()[0].playState"), "running")
        p.hover("#tick", position={"x": 20, "y": 10}); p.wait_for_timeout(100)  # hovering the tape stops it
        self.assertEqual(p.evaluate("document.getElementById('tickTrack').getAnimations()[0].playState"), "paused")
        p.click(first + " a.t >> nth=0"); p.wait_for_timeout(600)
        self.assertEqual(p.evaluate("location.hash"), "#/n/pv:aux/" + urllib.parse.quote("光伏玻璃"))
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/n/pv:aux")
        self.assertEqual(p.errors, [])

    def test_refresh_button(self):
        p = self.page(); p.goto(self.srv.url); self.unlock(p)
        p.goto(self.srv.url + "#/n/pv:aux"); p.wait_for_timeout(500)
        p.click("#refreshBtn"); p.wait_for_timeout(600)
        self.assertEqual(p.inner_text("#refreshBtn"), "已是最新")   # nothing newer on the server: it says so, and when the next prices land
        self.assertIn("已经是最新的", p.inner_text("#synced")); self.assertRegex(p.inner_text("#synced"), r"工作日 \d\d:\d\d 后更新")
        self.assertIn("光伏玻璃", p.inner_text("#view"))
        self.assertTrue(p.is_visible('#nav a[href="#/n/pv:aux"]'))
        self.assertEqual(p.errors, [])

    def test_teardown_platform_page(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertNotIn("储能拆解平台", p.inner_text("#nav"))  # part of the storage chain, not a directory line of its own
        p.goto(self.srv.url + "#/n/ess:system"); p.wait_for_timeout(500)
        p.click('#sec-more a[href="#/p/storage-teardown"]'); p.wait_for_timeout(800)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/n/ess:system")
        self.assertEqual(p.locator("#crumb a, #crumb span").all_inner_texts(), ["首页", "储能", "储能系统", "储能拆解平台"])
        self.assertIn("allow-scripts", p.get_attribute("#pageFrame iframe", "sandbox"))
        self.assertNotIn("allow-same-origin", p.get_attribute("#pageFrame iframe", "sandbox"))
        self.assertEqual(p.frame_locator("#pageFrame iframe").locator("#m").inner_text(), "拆解台测试页 ok")
        with p.context.expect_page() as info:  # 新窗口打开：同样放在沙盒里
            p.click("#pageOpen")
        w = info.value; w.wait_for_load_state()
        self.assertNotIn("allow-same-origin", w.get_attribute("iframe", "sandbox"))
        self.assertEqual(w.frame_locator("iframe").locator("#m").inner_text(), "拆解台测试页 ok")
        self.assertEqual(w.evaluate("document.title"), "储能拆解平台")
        w.close()
        p.goto(self.srv.url + "#/c/ess"); p.wait_for_timeout(400)
        self.assertEqual(p.locator('.rz2003-tools a[href="#/p/storage-teardown"]').count(), 1)
        self.assertEqual(p.errors, [])

    def test_whole_chain_page(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertNotIn("光伏2027环节×区域全景", p.inner_text("#nav"))   # the directory lists 环节 only; whole-block pages are tools on the block page
        p.goto(self.srv.url + "#/c/pv"); p.wait_for_timeout(400)
        p.click('.rz2003-tools a[href="#/p/pv2027"]'); p.wait_for_timeout(800)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/c/pv")
        self.assertEqual(p.locator("#crumb a, #crumb span").all_inner_texts(), ["首页", "光伏", "光伏2027环节×区域全景"])
        self.assertNotIn("allow-same-origin", p.get_attribute("#pageFrame iframe", "sandbox"))
        self.assertEqual(p.frame_locator("#pageFrame iframe").locator("#m").inner_text(), "光伏2027测试页 ok")
        self.assertEqual(p.get_attribute('#nav [data-tog="pv"]', "aria-expanded"), "true")  # opening the page opens its block
        p.goto(self.srv.url + "#/n/pv:install"); p.wait_for_timeout(400)
        self.assertEqual(p.locator('#view a[href="#/p/pv2027"]').count(), 0)  # not tied to one 环节
        self.assertEqual(p.errors, [])

    def test_chain_knowledge(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.goto(self.srv.url + "#/n/ess:cell"); p.wait_for_timeout(500)
        know = p.inner_text("#sec-know")
        self.assertIn("要点", know)
        self.assertIn("测试企业：2026 年储能电芯出货 100 GWh", know)
        self.assertEqual(p.locator(".rz2003-seg > span").count(), 4)  # 3 parts + the unlisted 5%
        self.assertIn("314Ah 70%", p.get_attribute(".rz2003-seg", "aria-label"))
        self.assertEqual(p.get_attribute(".rz2003-know .from a >> nth=0", "href"), "#/e/t-cellnote")
        self.assertEqual(p.locator("#sec-rel .rz2003-cards").count(), 1)   # one list, one line an entry, whatever its kind
        self.assertIn("储能电芯客户交流", p.inner_text("#sec-rel")); self.assertIn("储能电芯出货格局", p.inner_text("#sec-rel"))
        p.goto(self.srv.url + "#/c/ess"); p.wait_for_timeout(500)
        self.assertIn("最新要点", p.inner_text("#view")); self.assertEqual(p.locator('.rz2003-picks a[href="#/n/ess:cell/know"]').count(), 1)
        p.goto(self.srv.url + "#/n/pv:cell"); p.wait_for_timeout(400)
        self.assertEqual(p.locator("#sec-know").count(), 0)  # no knowledge yet: just the entries
        self.assertEqual(p.errors, [])

    def test_process_flow(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertEqual(sorted(p.evaluate("window.RZ2003_FX_ICONS")), FLOW_ICONS)  # every icon the data can name is drawn
        p.goto(self.srv.url + "#/n/pv:aux"); p.wait_for_timeout(500)
        # Ryan 2026-12-26: 「环节页工艺也置顶」 — the flow is the first section, drawn at once; materials and equipment open below it
        self.assertEqual(p.locator("#view > section").first.get_attribute("id"), "sec-flow")
        self.assertEqual(p.locator(".rz2003-subnav > *").first.get_attribute("data-jump"), "sec-flow")
        self.assertEqual(p.locator(".rz2003-proc").count(), 0)
        fx = p.locator(".rz2003-fx")
        self.assertEqual(fx.count(), 1)
        lane0, lane1 = '.rz2003-fx .fx-lane[data-lane="0"]', '.rz2003-fx .fx-lane[data-lane="1"]'
        self.assertEqual(p.locator(".rz2003-fx .fx-tabs button").count(), 2)
        self.assertTrue(p.is_visible(lane0)); self.assertFalse(p.is_visible(lane1))
        self.assertEqual(p.locator(lane0 + " .ico").count(), 3)  # one icon per step
        self.assertEqual(p.locator(lane0 + " .lbl > div").count(), 3)  # and one label under each
        self.assertEqual(p.locator(lane0 + " .flow circle").count(), 10)  # material dots in the two pipes
        self.assertIn("+ 纯碱", p.text_content(lane0 + " .feed text"))  # a feed dropping in from above
        self.assertEqual(p.get_attribute(lane0 + " a.go", "href"), "#/n/pv:aux/1")  # sub-industry link found by name
        p.click('.rz2003-fx [data-fx="route"][data-i="1"]'); p.wait_for_timeout(100)
        self.assertTrue(p.is_visible(lane1)); self.assertFalse(p.is_visible(lane0))
        self.assertEqual(p.get_attribute(lane1 + " a.go", "href"), "#/n/pv:module")
        p.click('.rz2003-fx [data-fx="play"]')
        self.assertIn("paused", fx.get_attribute("class")); self.assertEqual(p.inner_text('.rz2003-fx [data-fx="play"]'), "播放")
        p.click('.rz2003-fx [data-fx="rate"][data-r="2"]'); p.wait_for_timeout(150)
        self.assertEqual(p.get_attribute('.rz2003-fx [data-fx="rate"][data-r="2"]', "aria-pressed"), "true")
        self.assertTrue(p.evaluate("() => { const a = document.querySelector('.rz2003-fx').getAnimations({subtree: true}); return a.length > 0 && a.every(x => x.playbackRate === 2); }"))
        self.assertIn("典型区间", p.inner_text(".rz2003-fx figcaption"))
        p.click("#sec-flow [data-lz]"); p.wait_for_timeout(300)
        self.assertIn("光伏玻璃", p.inner_text("#sec-flow .rz2003-proc")); self.assertEqual(p.locator(".rz2003-fx").count(), 1)
        p.goto(self.srv.url + "#/n/pv:aux/" + "胶膜"); p.wait_for_timeout(500)   # a sub-industry shows its own route
        self.assertEqual(p.locator("#sec-flow .fx-lane").count(), 1); self.assertIn("EVA 粒子", p.inner_text("#sec-flow")); self.assertEqual(p.inner_text("#sec-flow h2"), "制造工艺")
        p.goto(self.srv.url + "#/n/pv:aux/" + "银浆"); p.wait_for_timeout(500)   # one without a route: whose flow this is
        self.assertIn("制造工艺 · 辅材", p.inner_text("#sec-flow h2"))
        p.goto(self.srv.url + "#/n/pv:aux/flow"); p.wait_for_timeout(700); self.assertLess(p.locator("#sec-flow").bounding_box()["y"], 300)
        p.goto(self.srv.url + "#/n/ess:material/" + "正极"); p.wait_for_timeout(500); self.assertEqual(p.locator("#sec-flow").count(), 0)   # no flow: the page starts with the prices
        self.assertEqual(p.errors, [])

    def test_process_flow_on_the_block_pages(self):
        """ryantey2003 · Ryan 2026-12-25: 制造工艺 of 光伏 and 储能 at the top of their own summary pages, one 环节 at a time"""
        p = self.page(); p.goto(self.srv.url); self.unlock(p)
        for k in ("ess", "pv"):
            p.goto(self.srv.url + "#/c/" + k); p.wait_for_timeout(500)
            self.assertLess(p.locator("#sec-flow").bounding_box()["y"], p.locator("#sec-blk").bounding_box()["y"])
            self.assertEqual(p.locator(".rz2003-subnav [data-jump]").nth(int(k == "ess")).get_attribute("data-jump"), "sec-flow")   # 储能 opens with 电池选型
            p.click('.rz2003-subnav [data-jump="sec-tbl"]'); p.wait_for_timeout(900); self.assertLess(p.locator("#sec-tbl").bounding_box()["y"], 300)
        p.goto(self.srv.url + "#/c/pv"); p.wait_for_timeout(500)
        tabs = p.locator("#sec-flow [data-fxseg]"); names = tabs.all_inner_texts(); self.assertIn("辅材", names); self.assertEqual(len(names), len(set(names)))
        self.assertEqual(p.locator("#sec-flow .rz2003-fx").count(), 1); self.assertEqual(p.locator('#sec-flow [data-fxseg][aria-selected="true"]').count(), 1)
        p.click('#sec-flow [data-fxseg="pv:aux"]'); p.wait_for_timeout(200)
        self.assertEqual(p.get_attribute('#sec-flow [data-fxseg="pv:aux"]', "aria-selected"), "true")
        self.assertEqual(p.locator("#sec-flow .rz2003-fx").count(), 1); self.assertEqual(p.get_attribute("#sec-flow .fx-to", "href"), "#/n/pv:aux/price")   # past the same flow, which opens that page
        self.assertIn("+ 纯碱", p.text_content('#sec-flow .fx-lane[data-lane="0"] .feed text'))
        self.assertFalse(p.is_visible("#sec-flow .fx-hint"))   # three steps fit: nothing to slide
        p.click('#sec-flow [data-fx="route"][data-i="1"]'); p.wait_for_timeout(100); self.assertTrue(p.is_visible('#sec-flow .fx-lane[data-lane="1"]'))
        p.click("#sec-flow .fx-to"); p.wait_for_timeout(400); self.assertEqual(p.evaluate("location.hash"), "#/n/pv:aux/price")
        p.go_back(); p.wait_for_timeout(500); self.assertEqual(p.get_attribute('#sec-flow [data-fxseg="pv:aux"]', "aria-selected"), "true")   # the 环节 last looked at
        p.goto(self.srv.url + "#/c/pv/flow"); p.wait_for_timeout(700); self.assertLess(p.locator("#sec-flow").bounding_box()["y"], 300)
        p.goto(self.srv.url + "#/c/power"); p.wait_for_timeout(400); self.assertEqual(p.locator("#sec-flow").count(), 0)
        self.assertEqual(p.errors, [])

    def test_battery_fit(self):
        """ryantey2003 · Ryan 2026-12-29: which battery suits which use, first on the 储能 page; a use sorts the batteries, a battery says where it fits best"""
        p = self.page(); p.goto(self.srv.url); self.unlock(p); p.goto(self.srv.url + "#/c/ess"); p.wait_for_selector("#sec-fit")
        self.assertEqual(p.locator("#view > section").first.get_attribute("id"), "sec-fit"); self.assertEqual(p.locator(".rz2003-subnav [data-jump]").first.get_attribute("data-jump"), "sec-fit")
        names = lambda: [t.split("\n")[0] for t in p.locator("#sec-fit tbody th").all_inner_texts()]; say = lambda: p.inner_text("#fitSay")
        order = ["甲电池 大号", "乙电池", "丙<电池"]; self.assertEqual(names(), order)
        self.assertEqual(p.locator("#sec-fit thead b").all_inner_texts(), ["场景一", "场景二 / 三", "场景四"]); self.assertEqual(p.locator("#sec-fit thead small").all_inner_texts(), ["甲大、丙", "乙", "甲大、乙"])   # the best of each use, ties and all
        self.assertEqual(p.locator("#sec-fit td .top").all_inner_texts(), ["4", "3", "5", "3", "4"]); self.assertIn("SMM 40,585 元/吨", p.inner_text("#sec-fit tbody th >> nth=0")); self.assertIn("测试机构", p.inner_text("#sec-fit .rz2003-cdsrc"))
        p.click('[data-fituse="1"]'); p.wait_for_timeout(500); self.assertEqual(names(), ["乙电池", "丙<电池", "甲电池 大号"]); self.assertIn("场景二 / 三最适合用乙电池，5 分", say())
        self.assertEqual((p.locator("#sec-fit td.off").count(), p.get_attribute('[data-fituse="1"]', "aria-pressed"), p.evaluate("document.activeElement.dataset.fituse")), (6, "true", "1"))
        self.assertEqual(p.get_attribute("#fitSay a", "href"), "#/n/ess:system/price")
        p.click("#sec-fit tbody tr >> nth=0 >> td >> nth=0"); self.assertEqual(names(), ["甲电池 大号", "丙<电池", "乙电池"]); self.assertIn("甲电池 大号、丙<电池，都是 4 分", say()); self.assertEqual(p.get_attribute("#fitSay a", "href"), "#/m/ess")   # a tile picks its use
        p.click('[data-fituse="2"]'); self.assertEqual(p.locator("#fitSay a").count(), 0)   # only addresses of this site become links
        p.click('[data-fittech="0"]'); self.assertEqual(names(), order); self.assertIn("甲电池 大号最适合场景一，4 分；分最低的是场景二 / 三，2 分", say()); self.assertIn("磷酸铁锂（测试） 40,585 元/吨（12-10）", say()); self.assertEqual(p.locator("#sec-fit td.off").count(), 6)
        p.click("#fitSay a"); p.wait_for_timeout(400); self.assertEqual(p.evaluate("location.hash"), "#/n/ess:cell/price"); p.go_back(); p.wait_for_selector("#sec-fit"); self.assertEqual(p.get_attribute('[data-fittech="0"]', "aria-pressed"), "true")   # as he left it
        p.click('[data-fittech="0"]'); self.assertEqual(p.locator("#sec-fit td.off").count(), 0); self.assertIn("点一个场景", say())
        p.focus('[data-fittech="2"]'); p.keyboard.press("Enter"); self.assertIn("丙<电池最适合场景一", say())
        p.goto(self.srv.url + "#/c/pv"); p.wait_for_selector("#sec-flow"); self.assertEqual(p.locator("#sec-fit").count(), 0)
        p.goto(self.srv.url + "#/c/ess/fit"); p.wait_for_selector("#sec-fit"); p.wait_for_timeout(500); self.assertLess(p.locator("#sec-fit").bounding_box()["y"], 400)
        with p.expect_download(timeout=30000) as d: p.click(".rz2003-head .rz2003-xlb")
        x = read_xlsx(d.value.path())["电池选型"]; self.assertEqual(x[0][:4], ["电池", "场景一", "场景二 / 三", "场景四"]); self.assertEqual(x[1][:6], ["甲电池 大号", 4, 2, 3, 40585, "元/吨"])
        self.assertEqual(p.evaluate("() => chainNode({node: 'ess:cell'}).battery_fit.scores[1]"), {"battery": "乙电池", "场景一": 1, "场景二 / 三": 5, "场景四": 3})   # 问资料库 can read it too
        p.set_viewport_size({"width": 390, "height": 844}); p.wait_for_timeout(200); self.assertFalse(p.evaluate("() => document.documentElement.scrollWidth > innerWidth"))
        self.assertGreaterEqual(p.locator("#sec-fit td span").first.bounding_box()["height"], 44); self.assertEqual(p.errors, [])

    def test_series_groups_and_country_ranking(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.goto(self.srv.url + "#/n/pv:trade"); p.wait_for_timeout(500)
        rank = p.locator("#sec-trade > .rz2003-rank")   # the leading by-country group: its ten largest
        self.assertEqual(rank.count(), 1); self.assertEqual(rank.locator("em").count(), 10)
        p.click("#sec-trade [data-lz]"); p.wait_for_timeout(300)
        heads = [" ".join(t.split()) for t in p.locator(".rz2003-lz .rz2003-sgh[data-grp]").all_inner_texts()]
        self.assertEqual(heads, ["进出口 2", "组件出口（分国别） 15"])
        # a group shows 12 charts; the rest wait behind 展开其余
        self.assertEqual(p.locator(".rz2003-lz .rz2003-scs").count(), 3)
        more = p.locator(".rz2003-more")
        self.assertEqual(more.locator("summary").inner_text().strip(), "展开其余 3 张图")
        self.assertFalse(more.locator(".rz2003-sc").first.is_visible())
        more.locator("summary").click(); p.wait_for_timeout(200)
        self.assertTrue(more.locator(".rz2003-sc").first.is_visible())
        rank = p.locator(".rz2003-lz .rz2003-rank")
        self.assertEqual(rank.count(), 1)
        self.assertIn("2026-10", rank.locator("p").inner_text())
        names = rank.locator("span").all_inner_texts()
        self.assertEqual(names[:3], ["沙特阿拉伯", "荷兰", "巴西"])  # largest first
        self.assertEqual(names[-1], "其他")  # the remainder goes last, whatever its size
        self.assertEqual(rank.locator("em").first.inner_text(), "3.87")
        w = [float(b.get_attribute("style").split(":")[1].rstrip("%")) for b in rank.locator("b").all()]
        self.assertEqual(w[-1], 100.0)  # bars share one scale
        # few charts: one grid, nothing to expand
        p.goto(self.srv.url + "#/n/pv:aux"); p.wait_for_timeout(500)
        self.assertEqual(p.locator("#sec-cap .rz2003-sgh, #sec-cap [data-lz]").count(), 0)

    def test_reads_the_way_he_works(self):
        """ryantey2003 · 2026-12-24: a price says how it moved since the last quote and over a week; one SMM stopped quoting never stands for today's;
        the ones he stars lead; Back returns to where he was; what changed since his last visit is marked; a search is one Back step."""
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}); p = ctx.new_page(); p.errors = []
        p.on("pageerror", lambda e: p.errors.append(str(e)))
        p.goto(self.srv.url)
        p.evaluate("localStorage.setItem('rz2003-seen', JSON.stringify({at: new Date(2026, 11, 11, 9).getTime(), prev: 0}))")   # his last visit: 12-11
        self.unlock(p)
        tick = p.inner_text("#tick .grp:first-child")
        self.assertIn("40,585", tick); self.assertNotIn("60,000", tick)   # 正极: the price quoted on the data date, not the first in the list (last quoted in July)
        p.goto(self.srv.url + "#/n/ess:material"); p.wait_for_timeout(500)
        self.assertEqual(p.title(), "知识库 · 电池材料 · Ryanzzy 光储研究")
        p.goto(self.srv.url + "#/c/ess"); p.wait_for_timeout(400); row = p.locator('.rz2003-blk tr:has(td.nm b:text-is("正极"))').inner_text()   # the block's table takes the price quoted on the data date too
        self.assertIn("40,585", row); self.assertIn("▼ 115", row); self.assertNotIn("停报", row)
        p.goto(self.srv.url + "#/n/ess:material"); p.wait_for_timeout(500)
        rows = p.locator("#sec-price .rz2003-pt tbody tr")
        self.assertEqual([t.strip() for t in rows.nth(0).locator("td").all_inner_texts()[3:7]], ["▼ 115", "▼ 1.0%", "▼ 2.1%", "▼ 6.5%"])   # 涨跌 (the number itself), 近 1 周, 近 1 月, 近 3 月
        self.assertIn("old", rows.nth(1).get_attribute("class")); self.assertIn("停更 07-17", " ".join(rows.nth(1).inner_text().split()))   # still listed, at the bottom
        self.assertEqual(p.locator(".rz2003-pt.fit").count(), 1)   # the table fits: its column names stay in sight while it scrolls
        rows.nth(0).locator("[data-star]").click(); p.wait_for_timeout(300)   # ☆: kept on this device; the row's own click (the history) is not triggered
        self.assertEqual(json.loads(p.evaluate("localStorage.getItem('rz2003-star-prices')")), ["T-LFP-1"])
        self.assertIn("star", p.locator("#sec-price .rz2003-pt tbody tr").nth(0).get_attribute("class")); self.assertFalse(p.is_visible("#zoom"))
        p.locator("#sec-price .rz2003-pt tbody tr").nth(1).locator("[data-star]").click(); p.wait_for_timeout(300)
        p.locator("#sec-price .rz2003-pt tbody tr [data-star=T-LFP-1]").click(); p.wait_for_timeout(300)   # now only the stopped one is starred: it leads its table and tile, with its date
        self.assertIn("停报的磷酸铁锂", p.locator("#sec-price .rz2003-pt tbody tr").nth(0).inner_text())
        self.assertNotIn("60,000", p.inner_text("#tick .grp:first-child"))   # and still never runs in the ticker as today's price
        p.evaluate("localStorage.removeItem('rz2003-star-prices')")
        # Back: the list filter and the place on the page come back
        p.set_viewport_size({"width": 1440, "height": 300})
        p.goto(self.srv.url + "#/a"); p.wait_for_timeout(400)
        kinds = [x["type"] for x in ITEMS]; ft = max(set(kinds), key=kinds.count)
        p.click('.rz2003-chips [data-ft="%s"]' % ft); p.wait_for_timeout(300)
        p.evaluate("window.scrollTo(0, 120)"); p.wait_for_timeout(200)
        y = p.evaluate("window.scrollY"); self.assertGreater(y, 50)
        p.locator(".rz2003-card").first.click(); p.wait_for_timeout(400)
        self.assertTrue(p.evaluate("location.hash").startswith("#/e/")); self.assertEqual(p.evaluate("window.scrollY"), 0)
        p.go_back(); p.wait_for_timeout(500)
        self.assertEqual(p.get_attribute('.rz2003-chips [data-ft="%s"]' % ft, "aria-pressed"), "true")
        self.assertEqual(p.evaluate("window.scrollY"), y)
        p.set_viewport_size({"width": 1440, "height": 900})
        # 新: what was added or updated since the day of his last visit; 最近更新 is one line per entry under day headings
        p.goto(self.srv.url + "#/r"); p.wait_for_timeout(400)
        fresh = sum(1 for x in ITEMS if str(x.get("updated") or x.get("added") or x.get("date") or "")[:10] >= "2026-12-11")
        self.assertGreater(fresh, 0); self.assertEqual(p.locator(".rz2003-days .rz2003-new").count(), fresh)
        self.assertIn("%d 新" % fresh, p.inner_text("#nav a[href='#/r']")); self.assertIn("%d 份是 12-11 以来更新的" % fresh, p.inner_text(".rz2003-head"))
        self.assertGreater(p.locator(".rz2003-day").count(), 1); self.assertEqual(p.locator(".rz2003-days li").count(), len(ITEMS))
        # a search is one step in the history however long he types, and emptying the box returns to this page
        n0 = p.evaluate("history.length"); p.click("#q"); p.keyboard.type("镀"); p.wait_for_timeout(450); p.keyboard.type("膜"); p.wait_for_timeout(450)
        self.assertEqual(p.evaluate("decodeURIComponent(location.hash)"), "#/q/镀膜"); self.assertEqual(p.evaluate("history.length"), n0 + 1)
        p.fill("#q", ""); p.wait_for_timeout(700)
        self.assertEqual(p.evaluate("location.hash"), "#/r")
        self.assertEqual(p.errors, []); ctx.close()

    def test_quick_find_and_trail(self):
        """ryantey2003 · the search box also jumps: pages, prices, indicators, companies and provinces of all three libraries (RZFIND);
        the answer is often in the list itself. Pages opened lately and pinned ones follow him across the libraries."""
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
            self.assertIn("RZFIND v1", f.read())   # the same block is in the cost and trade libraries: a new version goes to all three
        ctx = self.browser.new_context(viewport={"width": 1440, "height": 900}); p = ctx.new_page(); p.errors = []
        p.on("pageerror", lambda e: p.errors.append(str(e)))
        p.goto(self.srv.url)
        # what the other two libraries left in this tab: listed when it is for the same data key, ignored otherwise
        p.evaluate("""() => { sessionStorage.setItem('rz2003-find-cost', JSON.stringify({v: 1, kid: 'testkid00001', t: [['测试组件 成本', '成本 0.62 元/W · SMM 价 0.70', '#/p/module/x', 'node', ''], ['TOPCon 210R 成本拆解（虚构）', '', '#/p/cell/x', 'node', '']]}));
          sessionStorage.setItem('rz2003-find-trade', JSON.stringify({v: 1, kid: 'another-key', t: [['测试组件出口', '', '#/p/module', 'node', '']]})); }""")
        self.unlock(p)
        n = p.evaluate("JSON.parse(sessionStorage.getItem('rz2003-find-research')).t.length")
        self.assertGreater(n, len(ITEMS) + 20)
        self.assertIsNone(p.evaluate("localStorage.getItem('rz2003-find-research')"))   # kept where the key is kept: this tab only unless 记住 is on
        p.goto(self.srv.url + "#/c/pv"); p.wait_for_timeout(400)
        p.keyboard.press("/"); self.assertEqual(p.evaluate("document.activeElement.id"), "q")   # "/" puts the cursor in the box
        p.keyboard.type("镀膜"); p.wait_for_timeout(500)
        row = p.locator("#rzFind a", has_text="3.2mm 镀膜玻璃")
        self.assertIn("17 元/平方米", row.inner_text())   # the latest price, in the list
        self.assertEqual(p.evaluate("location.hash"), "#/q/" + urllib.parse.quote("镀膜"))   # the page behind still searches the entries
        p.set_viewport_size({"width": 1440, "height": 320})   # a page much longer than the window, as the real segment pages are
        p.keyboard.press("ArrowDown"); p.keyboard.press("Enter"); p.wait_for_timeout(900)
        self.assertEqual(p.evaluate("location.hash"), "#/n/pv:aux/" + urllib.parse.quote("光伏玻璃"))
        self.assertEqual(p.locator("tr.rz2003-found").count(), 1)   # the row it pointed at is marked
        self.assertIn("3.2mm 镀膜玻璃", p.inner_text("tr.rz2003-found"))
        box = p.locator("tr.rz2003-found").bounding_box()
        self.assertTrue(box["y"] >= 0 and box["y"] + box["height"] <= 320, box)   # and it is on screen: the jump to the sub-industry does not run after it
        p.click("#q"); p.fill("#q", ""); p.keyboard.type("镀膜"); p.wait_for_timeout(500)   # the same pick again, the page already open: no navigation, the row is shown again
        p.evaluate("window.scrollTo(0, 0)"); p.keyboard.press("ArrowDown"); p.keyboard.press("Enter"); p.wait_for_timeout(700)
        self.assertEqual(p.locator("tr.rz2003-found").count(), 1)
        p.set_viewport_size({"width": 1440, "height": 900})
        p.click("#q"); p.fill("#q", ""); p.keyboard.type("210 r"); p.wait_for_timeout(500)   # a second word must not match inside the first word's <mark>
        self.assertEqual(p.locator("#rzFind a", has_text="成本拆解（虚构）").locator(".l").inner_html(), "TOPCon <mark>210</mark><mark>R</mark> 成本拆解（虚构）")
        p.keyboard.press("Escape"); p.fill("#q", ""); p.wait_for_timeout(600)
        p.click("#q"); p.keyboard.type("山东"); p.wait_for_timeout(500)
        self.assertEqual(p.inner_text("#rzFind a >> nth=0 >> .l"), "山东电力市场")   # a province leads with its page
        p.fill("#q", ""); p.keyboard.type("测试组件"); p.wait_for_timeout(500)
        rows = p.locator("#rzFind a")
        self.assertEqual(rows.count(), 2)   # this library's 测试组件A (company) and the cost library's product; the other key's list is not read
        other = p.locator("#rzFind a", has_text="测试组件 成本")
        self.assertEqual(other.get_attribute("href"), "https://ryanzy21.github.io/ryanzzy-cost/#/p/module/x")
        self.assertEqual(other.locator(".lb").inner_text(), "成"); self.assertIn("0.62", other.inner_text())
        p.keyboard.press("Escape"); self.assertFalse(p.is_visible("#rzFind"))
        # the trail: lately opened pages, and the ones pinned as 常用, on the home page and under the empty box
        p.goto(self.srv.url + "#/n/ess:cell"); p.wait_for_timeout(400)
        pin = p.locator("#view .rz2003-head h1 .rz2003-pin")
        self.assertEqual(pin.get_attribute("aria-pressed"), "false")
        pin.click(); self.assertEqual(pin.get_attribute("aria-pressed"), "true")
        p.goto(self.srv.url + "#/"); p.wait_for_timeout(500)
        trail = p.locator(".rz2003-trail")
        self.assertIn("常用", trail.inner_text()); self.assertIn("储能 · 电芯", trail.inner_text()); self.assertIn("光伏 · 辅材", trail.inner_text())
        self.assertEqual(trail.locator('a[href="#/n/ess:cell"]').count(), 1)   # pinned: not repeated under 最近看过
        self.assertEqual([a.get_attribute("href") for a in trail.locator('a[href^="#/n/pv:aux"]').all()], ["#/n/pv:aux/" + urllib.parse.quote("光伏玻璃")])   # one page whichever part of it the address named
        p.goto(self.srv.url + "#/n/ess:cell/cap"); p.wait_for_timeout(400)
        self.assertEqual(p.get_attribute("#view .rz2003-head h1 .rz2003-pin", "aria-pressed"), "true")
        p.goto(self.srv.url + "#/"); p.wait_for_timeout(500); trail = p.locator(".rz2003-trail")
        p.click("#hq"); p.wait_for_timeout(300)
        self.assertIn("常用", p.inner_text("#rzFind")); self.assertIn("最近看过", p.inner_text("#rzFind"))
        p.keyboard.press("Escape")
        p.reload(); p.wait_for_selector("#nav a", timeout=15000); p.wait_for_timeout(500)
        self.assertIn("储能 · 电芯", p.inner_text(".rz2003-trail"))   # survives a reload of this tab
        self.assertNotIn(RT2003, p.inner_text("body"))
        p.click("#lockBtn"); p.wait_for_timeout(1500)   # 锁定 forgets all of it
        self.assertEqual(p.evaluate("Object.keys(sessionStorage).concat(Object.keys(localStorage)).filter(k => /find|trail|rz2003-pos/.test(k))"), [])   # nor the addresses and search words of the session
        # a saved key that no longer opens the data (the key was changed, a visitor's access ended) takes the readable lists with it
        p.evaluate("""() => { localStorage.setItem('rz2003-research-key', JSON.stringify({kid: 'an-old-key', k: 'AAAA', s: 'owner'}));
          for (const k of ['rz2003-find-research', 'rz2003-find-cost', 'rz2003-trail']) localStorage.setItem(k, JSON.stringify({v: 1, kid: 'an-old-key', t: [], pins: [], seen: []})); }""")
        p.reload(); p.wait_for_selector("#pw", timeout=15000); p.wait_for_timeout(800)
        self.assertEqual(p.evaluate("Object.keys(localStorage).filter(k => /find|trail|research-key/.test(k))"), [])
        self.assertEqual(p.errors, []); ctx.close()

    def test_power_curves_and_storage(self):
        """ryantey2003 · 分时电价曲线 and 储能收益测算: the arithmetic, the settings, the ranking, the Excel files."""
        p = self.page(); p.goto(self.srv.url); self.unlock(p)
        p.goto(self.srv.url + "#/c/power"); p.wait_for_timeout(600)
        doors = p.inner_text(".pw-tools")
        self.assertIn("2 小时储能套利最多：山东", doors); self.assertNotIn("江苏", doors)   # not the area with three days of data
        self.assertEqual(p.locator(".pw-hub thead th").count(), 3)   # 环节 / 最新的数 / 最近的规则和变化: not the chain's 进出口 and 成本
        hub = p.inner_text(".pw-hub"); self.assertIn("91.5", hub); self.assertIn("41.5", hub)
        p.click('#pwBoard [data-pwm="da"]'); p.wait_for_timeout(200)          # which areas have real-time prices only is read from the data
        self.assertTrue(p.inner_text("#pwBoard .side .cap").endswith("近 30 天平均；蒙西、四川为实时价"), p.inner_text("#pwBoard .side .cap"))
        p.click('#pwBoard [data-pwm="sp2"]'); p.wait_for_timeout(200)
        self.assertIn("560", p.inner_text('#pwBoard .t[href="#/m/%E5%B1%B1%E4%B8%9C"]')); self.assertNotIn("888", p.inner_text("#pwBoard"))   # 蒙西's curves end in July
        self.assertTrue(p.inner_text("#pwBoard .side .cap").endswith("近 30 天平均；蒙西的数据停在 07-24，没有画"), p.inner_text("#pwBoard .side .cap"))
        # the calculator
        p.click('.pw-tools a[href="#/m/ess"]'); p.wait_for_selector("#pwEssOut .k", timeout=20000)
        self.assertEqual(p.inner_text("#view h1"), "储能收益测算"); self.assertEqual(p.input_value("#pwEssP"), "山东")
        for (h, cyc), want in STORAGE_WANT.items():
            self.assertAlmostEqual(p.evaluate("([d, h, c]) => pwDayGain(d, h, .85, c)[0]", [STORAGE_DAY, h, cyc]), want, 3, (h, cyc))
        self.assertEqual(p.evaluate("d => pwDayGain(d, 2, .85, 1)[0]", [100] * 12 + [50] * 12), 0)   # cheap hours after the dear ones earn nothing
        self.assertAlmostEqual(p.evaluate("d => pwDayGain(d, 1, .8, 1)[0]", [-50] * 12 + [0] * 12), 62.5, 6)   # paid to charge
        # three quarters of the spread and 60 yuan of fees per MWh sold: .75 × (620 + 590) − (.75 + 1 ÷ .85 − 1) × (.85 × 40 + .85 × 50 + .3 × 60) − 60 × 2
        self.assertAlmostEqual(p.evaluate("d => pwDayGain(d, 2, .85, 1, null, [.75, 60])[0]", STORAGE_DAY), 699.9485, 3)
        self.assertEqual(p.evaluate("d => pwDayGain(d, 2, .85, 1, null, [1, 600])[0]", STORAGE_DAY), 0)      # fees above the spread: it stays idle
        self.assertEqual([p.input_value("#pwI-" + k) for k in ("fee", "take", "days", "life")], ["0.06", "80", "300", "12"])   # the province's own fee, the file's settings
        self.assertIn("测试参数说明", p.inner_text("#view"))
        self.assertEqual(p.input_value("#pwI-capex"), "1.02"); self.assertIn("不含税 0.90 × 1.13", p.inner_text('[data-pes="capex"]'))   # SMM's mean is without VAT, the incomes are with it
        p.fill("#pwI-capex", "2"); p.wait_for_timeout(300); p.fill("#pwI-capex", ""); p.press("#pwI-capex", "Tab"); p.wait_for_timeout(300)
        self.assertEqual(p.input_value("#pwI-capex"), "1.02")                                                                          # an emptied field goes back to the default
        p.fill("#pwI-capex", ""); p.click('#pwEssIn [data-pe="h:4"]'); p.wait_for_timeout(400)                                          # leaving it by a click on a button: the click counts
        self.assertEqual((p.get_attribute('#pwEssIn [data-pe="h:4"]', "aria-pressed"), p.input_value("#pwI-capex"), p.evaluate("document.activeElement.dataset.pe")), ("true", "0.9", "h:4"))
        p.click('#pwEssIn [data-pe="h:2"]'); p.wait_for_timeout(200)
        # months without prices: named, and left open in the chart
        gap = p.evaluate("() => { const l = pwNoMs({from: '2025-11-20', to: '2026-06-20', m: [['2025-11', 1, 3], ['2025-12', 1, 31], ['2026-02', 1, 9], ['2026-04', 1, 30], ['2026-05', 1, 31], ['2026-06', 1, 5]]}); return [l, pwMsT(l), pwMsT(['2025-12', '2026-01', '2026-05'])]; }")
        self.assertEqual(gap, [["2026-01", "2026-02", "2026-03"], "1–3 月", "12–1、5 月"])
        bars = p.evaluate("() => seriesChart({n: 'x', u: 'y', k: 'bar', slots: ['2026-01', '2026-02', '2026-03', '2026-04'], p: [['2026-01', 1], ['2026-04', 2]]}, 400, 180, false)")
        self.assertIn("没有数据", bars); xs = [float(x) for x in re.findall(r'<rect class="b[^>]* x="([\d.]+)"', bars)]; self.assertGreater(xs[1] - xs[0], 200)
        # in January the overseas table still speaks of the year before
        self.assertEqual(p.evaluate("() => ['2026-12-31', '2027-01-06', '2027-06-30'].map(to => pwOverYear({to, m: [...Array(+to.slice(0, 4) === 2027 ? 12 + +to.slice(5, 7) : 12).keys()].map(i => [(2026 + Math.floor(i / 12)) + '-' + String(i % 12 + 1).padStart(2, '0'), 1, 30])}))"), ["2026", "2026", "2027"])
        p.click('#pwEssIn [data-pe="lev:2"]'); p.wait_for_timeout(300); self.assertEqual((p.input_value("#pwI-take"), p.input_value("#pwI-days")), ("95", "300"))
        p.select_option("#pwEssP", "四川"); p.wait_for_timeout(300); self.assertEqual(p.input_value("#pwI-fee"), "0.07")        # no figure for this one: the national mean
        p.select_option("#pwEssP", "山东"); p.click('#pwEssIn [data-pe="lev:1"]'); p.wait_for_timeout(300)
        self.assertEqual(p.locator(".pw-dur tbody tr").count(), 5)
        p.evaluate("document.querySelector('#pwEssIn details').open = true")
        for k, v in (("capex", "1"), ("cap", "0"), ("fee", "0"), ("eta", "85"), ("take", "100"), ("days", "365"), ("loss", "0"), ("other", "0"), ("om", "0"), ("fade", "0"), ("life", "10"), ("loan", "0")):
            p.fill("#pwI-" + k, v)
        p.wait_for_timeout(400)
        out = p.inner_text("#pwEssOut")
        year = STORAGE_WANT[2, 1] * 365 / 1000   # yuan per kW a year, on 2,000 yuan per kW
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if sum(year / (1 + mid) ** y for y in range(1, 11)) > 2000 else (lo, mid)
        for t in ("401 元/千瓦", "%.1f 年" % (2000 / year), "%.1f%%" % (lo * 100), "%.2f 元/Wh" % (sum(year / 1.065 ** y for y in range(1, 11)) / 2000), "84 天", "不满一年"):
            self.assertIn(t, out)
        p.fill("#pwI-loss", "0.1"); p.wait_for_timeout(300)   # grid fees on the energy lost: 2 MWh × (1 ÷ 0.85 − 1) × 100 yuan a day
        self.assertIn("%.0f 元/千瓦" % ((STORAGE_WANT[2, 1] - 2 * (1 / .85 - 1) * 100) * .365), p.inner_text("#pwEssOut"))
        p.fill("#pwI-eta", "500"); p.wait_for_timeout(300)   # out of range: marked, not used
        self.assertEqual(p.get_attribute("#pwI-eta", "aria-invalid"), "true")
        rows = p.locator("#pwEssR tbody tr"); self.assertEqual(rows.count(), 3)   # 山东, 甘肃, 四川; the broken curve is left out
        self.assertIn("甘肃", rows.nth(0).inner_text())   # its capacity price puts it first
        self.assertIn("山东", p.inner_text("#pwEssR tbody tr.on")); self.assertIn("按实时价", p.locator("#pwEssR tbody tr", has_text="四川").inner_text())
        with p.expect_download() as dl:
            p.click(".rz2003-head [data-xl]")
        book = read_xlsx(dl.value.path())
        self.assertIn("ryantey2003", dl.value.suggested_filename); self.assertEqual(sorted(r[0] for r in book["各省对比"][1:]), sorted(["山东", "甘肃", "四川"]))
        p.click('#pwEssIn [data-pe="reset:1"]'); p.wait_for_timeout(300)
        p.select_option("#pwEssP", "甘肃"); p.wait_for_timeout(300)   # the province's own capacity price: 330 × 2 ÷ 6 × 0.8953, less 1.74%
        self.assertEqual(p.input_value("#pwI-cap"), "97"); self.assertIn("#/m/ess/", p.evaluate("location.hash"))
        self.assertEqual(p.evaluate("() => { const k = pwCapK('甘肃'); return [k(1), k(.9), pwCapK('山东')(.5)]; }"), [1, .9, 1])   # paid by the hours the battery still lasts
        paid = p.locator(".pw-dur tbody tr", has_text="4 小时").locator("td").nth(3).inner_text(); p.fill("#pwI-cap", "150"); p.wait_for_timeout(300)
        self.assertEqual([p.locator(".pw-dur tbody tr", has_text=h + " 小时").locator("td").nth(3).inner_text() for h in ("2", "4")], ["150", paid])   # a typed price belongs to its duration
        p.click('.pw-dur [data-pe="h:4"]'); p.wait_for_timeout(300); self.assertEqual(p.input_value("#pwI-cap"), paid); self.assertIn("4 小时储能按", p.inner_text("#pwCv"))
        p.click('#pwEssIn [data-pe="h:2"]'); p.wait_for_timeout(200)
        p.select_option("#pwEssP", "山东"); p.wait_for_timeout(300)   # a draft without the hours it is paid for: not counted, and said so
        self.assertEqual(p.input_value("#pwI-cap"), "0"); self.assertIn("没计入", p.inner_text('[data-pes="cap"]'))
        # the day below follows the calculator: its market, its fees
        self.assertIn("扣完费", p.inner_text("#pwCv")); p.click('#pwEssIn [data-pe="mk:rt"]'); p.wait_for_timeout(300); p.fill("#pwCvD", "2026-12-10"); p.wait_for_timeout(300); self.assertIn("按实时价", p.inner_text("#pwCv"))
        p.fill("#pwI-fee", "1"); p.wait_for_timeout(400); self.assertIn("不充", p.inner_text("#pwCv")); p.click('#pwEssIn [data-pe="reset:1"]'); p.click('#pwEssIn [data-pe="mk:da"]'); p.fill("#pwCvD", "2026-12-23"); p.wait_for_timeout(300)
        # the assistant reads the same numbers, and leaves the page's own settings alone
        ask = p.evaluate("async () => ({a: await powerMarket({topic: 'storage', hours: 4, capex: 1}), b: await powerMarket({topic: 'curve', province: '山东', date: '2026-12-10'}), c: await powerMarket({market: '德国'})})")
        self.assertEqual((ask["a"]["hours"], ask["a"]["settings"]["投资成本，含税（元/Wh）"], len(ask["a"]["rows"])), (4, 1, 5)); self.assertIn("算不了", str(ask["a"]["rows"]))
        self.assertEqual((ask["b"]["rows"][0]["2026-12-10"]["日前"][:2], ask["b"]["rows"][0]["2026-12-10"]["实时"][:2]), ([310, 300], [320, 310]))
        self.assertEqual((len(ask["c"]["markets"]), ask["c"]["prices"][0]["avg_30d"]), (1, 91.5))
        p.evaluate("() => pwEssRedraw()"); p.wait_for_timeout(200)
        self.assertEqual(p.get_attribute('#pwEssIn [data-pe="h:2"]', "aria-pressed"), "true"); self.assertNotEqual(p.input_value("#pwI-capex"), "1")
        # the curves
        p.goto(self.srv.url + "#/m/curve/" + "山东"); p.wait_for_selector("#pwCv svg path.pl", timeout=20000)
        self.assertEqual(p.input_value("#pwCvD"), "2026-12-23"); self.assertEqual(p.locator("#pwCv svg path.pl").count(), 1)   # real-time prices end four days earlier
        self.assertEqual(p.locator("#pwCv svg rect.bd.d").count(), 1); self.assertIn("18–20 点放", p.inner_text("#pwCv"))
        p.fill("#pwCvD", "2026-12-10"); p.wait_for_timeout(300); self.assertEqual(p.locator("#pwCv svg path.pl").count(), 2)
        self.assertGreater(p.locator("#pwHeat rect.hc").count(), 24 * 10)
        # a date typed on the keyboard counts once it is finished; half of it does not move the page
        p.evaluate("() => { const e = document.getElementById('pwCvD'); e.focus(); e.dispatchEvent(new KeyboardEvent('keydown', {key: '1', bubbles: true})); e.value = '2026-11-02'; e.dispatchEvent(new Event('change', {bubbles: true})); }")
        self.assertEqual(p.locator("#pwCv svg path.pl").count(), 2); p.evaluate("() => { document.getElementById('pwCvD').value = '2026-12-23'; }"); p.locator("#pwCvD").press("Enter"); p.wait_for_timeout(200)
        self.assertEqual((p.locator("#pwCv svg path.pl").count(), p.input_value("#pwCvD")), (1, "2026-12-23"))
        # back to where he was: the curves are there at once
        for h in ("#/m/curve/", "#/m/ess/", "#/m/"):
            p.goto(self.srv.url + "#/c/ess"); p.wait_for_timeout(200)
            if h == "#/m/ess/":   # also after another province was picked on the page
                p.goto(self.srv.url + h + "甘肃"); p.wait_for_selector("#pwEssP"); p.select_option("#pwEssP", "山东"); p.evaluate("() => scrollTo(0, 600)"); p.wait_for_timeout(300)
                p.evaluate("() => { location.hash = '#/c/pv'; }"); p.wait_for_timeout(400); p.go_back(); p.wait_for_timeout(500); self.assertEqual((p.input_value("#pwEssP"), round(p.evaluate("scrollY"))), ("山东", 600)); p.goto(self.srv.url + "#/c/ess"); p.wait_for_timeout(200)
            p.goto(self.srv.url + h + "山东"); p.wait_for_selector("#pwCv svg path.pl"); p.evaluate("() => scrollTo(0, 700)"); p.wait_for_timeout(300); y = p.evaluate("Math.round(scrollY)")
            p.evaluate("() => { location.hash = '#/c/pv'; }"); p.wait_for_timeout(400); p.go_back(); p.wait_for_timeout(500); self.assertAlmostEqual(p.evaluate("scrollY"), y, delta=3, msg=h)
        p.goto(self.srv.url + "#/m/curve/" + "山东"); p.wait_for_selector("#pwCv svg path.pl"); p.fill("#pwCvD", "2026-12-10"); p.wait_for_timeout(200)
        p.click("#pwCv [data-pv='mode:avg']"); p.wait_for_timeout(200); self.assertIn("2026-12 平均的一天", p.inner_text("#pwCv"))
        self.assertEqual(p.locator(".pw-cmp tbody tr").count(), 5); t = p.inner_text(".pw-cmp tbody"); self.assertEqual([k for k in ("至 07-24", "至 12-11", "至 12-19", "至 12-23") if k in t], ["至 07-24", "至 12-11"])   # more than ten days behind
        with p.expect_download() as dl:
            p.click(".rz2003-head [data-xl]")
        book = read_xlsx(dl.value.path()); self.assertEqual(book["日前（每小时）"][1][1:4], [310.0, 300.0, 280.0])
        # a province's page and the boards carry them too; overseas has a price table
        p.goto(self.srv.url + "#/m/" + "山东"); p.wait_for_selector("#pwCv svg path.pl", timeout=20000)
        self.assertIn("401", p.inner_text("#pw-ess")); self.assertNotIn("带 *", p.inner_text("#pw-ess"))
        p.goto(self.srv.url + "#/n/power:overseas"); p.wait_for_timeout(500)
        with p.expect_download() as dl:
            p.click(".rz2003-head [data-xl]")
        book = read_xlsx(dl.value.path()); self.assertEqual((len(book["海外电价"]), len(book["海外电价·月均"])), (4, 13))
        self.assertTrue(p.evaluate("() => document.querySelector('#pwOver .pw-ovf').getBoundingClientRect().top < document.querySelector('#pwOver .pw-ov').getBoundingClientRect().top"))   # the chart of the chosen market comes first
        self.assertEqual(p.locator(".pw-ov tbody tr").count(), 3); self.assertIn("测试电价说明", p.inner_text("#pwOver"))
        p.click('.pw-ov [data-pwo="CAISO"]'); p.wait_for_timeout(200); self.assertIn("测试枢纽", p.inner_text(".pw-ovf"))
        p.click('.pw-ov [data-pwo="IT"]'); p.wait_for_timeout(200); self.assertEqual(p.locator(".pw-ovf figure").count(), 1); self.assertIn("测试只有日均价", p.inner_text("#pwOver"))
        # 刷新 keeps his place; the order he sorted by and the focus outlive a change
        p.goto(self.srv.url + "#/m/ess/" + "山东"); p.wait_for_selector("#pwEssR th"); p.click('#pwEssR th:has-text("容量电价") button'); first = lambda: p.locator("#pwEssR tbody tr td").first.inner_text().split("\n")[0]; self.assertEqual(first(), "甘肃")
        p.fill("#pwI-capex", "1.1"); p.wait_for_timeout(300); self.assertEqual((first(), p.locator("#pwEssR th[aria-sort]").inner_text().split("\n")[0], p.evaluate("document.activeElement.id")), ("甘肃", "容量电价", "pwI-capex"))
        p.focus("#pwDraft"); p.keyboard.press("Space"); p.wait_for_timeout(200); self.assertEqual(p.evaluate("document.activeElement.id"), "pwDraft"); p.keyboard.press("Space")
        p.evaluate("() => scrollTo(0, 650)"); p.wait_for_timeout(200); p.click("#refreshBtn"); p.wait_for_function("() => /最新|已刷新/.test(document.getElementById('refreshBtn').textContent)"); p.wait_for_timeout(300)
        self.assertEqual((round(p.evaluate("scrollY")), p.locator("#pwEssOut .k b").count()), (650, 4)); p.click('#pwEssIn [data-pe="reset:1"]')
        # the rules file is missing: said, not shown as no capacity price
        p.route("**/page_power-market_*", lambda x: x.abort()); p.click("#refreshBtn"); p.wait_for_function("() => document.querySelector('#pwEssOut') && /没读到/.test(document.querySelector('#pwEssOut').innerText)"); p.unroute("**/page_power-market_*")
        p.wait_for_function("() => !document.getElementById('refreshBtn').disabled"); p.click("#refreshBtn"); p.wait_for_function("() => document.querySelector('#pwEssOut') && !/没读到/.test(document.querySelector('#pwEssOut').innerText)")
        p.goto(self.srv.url + "#/m/curve/" + "北京"); p.wait_for_selector("#pwCv svg"); self.assertIn("北京没有分时电价", p.inner_text("#view"))
        p.goto(self.srv.url + "#/m/ess/" + "山东省"); p.wait_for_selector("#pwEssP"); self.assertEqual(p.input_value("#pwEssP"), "山东"); self.assertNotIn("没有分时电价，算不了", p.inner_text("#view"))
        p.goto(self.srv.url + "#/m/ess/北京"); p.wait_for_selector("#pwEssP"); self.assertIn("北京没有分时电价，算不了", p.inner_text("#view"))
        self.assertEqual(p.evaluate("() => pwYm('2026-12<b>x')"), "2026-12&lt;b&gt;x")
        p.set_viewport_size({"width": 1200, "height": 900})
        for h in ("#/m", "#/m/curve", "#/m/ess", "#/n/power:overseas"):
            p.goto(self.srv.url + h); p.wait_for_timeout(500); self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 1, h)
        for a in ("北京", "山东", "甘肃"):   # an empty date is left out, not printed
            p.goto(self.srv.url + "#/m/" + a); p.wait_for_timeout(300); self.assertNotIn("undefined", p.inner_text("#view"), a)
        ph = self.page(390, 844); ph.goto(self.srv.url); self.unlock(ph)
        # on a phone the result stays in sight while a setting further down is changed
        ph.goto(self.srv.url + "#/m/ess/" + "山东"); ph.wait_for_selector("#pwEssB b"); ph.evaluate("() => document.getElementById('pwI-other').scrollIntoView({block: 'center'})"); ph.wait_for_timeout(200)
        bar = ph.inner_text("#pwEssB"); ph.fill("#pwI-other", "100"); ph.wait_for_timeout(400); self.assertNotEqual(ph.inner_text("#pwEssB"), bar)
        self.assertTrue(ph.evaluate("() => { const r = document.getElementById('pwEssB').getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight / 2 && document.getElementById('pwEssB').contains(document.elementFromPoint(60, r.top + r.height / 2)); }"))
        for h in ("#/m/ess", "#/m/curve", "#/c/power", "#/n/power:overseas"):
            ph.goto(self.srv.url + h); ph.wait_for_timeout(900)
            self.assertLessEqual(ph.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 1, h)

    def test_power_market(self):
        """ryantey2003 · 电力市场 is a line of its own: a board of the 33 grid areas, every area side by side, one page per province, the rules."""
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertIn("山东日前", p.inner_text("#tick"))   # the ticker carries each province's day-ahead price
        p.goto(self.srv.url + "#/c/power"); p.wait_for_timeout(600)
        self.assertEqual(p.inner_text("#view h1"), "电力")
        tiles = p.locator("#pwBoard .tiles .t")
        self.assertEqual(tiles.count(), 33)
        self.assertEqual(p.get_attribute('#pwBoard [data-pwm][aria-pressed="true"]', "data-pwm"), "stage")
        self.assertIn("正式", p.inner_text('#pwBoard .t[href="#/m/%E5%B1%B1%E4%B8%9C"]'))
        side = p.inner_text("#pwBoard .side")
        self.assertTrue(side.find("正式运行") < side.find("连续结算试运行") < side.find("未启动"), side)
        p.click('#pwBoard [data-pwm="da"]'); p.wait_for_timeout(200)   # 30-day average: from the intraday curves where there are any, from SMM's daily means elsewhere (蒙西, real-time only)
        self.assertIn("311.7", p.inner_text('#pwBoard .t[href="#/m/%E5%B1%B1%E4%B8%9C"]'))
        self.assertIn("290", p.inner_text('#pwBoard .t[href="#/m/%E8%92%99%E8%A5%BF"]'))
        self.assertEqual(p.locator("#pwBoard .bars a").count(), 4)   # 山东, 甘肃, 四川, 蒙西; 江苏 has three days only
        p.click('#pwBoard [data-pwm="cap"]'); p.wait_for_timeout(200)   # a draft standard carries a star
        self.assertIn("343*", p.inner_text("#pwBoard .bars")); self.assertIn("330", p.inner_text("#pwBoard .bars")); self.assertNotIn("330*", p.inner_text("#pwBoard .bars"))
        p.click('#pwBoard [data-pwm="cap4"]'); p.wait_for_timeout(200)   # what a 4-hour battery gets: only where the rule gives the hours
        self.assertEqual(p.locator("#pwBoard .bars a").count(), 1); self.assertIn("194", p.inner_text("#pwBoard .bars"))
        p.click('#pwBoard [data-pwm="abs"]'); p.wait_for_timeout(200)   # SMM's 河北 covers both Hebei grids
        for area in ("冀北", "冀南"):
            self.assertIn("90", p.locator("#pwBoard .t", has_text=area).inner_text())
        self.assertEqual(p.locator(".rz2003-blk tbody tr").count(), 8)
        self.assertIn("全国市场交易电量测试句", p.inner_text("#view"))
        # every area side by side; a heading sorts
        p.click('.pw-tools a[href="#/m"]'); p.wait_for_timeout(500)
        self.assertEqual(p.locator(".pw-cmp tbody tr").count(), 33)
        p.click(".pw-cmp th:nth-child(4) button"); p.wait_for_timeout(200)   # 峰谷价差, largest first
        self.assertEqual(p.inner_text(".pw-cmp tbody tr:first-child td:first-child").strip(), "山东")
        self.assertEqual(p.get_attribute(".pw-cmp th:nth-child(4)", "aria-sort"), "descending")
        p.focus(".pw-cmp th:nth-child(4) button"); p.keyboard.press("Enter"); p.wait_for_timeout(200)   # the keyboard sorts too
        self.assertEqual(p.get_attribute(".pw-cmp th:nth-child(4)", "aria-sort"), "ascending")
        self.assertEqual(p.locator(".pw-cmp").get_attribute("data-noxl"), "")   # its own export button, not the generic one that reads cells
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/c/power")
        # one province
        p.click('.pw-cmp tbody a[href="#/m/%E5%B1%B1%E4%B8%9C"]'); p.wait_for_timeout(600)
        self.assertEqual(p.inner_text("#view h1"), "山东电力市场")
        kp = p.inner_text(".pw-kp")
        for t in ("正式运行", "311.7", "0.9762", "0.2610", "0.3100", "343", "征求意见，2027-01 起", "96.2", "比前 30 天"):
            self.assertIn(t, kp)
        self.assertNotIn("0.38", kp)   # the deep-sea round is not the province's wind price
        view = p.inner_text("#view")
        for t in ("-100 ～ 1,500", "-80 ～ 1,300", "限价测试备注", "零售测试句", "存量项目：存量机制电价测试句", "低谷测试第一行", "深谷测试第二行", "调频测试句", "煤电容量电价 165", "1.2139", "0.2377", "测试来源 2026-12-01"):
            self.assertIn(t, view)
        self.assertEqual(p.locator("#pw-spot .pw-fig svg path.pl").count(), 2)   # day-ahead and real-time on one axis
        self.assertEqual(p.locator(".pw-tar > div").count(), 5)
        self.assertEqual(p.get_attribute('.pw-sec a.pw-src[href="https://example.com/pm"]', "target"), "_blank")
        self.assertIn("原文：测试原文摘录", p.locator('.pw-sec a.pw-src').first.get_attribute("title"))
        with p.expect_download() as dl:
            p.click(".rz2003-head [data-xl]")
        book = read_xlsx(dl.value.path())
        self.assertIn("山东", dl.value.suggested_filename); self.assertIn("ryantey2003", dl.value.suggested_filename)
        self.assertEqual(book["现货进展与限价"][1][:7], ["山东", "正式运行", 45460.0, -100.0, 1500.0, -80.0, 1300.0])   # 2024-06-17 as a date
        self.assertIn(["山东", 46357.0, 1.2139], [r[:3] for r in book["分时电价"]])   # 2026-12 as a date; every month the zone has
        self.assertEqual(len(book["分时电价"]), 3)   # header, 2026-11, 2026-12: the month with only a 0 is not a row
        self.assertEqual(len(book["机制电价"]), 5)   # header + 山东's four rounds
        p.select_option("#pwPick", "甘肃"); p.wait_for_timeout(500)
        self.assertEqual(p.inner_text("#view h1"), "甘肃电力市场")
        self.assertIn("194", p.inner_text("#pw-cap"))   # a 4-hour battery: 330 × 4 / 6 × 0.8953, less 1.74% auxiliary power
        self.assertIn("4 小时储能 194", p.inner_text(".pw-kp"))
        self.assertEqual(p.evaluate("document.activeElement.id"), "pwPick")   # the keyboard stays on the picker
        # the rules
        p.goto(self.srv.url + "#/m/rules"); p.wait_for_timeout(500)
        self.assertEqual(p.locator(".pw-flow li").count(), 7)
        self.assertEqual(p.locator(".pw-doc").count(), 4)
        self.assertEqual(p.inner_text(".pw-doc:first-child h4 a"), "未公开的签约通知（测试）")   # newest first; a document without a public date sorts and shows by the day it was reported
        self.assertIn("报道日期", p.inner_text(".pw-doc:first-child time"))
        p.click('#pwDocs [data-pwg="现货"]'); p.wait_for_timeout(200)
        self.assertEqual(p.locator(".pw-doc").count(), 1)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/c/power")
        # the boards carry their own tables
        p.goto(self.srv.url + "#/n/power:tou"); p.wait_for_timeout(500)
        rows = p.locator("#sec-price .pw-t tbody tr")
        self.assertEqual(rows.count(), 3)   # every price zone SMM lists, widest spread first
        self.assertIn("珠三角六市", rows.first.inner_text())
        self.assertIn("2026-12", rows.nth(2).inner_text()); self.assertNotIn("2027-01", p.inner_text("#sec-price"))   # a month shows once its three main periods are in; a 0 is "does not apply"
        self.assertEqual(p.locator("#sec-price .rz2003-sc").count(), 0)   # one table, not a chart per period
        self.assertIn("低谷测试第一行", p.inner_text("#pw-b"))
        p.goto(self.srv.url + "#/n/power:capacity"); p.wait_for_timeout(500)
        view = p.inner_text("#view")
        for t in ("各省容量电价", "343", "194", "厂用电 1.74%", "还没有看到省级文件：北京", "煤电容量电价", "调频测试句", "容量电价机制通知（测试）"):
            self.assertIn(t, view)
        p.goto(self.srv.url + "#/n/power:overseas"); p.wait_for_timeout(500)
        self.assertIn("日前拍卖测试", p.inner_text(".pw-over"))
        self.assertTrue(p.get_attribute('.pw-over a[href="https://example.com/ws"]', "title").startswith("检索摘要："))   # a search summary is not called the original wording
        p.goto(self.srv.url + "#/n/power:spot"); p.wait_for_timeout(500)
        self.assertIn("各省现货市场走到哪一步", p.inner_text("#view")); self.assertIn("电力现货市场基本规则（测试）", p.inner_text("#pw-docs"))
        self.assertIn("各省现货走到哪一步、限价多少", p.inner_text("#view"))   # a plain line, not the chain's 上游 → 环节 → 下游
        first = p.locator("#pw-a .pw-t.clamp tbody tr").first   # long text shows two lines until the row is clicked or Enter is pressed on it
        first.click(); self.assertIn("open", first.get_attribute("class") or "")
        first.press("Enter"); self.assertNotIn("open", first.get_attribute("class") or "")
        # auction rounds: one year and one technology at a time
        p.goto(self.srv.url + "#/n/power:mech"); p.wait_for_timeout(500)
        self.assertEqual(p.get_attribute('#pwMechBox [data-pwy][aria-pressed="true"]', "data-pwy"), "2026")
        self.assertEqual(p.locator("#pwMechBox .pw-t tbody tr").count(), 1); self.assertIn("0.2610", p.inner_text("#pwMechBox .pw-t"))
        p.click('#pwMechBox [data-pwt="all"]'); p.wait_for_timeout(200)
        self.assertEqual(p.locator("#pwMechBox .pw-t tbody tr").count(), 4)
        p.click('#pwMechBox [data-pwy="all"]'); p.wait_for_timeout(200)
        self.assertEqual(p.locator("#pwMechBox .pw-t tbody tr").count(), 5)
        self.assertEqual(p.inner_text("#pwMechBox .pw-t tbody tr:first-child td:nth-child(4)").strip(), "0.3800")   # dearest first
        p.goto(self.srv.url + "#/n/power:spot"); p.wait_for_timeout(400)
        row = p.locator(".rz2003-pt tbody tr", has_text="实时市场发电侧均价").inner_text()
        self.assertIn("-20", row); self.assertNotIn("%", row)   # no percentage change against a negative price
        for loose, want in (("冀南", "#/m/" + "河北南网"), ("山东省", "#/m/" + "山东")):
            p.goto(self.srv.url + "#/m/" + loose); p.wait_for_timeout(500)
            self.assertEqual(p.evaluate("decodeURIComponent(location.hash)"), want)
        p.goto(self.srv.url + "#/m/" + "内蒙古"); p.wait_for_timeout(500)
        self.assertEqual(p.locator('.pw-doors a').count(), 2); self.assertEqual(p.inner_text("#view h1"), "按省份查")
        # untrusted text in the hand-kept file never becomes markup (the 西藏 rows of the test data carry tags and a number where text belongs)
        for h in ("#/m/" + "西藏", "#/n/power:capacity", "#/n/power:mech", "#/m"):
            p.goto(self.srv.url + h); p.wait_for_timeout(500)
            if h.endswith("mech"):
                p.click('#pwMechBox [data-pwt="all"]'); p.wait_for_timeout(200)
            self.assertEqual(p.evaluate("document.querySelectorAll('#view img[src=x], #view script').length"), 0, h)
            self.assertIn("西藏", p.inner_text("#view"))
        self.assertIsNone(p.evaluate("window.__pw || null"))
        # a search for a province leads with its page; the storage chain links across
        p.goto(self.srv.url + "#/q/" + "山东"); p.wait_for_timeout(500)
        self.assertEqual(p.locator('.pw-doors a[href="#/m/%E5%B1%B1%E4%B8%9C"]').count(), 1)
        p.goto(self.srv.url + "#/q/" + "山东能源集团"); p.wait_for_timeout(500)   # a company that carries a province's name is not a power-market search
        self.assertEqual(p.locator(".pw-doors").count(), 0)
        p.goto(self.srv.url + "#/n/ess:market"); p.wait_for_timeout(500)
        self.assertEqual(p.locator('#sec-more a[href="#/c/power"]').count(), 1)
        # a phone: the board still fits
        ph = self.page(390, 844); ph.goto(self.srv.url); self.unlock(ph)
        ph.goto(self.srv.url + "#/m/" + "山东"); ph.wait_for_timeout(600)
        self.assertLessEqual(ph.evaluate("document.documentElement.scrollWidth"), 390)
        ph.goto(self.srv.url + "#/c/power"); ph.wait_for_timeout(600)
        self.assertLessEqual(ph.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertGreaterEqual(ph.locator("#pwBoard .t").first.bounding_box()["height"], 40)
        self.assertEqual(p.errors, []); self.assertEqual(ph.errors, [])

    def test_chain_data(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.goto(self.srv.url + "#/n/pv:aux"); p.wait_for_timeout(500)
        self.assertEqual([" ".join(t.split()) for t in p.locator(".rz2003-subnav button").all_inner_texts()], ["制造工艺", "价格 2", "产能产量 2"])
        self.assertEqual([x.strip() for x in p.locator(".rz2003-prods a").all_inner_texts()], ["全部", "光伏玻璃", "银浆"])
        self.assertEqual(p.locator(".rz2003-pt tbody tr").count(), 2)
        down = p.locator("#sec-price .rz2003-pt").nth(1).locator(".rz2003-chg.dn").first
        self.assertEqual(down.inner_text(), "▼ 14.7%")  # arrow and number, not colour alone
        self.assertEqual(p.locator("#sec-price .rz2003-chg").first.inner_text(), "▲ 0.7")   # 涨跌: 17 against 16.3 at the quote before, as the number itself
        self.assertEqual(p.locator("#sec-price .rz2003-pt").first.locator("tbody td:nth-child(7) .rz2003-chg").inner_text(), "持平")   # 近 1 月
        p.click("#sec-price .rz2003-pt tbody tr >> nth=0"); p.wait_for_timeout(300)  # a price row opens its whole history
        self.assertTrue(p.is_visible("#zoom"))
        self.assertIn("3.2mm 镀膜玻璃", p.inner_text("#zoomT"))
        self.assertEqual(p.locator("#zoom .tb tbody tr").count(), 3)
        p.keyboard.press("Escape"); p.wait_for_timeout(200)
        self.assertFalse(p.is_visible("#zoom"))
        self.assertEqual(p.locator("#sec-cap .rz2003-sc").count(), 2)
        self.assertEqual(p.locator("#sec-cap .rz2003-sc").first.locator("rect.b").count(), 2)  # a flow: bars
        self.assertEqual(p.locator("#sec-cap .rz2003-sc").nth(1).locator("path.l").count(), 1)  # a level: a line
        self.assertEqual(p.locator("#sec-cap .rz2003-sc rect.hit").nth(1).get_attribute("data-t"), "2026-10：148.8 万吨")
        p.click('.rz2003-subnav [data-jump="sec-cap"]'); p.wait_for_timeout(900)
        self.assertGreater(p.evaluate("scrollY"), 0)
        y = p.locator("#sec-cap").bounding_box()["y"]
        self.assertTrue(p.locator(".rz2003-bar").bounding_box()["height"] - 2 <= y < 900, y)  # on screen, not under the sticky bar
        p.click("#sec-flow [data-lz]"); p.wait_for_timeout(300); self.assertIn("测试工艺来源", p.inner_text(".rz2003-proc"))
        # pointing at a chart shows that period's value with a guide line
        h = p.locator("#sec-cap .rz2003-sc >> nth=0").locator("rect.hit").nth(1)
        p.wait_for_function("() => new Promise(r => { const y = scrollY; setTimeout(() => r(scrollY === y), 300); })")  # smooth scrolling has stopped
        h.hover(); p.wait_for_timeout(300)
        self.assertTrue(p.is_visible(".rz2003-tipbox"))
        self.assertEqual(p.inner_text(".rz2003-tipbox"), "2026-10：148.8 万吨")
        self.assertEqual(p.locator("#sec-cap .rz2003-sc >> nth=0").locator("line.xh").count(), 1)
        p.mouse.move(5, 5); p.wait_for_timeout(100)
        self.assertFalse(p.is_visible(".rz2003-tipbox"))
        # a chart opens large with its numbers, newest first; Esc closes
        p.click("#sec-cap .rz2003-sc >> nth=0"); p.wait_for_timeout(200)
        self.assertTrue(p.is_visible("#zoom"))
        self.assertIn("光伏玻璃月度产量（测试）", p.inner_text("#zoom h3"))
        self.assertEqual(p.locator("#zoom tbody tr").count(), 2)
        self.assertEqual([" ".join(t.split()) for t in p.locator("#zoom tbody tr").first.locator("td").all_inner_texts()], ["2026-10", "148.8", "▼ 0.8%"])
        self.assertGreater(p.locator("#zoom .ch svg").bounding_box()["width"], 700)
        p.keyboard.press("Escape"); p.wait_for_timeout(100)
        self.assertFalse(p.is_visible("#zoom"))
        p.goto(self.srv.url + "#/n/ess:system"); p.wait_for_timeout(500); p.click("#sec-more [data-lz]"); p.wait_for_timeout(200)
        self.assertIn("含 12 个电池簇", p.inner_text(".rz2003-proc"))
        self.assertEqual(p.errors, [])

    def test_fold_sidebar(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertFalse(p.is_visible("#menuBtn")); self.assertFalse(p.is_visible(".rz2003-bar-logo"))
        p.click("#sideFold"); p.wait_for_timeout(200)  # ≡ next to the logo folds the sidebar away
        self.assertFalse(p.is_visible("#side")); self.assertFalse(p.is_visible(".rz2003-grip"))
        self.assertLess(p.locator(".rz2003-pane").bounding_box()["x"], 2)  # the page takes the whole width
        self.assertTrue(p.is_visible("#menuBtn")); self.assertTrue(p.is_visible(".rz2003-bar-logo"))
        p.reload(); p.wait_for_selector("#app:not([hidden])", timeout=15000)  # the per-tab key opens it again by itself
        self.assertFalse(p.is_visible("#side"))  # remembered on this device
        p.click("#menuBtn"); p.wait_for_timeout(200)  # ≡ in the top bar brings it back
        self.assertTrue(p.is_visible("#side")); self.assertFalse(p.is_visible(".rz2003-bar-logo"))
        self.assertEqual(p.get_attribute("#sideFold", "aria-expanded"), "true")
        m = self.page(390, 844); m.goto(self.srv.url)  # phone: ≡ in the drawer closes it
        self.unlock(m)
        m.click("#menuBtn"); m.wait_for_timeout(400)
        self.assertGreaterEqual(m.locator("#side").bounding_box()["x"], -1)
        m.click("#sideFold"); m.wait_for_timeout(400)
        self.assertLess(m.locator("#side").bounding_box()["x"], -100)
        self.assertEqual(p.errors + m.errors, [])

    def test_sidebar_width_and_no_counts(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertEqual(p.locator("#nav a small").count(), 0)  # no counts in the directory
        w0 = p.locator("#side").bounding_box()["width"]; g = p.locator(".rz2003-grip").bounding_box()
        p.mouse.move(g["x"] + 4, 400); p.mouse.down(); p.mouse.move(g["x"] + 64, 400, steps=5); p.mouse.up()
        w1 = p.locator("#side").bounding_box()["width"]
        self.assertLess(abs(w1 - w0 - 60), 4)
        self.assertLess(abs(p.locator(".rz2003-pane").bounding_box()["x"] - w1), 2)  # the page moves with it
        p.reload(); p.wait_for_selector("#app:not([hidden])", timeout=15000)  # the per-tab key opens it again after a reload
        self.assertLess(abs(p.locator("#side").bounding_box()["width"] - w1), 2)  # remembered
        p.dblclick(".rz2003-grip"); p.wait_for_timeout(100)
        self.assertLess(abs(p.locator("#side").bounding_box()["width"] - w0), 2)
        # the logo scales with the sidebar and is never cut off, down to the narrowest drag width
        g = p.locator(".rz2003-grip").bounding_box()
        p.mouse.move(g["x"] + 4, 400); p.mouse.down(); p.mouse.move(20, 400, steps=5); p.mouse.up()
        for _ in range(2):
            side, logo = p.locator("#side").bounding_box(), p.locator("#side .rz2003-logo").bounding_box()
            self.assertLessEqual(logo["x"] + logo["width"], side["x"] + side["width"] - 8)
            self.assertTrue(p.evaluate("() => { const a = document.querySelector('#side .rz2003-logo'); return a.scrollWidth <= a.clientWidth + 1; }"))
            p.dblclick(".rz2003-grip"); p.wait_for_timeout(100)
        self.assertEqual(p.errors, [])

    def test_fits_the_screen(self):
        for w in (1280, 2560):
            p = self.browser.new_page(viewport={"width": w, "height": 900}); p.goto(self.srv.url)
            self.unlock(p)
            hero = p.locator(".rz2003-hero > div").first.bounding_box(), p.locator(".rz2003-map").bounding_box()
            self.assertLess(abs(hero[0]["y"] - hero[1]["y"]), 80, w)  # map stays beside the title, also on a 13-inch laptop
            main, view = p.locator(".rz2003-main").bounding_box(), p.viewport_size["width"] - p.locator("#side").bounding_box()["width"]
            self.assertGreater(main["width"], view - 2, w)  # no empty band on a wide screen
            self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), w)
            p.close()

    def test_trade_data(self):
        # 贸易数据 sits right above 财报分析; 腾道 / GTT open into the trade platform drawn by the site itself (no embedded page)
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        nav = p.inner_text("#nav")
        self.assertNotIn("贸易数据", nav); p.click("#nav .rz2003-navmore"); p.wait_for_timeout(150); nav = p.inner_text("#nav")
        self.assertTrue(0 < nav.find("其他") < nav.find("贸易数据") < nav.find("财报分析"), nav)
        kids = [t.strip() for t in p.locator('#nav [data-fold="trade"] .kids a').all_text_contents()]
        self.assertEqual(kids, ["腾道", "电池片", "组件", "锂盐", "GTT", "多晶硅", "硅片", "电池片", "组件", "逆变器", "锂盐", "锂电池", "SMM 海关数据", "组件"])
        p.goto(self.srv.url + "#/x"); p.wait_for_timeout(400)
        self.assertEqual(p.locator(".rz2003-segs .seg").count(), 3)
        bars = p.evaluate("[...document.querySelectorAll('.rz2003-segs .seg')].map(a => getComputedStyle(a).borderLeftColor)")
        self.assertEqual(len(set(bars)), 3)  # each source its own colour
        # the platform on the source page: filters, KPIs from the latest complete month, every tab draws
        p.goto(self.srv.url + "#/x/tendata"); p.wait_for_selector("#ti-kpis .kpi", timeout=20000)
        self.assertEqual(p.inner_text("#crumb").replace("\n", ""), "首页/贸易数据/腾道")
        self.assertEqual(p.locator("iframe").count(), 0)
        self.assertIn("2025-05", p.inner_text("#ti-kpis"))  # 2025-06 still misses its big source
        self.assertIn("165.0", p.inner_text("#ti-kpis"))     # 30 + 15 + 120 万美元; the duplicate and the 900 USD/kg row stay out
        self.assertEqual(p.locator("#ti-chips .chip .pd").count(), 0)  # all products: no product chip
        for tab in ["trend", "mix", "country", "price", "co", "who", "flow", "detail", "about"]:
            p.click('#ti-nav .tab[data-t="' + tab + '"]'); p.wait_for_timeout(150)
            self.assertGreater(len(p.inner_text("#ti-panel")), 20, tab)
        p.click('#ti-nav .tab[data-t="co"]'); p.wait_for_timeout(150)
        self.assertIn("JINKO SOLAR", p.inner_text("#ti-panel"))
        p.click('#ti-nav .tab[data-t="trend"]'); p.wait_for_timeout(150)
        with p.expect_download(timeout=30000) as d:
            p.click("#ti-panel .rz2003-xl >> nth=0")
        self.assertTrue(d.value.suggested_filename.endswith("_ryantey2003.xlsx"), d.value.suggested_filename)
        book = read_xlsx(d.value.path())
        self.assertEqual(book["月度"][0][:2], ["月份", "金额（美元）"])
        self.assertIn("筛选条件", book)
        # a product page: the product filter is set, its chip carries the product colour, the panel takes it too
        p.goto(self.srv.url + "#/x/gtt/module"); p.wait_for_selector("#ti-kpis .kpi", timeout=20000)
        self.assertEqual(p.inner_text("#crumb").replace("\n", ""), "首页/贸易数据/GTT/组件")
        self.assertEqual(p.get_attribute('#nav a[href="#/x/gtt/module"]', "aria-current"), "page")
        self.assertEqual(p.locator("#ti-chips .chip .pd").count(), 1)
        self.assertEqual(p.evaluate("getComputedStyle(document.getElementById('ti-panel')).getPropertyValue('--pc').trim()"), "light-dark(#2B78D6,#6AA6F2)")  # 组件 = the first palette colour
        p.click('#ti-nav .tab[data-t="matrix"]'); p.wait_for_timeout(150)
        self.assertIn("荷兰", p.inner_text("#ti-panel"))
        p.goto(self.srv.url + "#/x/tendata/lithium"); p.wait_for_timeout(600)
        self.assertIn("还没有锂盐", p.inner_text("#view"))   # no lithium rows in this source yet
        p.goto(self.srv.url + "#/x/smm/module"); p.wait_for_timeout(400)
        self.assertGreaterEqual(p.locator("#view .rz2003-sc").count(), 2)  # the SMM export series as charts
        self.assertEqual(p.errors, [])

    def test_cost_tree(self):
        # 组件成本拆解: a tree read top to bottom (组件 → its items → 电池片's → 硅片's), repainted in place by the date controls and price sliders
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        txt = lambda sel: " ".join(p.inner_text(sel).split())  # a node's lines as one string
        p.goto(self.srv.url + "#/c/pv"); p.wait_for_timeout(300)
        self.assertNotIn("成本拆解", p.inner_text(".rz2003-tools"))   # part of 组件 now, not a tool to look for (Ryan 2026-12-25)
        p.goto(self.srv.url + "#/n/pv:module"); p.wait_for_timeout(500)
        self.assertEqual(p.locator("#sec-cost #ctTree .ct-nd").count(), 7); self.assertIn("组件成本拆解 TOPCon 210R · 元/W", txt("#ctBox .ct-hd h3"))
        p.goto(self.srv.url + "#/k"); p.wait_for_timeout(900)   # the old address leads to the 成本 part of 组件
        self.assertEqual(p.evaluate("location.hash"), "#/n/pv:module/cost"); self.assertLess(p.locator("#sec-cost").bounding_box()["y"], 300)
        self.assertEqual(p.inner_text("#crumb").replace("\n", ""), "首页/光伏/组件")
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 4)  # the trunk is open: 组件, its items, 电池片's, 硅片's
        root = txt("#ct-n-0-BX")
        self.assertIn("组件", root); self.assertIn("0.3060", root); self.assertIn("6.99%", root)  # vs the day before: 0.306 / 0.286
        self.assertIn("市场价 0.7500", root); self.assertIn("利润 +0.4440", root)
        self.assertEqual(p.locator('#ctTree .ct-lv[data-of="BX"] .ct-nd').count(), 2)  # 电池片 (bought at its price) + 人工
        cell = txt("#ct-n-1-BA")
        self.assertIn("电池片", cell); self.assertIn("98%", cell); self.assertIn("市场价 0.3000", cell); self.assertIn("成本 0.1010", cell)
        self.assertIn("up", p.get_attribute("#ct-n-1-BA", "class"))  # 0.28 → 0.30: tinted red
        tops = p.evaluate("['ct-n-0-BX','ct-n-1-BA','ct-n-2-AK','ct-n-3-S'].map(i => document.getElementById(i).getBoundingClientRect().top)")
        self.assertEqual(tops, sorted(tops)); self.assertGreater(tops[1] - tops[0], 60)  # top to bottom
        mids = p.evaluate("['ct-n-0-BX','ct-n-1-BA','ct-n-2-AK','ct-n-3-S'].map(i => { const r = document.getElementById(i).getBoundingClientRect(); return r.left + r.width / 2; })")
        self.assertLess(max(mids) - min(mids), 1.5)  # one straight trunk
        self.assertNotIn("不变", p.inner_text("#ctTree")); self.assertNotIn("持平", p.inner_text("#ctTree"))  # an unchanged item carries no mark
        # every item hangs from its parent by a branch; the bigger share gets the thicker one
        self.assertEqual(p.locator("#ctLinks path.br").count(), 6)
        w = p.evaluate("['ct-p-1-BA','ct-p-1-P'].map(i => parseFloat(document.getElementById(i).style.strokeWidth))")
        self.assertGreater(w[0], w[1] * 2)
        self.assertIn("up", p.get_attribute("#ct-p-1-BA", "class") or "")
        # a sub-stage opens one more row; an item shows its formula and the SMM price behind it
        p.click("#ct-n-3-S"); p.wait_for_timeout(1000)
        self.assertEqual(p.locator('#ctTree .ct-lv[data-of="S"] .ct-nd').count(), 2)
        self.assertEqual(p.get_attribute("#ct-n-3-S", "aria-expanded"), "true")
        self.assertEqual(p.locator("#ctLinks path.br").count(), 8)
        p.click("#ct-n-4-E"); p.wait_for_timeout(400)
        det = p.inner_text('[data-ryantey2003="cost-detail"]')
        self.assertIn("硅料价格 × 硅料单耗 × 硅料系数", det)
        self.assertIn("= 40 × 0.02 × 0.08 = 0.0640", det)
        self.assertIn("驱动价格 · N型多晶硅价格指数", p.inner_text("#ctCharts"))
        # 联动测算 (Ryan 2026-12-23: 拉动原料，最终要联动到组件成本): poly +25% (40 → 50) adds 0.016 to 硅料 and, by default, to every stage above it
        self.assertEqual(p.locator("[data-ctwhat]").count(), 4)
        self.assertTrue(p.is_checked("[data-ctpass]"))
        p.fill('[data-ctwhat="SMM-PV-PS-004"]', "25"); p.wait_for_timeout(500)
        self.assertIn("▲ 0.0160", txt("#ct-n-4-E"))
        self.assertIn("成本 0.0920 ▲ 0.0160 市场价 0.1110 ▲ 0.0160", txt("#ct-n-2-AK"))
        self.assertIn("成本 0.1170 ▲ 0.0160 市场价 0.3160 ▲ 0.0160", txt("#ct-n-1-BA"))
        root = txt("#ct-n-0-BX")
        self.assertIn("成本 0.3220 ▲ 0.0160", root)
        self.assertIn("市场价 0.7500 利润 +0.4280 ▼ 0.0160", root)  # nobody buys 组件 further down: its price stays, its profit shrinks
        res = txt("#ctRes")
        self.assertIn("组件成本 0.3220 元/W ▲ 0.0160（+5.23%）", res); self.assertIn("利润 +0.4440 → +0.4280", res)
        for k in ("4-E", "3-S", "2-AK", "1-BA"):  # the whole way up the tree is red
            self.assertIn("up", p.get_attribute("#ct-p-" + k, "class").split(), k)
        self.assertNotIn("up", p.get_attribute("#ct-p-1-P", "class").split())
        self.assertIn("测算比当天", p.inner_text("#ctLeg"))
        # rises are red, falls green (Ryan: 涨价、跌价用颜色标注): the moved price, its slider, the node; 硅片's own price follows its cost
        self.assertGreater(p.locator("#ct-n-4-E .rz2003-chg.up").count(), 0)
        self.assertEqual(p.get_attribute("#ct-so-SMM-PV-PS-004", "class"), "up")
        self.assertIn("up", p.get_attribute("#ct-sv-SMM-PV-PS-004", "class"))
        self.assertIn("40 → 50", p.inner_text('[data-ryantey2003="cost-sim"]'))
        self.assertIn("0.95 → 1.11", txt("#ct-sv-SMM-PV-WF-003")); self.assertEqual(p.inner_text("#ct-so-SMM-PV-WF-003"), "跟成本")
        # a price the reader moves is taken as moved: what is above it no longer follows the cost below
        p.fill('[data-ctwhat="SMM-PV-CL-003"]', "-10"); p.wait_for_timeout(300)
        self.assertIn("成本 0.2760 ▼ 0.0300", txt("#ct-n-0-BX")); self.assertIn("电池片按你定的价算", txt("#ctRes"))
        p.fill('[data-ctwhat="SMM-PV-CL-003"]', "0"); p.wait_for_timeout(300)
        # market prices held: the change ends at 硅片, and the page says so
        p.uncheck("[data-ctpass]"); p.wait_for_timeout(500)
        self.assertIn("成本 0.0920 ▲ 0.0160 市场价 0.0950 利润 +0.0030 ▼ 0.0160", txt("#ct-n-2-AK"))
        self.assertNotIn("▲", txt("#ct-n-0-BX")); self.assertNotIn("▲", txt("#ct-n-1-BA"))
        self.assertIn("硅片按市场价卖，变化停在这里", txt("#ctRes"))
        p.check("[data-ctpass]"); p.wait_for_timeout(300)
        self.assertIn("成本 0.3220 ▲ 0.0160", txt("#ct-n-0-BX"))
        p.click("[data-ctreset]"); p.wait_for_timeout(400)
        self.assertNotIn("▲ 0.0160", txt("#ct-n-2-AK"))
        self.assertEqual(p.input_value('[data-ctwhat="SMM-PV-PS-004"]'), "0")
        # dates: the slider, a picked day (a day without data lands on the last one before it), 最新, and 回放
        p.fill("#ctScrub", "1"); p.wait_for_timeout(400)
        self.assertIn("0.2860", txt("#ct-n-0-BX"))
        self.assertEqual(p.input_value("#ctDay"), "2026-12-16")
        p.fill("#ctDay", "2026-12-15"); p.wait_for_timeout(400)
        self.assertIn("0.2760", txt("#ct-n-0-BX"))
        self.assertEqual(p.input_value("#ctScrub"), "0")
        p.fill("#ctDay", "2026-12-20"); p.wait_for_timeout(400)  # a Sunday after the data ends
        self.assertEqual(p.input_value("#ctDay"), "2026-12-17")
        p.fill("#ctScrub", "0"); p.click("[data-ctlast]"); p.wait_for_timeout(300)
        self.assertEqual(p.input_value("#ctDay"), "2026-12-17")
        p.fill("#ctScrub", "0"); p.click("#ctPlay"); p.wait_for_timeout(900)
        self.assertEqual(p.input_value("#ctDay"), "2026-12-17")
        self.assertEqual(p.get_attribute("#ctPlay", "aria-pressed"), "false")
        # a trunk node closes when clicked again while selected, and opens again
        p.click("#ct-n-1-BA"); p.wait_for_timeout(300)
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 5)
        self.assertIn("电池片总成本", p.inner_text('[data-ryantey2003="cost-detail"] h3'))
        self.assertIn("电池片市场价", p.inner_text("#ctCharts"))
        p.click("#ct-n-1-BA"); p.wait_for_timeout(300)
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 2)
        p.click("#ct-n-1-BA"); p.wait_for_timeout(1000)
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 5)
        p.click("#ctTab summary"); p.wait_for_timeout(300)
        self.assertIn("硅料成本", p.inner_text("#ctTabBody"))
        with p.expect_download(timeout=30000) as d:
            p.click("#ctBox .ct-hd .rz2003-xl")
        book = read_xlsx(d.value.path())
        self.assertEqual(book["成本树"][1][1], "组件总成本")
        self.assertAlmostEqual(book["成本树"][1][2], 0.306)
        self.assertIn("公式", book)
        self.assertEqual(p.errors, [])

    def test_cost_tree_on_each_page(self):
        """ryantey2003 · 硅片, 电池片 and 组件 each show the tree of their own product: 电池片's starts at 电池片 and has nothing of 组件 in it"""
        p = self.page(); p.goto(self.srv.url); self.unlock(p)
        txt = lambda sel: " ".join(p.inner_text(sel).split())
        for old, new in (("#/k/210r/wafer", "#/n/pv:wafer/cost"), ("#/k/183/cell", "#/n/pv:cell/cost/183"), ("#/k/hjt210", "#/n/pv:module/cost/hjt210"), ("#/k/ess-314-ex/cell", "#/n/ess:cell/cost/ess-314-ex"), ("#/k/ess-314/cabin", "#/n/ess:system/cost"), ("#/k/none", "#/n/pv:module/cost")):
            p.goto(self.srv.url + old); p.wait_for_timeout(400); self.assertEqual(p.evaluate("location.hash"), new)
        p.goto(self.srv.url + "#/n/pv:cell"); p.wait_for_timeout(500)
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 3); self.assertIn("电池片", txt("#ct-n-0-BB")); self.assertIn("成本 0.1010 市场价 0.3000 ▲ 7.14% 利润 +0.1990", txt("#ct-n-0-BB"))
        self.assertIn("电池片成本 0.1010 元/W", txt("#ctRes")); self.assertNotIn("组件", txt("#ctTree")); self.assertNotIn("组件环节", txt(".ct-sim"))
        p.fill('[data-ctwhat="SMM-PV-PS-004"]', "25"); p.wait_for_timeout(300)
        self.assertIn("成本 0.1170 ▲ 0.0160 市场价 0.3000 利润 +0.1830 ▼ 0.0160", txt("#ct-n-0-BB"))   # its own market price stays: here nobody buys it further down
        self.assertEqual(p.get_attribute("#sec-cost a.rz2003-lib", "href"), "https://ryanzy21.github.io/ryanzzy-cost/#/p/cell/topcon-210r")
        with p.expect_download(timeout=30000) as d:
            p.click("#ctBox .ct-hd .rz2003-xl")
        book = read_xlsx(d.value.path()); self.assertIn("电池片成本拆解", d.value.suggested_filename); self.assertEqual(book["成本树"][1][1], "电池片总成本")
        self.assertNotIn("组件总成本", json.dumps(book, ensure_ascii=False)); self.assertIn("硅料成本", json.dumps(book, ensure_ascii=False))
        # another model: the same page, day and assumption; the address and the cost library's link follow, nothing above is drawn again
        p.evaluate("document.querySelector('#view h1').dataset.kept = '1'"); p.locator('[data-ctmodel="183"]').scroll_into_view_if_needed(); y = p.evaluate("scrollY")
        p.click('[data-ctmodel="183"]'); p.wait_for_timeout(400)
        self.assertEqual(p.evaluate("location.hash"), "#/n/pv:cell/cost/183"); self.assertEqual(p.evaluate("document.querySelector('#view h1').dataset.kept"), "1"); self.assertEqual(p.evaluate("scrollY"), y)
        self.assertEqual(p.input_value('[data-ctwhat="SMM-PV-PS-004"]'), "25"); self.assertEqual(p.get_attribute("#sec-cost a.rz2003-lib", "href"), "https://ryanzy21.github.io/ryanzzy-cost/#/p/cell/topcon-183")
        p.click('[data-ctmodel="210r"]'); p.wait_for_timeout(300); self.assertEqual(p.evaluate("location.hash"), "#/n/pv:cell/cost")
        # another 环节 starts from today's prices again
        p.goto(self.srv.url + "#/n/pv:wafer"); p.wait_for_timeout(500)
        self.assertEqual(p.input_value('[data-ctwhat="SMM-PV-PS-004"]'), "0"); self.assertIn("硅片成本", txt("#ctRes")); self.assertEqual(p.locator("[data-ctpass]").count(), 0)
        self.assertNotIn("BC 210R", p.locator('[aria-label="型号"] button').all_inner_texts())   # BC and HJT have no wafer stage of their own
        p.goto(self.srv.url + "#/n/ess:cell/" + urllib.parse.quote("钠离子电池")); p.wait_for_timeout(300); self.assertEqual(p.locator("#ctBox").count(), 0)
        self.assertEqual(p.errors, [])

    def test_cost_tree_older_days(self):
        # a day on which SMM had no price for one item (银浆 before 2025-12): the item keeps the day's recorded cost and a raw material still reaches 组件
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        txt = lambda sel: " ".join(p.inner_text(sel).split())
        p.goto(self.srv.url + "#/k/183"); p.wait_for_timeout(500)
        p.fill("#ctDay", "2026-12-15"); p.wait_for_timeout(300)
        self.assertIn("成本 0.1460", txt("#ct-n-1-BA")); self.assertIn("当天没有价格", txt("#ct-sv-SMM-PV-SP-005"))
        p.fill('[data-ctwhat="SMM-PV-PS-004"]', "25"); p.wait_for_timeout(300)          # 0.056 × 25% = 0.014
        self.assertIn("成本 0.1600 ▲ 0.0140", txt("#ct-n-1-BA")); self.assertIn("成本 0.2900 ▲ 0.0140", txt("#ct-n-0-BX"))
        self.assertIn("0.0500", txt("#ct-n-2-BS")); self.assertNotIn("▲", txt("#ct-n-2-BS"))
        self.assertIn("组件成本 0.2900 元/W ▲ 0.0140", txt("#ctRes"))
        # that day's 银浆 does not follow from today's formula (9000 × 0.000005): said with or without a moved price
        p.click("#ct-n-2-BS"); p.wait_for_timeout(200)
        self.assertIn("当时的单耗", txt("#ctF"))
        # a price that only this model has does not put another model into 测算
        p.click("[data-ctreset]"); p.click("[data-ctlast]"); p.fill('[data-ctwhat="SMM-PV-SP-005"]', "20"); p.wait_for_timeout(200)
        self.assertIn("▲ 0.0100", txt("#ct-n-0-BX")); self.assertIn("测算比当天", txt("#ctLeg"))
        p.click('[aria-label="型号"] button:has-text("TOPCon 210R")'); p.wait_for_timeout(500)
        self.assertIn("较前一日", txt("#ctLeg")); self.assertFalse(p.is_visible("[data-ctreset]"))
        self.assertEqual(p.errors, [])

    def test_cost_tree_bc_and_storage(self):
        # BC (structure sheet: the cell stage is made in house, opens by default, has no market price) and storage (元/Wh,
        # its own page under 储能产业链; a dearer lithium carbonate raises the cell because the residuals stay put)
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        txt = lambda sel: " ".join(p.inner_text(sel).split())
        p.goto(self.srv.url + "#/k/bc210r/module"); p.wait_for_timeout(600)
        self.assertEqual(p.inner_text("#crumb").replace("\n", ""), "首页/光伏/组件")
        self.assertEqual(p.locator('[aria-label="型号"] button').all_inner_texts(), ["TOPCon 210R", "TOPCon 183", "BC 210R", "HJT 210"])  # storage is not a PV model
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 3)  # 组件, its items with 电池片 open, 电池片's items
        root = txt("#ct-n-0-M36")
        self.assertIn("0.2895", root); self.assertIn("市场价 0.7700", root); self.assertIn("利润 +0.4805", root)
        cell = txt("#ct-n-1-M20")
        self.assertIn("电池片", cell); self.assertIn("成本", cell); self.assertNotIn("市场价", cell)  # SMM has no BC cell price
        self.assertEqual(p.get_attribute("#ct-n-1-M20", "aria-expanded"), "true")
        self.assertEqual(p.locator('#ctTree .ct-lv[data-of="M20"] .ct-nd').count(), 3)  # 硅片, 化学试剂, 主栅银
        self.assertEqual(p.locator("[data-ctpass]").count(), 0)  # made in house: a dearer wafer is in 组件's cost at once, nothing to pass on
        p.fill('[data-ctwhat="SMM-PV-WF-003"]', "10"); p.wait_for_timeout(300)
        self.assertIn("▲ 0.0096", txt("#ct-n-0-M36")); p.click("[data-ctreset]")
        p.click("#ct-n-1-M20"); p.wait_for_timeout(300); p.click("#ct-n-1-M20"); p.wait_for_timeout(300)  # select, then close
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 2)
        p.goto(self.srv.url + "#/n/ess:cell"); p.wait_for_timeout(400)
        self.assertIn("储能电芯成本拆解 储能 314Ah · 含税 · 元/Wh", txt("#ctBox .ct-hd h3")); self.assertIn("电芯成本 0.3100 元/Wh", txt("#ctRes"))
        p.goto(self.srv.url + "#/k/ess-314"); p.wait_for_timeout(600)
        self.assertEqual(p.inner_text("#crumb").replace("\n", ""), "首页/储能/储能系统")
        self.assertEqual(p.locator('[aria-label="型号"]').count(), 0)
        self.assertEqual([(e.inner_text(), e.get_attribute("aria-pressed")) for e in p.locator('[aria-label="口径"] button').all()], [("含税", "true"), ("不含税", None)])
        self.assertIn("储能系统成本拆解 储能 314Ah · 含税 · 元/Wh", txt("#ctBox .ct-hd h3"))
        root = txt("#ct-n-0-SYS")
        self.assertIn("0.5000", root); self.assertIn("储能系统成本 0.5000 元/Wh", txt("#ctRes"))  # 0.45 cabin + 0.1 元/W PCS over 2 hours
        self.assertEqual(p.locator("#ctTree .ct-lv").count(), 4)  # system → cabin, PCS → cell, the rest → the cell's items
        self.assertIn("市场价 0.3500", txt("#ct-n-2-CELP")); self.assertIn("成本 0.3100", txt("#ct-n-2-CELP"))
        p.click("#ct-n-3-CAT"); p.wait_for_timeout(900)
        self.assertEqual(p.locator('#ctTree .ct-lv[data-of="CAT"] .ct-nd').count(), 2)  # 锂（碳酸锂）, 磷酸铁及加工
        self.assertIn("0.0485", txt("#ct-n-4-LIX"))              # 90,000 元/t × 0.245 × 2,200 t/GWh
        p.fill('[data-ctwhat="SMM-Li-LC-001"]', "10"); p.wait_for_timeout(500)
        self.assertIn("▲ 0.0049", txt("#ct-n-3-CAT"))
        self.assertIn("成本 0.3149 ▲ 0.0049 市场价 0.3549 ▲ 0.0049 利润 +0.0400", txt("#ct-n-2-CELP"))  # the cell's cost, then its price …
        self.assertIn("市场价 0.4549 ▲ 0.0049", txt("#ct-n-1-DCP"))    # … the cabin's …
        self.assertIn("0.5049 ▲ 0.0049", txt("#ct-n-0-SYS"))           # … and the system
        p.uncheck("[data-ctpass]"); p.wait_for_timeout(500)
        self.assertNotIn("▲", txt("#ct-n-0-SYS"))
        p.check("[data-ctpass]"); p.wait_for_timeout(300)
        with p.expect_download(timeout=30000) as d:
            p.click("#ctBox .ct-hd .rz2003-xl")
        book = read_xlsx(d.value.path())
        self.assertEqual(book["成本树"][0][2], "元/Wh")
        # 不含税: the same tree, day and assumption, every figure / 1.13; the sliders keep SMM's own quotes
        p.click('[aria-label="口径"] button >> text="不含税"'); p.wait_for_timeout(700)
        self.assertTrue(p.url.endswith("#/n/ess:system/cost/ess-314-ex")); self.assertIn("储能 314Ah · 不含税 · 元/Wh", txt("#ctBox .ct-hd h3"))
        self.assertIn("现在是不含税", p.inner_text(".ct-top"))
        self.assertEqual(p.inner_text("#crumb").replace("\n", ""), "首页/储能/储能系统")
        self.assertIn("成本 0.2786 ▲ 0.0043 市场价 0.3140 ▲ 0.0043 利润 +0.0354", txt("#ct-n-2-CELP"))   # (0.31 + 0.004851) / 1.13, (0.35 + 0.004851) / 1.13
        self.assertIn("储能系统成本 0.4468 元/Wh", txt("#ctRes"))
        p.click("[data-ctreset]"); p.wait_for_timeout(300)
        self.assertIn("储能系统成本 0.4425 元/Wh", txt("#ctRes")); self.assertIn("0.35 元", txt('[id="ct-sv-SMM-LB-ES-005"]'))
        p.click("#ct-n-3-SEP"); p.wait_for_timeout(300)
        self.assertIn("÷ 增值税 1.13", txt("#ctF"))
        with p.expect_download(timeout=30000) as d:
            p.click("#ctBox .ct-hd .rz2003-xl")
        self.assertIn("不含税", d.value.suggested_filename)
        self.assertAlmostEqual(read_xlsx(d.value.path())["成本树"][1][2], 0.5 / 1.13)
        self.assertEqual(p.errors, [])

    def test_cost_tree_before_tax_versions(self):
        # chain data from before the two versions: one storage tree, no switch
        old = json.loads(json.dumps(CD)); old["cost"]["models"].pop(); old["cost"]["models"][-1].pop("tax"); iv = os.urandom(12)
        box = json.dumps({"generator": RT2003 + "-research-site", "v": 1, "kid": "testkid00001", "iv": b64(iv),
                          "ct": b64(AESGCM(self.raw).encrypt(iv, gzip.compress(json.dumps(old, ensure_ascii=False).encode()), None))})
        p = self.page(); p.route("**/page_chain-data_*", lambda r: r.fulfill(body=box, content_type="application/json")); p.goto(self.srv.url); self.unlock(p)
        p.goto(self.srv.url + "#/k/ess-314"); p.wait_for_timeout(600)
        self.assertEqual(p.locator('[aria-label="口径"]').count(), 0); self.assertIn("储能 314Ah · 元/Wh", p.inner_text("#ctBox .ct-hd h3"))
        self.assertNotIn("含税", p.inner_text(".ct-top > p")); self.assertEqual(p.errors, [])

    def test_cost_tree_layout(self):
        # small items of a kind share a node; the tree fits the page (no scroll box of its own), with the sliders beside it on a laptop
        # and below it on a phone, where the tree becomes one column
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        txt = lambda sel: " ".join(p.inner_text(sel).split())
        p.set_viewport_size({"width": 1440, "height": 900})
        p.goto(self.srv.url + "#/k/hjt210"); p.wait_for_timeout(600)
        names = lambda: p.locator('#ctTree .ct-lv[data-of="M36"] .ct-nd.leaf .n').all_inner_texts()
        self.assertEqual(sorted(names()), sorted(["玻璃", "铝边框", "制造及三费"]))  # 背板 is zero and left out
        self.assertIn("0.1130", txt("#ct-n-1-G4_M36"))  # 0.063 + 0.05
        self.assertIn("0.0580", txt("#ct-n-1-G5_M36"))  # 0.008 + 0.025 + 0.012 + 0.013
        p.hover("#ct-n-1-G5_M36"); p.wait_for_timeout(500)
        tip = p.inner_text(".ct-tip")
        for w in ("人工", "折旧", "其他", "三费"):
            self.assertIn(w, tip)
        p.click("#ct-n-1-G5_M36"); p.wait_for_timeout(300)
        self.assertIn("制造及三费", p.inner_text('[data-ryantey2003="cost-detail"] h3'))
        p.click("[data-ctall]"); p.wait_for_timeout(900)
        self.assertEqual(sorted(names()), sorted(["正面玻璃", "背面玻璃", "铝边框", "人工", "折旧", "其他", "组件三费"]))
        self.assertEqual(p.inner_text("[data-ctall]"), "合并小项")
        p.click("[data-ctall]"); p.wait_for_timeout(900)
        self.assertEqual(len(names()), 3)
        # the merged nodes are for the page: the workbook keeps the model's own items
        # 明细表 lists every item of 组件, 电池片 included: the shares add up to 100%
        p.click("#ctTab summary"); p.wait_for_timeout(200)
        rows = p.evaluate("[...document.querySelectorAll('#ctTabBody tbody tr')].map(r => [r.className, ...[...r.cells].map(c => c.innerText.trim())])")
        part = rows[1:[k for k, r in enumerate(rows) if r[0] == "g"][1]]
        self.assertIn("电池片制造成本", [r[1] for r in part]); self.assertAlmostEqual(sum(float(r[3].rstrip("%")) for r in part), 100, delta=.5)
        p.click("#ctTab summary")
        with p.expect_download(timeout=30000) as d:
            p.click("#ctBox .ct-hd .rz2003-xl")
        book = read_xlsx(d.value.path())
        self.assertNotIn("制造及三费", json.dumps(book, ensure_ascii=False))
        self.assertAlmostEqual(book["成本树"][1][2], 0.384543)
        fits = """() => { const t = document.getElementById('ctTree'), r = t.getBoundingClientRect(), cut = [...t.querySelectorAll('.ct-nd')].filter(e => { const q = e.getBoundingClientRect(); return q.left < r.left - 1 || q.right > r.right + 1; }).length;
            return {cut, page: document.documentElement.scrollWidth - document.documentElement.clientWidth, scroll: getComputedStyle(t).overflowX}; }"""
        for w, h in ((1920, 947), (1440, 900), (1280, 720), (1024, 768), (390, 844)):
            p.set_viewport_size({"width": w, "height": h}); p.wait_for_timeout(350)
            for hash_ in ("#/k/hjt210", "#/k/ess-314", "#/k/ess-314-ex"):
                p.goto(self.srv.url + hash_); p.wait_for_timeout(400)
                f = p.evaluate(fits)
                self.assertEqual((f["cut"], f["scroll"]), (0, "visible"), (w, hash_)); self.assertLessEqual(f["page"], 0, (w, hash_))
            box = lambda sel: p.locator(sel).bounding_box()
            tree, sim = box("#ctTree"), box(".ct-sim")
            if w >= 1280:
                self.assertLess(sim["x"] + sim["width"], tree["x"] + 1); self.assertLess(abs(sim["y"] - tree["y"]), 4)
                # Ryan 2026-12-25 「你这个左边空太多了」: both columns end together, and the charts start under them at the left edge
                det, cht = box("#ctDetail"), box("#ctCharts"); self.assertLess(abs(sim["y"] + sim["height"] - det["y"] - det["height"]), 90, w)
                self.assertLess(abs(cht["x"] - sim["x"]), 2); self.assertGreater(cht["width"], sim["width"] + tree["width"]); self.assertLess(cht["y"] - det["y"] - det["height"], 40)
            else:
                self.assertGreater(sim["y"], tree["y"] + tree["height"])
        self.assertEqual(p.locator("#ctLinks").is_visible(), False)  # the phone's column draws no bands
        # the bands follow the tree when only the sidebar changes: the trunk band still starts under 组件's middle
        p.set_viewport_size({"width": 1440, "height": 900}); p.goto(self.srv.url + "#/k/hjt210"); p.wait_for_timeout(600)
        off = """() => { const n = document.getElementById('ct-n-0-M36').getBoundingClientRect(), b = document.getElementById('ct-p-1-M20').getBoundingClientRect(); return Math.abs(n.left + n.width / 2 - b.left - b.width / 2); }"""
        self.assertLess(p.evaluate(off), 2)
        wide = p.locator("#ctTree").bounding_box()["width"]
        p.click("#sideFold"); p.wait_for_timeout(700)
        self.assertGreater(p.locator("#ctTree").bounding_box()["width"], wide + 50); self.assertLess(p.evaluate(off), 2)
        # a reopened row's bands end on its items; the keyboard focus stays on the card that was closed and opened
        p.focus("#ct-n-1-M20"); p.keyboard.press("Enter"); p.wait_for_timeout(200); p.keyboard.press("Enter"); p.wait_for_timeout(300)
        self.assertEqual(p.locator('#ctTree .ct-lv[data-of="M20"]').count(), 0); self.assertEqual(p.evaluate("document.activeElement.id"), "ct-n-1-M20")
        p.keyboard.press("Enter"); p.wait_for_timeout(1100)
        gap = p.evaluate("""() => Math.max(...[...document.querySelectorAll('#ctTree .ct-lv[data-of="M20"] .ct-nd')].map(e => { const b = document.getElementById('ct-p-' + e.id.slice(5)), q = b.getPointAtLength(b.getTotalLength()), t = document.getElementById('ctTree').getBoundingClientRect().top; return Math.abs(q.y + t - e.getBoundingClientRect().top); }))""")
        self.assertLess(gap, 1.5)
        # the sliders stay under the pointer while the result above them changes
        for hash_ in ("#/k/210r", "#/k/ess-314", "#/k/183"):
            p.goto(self.srv.url + hash_); p.wait_for_timeout(500)
            moved = p.evaluate("""() => [...document.querySelectorAll('[data-ctwhat]')].map(e => { const y = () => e.getBoundingClientRect().top + scrollY, a = y(); let m = 0;
                for (const v of [1, 30, -30, 0]) { e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); m = Math.max(m, Math.abs(y() - a)); } return m; })""")
            self.assertLess(max(moved), 1, hash_)
        # a tooltip that was only brushed never opens
        box = p.locator("#ct-n-1-P").bounding_box(); p.mouse.move(box["x"] + 20, box["y"] + 20); p.wait_for_timeout(60); p.mouse.move(4, 4); p.wait_for_timeout(500)
        self.assertFalse(p.is_visible(".ct-tip"))
        self.assertEqual(p.errors, [])

    def test_excel_export(self):
        # every page with data downloads a real .xlsx: numbers stay numbers, dates stay dates, the file carries the watermark
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        def grab(sel):
            with p.expect_download(timeout=30000) as d:
                p.click(sel)
            self.assertTrue(d.value.suggested_filename.endswith("_ryantey2003.xlsx"), d.value.suggested_filename)
            return read_xlsx(d.value.path())
        p.goto(self.srv.url + "#/n/pv:aux"); p.wait_for_timeout(500)
        book = grab(".rz2003-head .rz2003-xlb")
        self.assertIn("ryantey2003", book["_core"])
        self.assertEqual(book["价格"][0][:4], ["细分产业", "价格", "规格", "最新"])
        glass = next(r for r in book["价格"][1:] if r[1] == "3.2mm 镀膜玻璃")
        self.assertEqual(glass[3], 17)  # a number, not text
        self.assertEqual(book["价格历史"][0][0], "日期")
        self.assertTrue(isinstance(book["价格历史"][1][0], float))  # dates are Excel dates
        self.assertIn("说明", book)
        p.goto(self.srv.url + "#/n/pv:aux/" + "光伏玻璃"); p.wait_for_timeout(500)
        sub = grab(".rz2003-head .rz2003-xlb")
        self.assertTrue(all(r[0] == "光伏玻璃" for r in sub["价格"][1:]))
        p.click("#sec-price .rz2003-pt tbody tr >> nth=0"); p.wait_for_timeout(300)
        zoom = grab("#zoom .rz2003-xlb")
        first = [k for k in zoom if not k.startswith("_") and k != "说明"][0]
        self.assertEqual(zoom[first][0][0], "期间")
        self.assertTrue(zoom[first][0][1].startswith("数值"))
        self.assertEqual(len(zoom[first]), 4)  # header + the three periods the dialog lists
        p.keyboard.press("Escape")
        p.goto(self.srv.url + "#/f"); p.wait_for_timeout(500)
        fin = grab(".rz2003-head .rz2003-xlb")
        self.assertEqual(sorted(k for k in fin if k.endswith("公司")), ["储能公司", "光伏公司"])
        self.assertIn("999001", [r[1] for r in fin["光伏公司"]])  # codes stay text, leading zeros and all
        table = grab(".rz2003-xbar .rz2003-xl >> nth=0")  # any plain table: what it shows
        name = [k for k in table if not k.startswith("_") and k != "说明"][0]
        self.assertEqual(table[name][0][0], "环节")
        p.goto(self.srv.url + "#/f/c/999001"); p.wait_for_timeout(500)
        self.assertEqual(p.locator(".rz2003-xbar").count(), 0)  # the header button already exports this table, every period
        co = grab(".rz2003-head .rz2003-xlb")
        self.assertEqual(co["测试组件A"][0][0], "项目")
        self.assertEqual(p.errors, [])

    def test_financial_statements(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        nav = p.inner_text("#nav")
        self.assertNotIn("财报分析", nav); p.click("#nav .rz2003-navmore"); p.wait_for_timeout(150)
        p.click('#nav a[href="#/f"]'); p.wait_for_timeout(500)
        view = p.inner_text("#view")
        self.assertIn("1 / 3", view)  # loss-making companies in 2025
        self.assertEqual(p.locator(".rz2003-fbar").count(), 3)  # PV: two segments; storage: one
        self.assertEqual([t.split()[0] for t in p.locator(".rz2003-fch").all_inner_texts()], ["光伏", "储能"])
        self.assertEqual(p.evaluate("getComputedStyle(document.querySelector('.rz2003-fbar i.neg')).backgroundColor"), "rgb(168, 48, 44)")  # losses stay red under the blue design
        self.assertIn("储能", p.text_content('#nav .rz2003-fold[data-fold="fin"] .rz2003-navlab >> nth=1'))
        self.assertIn("测试财报来源", view)
        p.click('.rz2003-tw a[href="#/f/%E7%BB%84%E4%BB%B6%2F%E4%B8%80%E4%BD%93%E5%8C%96"]'); p.wait_for_timeout(500)
        self.assertIn("测试组件A", p.inner_text(".rz2003-tw"))
        self.assertIn("-42.5", p.inner_text(".rz2003-tw"))
        p.click('.rz2003-tw a[href="#/f/c/999001"]'); p.wait_for_timeout(500)
        self.assertEqual(p.locator(".rz2003-fchart svg").count(), 2)
        table = p.inner_text(".rz2003-tw")
        self.assertIn("营业收入", table)
        self.assertIn("420", table)
        self.assertIn("资产负债率", table)
        self.assertEqual(p.inner_text("#crumb").replace("\n", ""), "首页/财报分析/组件/一体化/测试组件A")
        p.goto(self.srv.url + "#/n/pv:module"); p.wait_for_timeout(400)
        self.assertIn("组件/一体化 1 家", p.inner_text("#sec-more .rz2003-tools"))
        # a PV company with a storage business shows under the storage segment too
        p.goto(self.srv.url + "#/f/" + "%E7%94%B5%E8%8A%AF"); p.wait_for_timeout(400)
        seg = p.inner_text(".rz2003-tw")
        self.assertIn("测试电芯C", seg); self.assertIn("测试逆变器B", seg); self.assertIn("主列逆变器", seg)
        p.goto(self.srv.url + "#/c/ess"); p.wait_for_timeout(400)
        self.assertEqual(p.locator('.rz2003-tools a[href="#/f"]').count(), 1)
        self.assertEqual(p.errors, [])

    def test_lock_screen_controls(self):
        p = self.page(); p.goto(self.srv.url)
        p.fill("#pw", "abc")
        p.click("#pwToggle")
        self.assertEqual(p.get_attribute("#pw", "type"), "text")
        self.assertEqual(p.get_attribute("#pwToggle", "aria-pressed"), "true")
        p.click("#pwToggle")
        self.assertEqual(p.get_attribute("#pw", "type"), "password")
        self.assertFalse(p.is_visible("#capsMsg"))
        self.unlock(p)
        self.assertEqual(p.get_attribute("#pw", "type"), "password")
        self.assertEqual(p.errors, [])

    def test_map_click_and_region_pages(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.click('.rz2003-mapbox path[data-i="IND"]'); p.wait_for_timeout(400)
        self.assertEqual(p.evaluate("location.hash"), "#/g/IND")
        self.assertIn("TOPCon 组件 FOB", p.inner_text("#view"))
        p.goto(self.srv.url + "#/g/VNM"); p.wait_for_timeout(400)
        self.assertIn("TOPCon 组件 FOB", p.inner_text("#view"))  # reached through 东南亚
        p.goto(self.srv.url + "#/g"); p.wait_for_timeout(400)
        view = p.inner_text("#view")
        self.assertIn("东南亚", view)
        self.assertIn("印度", view)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/g")
        self.assertEqual(p.errors, [])

    def test_mobile_menu(self):
        p = self.page(390, 844); p.goto(self.srv.url)
        self.unlock(p)
        self.assertLess(p.locator("#side").bounding_box()["x"], -100)
        p.click("#menuBtn"); p.wait_for_timeout(400)
        self.assertGreaterEqual(p.locator("#side").bounding_box()["x"], -1)
        p.click('#nav a[href="#/c/ess"]'); p.wait_for_timeout(500)
        self.assertEqual(p.inner_text("#view h1").strip(), "储能")
        self.assertLess(p.locator("#side").bounding_box()["x"], -100)
        self.assertEqual(p.errors, [])

    def test_works_without_map_file(self):
        p = self.page(); p.goto(self.srv_nomap.url)
        self.unlock(p)
        self.assertTrue(p.is_visible("#app"))
        self.assertIn("地图文件没读到", p.inner_text("#view"))
        p.goto(self.srv_nomap.url + "#/p/storage-teardown"); p.wait_for_timeout(600)
        self.assertIn("还没加密上传", p.inner_text("#view"))
        p.goto(self.srv_nomap.url + "#/g/中国"); p.wait_for_timeout(400)
        self.assertIn("碳酸锂价格周评", p.inner_text("#view"))

    def test_notice_when_no_data_yet(self):
        p = self.page(); p.goto(self.srv_empty.url); p.wait_for_timeout(800)
        self.assertIn("资料还没上传", p.inner_text("#lockMsg"))


if __name__ == "__main__":
    unittest.main()
