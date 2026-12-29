"""独立静态页面片段，工作台无需执行脚本。"""
from html import escape
from swing import NAMES

HOT = {1: "热", 0: "未热", -1: "未知"}
SEAT = {"buy": "见机构买榜", "other": "有榜未见机构买方", "absent": "无单日榜记录", "invalid": "榜单明细待核"}


def fmt(x):
    return "—" if x is None else f"{x:+.2%}"


def price(x):
    return "—" if x is None else f"{x:.2f}"


def day(x):
    return f"{x[:4]}-{x[4:6]}-{x[6:]}" if x else "—"


def judgement(s):
    p = s["primary"]
    if not p:
        return "复核期尚无可比的到期记录。"
    base = next(g for g in s["groups"] if g["policy"] == "either")
    return (
        f"同票 {p['n']} 对，相对固定 T+10 的 20 日净差 {p['delta']*100:+.2f} 个百分点，"
        f"上市月重抽 95% 区间 [{p['low']*100:+.2f}, {p['high']*100:+.2f}] 个百分点。"
        f"两种形态先到者净均值 {fmt(base['mean20'])}，{base['wins20']}/{base['n20']} 胜。"
        + ("达到继续独立前推的条件。" if s["supported"] else "未通过预设条件，只作观察。")
    )


def synopsis(r):
    line = f"{r['name']} {r['symbol']} · T+{r['age']} · {r['action']}。"
    if r["age"] > 60:
        line += f"最后观察日 {day(r['date'])}。"
    if r["age"] <= 60:
        line += f"{r['reason']}。"
    if r["first_signal"]:
        line += f"首次确认 {day(r['first_signal'])}。"
    return line + explain(r)


def explain(r):
    return (
        f"近 {min(r['age']+1,11)} 日{SEAT[r['seat_group']]}，买榜 {r['buy_days']} 天、卖榜 {r['sell_days']} 天。"
        f"{r['sector'] or '行业待定'}{HOT[r['industry_hot']]}，概念{HOT[r['concept_hot']]}{(' · '+r['hot_names']) if r['hot_names'] else ''}，"
        f"次新风格{HOT[r['style_hot']]}。"
    )


def ten(r):
    if not r["ten_date"]:
        return "尚未到 T+10。"
    s = f"T+10（{day(r['ten_date'])}）{r['ten_sector'] or '行业'} {HOT[r['ten_industry_hot']]}，行业超额 {fmt(r['ten_excess'])}，个股相对行业 {fmt(r['ten_relative'])}。"
    if r["ten_new"]:
        s += "今日只记作行业观察样本。"
    return s


def extra(s):
    p = s["posthoc"]
    same = p["same_exit"]
    hot = next(x for x in p["industry"] if x["window"] == "test" and x["hot"] == 1)
    if not same["n"]:
        return "尚无共同卖点的可比样本。"
    return (
        f"同样在 T+20 收盘卖出，{same['n']} 只可比股票从上市次开介入的均值为 {fmt(same['first'])}，从 T+11 开盘介入为 {fmt(same['wait'])}。后者少承担十天风险。"
        f"T+10 行业热的 20 日记录 {hot['n']} 笔，均值 {fmt(hot['mean'])}，中位数 {fmt(hot['median'])}，剔除前三笔大涨后为 {fmt(hot['mean_without_top3'])}。只作事后诊断。"
    )


