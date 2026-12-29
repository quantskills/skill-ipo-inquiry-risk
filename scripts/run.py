"""QuantStudio 命令行。输入缓存与结果均写入调用者工作区。"""
from __future__ import annotations
import argparse
import json
import math
import os
import platform
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
import pandas as pd
from domestic import (
    CN,
    END,
    SPLIT,
    Source,
    QualityError,
    atomic,
    digest,
    master,
    prices,
    require,
    sha,
    stamp,
    ymd,
)
from ratings import features, rate
from study import accounts, delayed_exit, diagnostics, event_panel, group_table, prior_performance
from reporting import markdown, webpage
from swing import examine

ROOT = Path(__file__).resolve().parents[1]
SWING = "b8585d02b7abe0cc836d3db21171d095690bc5cdcc110b7fd27543627cc003e8"
FREEZE = "a541e480ea75048c5687959d025fa651ea272ff855b7262e2b9a1415cb272085"


def clean(v):
    if isinstance(v, dict):
        return {str(k): clean(i) for k, i in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(i) for i in v]
    if isinstance(v, np.generic):
        return clean(v.item())
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def encode(obj):
    return (json.dumps(clean(obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def date_arg(raw, clock):
    last = (clock - timedelta(days=int(clock.hour < 18))).date()
    if not raw:
        return ymd(last)
    require(bool(re.fullmatch(r"\d{4}-\d\d-\d\d", raw)), "日期应为 YYYY-MM-DD")
    try:
        dt = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        raise QualityError("日期无效") from None
    require(SPLIT <= ymd(dt) and dt <= last, "截至日须自 2024 年起且不晚于北京时间最近盘后日期（18 点）")
    return ymd(dt)


def symbol_arg(raw):
    if not raw:
        return ""
    code = raw.upper().strip()
    if re.fullmatch(r"\d{6}", code):
        code += "." + ("SH" if code.startswith("6") else "SZ" if code.startswith(("0", "3")) else "BJ")
    require(bool(re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", code)), "股票代码示例 688815.SH")
    return code


def load(source, until):
    t = master(source, until)
    cal = t["calendar"].sort_values("date")
    dates = cal.date.tolist()
    require(dates[-1] >= SPLIT, "该日尚无留出期交易日")
    bars = prices(source, t["listing"], dates[-1])
    require(set(t["listing"].date).issubset(set(dates)), "名册含日历外上市日，请复核数据")
    require(set(bars.date).issubset(set(dates)), "行情含日历外日期")
    require(
        not t["first"]
        .merge(t["listing"], on=["date", "symbol"], how="left", indicator=True)
        ._merge.eq("left_only")
        .any(),
        "首日表现中存在名册未载入股票，请稍后重试",
    )
    cards, model = rate(features(t))
    check = cards.merge(
        bars[["symbol", "date", "raw_open", "raw_close"]], how="left", on=["symbol", "date"]
    )
    matched = check.raw_open.sub(check.first_open).abs().lt(0.011) & check.raw_close.sub(
        check.first_close
    ).abs().lt(0.011)
    require((matched | check.rating.eq("X")).all(), "存在首日原价不一致或缺少日线，暂停出卡")
    panel = event_panel(cards, bars, dates)
    # 未来的日常查询纳入封存之后才到期的个股，固定检验仍在 END 截断。
    prior = event_panel(cards, bars, dates, freeze=False) if dates[-1] > END else panel
    cards = prior_performance(cards, prior)
    cards["window"] = cards.date.map(dict(zip(cal.date, cal.next_trade_date)))
    cards["timing"] = np.select(
        [
            cards.period.eq("calibration"),
            cards.date.ne(dates[-1]),
            cards.rating.eq("A"),
            cards.rating.eq("C"),
            cards.rating.eq("B"),
        ],
        ["校准期描述", "窗口已过", "次日仅模拟跟踪", "回避追入", "只观察"],
        "不适用",
    )
    counts = dict(
        listings=len(cards),
        rated=int((cards.rating != "X").sum()),
        holdout=int(((cards.rating != "X") & (cards.period == "holdout")).sum()),
        quotations=int(cards.loc[cards.rating != "X", "bid_rows"].sum()),
        matched_prices=int(matched.sum()),
        excluded=cards.loc[cards.rating == "X", "reason"].value_counts().to_dict(),
    )
    return cards, model, counts, panel, bars, dates, cal.next_trade_date.iloc[-1]


def compose(source, until, mode, symbol):
    cards, model, counts, panel, bars, dates, nxt = load(source, until)
    current = dates[-1]
    on_day = cards[cards.date == current]
    if symbol:
        focus = cards[cards.symbol.eq(symbol)]
        require(not focus.empty, "截至指定日期，2022 年起的名册未找到该股票，请核对代码和上市日")
    else:
        recent = cards[cards.board_type != "北交所"].sort_values(
            ["date", "symbol"], ascending=[False, True]
        )
        focus = pd.concat([on_day, recent.head(8)]).drop_duplicates("symbol")
    data = dict(
        task="TS2026120716E633",
        mode=mode,
        requested=until,
        as_of=current,
        next_day=nxt,
        symbol=symbol,
        new_listings=len(on_day),
        new_rated=int(on_day.rating.ne("X").sum()),
        model=model,
        coverage=counts,
        cards=focus.to_dict("records"),
        holdout_end=min(current, END),
    )
    tables = dict(cards=cards if mode == "verify" else focus)
    if mode == "verify":
        review, ledger, orders = accounts(cards, bars, dates, panel)
        diag, peers = diagnostics(cards, panel, ledger, review["accounts"])
        delayed = delayed_exit(panel, bars, dates)
        all20 = panel[(panel.period == "holdout") & (panel.horizon == 20)].net.dropna()
        extra = delayed[(delayed.period == "holdout") & (delayed.horizon == 20)].delayed_net.dropna()
        joined = pd.concat([all20, extra])
        diag["delayed20"] = dict(
            added=len(extra), n=len(joined), mean=joined.mean(), win=(joined > 0).mean()
        )
        groups = group_table(panel)
        data.update(
            review=review,
            diagnostics=diag,
            cohorts=groups[
                (groups.period == "holdout")
                & groups.axis.isin(["all", "rating", "first_gain", "price"])
            ].to_dict("records"),
        )
        tables.update(
            events=panel,
            groups=groups,
            ledger=ledger,
            orders=orders,
            delayed=delayed,
            peers=peers,
            decisions=pd.DataFrame(review["opportunities"]),
            annual=pd.DataFrame(diag["annual"]),
        )
    data["swing"], more = examine(source, cards, bars, dates, symbol, mode)
    tables.update(more)
    return clean(data), tables


def unpack_checks(meta):
    records = meta["calls"]
    require(digest([(i["request"], i["sha256"]) for i in records]) == meta["input_sha256"], "输入指纹不一致")
    return {record["request"]: record for record in records}


def run(args):
    freeze = sha((ROOT / "references/freeze.md").read_bytes())
    require(freeze == FREEZE, "冻结文件已变动，请使用与脚本配套的版本")
    require(sha((ROOT / "references/swing_freeze.md").read_bytes()) == SWING, "二次机会规则文件已变动")
    until = date_arg(args.as_of, datetime.now(CN))
    sym = symbol_arg(args.symbol)
    mode = args.mode
    pinned = None
    if args.replay:
        original = json.loads(Path(args.replay).read_text(encoding="utf8"))
        require(
            original["freeze"] == freeze
            and original.get("swing_freeze") == SWING
            and original["provider"] == "PandaData CN",
            "回放来源或规则不匹配",
        )
        pinned = unpack_checks(original)
        until = date_arg(
            datetime.strptime(original["requested"], "%Y%m%d").strftime("%Y-%m-%d"), datetime.now(CN)
        )
        sym = symbol_arg(original["symbol"])
        mode = original["mode"]
        require(mode in ("daily", "verify"), "回放模式无效")
    cache = Path(args.cache).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    require(
        cache != out and not cache.is_relative_to(out) and not out.is_relative_to(cache), "缓存与报告须分开存放"
    )
    require(
        not any(
            p.is_relative_to(ROOT / "scripts") or p.is_relative_to(ROOT / "references")
            for p in [out, cache]
        ),
        "不要写入源码子目录",
    )
    require(not out.exists() or out.is_dir(), "结果路径必须是目录")
    if out.exists() and any(out.iterdir()):
        out = out.with_name(out.name + "-" + uuid.uuid4().hex[:8])
    source = Source(
        cache, offline=bool(args.replay or args.offline), refresh=args.refresh, pinned=pinned
    )
    data, tables = compose(source, until, mode, sym)
    inputs = digest([(i["request"], i["sha256"]) for i in source.calls])
    if args.replay:
        require(original["input_sha256"] == inputs, "请求顺序或数据与回放清单不一致")
    meta = dict(
        provider="PandaData CN",
        created=stamp(),
        mode=mode,
        requested=until,
        as_of=data["as_of"],
        symbol=sym,
        python=platform.python_version(),
        pandas=pd.__version__,
        numpy=np.__version__,
        calls=source.calls,
        input_sha256=inputs,
        freeze=freeze,
        swing_freeze=SWING,
        live_calls=sum(i["source"] == "api" for i in source.calls),
    )
    data["input_sha256"] = inputs
    outputs = {
        "report.json": encode(data),
        "report.md": markdown(data).encode(),
        "report.html": webpage(data, tables).encode(),
        "swing_rules.md": (ROOT / "references/swing_freeze.md").read_bytes(),
        "rules.md": (ROOT / "references/rules.md").read_bytes(),
    }
    for name, table in tables.items():
        outputs[name + ".csv"] = table.to_csv(
            index=False, lineterminator="\n", float_format="%.12g"
        ).encode("utf-8-sig")
    meta["results"] = {file: sha(content) for file, content in outputs.items()}
    if args.replay:
        require(meta["results"] == original["results"], "输出不一致，请核查源码版本或依赖，未覆盖原文件")
    outputs["meta.json"] = encode(meta)
    out.mkdir(parents=True, exist_ok=True)
    require(not any(out.iterdir()), "目标目录非空，请换新目录")
    for name, content in outputs.items():
        atomic(out / name, content)
    print(
        json.dumps(
            dict(
                out=str(out),
                as_of=data["as_of"],
                mode=mode,
                input_sha256=inputs,
                api_calls=meta["live_calls"],
                files=len(outputs),
                replay_match=True if args.replay else None,
            ),
            ensure_ascii=False,
        )
    )


def cli():
    p = argparse.ArgumentParser(description="次新股盘后风险卡和留出期检验")
    p.add_argument("--as-of", help="YYYY-MM-DD，自 2024 年起")
    p.add_argument("--symbol", default="")
    p.add_argument("--cache", default="ipo_cache")
    p.add_argument("--out", default="ipo_out")
    p.add_argument("--mode", choices=["daily", "verify"], default="daily")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--replay", help="按指定的 meta.json 钉住输入和参数，离线比对本次结果")
    group.add_argument("--offline", action="store_true", help="仅使用本机已有缓存")
    group.add_argument("--refresh", action="store_true", help="获取全量新版本")
    args = p.parse_args()
    os.umask(0o077)
    try:
        run(args)
    except QualityError as exc:
        print("本次未生成有效报告。" + str(exc), file=sys.stderr)
        return 2
    except (ValueError, KeyError, ImportError, OSError, TypeError) as exc:
        print(f"本次运行失败 [{type(exc).__name__}]。请核对运行依赖、缓存、授权路径和数据结构。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(cli())
