"""适用于离线与受限工作台的静态报告。数值均来自同一份运算结果。"""
from __future__ import annotations
from html import escape
from pathlib import Path
import math
from ratings import LEVEL, LABEL
from swing_view import content, swing_md, judgement

NAMES = {"all": "全选", "price": "首日价格与换手", "rule": "只跟踪 A", "only_C_removed": "仅排除 C"}
H = (5, 20, 60)


def day(x):
    return f"{x[:4]}-{x[4:6]}-{x[6:]}" if x else "—"


def num(x, style=".2f"):
    return "—" if x is None or not math.isfinite(float(x)) else format(x, style)


def pct(x):
    return num(x, ".2%")


def points(x):
    return num(x * 100, "+.2f") + " 个百分点" if x is not None else "—"


def multiple(x):
    return "—" if x is None else f"{x:,.1f} 倍"


def hist(c, h, prefix="prior"):
    n = c[f"{prefix}_n{h}"]
    w = c[f"{prefix}_wins{h}"]
    ret = c[f"{prefix}_mean{h}"]
    return f"{w}/{n} 胜 · {w/n:.1%} · 均值 {pct(ret)}" + ("（样本少）" if n < 30 else "") if n else "无可用历史"


def pick(d, axis, group, h=20):
    return next(
        (
            r
            for r in d.get("cohorts", [])
            if r["axis"] == axis and r["group"] == group and r["horizon"] == h
        ),
        {},
    )


def headline(d):
    if "swing" in d:
        x = d["swing"]
        if d["symbol"] and x["watch"]:
            r = x["watch"][0]
            return f"{r['name']} · {r['action']}"
        if not d["symbol"]:
            return f"新股上市 {d['new_listings']} 只，次新首次触发 {x['new']} 只"
    if d["symbol"]:
        c = d["cards"][0]
        if c["date"] != d["as_of"]:
            return f"{c['symbol']} 上市日复盘，入场窗口已过"
        return f"{c['symbol']} · {c['action']}" + ("，仅作模拟" if c["rating"] == "A" else "")
    if not d["new_listings"]:
        return "无新股上市，不新增跟踪"
    return f"当日上市 {d['new_listings']} 只，可评级 {d['new_rated']} 只"


def alert(d):
    if "swing" in d and d["swing"]["watch"]:
        s = d["swing"]
        if d["symbol"]:
            r = s["watch"][0]
            return f"首日风险 {r['rating']} 档。" + (
                f"只复盘至 {day(r['date'])}，超过 T+60 不补追。" if r["age"] > 60 else r["reason"] + "。首次确认后只模拟一次。"
            )
        names = "、".join(r["name"] for r in s["watch"] if r["new"])
        return f"覆盖 {len(s['watch'])} 只上市后 60 个交易日内的可评级股票。" + (
            names + " 只作模拟观察。" if names else "继续等，已触发的股票不补追。"
        )
    eligible = [c["symbol"] for c in d["cards"] if c["rating"] == "A" and c["date"] == d["as_of"]]
    if d["symbol"] and d["cards"][0]["date"] != d["as_of"]:
        return "本次只复核指定股票的原始评级，不生成补追计划。"
    if eligible:
        return f"{day(d['next_day'])} 开盘只做模拟跟踪 · " + "、".join(eligible) + "。实盘选股依据不足。"
    if d["mode"] == "verify" and not d["symbol"]:
        g = pick(d, "first_gain", "double")
        if g and g["n"]:
            return f"留出期首日翻倍组，次日开盘介入后 20 日净均值 {pct(g['mean'])}，胜率 {pct(g['win'])}。历史卡不补追。"
    return "没有符合条件的新增模拟跟踪对象。已过窗口的卡片只供复盘。"