def swing_md(d):
    s = d["swing"]
    out = [
        "## 次新股盘后观察",
        f"本次范围 {len(s['watch'])} 只，首次触发 {s['new']} 只。只按确认次日开盘模拟，过期不补追。",
        judgement(s),
        extra(s),
    ]
    if s["early_new"]:
        out.append(
            "当日新增 T+10 行业热研究观察 "
            + "、".join(r["symbol"] for r in s["watch"] if r["ten_new"])
            + "。不升级为买点。"
        )
    for r in s["watch"]:
        out.append(synopsis(r) + ten(r))
    cases = sorted(s["cases"], key=lambda r: (r["date"], r["policy"] == "either", r["policy"]))
    if cases:
        out.append("### 该股分时点复盘")
        out.extend(
            f"{NAMES[x['policy']]} · 确认 {day(x['date'])} · 5 日 {fmt(x['net5'])} · 20 日 {fmt(x['net20'])}"
            for x in cases
        )
    if s["groups"]:
        out.append("### 2025 年起上市的时间外复核")
        out.append(
            "|路线|20日有效|20日净均值|20日胜率|组合净收益|均仓|\n|---|---:|---:|---:|---:|---:|\n"
            + "\n".join(
                f"|{NAMES[g['policy']]}|{g['n20']}|{fmt(g['mean20'])}|{g['win20']:.1%}|{fmt(s['accounts'][g['policy']]['return'])}|{s['accounts'][g['policy']]['exposure']:.1%}|"
                for g in s["groups"]
                if g["n20"]
            )
        )
    out.append("只看单日机构专用的公开买方记录，不推断净流入或持仓。热度按五日相对沪深市场涨幅与上涨家数，剔除本股。缺失单列。详见 swing_rules.md。")
    return out


def trend(r):
    path = r["path"]
    if len(path) < 2 or not any(z["c"] for z in path):
        return ""
    prices = [x["c"] for x in path]
    vals = [x for x in prices if x]
    lo, hi = min(vals), max(vals)
    delta = hi - lo or 1
    a = lambda i: 92 + i * 513 / (len(path) - 1)
    b = lambda x: 20 + (hi - x) * 131 / delta
    grid = []
    for n in (hi, (hi + lo) / 2, lo):
        y = b(n)
        grid.append(
            f'<path d="M92 {y:.1f}H605" stroke="#d6dfde"/><text x="82" y="{y+4:.1f}" text-anchor="end">{n:.2f}</text>'
        )
    for h, color in ((1, "#193952"), (5, "#c47236"), (10, "#087565")):
        lines = []
        move = True
        for i in range(h - 1, len(path)):
            chunk = prices[i - h + 1 : i + 1]
            if None in chunk:
                move = True
                continue
            lines.append(("M" if move else "L") + f"{a(i):.1f} {b(sum(chunk)/h):.1f}")
            move = False
        if lines:
            grid.append(
                f'<path d="{" ".join(lines)}" stroke="{color}" stroke-width="{2.3 if h==1 else 1.7}" fill="none"/>'
            )
    for i, x in enumerate(path):
        if x["d"] == r["first_signal"] and x["c"]:
            grid.append(
                f'<path d="M{a(i):.1f} 12V157" stroke="#af5729" stroke-dasharray="4 3"/><circle cx="{a(i):.1f}" cy="{b(x["c"]):.1f}" r="5" fill="#af5729" stroke="white"/>'
            )
    return f"""<figure class="curve"><svg viewBox="0 0 618 181" font-size="12" role="img" aria-label="上市以来的收盘价和移动平均线">{''.join(grid)}
    <text x="92" y="174">{day(path[0]['d'])}</text><text x="605" y="174" text-anchor="end">{day(path[-1]['d'])}</text></svg>
    <figcaption>收盘价（深蓝）　MA5（橙）　MA10（绿）　虚线标首次确认</figcaption></figure>"""


