"""PandaData 国内 SDK。连接与错误脱敏沿用同作者 skill-microcap-stampede，GPL-3.0-only。"""
from __future__ import annotations
import gzip, contextlib, hashlib, io, json, logging, os, re, signal, threading, time, uuid
from datetime import datetime, timezone, timedelta
from importlib.metadata import version
from pathlib import Path
import pandas as pd
import numpy as np

CN = timezone(timedelta(hours=8))


class QualityError(ValueError):
    pass


def stamp():
    return datetime.now(CN).isoformat(timespec="seconds")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class _SlowBatch(BaseException):
    """中断 SDK 内部的长时间读取和内层重试。"""


@contextlib.contextmanager
def deadline():
    if (
        not hasattr(signal, "SIGALRM")
        or threading.current_thread() is not threading.main_thread()
        or signal.getitimer(signal.ITIMER_REAL)[0]
    ):
        yield
        return

    def abort(*_):
        raise _SlowBatch

    old = signal.signal(signal.SIGALRM, abort)
    try:
        signal.alarm(60)
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def safe_call(fun, **params):
    # SDK 的异常及原始日志可能带请求信息，只公开接口名与状态码。
    level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        for attempt in range(3):
            try:
                with deadline(), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(
                    io.StringIO()
                ):
                    return fun(**params)
            except _SlowBatch:
                # 瞬时超时重试一次，失败才交给外层分块或停止。禁止拿旧日历顶替。
                if attempt == 0 and fun.__name__ != "init_token":
                    time.sleep(2)
                    continue
                raise QualityError(f"{fun.__name__} [SLOW] 单批超时") from None
            except Exception as exc:
                code = re.search(r"\b[1-6]\d{5}\b", str(exc))
                kind = code.group() if code else type(exc).__name__
                hint = {
                    "500009": "当日流量不足，保留缓存，额度恢复后续跑",
                    "600003": "查询结果过大或当前套餐受限",
                    "PermissionError": "请将独立 Python 虚拟环境建在会话工作区内，确保 SDK 的登录缓存可写",
                    "100008": "日期范围不支持",
                    "100002": "参数或字段不支持",
                }.get(kind, "请检查 SDK、网络或登录权限")
                if code or attempt == 2 or fun.__name__ == "init_token":
                    raise QualityError(f"{fun.__name__} [{kind}] {hint}") from None
                time.sleep(2**attempt)
    finally:
        logging.disable(level)


def connect():
    import panda_data as api

    ver = version("panda-data")
    if tuple(int(x) for x in re.findall(r"\d+", ver)[:3]) < (1, 0, 7):
        raise QualityError("需要国内 panda-data >= 1.0.7")
    path = Path(os.getenv("PANDA_CREDENTIAL_FILE", "~/.pandadata/pandadata.env")).expanduser()
    conf = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            k, _, v = line.strip().partition("=")
            if k in ("DEFAULT_USERNAME", "DEFAULT_PASSWORD"):
                conf[k] = v.strip().strip('"').strip("'")
    user = os.getenv("PANDA_USERNAME") or conf.get("DEFAULT_USERNAME")
    password = os.getenv("PANDA_PASSWORD") or conf.get("DEFAULT_PASSWORD")
    if not (user and password):
        raise QualityError("请在运行环境配置 PandaData 双变量，或提供只读的 pandadata.env 路径。切勿把凭证填入会话。")
    safe_call(api.init_token, username=user, password=password)
    return api, ver


def require(ok, msg):
    if not ok:
        raise QualityError(msg)


START = "20220101"
SPLIT = "20240101"
END = "20261229"
A_SHARE = r"^(?:6(?:0|8)\d{4}\.SH|(?:00|30)\d{4}\.SZ)$"
SOURCES = {
    "calendar": ("get_trade_cal", "nature_date next_trade_date"),
    "listing": ("get_stock_ipo_listing", "symbol date name issue_price board_type"),
    "first": ("get_stock_ipo_first_day", "symbol date open close turnover"),
    "bid": ("get_stock_ipo_offline_bid", "symbol date investor_name bid_price"),
    "stat": (
        "get_stock_ipo_offline_stat",
        "symbol date investor_type offline_apply_shares offline_issued_shares apply_ratio offline_place_ratio",
    ),
    "pre": ("get_stock_daily_pre", "symbol date open close"),
    "market": ("get_stock_daily_pre", "symbol date close trade_status"),
    "seats": ("get_lhb_detail", "symbol date type side rank agency b_value s_value"),
    "lists": ("get_lhb_list", "symbol date type start_date end_date"),
    "sector": ("get_industry_constituents", "stock_symbol l2_name in_date"),
    "concept": ("get_concept_constituents", "concept_stock date concept"),
    "raw": ("get_stock_daily", "symbol date open close volume limit_up limit_down trade_status"),
}