def conclusion(d):
    r = d["review"]
    p = r["primary"]
    base = pick(d, "all", "all")
    a = pick(d, "rating", "A")
    return (
        f"20 日可交易样本 {base.get('n',0)} 笔，扣费后均值 {pct(base.get('mean'))}，胜率 {pct(base.get('win'))}。"
        f"A 档 {a.get('wins',0)}/{a.get('n',0)} 胜，均值 {pct(a.get('mean'))}，相差 {points(p['delta'])}。"
        f"按上市月重抽的 95% 区间为 [{pct(p['ci_low'])}, {pct(p['ci_high'])}]，A 档覆盖 {p['months']} 个月。"
        f"主检验至少需要 30 笔并覆盖 12 个月。本次判定为{p['label']}。"
    )


def case_text(c):
    if c["rating"] == "X":
        return c["reason"] + "。暂停判断。"
    return (
        f"热度 {num(c['heat'],'.1f')}/100，{num(c['managers'],',.0f')} 位管理人，认购 {multiple(c['subscription'])}。"
        f"报价分歧 {pct(c['dispersion'])}（{LEVEL[c['disp_group']]}），首日换手 {pct(c['turnover'])}（{LEVEL[c['turn_group']]}）。"
        f"首收较发行价 {pct(c['first_gain'])}，较开盘 {pct(c['intraday'])}。{c['reason']}。"
    )


def markdown(d):
    c = d["coverage"]
    out = [
        "# 新股网下询价与次新股风险卡",
        f"数据日 {day(d['as_of'])} · 下一交易日 {day(d['next_day'])} · PandaData 国内版",
        "## " + headline(d),
        alert(d),
        "首日 A 档仅供模拟观察，B 档不参与，C 档回避追入，X 档不作判断。热度分不代表盈利概率。",
    ]
    out.extend(swing_md(d))
    out.append("## 上市当晚的风险卡")
    for card in d["cards"]:
        out += [
            f"### {card['symbol']} {card['name']} · {card['rating']} {card['action']} · {card['timing']}",
            f"上市 {day(card['date'])}，原定次日 {day(card['window'])}。" + case_text(card),
        ]
        if card["rating"] != "X" and card["period"] != "calibration":
            out.append("当时已到期的同档记录（含校准期）" + "，".join(f"{h} 日 {hist(card,h)}" for h in H) + "。")
            out.append("同分歧与换手组合的 20 日记录为 " + hist(card, 20, "joint") + "。")
    if d["mode"] == "verify":
        r = d["review"]
        out += [
            "## 历史时间留出 · 2024-01-01 至 " + day(d["holdout_end"]),
            conclusion(d),
            "|范围|交易日|有效|未到|受阻或缺失|净均值|胜率|到期破发|阴跌|\n|---|---:|---:|---:|---:|---:|---:|---:|---:|\n"
            + "\n".join(
                f"|{name}|{h}|{g['n']}|{g['pending']}|{g['blocked']}|{pct(g['mean'])}|{pct(g['win'])}|{pct(g['break_rate'])}|{pct(g['drift'])}|"
                for label, axis, key in [
                    ("全部", "all", "all"),
                    ("首涨至少翻倍", "first_gain", "double"),
                    ("A", "rating", "A"),
                    ("C", "rating", "C"),
                ]
                for h in H
                if (g := pick(d, axis, key, h))
                for name in [label]
            ),
        ]
        out += ["## 冻结账户 · 每只上限 10% · T+20 收盘起退出"]
        for key, info in r["accounts"].items():
            out.append(
                f"{NAMES[key]}买入 {info['buys']} 笔，平均仓位 {pct(info['avg_exposure'])}，累计收益 {pct(info['return'])}，最大回撤 {pct(info['max_drawdown'])}。"
            )
        out += readthrough(d)
    out += [
        f"名册 {c['listings']} 条，可评 {c['rated']} 条，留出 {c['holdout']} 条。逐只原因见 cards.csv。",
        METHOD,
        BOUNDARY,
        "输入指纹 " + d["input_sha256"],
    ]
    return "\n\n".join(out) + "\n"