def observe(r, opened=False):
    first = day(r["first_signal"])
    past = "最后观察点" if r["age"] > 60 else "观察日"
    title = (
        "观察已结束，以下为 T+60 当日状态"
        if r["age"] > 60
        else "已于 " + first + " 确认，以下为当前状态"
        if r["first_signal"] and not r["new"]
        else r["reason"]
    )
    prior = (
        f"{r['prior_wins']} / {r['prior_n']} 胜，净均值 {fmt(r['prior_mean'])}" if r["prior_n"] else "暂无到期样本"
    )
    status = ("T+10 热观察 · " if r["ten_new"] else "") + " · ".join(
        [
            SEAT[r["seat_group"]],
            (r["sector"] or "行业") + " " + HOT[r["industry_hot"]],
            "次新 " + HOT[r["style_hot"]],
        ]
    )
    return f"""<details class="watchitem" {'open' if opened or r['new'] else ''}>
    <summary><span><b>{escape(r['name'])}</b> <small>{r['symbol']}　T+{r['age']}</small></span>
    <span class="wt">{escape(status)}</span><b class="wa">{r['action']}</b></summary>
    <div class="wbody"><div><h3>{escape(title)}</h3>
    <p>{past} {day(r['date'])}，收盘 {price(r['raw_close'])} 元。MA5 为 {price(r['ma5'])}，MA10 为 {price(r['ma10'])}。</p>
    <p>{escape(r['reason'])+"。" if r['age']<=60 and r["first_signal"] and not r["new"] else ""}{escape(ten(r))}</p><p>均线首次 {day(r['ma_date'])}　/　U 形首次 {day(r['u_date'])}。合并首次 {first}。</p>
    <p>{escape(explain(r))}最近见买方 {day(r['last_buy'])}。行业样本 {r['industry_n']} 只，五日超额 {fmt(r['industry_excess'])}，本股相对行业 {fmt(r['relative5'])}。</p>
    <p class="caption">首次确认时（未确认取观察日）其他股票已到期的合并路线 20 日记录为 {prior}。含探索期。</p></div><div>{trend(r)}</div></div></details>"""


