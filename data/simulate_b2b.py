"""Simulate a B2B marketing warehouse (data/b2b_marketing.duckdb).

Kestrel Power Systems is a fictional maker of power generation and grid equipment that sells
to utilities, industrial firms and data centres. The warehouse has the tables a B2B marketing
team usually joins: CRM accounts and contacts, campaigns and their weekly spend, campaign
touchpoints, leads, opportunities and daily web traffic.

It also has the quirks that make real marketing data hard to query:
  * the fiscal year runs April to March and is named after the year it ends in
  * planned budget and actual spend live in different tables
  * a lead's status shows only its current stage, so counting MQLs needs mql_date
  * a handful of internal test accounts sit in the CRM and must be left out
  * events and content syndication have no impressions or clicks

Data covers 1 April 2023 to 31 March 2026 (FY2024 to FY2026). The seed is fixed, so every
run gives the same database.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

SEED = 2026
START = date(2023, 4, 1)
END = date(2026, 3, 31)
DB_PATH = Path(__file__).resolve().parent / "b2b_marketing.duckdb"

REGIONS = {
    "North America": (0.30, ["United States", "Canada"]),
    "Europe": (0.25, ["Germany", "United Kingdom", "France", "Spain", "Italy", "Netherlands"]),
    "Middle East & Africa": (0.15, ["Saudi Arabia", "United Arab Emirates", "South Africa", "Egypt"]),
    "Asia Pacific": (0.22, ["India", "Australia", "Japan", "Indonesia", "Singapore"]),
    "Latin America": (0.08, ["Brazil", "Mexico", "Chile"]),
}
INDUSTRIES = {"utilities": 0.30, "manufacturing": 0.20, "oil_and_gas": 0.15, "data_centres": 0.10,
              "chemicals": 0.09, "mining": 0.08, "transport": 0.08}
PRODUCT_LINES = {
    # mean deal size (USD), lognormal sigma, median sales cycle (days)
    "gas_turbines": (1_800_000, 0.55, 240),
    "grid_solutions": (520_000, 0.60, 160),
    "wind_services": (300_000, 0.55, 120),
    "digital_software": (95_000, 0.65, 75),
}
CHANNELS = {
    # budget range (USD), weeks range, share of campaigns, MQL rate, win rate, lead yield per $1k
    "paid_search": ((30_000, 80_000), (8, 13), 0.20, 0.32, 0.27, 0.55),
    "paid_social": ((20_000, 60_000), (4, 9), 0.17, 0.18, 0.19, 0.70),
    "display": ((15_000, 40_000), (4, 9), 0.10, 0.14, 0.17, 0.45),
    "email": ((2_000, 8_000), (1, 4), 0.16, 0.28, 0.24, 3.50),
    "webinar": ((10_000, 25_000), (2, 5), 0.14, 0.45, 0.30, 1.40),
    "trade_show": ((80_000, 200_000), (1, 2), 0.08, 0.55, 0.36, 0.22),
    "content_syndication": ((20_000, 50_000), (6, 11), 0.15, 0.24, 0.20, 0.90),
}
TOUCH_TYPES = {
    "paid_search": ["ad_click", "form_fill"],
    "paid_social": ["ad_click", "form_fill"],
    "display": ["ad_click", "form_fill"],
    "email": ["email_click", "form_fill"],
    "webinar": ["webinar_registered", "webinar_attended"],
    "trade_show": ["booth_visit", "meeting_booked"],
    "content_syndication": ["content_download"],
}
LEAD_TOUCHES = {"form_fill", "webinar_attended", "booth_visit", "meeting_booked", "content_download"}
OTHER_SOURCES = {  # lead sources with no campaign: share of these leads, MQL rate, win rate
    "website_organic": (0.50, 0.38, 0.29),
    "sales_prospecting": (0.30, 0.50, 0.22),
    "partner_referral": (0.20, 0.60, 0.40),
}
JOB_LEVELS = {"C-suite": 0.06, "VP": 0.12, "Director": 0.22, "Manager": 0.30, "Individual contributor": 0.30}
LEVEL_MQL_LIFT = {"C-suite": 1.3, "VP": 1.25, "Director": 1.15, "Manager": 1.0, "Individual contributor": 0.75}
FUNCTIONS = ["engineering", "operations", "procurement", "finance", "IT"]
OPEN_STAGES = ["prospecting", "qualification", "proposal", "negotiation"]

NAME_A = ["Blue", "Iron", "Silver", "North", "Granite", "Summit", "Harbour", "Cedar", "Falcon", "Meridian",
          "Atlas", "Crescent", "Pioneer", "Vertex", "Orion", "Sterling", "Coastal", "Highland", "Riverbend", "Solace",
          "Aurora", "Bright", "Copper", "Delta", "Evergreen", "Frontier", "Golden", "Horizon", "Ivory", "Juniper"]
NAME_B = ["Energy", "Power", "Utilities", "Industries", "Manufacturing", "Data", "Resources", "Chemicals",
          "Logistics", "Grid", "Minerals", "Systems", "Fuels", "Networks", "Holdings", "Generation"]
NAME_C = ["Ltd", "Inc", "GmbH", "SA", "Group", "Corp", "plc", "Pty", "LLC", "AG"]


def fiscal_year(d: date) -> int:
    return d.year + 1 if d.month >= 4 else d.year


def fiscal_quarter(d: date) -> int:
    return ((d.month - 4) % 12) // 3 + 1


def rand_date(rng, lo: date, hi: date) -> date:
    return lo + timedelta(days=int(rng.integers(0, (hi - lo).days + 1)))


def make_accounts(rng) -> pd.DataFrame:
    n = 1200
    region_names = list(REGIONS)
    region_p = [REGIONS[r][0] for r in region_names]
    names, seen = [], set()
    while len(names) < n:
        nm = f"{rng.choice(NAME_A)} {rng.choice(NAME_B)} {rng.choice(NAME_C)}"
        if nm not in seen:
            seen.add(nm)
            names.append(nm)
    regions = rng.choice(region_names, size=n, p=region_p)
    countries = [rng.choice(REGIONS[r][1]) for r in regions]
    band = rng.choice(["1-500", "501-5000", "5001+"], size=n, p=[0.45, 0.38, 0.17])
    target_p = np.select([band == "5001+", band == "501-5000"], [0.40, 0.14], 0.04)
    acc = pd.DataFrame({
        "account_id": [f"A{i:04d}" for i in range(1, n + 1)],
        "account_name": names,
        "industry": rng.choice(list(INDUSTRIES), size=n, p=list(INDUSTRIES.values())),
        "region": regions,
        "country": countries,
        "employee_band": band,
        "is_target_account": rng.random(n) < target_p,
        "is_test": False,
        "created_date": [rand_date(rng, date(2015, 1, 1), date(2025, 12, 31)) for _ in range(n)],
    })
    tests = pd.DataFrame({
        "account_id": [f"A{i:04d}" for i in range(n + 1, n + 7)],
        "account_name": ["TEST Account Do Not Use", "Kestrel Internal QA", "Demo Utility (Sandbox)",
                         "TEST Data Centre", "Sales Training Account", "Kestrel Internal Demo"],
        "industry": ["utilities", "manufacturing", "utilities", "data_centres", "utilities", "oil_and_gas"],
        "region": ["North America", "Europe", "Asia Pacific", "North America", "Europe", "Middle East & Africa"],
        "country": ["United States", "Germany", "India", "United States", "United Kingdom", "United Arab Emirates"],
        "employee_band": ["5001+"] * 6,
        "is_target_account": [True, False, True, False, False, True],
        "is_test": True,
        "created_date": [date(2023, 5, 2)] * 6,
    })
    return pd.concat([acc, tests], ignore_index=True)


def make_contacts(rng, accounts: pd.DataFrame) -> pd.DataFrame:
    size = accounts["employee_band"].map({"1-500": 4, "501-5000": 8, "5001+": 15}).to_numpy()
    counts = rng.poisson(size)
    counts[accounts["is_test"].to_numpy()] = 6
    rows = []
    cid = 0
    for acc_id, k in zip(accounts["account_id"], counts):
        for _ in range(max(int(k), 1)):
            cid += 1
            rows.append((f"P{cid:05d}", acc_id,
                         rng.choice(list(JOB_LEVELS), p=list(JOB_LEVELS.values())),
                         rng.choice(FUNCTIONS),
                         rand_date(rng, date(2019, 1, 1), date(2026, 3, 1)),
                         bool(rng.random() < 0.82)))
    return pd.DataFrame(rows, columns=["contact_id", "account_id", "job_level", "job_function",
                                       "created_date", "email_opt_in"])


def make_campaigns(rng) -> pd.DataFrame:
    rows = []
    cid = 0
    q_start = START
    lines = list(PRODUCT_LINES)
    theme = {"gas_turbines": "Turbine Efficiency", "grid_solutions": "Grid Modernisation",
             "wind_services": "Wind Fleet Uptime", "digital_software": "Asset Performance Software"}
    label = {"paid_search": "Search", "paid_social": "Social", "display": "Display", "email": "Nurture Email",
             "webinar": "Webinar", "trade_show": "Trade Show", "content_syndication": "Content Syndication"}
    chan = list(CHANNELS)
    chan_p = np.array([CHANNELS[c][2] for c in chan])
    chan_p = chan_p / chan_p.sum()
    while q_start <= END:
        q_end = (pd.Timestamp(q_start) + pd.DateOffset(months=3) - pd.Timedelta(days=1)).date()
        for _ in range(int(rng.integers(11, 15))):
            cid += 1
            ch = rng.choice(chan, p=chan_p)
            (blo, bhi), (wlo, whi) = CHANNELS[ch][0], CHANNELS[ch][1]
            line = rng.choice(lines, p=[0.25, 0.30, 0.20, 0.25])
            region = "Global" if rng.random() < 0.35 else rng.choice(list(REGIONS))
            start = rand_date(rng, q_start, q_end - timedelta(days=14))
            start = start + timedelta(days=(7 - start.weekday()) % 7)
            weeks = int(rng.integers(wlo, whi + 1))
            end = min(start + timedelta(weeks=weeks) - timedelta(days=1), END)
            fy, fq = fiscal_year(start), fiscal_quarter(start)
            region_tag = "Global" if region == "Global" else {
                "North America": "NA", "Europe": "EU", "Middle East & Africa": "MEA",
                "Asia Pacific": "APAC", "Latin America": "LATAM"}[region]
            rows.append((f"C{cid:03d}", f"FY{fy % 100} Q{fq} {theme[line]} {label[ch]} {region_tag}",
                         ch, line, region, start, end,
                         float(round(rng.uniform(blo, bhi), -2))))
        q_start = (pd.Timestamp(q_start) + pd.DateOffset(months=3)).date()
    camp = pd.DataFrame(rows, columns=["campaign_id", "campaign_name", "channel", "product_line", "region",
                                       "start_date", "end_date", "budget_usd"])
    camp = camp[camp["start_date"] <= END].reset_index(drop=True)
    dup = camp.groupby("campaign_name").cumcount()
    camp.loc[dup > 0, "campaign_name"] += " " + (dup[dup > 0] + 1).astype(str)
    return camp


def make_spend(rng, campaigns: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c in campaigns.itertuples():
        weeks = pd.date_range(c.start_date, c.end_date, freq="W-MON")
        if len(weeks) == 0:
            weeks = pd.DatetimeIndex([pd.Timestamp(c.start_date)])
        actual = c.budget_usd * rng.uniform(0.88, 1.15)
        w = rng.gamma(4.0, 1.0, size=len(weeks))
        spend = actual * w / w.sum()
        for wk, s in zip(weeks, spend):
            s = round(float(s), 2)
            imp = clicks = None
            if c.channel in ("paid_search", "paid_social", "display"):
                cpm = {"paid_search": 45.0, "paid_social": 11.0, "display": 6.5}[c.channel]
                ctr = {"paid_search": 0.045, "paid_social": 0.009, "display": 0.0022}[c.channel]
                imp = int(s / cpm * 1000 * rng.uniform(0.85, 1.15))
                clicks = int(rng.binomial(imp, ctr * rng.uniform(0.8, 1.2)))
            elif c.channel == "email":
                clicks = int(s / 2.2 * rng.uniform(0.8, 1.2))
            rows.append((c.campaign_id, wk.date(), s, imp, clicks))
    return pd.DataFrame(rows, columns=["campaign_id", "week_start", "spend_usd", "impressions", "clicks"])


def make_funnel(rng, accounts, contacts, campaigns, spend):
    acc = accounts.set_index("account_id")
    con_region = contacts["account_id"].map(acc["region"]).to_numpy()
    con_target = contacts["account_id"].map(acc["is_target_account"]).to_numpy()
    con_test = contacts["account_id"].map(acc["is_test"]).to_numpy()
    con_ids = contacts["contact_id"].to_numpy()
    con_level = contacts["job_level"].to_numpy()
    camp_spend = spend.groupby("campaign_id")["spend_usd"].sum()

    touches, leads = [], []
    lead_open = {}
    tid = lid = 0

    def new_lead(contact_idx, created, source, campaign_id, product_line):
        nonlocal lid
        lid += 1
        leads.append(dict(lead_id=f"L{lid:05d}", contact_idx=contact_idx, created_date=created,
                          lead_source=source, lead_source_campaign_id=campaign_id, product_line=product_line))

    for c in campaigns.itertuples():
        ch = c.channel
        eligible = np.where((con_region == c.region) | (c.region == "Global"))[0]
        eligible = eligible[~con_test[eligible]]
        weight = np.where(con_target[eligible], 3.0 if ch in ("trade_show", "webinar") else 1.6, 1.0)
        weight = weight / weight.sum()
        n_leads = rng.poisson(camp_spend[c.campaign_id] / 1000 * CHANNELS[ch][5])
        n_touch = int(n_leads * rng.uniform(2.5, 4.0)) + 5
        picks = rng.choice(eligible, size=n_touch, p=weight)
        n_days = (c.end_date - c.start_date).days
        lead_types = [t for t in TOUCH_TYPES[ch] if t in LEAD_TOUCHES]
        other_types = [t for t in TOUCH_TYPES[ch] if t not in LEAD_TOUCHES] or lead_types
        for j, ci in enumerate(picks):
            tid += 1
            when = c.start_date + timedelta(days=int(rng.integers(0, n_days + 1)))
            is_lead_touch = j < n_leads
            ttype = rng.choice(lead_types) if is_lead_touch else rng.choice(other_types)
            touches.append((f"T{tid:06d}", con_ids[ci], c.campaign_id, when, ttype))
            if is_lead_touch:
                last = lead_open.get(ci)
                if last is None or (when - last).days > 180:
                    lead_open[ci] = when
                    new_lead(ci, when, "campaign", c.campaign_id, c.product_line)

    n_campaign_leads = len(leads)
    n_other = int(n_campaign_leads * 0.55)
    src_names = list(OTHER_SOURCES)
    src_p = [OTHER_SOURCES[s][0] for s in src_names]
    real = np.where(~con_test)[0]
    for _ in range(n_other):
        ci = int(rng.choice(real))
        when = rand_date(rng, START, END)
        new_lead(ci, when, str(rng.choice(src_names, p=src_p)), None,
                 str(rng.choice(list(PRODUCT_LINES), p=[0.25, 0.30, 0.20, 0.25])))

    # internal test accounts: a few leads and touches from QA runs
    test_idx = np.where(con_test)[0]
    test_campaigns = campaigns.sample(8, random_state=SEED)
    for c in test_campaigns.itertuples():
        for ci in rng.choice(test_idx, size=4, replace=False):
            tid += 1
            when = c.start_date + timedelta(days=1)
            touches.append((f"T{tid:06d}", con_ids[ci], c.campaign_id, when, "form_fill"))
            new_lead(int(ci), when, "campaign", c.campaign_id, c.product_line)

    touch_df = pd.DataFrame(touches, columns=["touch_id", "contact_id", "campaign_id", "touch_date", "touch_type"])
    camp_channel = campaigns.set_index("campaign_id")["channel"]

    lead_rows, opp_rows = [], []
    oid = 0
    for ld in leads:
        ci = ld["contact_idx"]
        acc_id = contacts.at[ci, "account_id"]
        a = acc.loc[acc_id]
        if ld["lead_source"] == "campaign":
            ch = camp_channel[ld["lead_source_campaign_id"]]
            p_mql, p_win = CHANNELS[ch][3], CHANNELS[ch][4]
        else:
            _, p_mql, p_win = OTHER_SOURCES[ld["lead_source"]]
        p_mql = min(0.95, p_mql * LEVEL_MQL_LIFT[con_level[ci]] * (1.15 if a.is_target_account else 1.0))
        created = ld["created_date"]
        mql = sql = None
        status = "open"
        if a.is_test:
            mql = created + timedelta(days=2)
            status = "mql"
        elif rng.random() < p_mql:
            mql = created + timedelta(days=int(rng.exponential(9)) + 1)
            status = "mql"
            if mql <= END and rng.random() < 0.42:
                sql = mql + timedelta(days=int(rng.exponential(8)) + 1)
                status = "sql"
            elif rng.random() < 0.35:
                status = "disqualified"
        else:
            status = "disqualified" if rng.random() < 0.45 else "open"
        if mql and mql > END:
            mql, sql, status = None, None, "open"
        if sql and sql > END:
            sql, status = None, "mql"

        opp_created = None
        if sql and rng.random() < 0.72:
            opp_created = sql + timedelta(days=int(rng.exponential(6)) + 1)
            if opp_created > END:
                opp_created = None
        if opp_created:
            status = "converted"
            oid += 1
            opp_rows.append(make_opp(rng, oid, acc_id, a, ld["lead_id"], ld["lead_source_campaign_id"],
                                     ld["product_line"], opp_created, p_win))
        score = int(np.clip(rng.normal(45 + (25 if mql else 0) + (15 if sql else 0), 12), 1, 100))
        lead_rows.append((ld["lead_id"], contacts.at[ci, "contact_id"], created, ld["lead_source"],
                          ld["lead_source_campaign_id"], status, mql, sql, score))

    # sales-sourced opportunities with no lead or campaign
    real_acc = accounts[~accounts["is_test"]]
    for _ in range(int(oid * 0.22)):
        oid += 1
        a = real_acc.iloc[int(rng.integers(0, len(real_acc)))]
        line = str(rng.choice(list(PRODUCT_LINES), p=[0.30, 0.30, 0.20, 0.20]))
        opp_rows.append(make_opp(rng, oid, a.account_id, a, None, None, line,
                                 rand_date(rng, START, END - timedelta(days=5)), 0.24))
    # test-account opportunities with placeholder amounts
    for i, acc_id in enumerate(accounts.loc[accounts["is_test"], "account_id"]):
        for k in range(3):
            oid += 1
            created = date(2023, 6, 1) + timedelta(days=150 * k + 20 * i)
            stage = ["closed_won", "closed_lost", "proposal"][k]
            opp_rows.append(dict(opportunity_id=f"O{oid:05d}", account_id=acc_id, source_lead_id=None,
                                 primary_campaign_id=str(test_campaigns.iloc[(i + k) % 8].campaign_id),
                                 product_line="gas_turbines", created_date=created,
                                 close_date=None if stage == "proposal" else created + timedelta(days=30),
                                 stage=stage, amount_usd=5_000_000.0))

    lead_df = pd.DataFrame(lead_rows, columns=["lead_id", "contact_id", "created_date", "lead_source",
                                               "lead_source_campaign_id", "lead_status", "mql_date", "sql_date",
                                               "lead_score"])
    opp_df = pd.DataFrame(opp_rows)
    return touch_df, lead_df, opp_df


def make_opp(rng, oid, acc_id, a, lead_id, campaign_id, line, created, p_win):
    mean, sigma, cycle = PRODUCT_LINES[line]
    size_mult = {"1-500": 0.55, "501-5000": 1.0, "5001+": 1.7}[a.employee_band]
    amount = float(round(mean * size_mult * rng.lognormal(-sigma ** 2 / 2, sigma), -2))
    p_win = min(0.8, p_win * (1.25 if a.is_target_account else 1.0))
    days = int(cycle * rng.lognormal(-0.08, 0.4))
    close = created + timedelta(days=max(days, 14))
    if close > END:
        progress = (END - created).days / max(days, 1)
        stage = OPEN_STAGES[min(int(progress * 4), 3)]
        close = None
    else:
        stage = "closed_won" if rng.random() < p_win else "closed_lost"
        if stage == "closed_lost" and rng.random() < 0.5:
            close = created + timedelta(days=max(int(days * rng.uniform(0.3, 0.9)), 7))
    return dict(opportunity_id=f"O{oid:05d}", account_id=acc_id, source_lead_id=lead_id,
                primary_campaign_id=campaign_id, product_line=line, created_date=created,
                close_date=close, stage=stage, amount_usd=amount)


def make_web_traffic(rng, spend, campaigns) -> pd.DataFrame:
    days = pd.date_range(START, END, freq="D")
    chan_spend = spend.merge(campaigns[["campaign_id", "channel"]], on="campaign_id")
    weekly = chan_spend.groupby(["channel", "week_start"])["spend_usd"].sum()
    rows = []
    base = {"organic_search": 2600, "direct": 1500, "referral": 380, "paid_search": 0, "paid_social": 0, "email": 0}
    engage = {"organic_search": 0.58, "direct": 0.63, "referral": 0.52, "paid_search": 0.49,
              "paid_social": 0.27, "email": 0.66}
    form_rate = {"organic_search": 0.009, "direct": 0.012, "referral": 0.010, "paid_search": 0.018,
                 "paid_social": 0.005, "email": 0.021}
    for d in days:
        t = (d.date() - START).days / 365.0
        dow = 0.45 if d.weekday() >= 5 else 1.0
        wk = (d - pd.Timedelta(days=d.weekday())).date()
        for ch in base:
            if ch in ("paid_search", "paid_social", "email"):
                s = weekly.get((ch, wk), 0.0)
                mean = s / 7 / {"paid_search": 6.2, "paid_social": 2.4, "email": 1.6}[ch] + 20
            else:
                mean = base[ch] * (1 + 0.12 * t) * (1 + 0.08 * np.sin(2 * np.pi * (d.day_of_year / 365.0)))
            sessions = int(rng.poisson(max(mean * dow, 1)))
            engaged = int(rng.binomial(sessions, engage[ch]))
            forms = int(rng.binomial(engaged, form_rate[ch] * 1.6))
            rows.append((d.date(), ch, sessions, engaged, forms))
    return pd.DataFrame(rows, columns=["traffic_date", "channel", "sessions", "engaged_sessions",
                                       "form_submissions"])


def build() -> None:
    rng = np.random.default_rng(SEED)
    accounts = make_accounts(rng)
    contacts = make_contacts(rng, accounts)
    campaigns = make_campaigns(rng)
    spend = make_spend(rng, campaigns)
    touches, leads, opps = make_funnel(rng, accounts, contacts, campaigns, spend)
    web = make_web_traffic(rng, spend, campaigns)

    if DB_PATH.exists():
        DB_PATH.unlink()
    con = duckdb.connect(str(DB_PATH))
    ddl = {
        "accounts": "account_id VARCHAR PRIMARY KEY, account_name VARCHAR, industry VARCHAR, region VARCHAR, "
                    "country VARCHAR, employee_band VARCHAR, is_target_account BOOLEAN, is_test BOOLEAN, "
                    "created_date DATE",
        "contacts": "contact_id VARCHAR PRIMARY KEY, account_id VARCHAR, job_level VARCHAR, job_function VARCHAR, "
                    "created_date DATE, email_opt_in BOOLEAN",
        "campaigns": "campaign_id VARCHAR PRIMARY KEY, campaign_name VARCHAR, channel VARCHAR, product_line VARCHAR, "
                     "region VARCHAR, start_date DATE, end_date DATE, budget_usd DECIMAL(12,2)",
        "campaign_spend_weekly": "campaign_id VARCHAR, week_start DATE, spend_usd DECIMAL(12,2), "
                                 "impressions BIGINT, clicks BIGINT",
        "touchpoints": "touch_id VARCHAR PRIMARY KEY, contact_id VARCHAR, campaign_id VARCHAR, touch_date DATE, "
                       "touch_type VARCHAR",
        "leads": "lead_id VARCHAR PRIMARY KEY, contact_id VARCHAR, created_date DATE, lead_source VARCHAR, "
                 "lead_source_campaign_id VARCHAR, lead_status VARCHAR, mql_date DATE, sql_date DATE, "
                 "lead_score INTEGER",
        "opportunities": "opportunity_id VARCHAR PRIMARY KEY, account_id VARCHAR, source_lead_id VARCHAR, "
                         "primary_campaign_id VARCHAR, product_line VARCHAR, created_date DATE, close_date DATE, "
                         "stage VARCHAR, amount_usd DECIMAL(14,2)",
        "web_traffic_daily": "traffic_date DATE, channel VARCHAR, sessions INTEGER, engaged_sessions INTEGER, "
                             "form_submissions INTEGER",
    }
    frames = {"accounts": accounts, "contacts": contacts, "campaigns": campaigns, "campaign_spend_weekly": spend,
              "touchpoints": touches, "leads": leads, "opportunities": opps, "web_traffic_daily": web}
    for name, cols in ddl.items():
        con.execute(f"CREATE TABLE {name} ({cols})")
        df = frames[name]
        con.register("df", df)
        con.execute(f"INSERT INTO {name} SELECT * FROM df ORDER BY 1")
        con.unregister("df")
        print(f"{name:<24}{len(df):>9,} rows")
    con.close()
    print(f"wrote data/{DB_PATH.name}")


if __name__ == "__main__":
    build()