METHOD = (
    "T 为上市日。观察收益以首收为基准。可交易收益以 T+1 开盘买入、T+5/20/60 收盘卖出，单边费滑 10 bp，"
    "前复权计收益，原价检查涨跌停与破发。净胜率以净收益严格为正计算。首日翻倍指收盘较发行价上涨至少 100%。"
    "到期破发按有效原价收盘低于发行价计。阴跌指净亏至少 10% 且至少六成交易日收盘低于入场价，要求路径完整。各项分母见明细。"
)
BOUNDARY = "沪深 A 股，主板从 2023-04-10 起。T 日盘后按公告日可见性还原，数据库后续更正、日线精度和盘中排队均可能影响结果。" "热度和等级不是概率。仅供研究，不能据此自动下单。"


def readthrough(d):
    r = d["review"]
    diag = d["diagnostics"]
    late = diag["delayed20"]
    mask = r["opportunities"][2]
    cv = r["opportunities"][3]
    return [
        f"以 20 日可交易机会为分母，限 A 档排除 {mask['removed']} 笔，避开 {mask['avoided_losses']} 笔亏损，也错过 {mask['missed_wins']} 笔盈利。"
        f"仅排除 C 档会避开 {cv['avoided_losses']} 笔亏损、错过 {cv['missed_wins']} 笔盈利。该组排序不保证符合风险高低。",
        f"在首日价格与换手筛选基础上，再加询价条件的净均值差为 {points(r['vs_price']['delta'])}。"
        f"按相同上市月与板块，能配对的 A 档有 {diag['peer_n']} 笔，平均差 {points(diag['peer_diff'])}。",
        f"将全选基线的日收益按实际平均仓位比缩放后，累计为 {pct(diag['matched_return'])}。仓位差会影响账户结果。"
        "这是使用整段仓位的事后对照，未计再平衡成本，不可用于发单。",
        f"20 日精确期限以外另有 {late['added']} 笔可延迟卖出，合并后 {late['n']} 笔均值 {pct(late['mean'])}，胜率 {pct(late['win'])}。"
        "分组主表排除期限受阻记录，逐日账户按可卖收盘顺延。",
    ]


def esc(v):
    return escape(str(v), quote=True)