def digest(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(uuid.uuid4().hex + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def as_number(s):
    return pd.to_numeric(s, errors="coerce").astype(float).replace([np.inf, -np.inf], np.nan)


def aggregate_bid(frame):
    # 每家管理人一票。仅保留价格分布和汇总计数，不缓存身份信息。
    rows = []
    for (symbol, date), g in frame.groupby(["symbol", "date"], sort=True):
        price = as_number(g.bid_price)
        investor = g.investor_name.fillna("").astype(str).str.strip()
        valid = price.gt(0) & investor.ne("")
        med = price[valid].groupby(investor[valid]).median().sort_values()
        rows.append(
            [
                symbol,
                date,
                len(g),
                int(valid.sum()),
                len(med),
                json.dumps(med.tolist(), separators=(",", ":")),
            ]
        )
    return pd.DataFrame(
        rows, columns=["symbol", "date", "bid_rows", "valid_quotes", "managers", "medians"]
    )


def normalize(key, raw, a, b):
    cols = SOURCES[key][1].split()
    require(isinstance(raw, pd.DataFrame), f"{key} 没有返回数据表")
    if raw.empty:
        raw = pd.DataFrame(columns=cols)
    require(set(cols) <= set(raw.columns), f"{key} 缺列，请检查国内 SDK 版本")
    f = raw[cols].copy().rename(columns={"nature_date": "date"})
    if key in ("market", "seats", "lists", "sector", "concept"):
        from context_data import reduce_frame

        return reduce_frame(key, f, a, b)
    for c in ["date", "next_trade_date"]:
        if c in f:
            f[c] = f[c].astype(str).str.replace("-", "", regex=False).str[:8]
    require(f.date.between(a, b).all() and f.date.str.fullmatch(r"\d{8}").all(), f"{key} 越界日期")
    if key == "bid":
        return aggregate_bid(f)
    for c in f.columns:
        if c not in ("symbol", "date", "next_trade_date", "board_type", "name", "investor_type"):
            f[c] = as_number(f[c])
    return f.sort_values([c for c in ["date", "symbol", "investor_type"] if c in f]).reset_index(
        drop=True
    )


class Source:
    """按完整请求做只增缓存，指纹核验失败时停止。离线要求已有完整请求集。"""

    def __init__(self, root, offline=False, refresh=False, pinned=None):
        self.root = Path(root)
        self.offline = offline
        self.refresh = refresh
        self.api = None
        self.calls = []
        self.pinned = pinned

    def get(self, key, a, b, symbols=None, force=False):
        fn, fields = SOURCES[key]
        kw = dict(start_date=a, end_date=b)
        if key == "calendar":
            kw.update(exchange="SH", is_trading_day=1)
        else:
            kw["fields"] = fields.split()
        if symbols is not None:
            kw.update(symbol=sorted(symbols))
            if key in ("raw", "pre"):
                kw["st"] = True
        if key in ("concept", "sector"):
            kw = dict(date=b, fields=fields.split())
            if key == "sector":
                kw.update(level="L2", reference="sws_2021")
        req = digest([3, fn, kw])
        folder = self.root / "blocks" / key
        meta = folder / (req + ".json")
        if self.pinned is not None or (
            not self.refresh and (self.offline or not force) and meta.exists()
        ):
            info = self.pinned.get(req) if self.pinned is not None else json.loads(meta.read_text())
            require(info and re.fullmatch("[a-f0-9]{64}", info["sha256"]), "缺少回放清单或内容摘要无效")
            require(info["request"] == req and info["api"] == fn, "缓存请求不一致")
            blob = (folder / (info["sha256"] + ".csv.gz")).read_bytes()
            require(sha(blob) == info["sha256"], "缓存哈希校验失败")
            frame = pd.read_csv(
                io.BytesIO(gzip.decompress(blob)),
                dtype={
                    c: str
                    for c in [
                        "symbol",
                        "date",
                        "next_trade_date",
                        "investor_type",
                        "in_date",
                        "start_date",
                        "end_date",
                        "type",
                        "concept",
                        "l2_name",
                    ]
                },
                float_precision="round_trip",
            )
            self.calls.append({**info, "source": "cache"})
            return frame
        require(not self.offline, "缺少离线块 " + key + " " + a + " " + b)
        if self.api is None:
            self.api, self.ver = connect()
        raw = safe_call(getattr(self.api, fn), **kw)
        frame = normalize(key, raw, a, b)
        blob = gzip.compress(
            frame.to_csv(index=False, lineterminator="\n").encode(), compresslevel=4, mtime=0
        )
        info = dict(
            api=fn,
            start=a,
            end=b,
            fields=fields,
            request=req,
            symbols=len(symbols or []),
            n_raw=len(raw),
            n_rows=len(frame),
            fetched=stamp(),
            version=self.ver,
            sha256=sha(blob),
        )
        atomic(folder / (info["sha256"] + ".csv.gz"), blob)
        atomic(meta, json.dumps(info, sort_keys=True).encode())
        self.calls.append(dict(**info, source="api"))
        print(f"{key} {a}..{b} {len(raw)} -> {len(frame)}", flush=True)
        return frame

    def block(self, key, a, b, symbols=None, force=False):
        split = self.root / "split" / digest([key, a, b, symbols])
        if self.pinned is not None:
            fn, fields = SOURCES[key]
            kw = dict(start_date=a, end_date=b)
            if key == "calendar":
                kw.update(exchange="SH", is_trading_day=1)
            else:
                kw["fields"] = fields.split()
            require(symbols is None, "分块查询不接受额外股票列表")
            if digest([3, fn, kw]) in self.pinned:
                return self.get(key, a, b)
            require(a < b, "回放清单不完整")
        elif not split.exists():
            try:
                f = self.get(key, a, b, symbols, force)
                # 按上限附近的可疑批次继续拆分，避免静默截断。
                if len(f) < 500000 and self.calls[-1]["n_raw"] not in (
                    50000,
                    100000,
                    200000,
                    500000,
                    1000000,
                ):
                    return f
                self.calls.pop()
            except QualityError as exc:
                if not any(x in str(exc) for x in ("600003", "100008", "[SLOW]")):
                    raise
                if a == b:
                    raise
            require(a < b, "单日批次过大，无法保证完整")
            atomic(split, b"split")
        mid = pd.Timestamp(a) + (pd.Timestamp(b) - pd.Timestamp(a)) // 2
        return pd.concat(
            [
                self.block(key, a, ymd(mid), symbols, force),
                self.block(key, ymd(mid + pd.Timedelta(days=1)), b, symbols, force),
            ],
            ignore_index=True,
        )


def ymd(t):
    return t.strftime("%Y%m%d")


def chunks(first, end, months):
    a = pd.Timestamp(first)
    while ymd(a) <= end:
        nxt = a + pd.DateOffset(months=months)
        yield ymd(a), min(ymd(nxt - pd.Timedelta(days=1)), end)
        a = nxt


def history(src, key, until, update=True):
    start = "20211001" if key in ("stat", "bid") else START
    m = 2 if key == "bid" else 12
    items = []
    for a, b in chunks(start, until, m):
        items.append(src.block(key, a, b, force=update and b == until))
    return pd.concat([x for x in items if len(x)] or items, ignore_index=True)


def master(src, until, update=True):
    tables = {
        k: history(src, k, until, update) for k in ("calendar", "listing", "first", "stat", "bid")
    }
    for k, f in tables.items():
        require(len(f) > 0, k + " 缺失")
        if k not in ("stat", "bid", "calendar"):
            require(not f.duplicated(["symbol", "date"]).any(), k + " 同日重复")
    cal = tables["calendar"].sort_values("date")
    require(cal.date.is_unique and list(cal.next_trade_date)[:-1] == list(cal.date)[1:], "交易日历不连续")
    require(
        ymd(pd.Timestamp(until) - pd.Timedelta(days=15)) <= cal.date.iloc[-1] <= until
        and cal.next_trade_date.iloc[-1] > until,
        "末尾日历缺失",
    )
    return tables


def prices(src, listing, until, update=True):
    # 将一只股票的整段日线放在同一请求内，避免按自然年拼接两种复权基准。
    parts = []
    for a, b in chunks(START, until, 6):
        sel = listing[listing.date.between(a, b) & listing.symbol.str.fullmatch(A_SHARE)]
        symbols = sorted(sel.symbol.unique())
        if not symbols:
            continue
        last = min(until, ymd(pd.Timestamp(b) + pd.Timedelta(days=180)))
        frames = []
        for k in ("pre", "raw"):
            series = []
            for pos in range(0, len(symbols), 90):
                group = symbols[pos : pos + 90]
                f = src.get(k, a, last, group, force=update and last == until)
                require(f.symbol.isin(group).all(), k + " 代码范围不符")
                series.append(f)
            f = pd.concat(series, ignore_index=True)
            require(not f.duplicated(["date", "symbol"]).any(), k + " 行情重复")
            if k == "raw":
                f = f.rename(columns={"open": "raw_open", "close": "raw_close"})
            frames.append(f)
        merged = frames[0].merge(frames[1], on=["symbol", "date"], how="outer", validate="one_to_one")
        parts.append(merged)
    require(bool(parts), "无沪深上市数据")
    result = pd.concat(parts, ignore_index=True).sort_values(["symbol", "date"])
    require(not result.duplicated(["date", "symbol"]).any(), "上市代码跨批重复")
    require(result.date.max() == until, "末日行情未到齐，暂停评级")
    return result.reset_index(drop=True)