def content(d, table):
    s = d["swing"]
    view = s["watch"]
    if not view:
        top = "本次范围没有可评级的次新股"
    elif d["symbol"]:
        top = "形态与方向回看" if view[0]["age"] > 60 else "观察条件与历史走势"
    elif s["new"]:
        top = f"今天有 {s['new']} 只首次确认，只作模拟"
    else:
        top = "今天没有新的形态确认"
    rows = "".join(observe(r, bool(d["symbol"])) for r in view)
    lead = f"""<section id="swing"><div class="eyebrow">上市后第 10 至 60 个交易日　/　盘后观察</div>
    <h2>{escape(top)}</h2><p>当天 T+10 行业热观察 {s["early_new"]} 只，仅登记研究。均线走强与 U 形修复取首次。窗口内每天复查，错过不补追。点击股票查看触发原因和走势图。</p>
    {rows}<p class="caption">T 为上市日。仅统计单日榜的机构专用买方，不推断净买入。无记录不代表机构没有交易。图价按观察日原价等比例还原。简称沿用上市名册，可能带 N 或 C。已过期个股的图只展示至 T+60。</p>"""
    cases = sorted(s["cases"], key=lambda r: (r["date"], r["policy"] == "either", r["policy"]))
    if cases:
        lead += "<h3>这只股票换个时点会怎样</h3>" + table(
            ["路线", "确认日", "次开原价", "5 日净收益", "20 日净收益", "20 日最差浮动", "确认日榜单回看", "行业"],
            [
                [
                    NAMES[x["policy"]],
                    day(x["date"]),
                    price(x["entry_open"]),
                    fmt(x["net5"]),
                    fmt(x["net20"]),
                    fmt(x["worst20"]),
                    SEAT[x["seat_group"]],
                    x["sector"] + " " + HOT[x["industry_hot"]],
                ]
                for x in cases
            ],
        )
        lead += '<p class="caption">仅列实际出现的时点，未到期或成交受阻以横线表示。首日后指上市次日开盘，其他路线指各确认日的次日开盘。合并路线只计一次。</p>'
    lead += "</section>"
    if not s["groups"]:
        return lead + '<section id="comparison"><p>2025 年开始复核，目前没有复核样本。</p></section>'
    ts = table(
        ["路线", "信号", "5 日均值", "20 日有效", "20 日均值", "中位数", "20 日胜 / 有效", "同龄差", "30 bp 均值"],
        [
            [
                NAMES[g["policy"]],
                g["signals"],
                fmt(g["mean5"]),
                g["n20"],
                fmt(g["mean20"]),
                fmt(g["median20"]),
                f"{g['wins20']} / {g['n20']}",
                fmt(g["peer_delta"]) if g["policy"] not in ("fixed10", "fixed20") else "—",
                fmt(g["stress20"]),
            ]
            for g in s["groups"]
        ],
    )
    context_labels = {
        "seat_group": "单日榜",
        "industry_hot": "行业",
        "concept_hot": "概念",
        "style_hot": "次新风格",
        "year": "年份",
        "rating": "首日等级",
        "relative": "相对行业",
    }
    labels = {**SEAT, "0": "未热", "1": "热", "-1": "未知", "ahead": "更强", "behind": "不强", "unknown": "未知"}
    lens = []
    for g in s["context"]:
        if g["group"] not in context_labels:
            continue
        lens.append(
            [
                NAMES[g["policy"]],
                context_labels[g["group"]],
                labels.get(g["value"], g["value"]),
                g["n20"],
                fmt(g["mean5"]),
                fmt(g["mean20"]),
                f"{g['wins20']} / {g['n20']}",
                fmt(g["worst20"]),
            ]
        )
    xt = table(["时点", "分组", "状态", "20 日有效", "5 日均值", "20 日均值", "胜 / 有效", "平均最差浮动"], lens)
    book = table(
        ["账户", "买入", "已卖", "期末在持", "平均仓位", "净收益", "最大回撤"],
        [
            [
                NAMES[k],
                x["buys"],
                x["sells"],
                x["positions"],
                f"{x['exposure']:.1%}",
                fmt(x["return"]),
                fmt(x["max_drawdown"]),
            ]
            for k, x in s["accounts"].items()
        ],
    )
    m = s["missed"]
    p = s["posthoc"]
    years = table(
        ["上市年", "行业热有效", "胜 / 有效", "均值", "中位数", "行业未热均值"],
        [
            [
                x["window"],
                x["n"],
                f"{x['wins']} / {x['n']}",
                fmt(x["mean"]),
                fmt(x["median"]),
                fmt(
                    next(
                        y["mean"] for y in p["industry"] if y["hot"] == 0 and y["window"] == x["window"]
                    )
                ),
            ]
            for x in p["industry"]
            if x["window"].isdigit() and x["hot"] == 1
        ],
    )
    q = p["account"]
    return (
        lead
        + f"""<section id="comparison"><div class="eyebrow">2025 年起上市　/　复核至 {day(s['end'])}　/　{ s['n']} 只</div>
    <h2>等形态，是否值得参与</h2><p>{judgement(s)}</p>{ts}
    <p class="caption">固定 T+10 指第 10 个交易日收盘确认、次日开盘试买。先到取两种形态中较早的一次，附加条件只在该天判断。同龄差为相对同上市年、同交易日龄的其他有效样本均值差。单边 10 bp，压力列单边 30 bp。未到期和阻塞不计收益。</p>
    <p>已有 {m['full']} 只走完 60 天，其中 {m['signals']} 只未触发。这些股票若按固定 T+10 介入，盈利 {m['wins20']} 笔，有效 {m['n20']} 笔。</p>
    <details class="drill"><summary>拆开机构买榜、行业和概念，看它们是否有帮助</summary>
    <p>比较同一时点内不同状态。行业用申万二级历史快照，概念只取五日窗口前已纳入的成分。方向热须五日超沪深等权至少 2 个百分点且六成以上上涨，剔除自身。概念缺历史调出，单独探索。机构组先对照有榜未见买方组。</p>{xt}</details>
    <details class="drill"><summary>看现金占用、收益和回撤</summary><p>日历同步，每只上限 10%，最多十只。入场受阻跳过，卖出受阻顺延，末日持仓按市值计。各策略独立建账。</p>{book}</details>
    <h3>行业先热，还是等图形走出来</h3>
    <p>{extra(s)}</p>{years}
    <p>事后补算的 T+10 行业热账户净收益 {fmt(q["return"])}，平均仓位 {q["exposure"]:.1%}，最大回撤 {fmt(q["max_drawdown"])}。按上市年拆开看，避免把少数大涨股当成稳定规律。它不改变首次形态触发规则。</p>
    <p class="caption">沿用第一版股票，时间外复核不能替代独立前推。同票比较要在事后知道是否触发，只用于诊断。多项切片不作为实盘买入依据。</p></section>"""
    )