def matrix(headers, rows, cls=""):
    h = "".join('<th scope="col">' + esc(x) + "</th>" for x in headers)
    body = "".join("<tr>" + "".join("<td>" + esc(x) + "</td>" for x in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table></div>'


def ticket(c, index):
    code = c["rating"]
    extra = c["timing"]
    details = f'<p class="reason">{esc(c["reason"])}</p>'
    if code != "X":
        details += (
            "<dl>"
            + "".join(
                f"<div><dt>{label}</dt><dd>{value}</dd></div>"
                for label, value in [
                    ("询价热度 / 100", num(c["heat"], ".1f")),
                    ("报价分歧 · " + LEVEL[c["disp_group"]], pct(c["dispersion"])),
                    ("网下认购", multiple(c["subscription"])),
                    ("首日换手 · " + LEVEL[c["turn_group"]], pct(c["turnover"])),
                    ("较发行价", pct(c["first_gain"])),
                    ("较开盘价", pct(c["intraday"])),
                ]
            )
            + "</dl>"
        )
        details += (
            f'<p>询价公布 {day(c["bid_date"])} · {num(c["managers"],",.0f")} 位管理人 · 报价中位数 ¥{num(c["q50"])} · '
            f'{pct(c["support"])} 的管理人报价不低于发行价 · 配售公布 {day(c["stat_date"])}<br>'
            f'发行 ¥{num(c["issue_price"])}　开盘 ¥{num(c["first_open"])}　收盘 ¥{num(c["first_close"])}　'
            f'原定次日 {day(c["window"])} · {esc(c["timing"])}</p>'
        )
        if c["period"] != "calibration":
            details += matrix(
                ["已到期", "同评级 · 胜数 / 样本 / 胜率 / 净均值", "同分歧与换手组合"],
                [(str(h) + " 日", hist(c, h), hist(c, h, "joint")) for h in H],
            )
            details += '<p class="caption">只纳入该股上市当晚已有结局的记录，含早期校准段。少于 30 笔仅作个案参考。</p>'
    return (
        f'<details class="ticket {code}" {"open" if not index else ""}><summary>'
        f'<span class="stamp">{code}</span><span class="ticker">{esc(c["name"])} <small>{esc(c["symbol"])}</small></span>'
        f'<span class="time">{day(c["date"])} 上市</span><span class="act">{LABEL[code]} · {extra}</span></summary>'
        f'<div class="inside">{details}</div></details>'
    )


def nav_chart(ledger):
    width, height = 860, 210
    scale = max(1.1, float(ledger.nav.max()) * 1.03)
    lines = []
    paths = []
    for k in (0, 0.5, 1):
        y = 12 + height * (1 - k / scale)
        lines.append(f'<path d="M44 {y}h860" stroke="#d9dcd9"/><text x="8" y="{y+5}">{k:g}</text>')
    for policy, color in [("all", "#263f55"), ("price", "#d69234"), ("rule", "#a13b33")]:
        g = ledger[ledger.policy == policy].reset_index(drop=True)
        points = ["44," + str(round(12 + height * (1 - 1 / scale), 2))]
        for i, v in enumerate(g.nav):
            points.append(f"{44+width*(i+1)/len(g):.1f},{12+height*(1-v/scale):.2f}")
        paths.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2.6" points="{" ".join(points)}"/>'
        )
    for idx in g.groupby(g.date.str[:4]).head(1).index:
        x = 44 + width * idx / len(g)
        if x < 859:
            lines.append(f'<text x="{x}" y="247">{g.loc[idx,"date"][:4]}</text>')
    return (
        "<figure><figcaption><span>全选</span><span>首日价格与换手</span><span>只跟踪 A</span></figcaption>"
        '<svg viewBox="0 0 924 250" role="img" aria-label="三本账户的每日净值，初始值为 1">'
        + "".join(lines + paths)
        + "</svg></figure>"
    )


def cohort(g):
    return (
        num(g["n"], ".0f"),
        pct(g["mean"]),
        pct(g["win"]),
        pct(g["mark_mean"]),
        pct(g["break_rate"]),
        pct(g["drift"]),
    )


def group_html(groups, h):
    selected = groups[groups.horizon == h]
    if selected.empty:
        return ""

    def get(a, k):
        return selected[(selected.axis == a) & (selected.group == k)].iloc[0]

    title = ["范围", "有效笔数", "净均值", "净胜率", "首收起均值", "到期破发", "阴跌"]
    summary = [
        (label, *cohort(get(axis, key)))
        for label, axis, key in [
            ("全部", "all", "all"),
            ("首日涨幅 ≥100%", "first_gain", "double"),
            ("首日涨幅 <100%", "first_gain", "under_double"),
            ("A · 跟踪", "rating", "A"),
            ("B · 观察", "rating", "B"),
            ("C · 回避", "rating", "C"),
            ("价格与换手", "price", "price"),
        ]
    ]
    lv = ["low", "mid", "high"]
    single = [
        (name + " · " + LEVEL[k], *cohort(get(axis, k)))
        for name, axis in [("分歧", "dispersion"), ("换手", "turnover")]
        for k in lv
    ]
    result = get("all", "all")
    cells = []
    for a in lv:
        cells.append(f'<b class="vertical">{LEVEL[a]}分歧</b>')
        for b in lv:
            cell = get("joint", a + "-" + b)
            n = cell["n"]
            if n == 0:
                cells.append('<div class="cell none">无样本</div>')
                continue
            shade = "#f5dcd7" if cell["mean"] < 0 else "#cfe6df"
            cells.append(
                f'<div class="cell" style="background:{shade}"><b>{pct(cell["mean"])}</b><span>胜 {pct(cell["win"])}<br>{n} 笔{" · 少" if n<30 else ""}</span></div>'
            )
    return (
        f'<article id="h{h}"><h3>T + {h} <small>上市后第 {h} 个交易日</small></h3>'
        f'<p>{result["total"]} 只可评，{result["pending"]} 只未到期，{result["blocked"]} 只受阻或缺失。'
        "破发参考发行价，净收益参考次日开盘价，二者衡量的风险不同。</p>"
        + matrix(title, summary)
        + '<h4>分歧 × 换手 · 交易净均值</h4><div class="grid"><span></span>'
        + "".join(f"<b>{LEVEL[k]}换手</b>" for k in lv)
        + "".join(cells)
        + "</div>"
        '<p class="caption">“少”表示有效样本不足 30 笔。空格没有可用收益，不能按零处理。</p>'
        '<details class="drill"><summary>分别查看分歧和换手的单项分组</summary>'
        + matrix(title, single)
        + "</details></article>"
    )


def verification(d, tables):
    p = d["review"]["primary"]
    r = d["review"]
    diag = d["diagnostics"]
    double = pick(d, "first_gain", "double")
    base = pick(d, "all", "all")
    table = tables["groups"]
    oos = table[table.period == "holdout"]
    focus = ""
    if double:
        focus = (
            f'<div class="metrics"><div><small>首日翻倍组 · 20 日</small><strong>{double["wins"]} / {double["n"]} 胜</strong></div>'
            f'<div><small>净均值</small><strong>{pct(double["mean"])}</strong></div><div><small>到期破发</small><strong>{pct(double["break_rate"])}</strong></div>'
            f'<div><small>阴跌</small><strong>{pct(double["drift"])}</strong></div></div>'
        )
    groupblocks = "".join(group_html(oos, h) for h in (20, 5, 60))
    if not groupblocks:
        groupblocks = "<p>留出段暂无可评级股票。</p>"
    ac = matrix(
        ["账户", "买入", "卖出", "受阻次数", "仓位受限", "平均仓位", "总收益", "最大回撤", "30 bp 总收益"],
        [
            (
                NAMES[k],
                v["buys"],
                v["sells"],
                v["blocked"],
                v["capacity_skips"],
                pct(v["avg_exposure"]),
                pct(v["return"]),
                pct(v["max_drawdown"]),
                pct(r["stress"][k]["return"]),
            )
            for k, v in r["accounts"].items()
        ],
    )
    trade = matrix(
        ["20 日机会", "保留", "排除", "避亏", "错过盈利", "保留净均值", "每份预算净收益"],
        [
            (
                NAMES[x["policy"]],
                x["kept"],
                x["removed"],
                x["avoided_losses"],
                x["missed_wins"],
                pct(x["kept_mean"]),
                pct(x["fixed_budget"]),
            )
            for x in r["opportunities"]
        ],
    )
    years = matrix(
        ["上市年", "可评", "分歧中位数", "换手中位数", "低分歧占比", "高换手占比", "A 组", "其中主板"],
        [
            (
                y["year"],
                y["n"],
                pct(y["dispersion"]),
                pct(y["turnover"]),
                pct(y["low_disp"]),
                pct(y["high_turn"]),
                y["A"],
                y["main_A"],
            )
            for y in diag["annual"]
        ],
    )
    late = tables["delayed"]
    delayed = matrix(
        ["代码", "期限", "到期", "受阻", "顺延日数", "首个可卖收盘", "延迟净收益"],
        [
            (
                x.symbol,
                x.horizon,
                day(x.due),
                "跌停" if x.status == "exit_limit_down" else "停牌或缺数",
                num(x.delay, ".0f"),
                day(x.sold),
                pct(x.delayed_net),
            )
            for x in late[late.period == "holdout"].itertuples()
        ],
    )
    info = readthrough(d)
    return (
        f'<section id="study"><div class="eyebrow">02　历史时间留出　/　2024-01-01 至 {day(d["holdout_end"])}</div>'
        f'<h2>{esc(p["label"])}</h2><p>{esc(conclusion(d))}</p>{focus}'
        "<p>首日翻倍指收盘较发行价上涨至少 100%。下表按次日开盘模拟介入，卖出费滑已扣。首收起均值单列，不计费。</p>"
        + (
            '<div class="jump"><a href="#h5">5 日</a><a href="#h20">20 日主检验</a><a href="#h60">60 日</a></div>'
            if base
            else ""
        )
        + groupblocks
        + '</section><section id="books"><div class="eyebrow">03　同一套资金约束</div><h2>减少交易，避开了多少亏损</h2>'
        + trade
        + f"<p>{esc(info[0])} 每份预算把未入选机会按现金零收益计，不作复利。</p>"
        "<h3>逐日账户净值</h3>"
        + nav_chart(tables["ledger"])
        + ac
        + "<p>初始净值 1，单票最多 10%，最多 10 只。仅 T+1 开盘尝试一次，先买后卖，T+20 收盘起退出。"
        "期末按市值计。基准单边 10 bp，压力测试 30 bp。受阻次数含重复尝试。</p>"
        f'<p>{esc(info[2])}</p></section><section id="limits"><div class="eyebrow">04　事后诊断</div>'
        "<h2>固定门槛还能区分新股吗</h2>" + years + f"<p>{esc(info[1])} 这些对照不用于改动规则。</p>"
        "<h3>到期受阻的个股</h3>" + delayed + f"<p>{esc(info[3])}</p></section>"
    )


def webpage(d, tables):
    style = Path(__file__).with_name("report.css").read_text(encoding="utf8")
    verify = d["mode"] == "verify"
    nav = '<a href="#study">样本外</a><a href="#books">账户</a><a href="#limits">适用边界</a>' if verify else ""
    tickets = "".join(ticket(c, i) for i, c in enumerate(d["cards"]))
    m = d["model"]
    n = d["coverage"]
    view = verification(d, tables) if verify else ""
    ranges = f"分歧 {pct(m['dispersion'][0])} / {pct(m['dispersion'][1])}，换手 {pct(m['turnover'][0])} / {pct(m['turnover'][1])}。"
    excl = "　·　".join(f"{esc(k)} {v}" for k, v in n["excluded"].items())
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="data:,"><title>次新风险卡 · {day(d['as_of'])}</title><style>{style}</style></head><body><main>
<header><div class="brand"><b>沪深新股研究</b><span>IPO / {day(d["as_of"])}</span></div><nav><a href="#swing">次新观察</a><a href="#comparison">时点比较</a><a href="#cards">首日评级</a>{nav}<a href="#method">口径</a></nav></header>
<div class="hero"><div class="eyebrow">新股网下询价热度与次新股交易避坑助手</div><h1>{esc(headline(d))}</h1>
<p>{esc(alert(d))}</p><div class="dateline"><span>数据日 {day(d["as_of"])}</span>　/　<span>下一交易日 {day(d["next_day"])}</span><wbr>　/　{'含历史检验' if verify else '盘后查询'}　·　仅模拟</div></div>
{content(d,matrix)}<section id="cards"><div class="eyebrow">01　发行与首日交易</div><h2>{'指定股票' if d["symbol"] else '当日与近期评级卡'}</h2>
<p>此处只判断上市次日。A 只作模拟跟踪，B 不参与，C 回避追入，X 缺依据。点击任意一行查看当时的历史胜率。</p>{tickets}</section>
{view}<section id="method"><div class="eyebrow">PANDADATA　/　计算说明</div><h2>口径与数据覆盖</h2>
<p>2022–2023 年 {m["n"]} 只校准。固定三分位切点为{ranges}等于切点归低侧。</p>
<p>每位管理人取一个报价中位数，分歧为四分位距除以中位数。网下认购倍数按各类申购总股数除以发行总股数。
认购倍数历史分位占 50 分，管理人数分位占 30 分，报价不低于发行价的管理人占比占 20 分。</p>
<p>C 由首收破发、较开盘跌至少 10%、分歧与换手双高任一触发。其余热度至少 50 且分歧、换手均非高档才进 A，其他为 B。</p>
<p>{METHOD}</p><p>名册 {n["listings"]} 条，评级 {n["rated"]} 条，用于评级的询价明细 {n["quotations"]:,} 条，首日价格一致 {n["matched_prices"]} 只。未评级的原因如下。</p>
<p class="caption">{excl}</p><p>{BOUNDARY}</p>
<footer>TS2026120716E633　·　PandaData CN　·　{d["input_sha256"][:16]}</footer></section></main></body></html>"""
