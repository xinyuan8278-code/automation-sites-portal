#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修正总览页里两个失效外站的登记链接，并按各站真实更新节奏校正「今日统计」。

源站 build_site_portal.py 仍登记着旧地址：
  #10 美股科技日报  https://ebebb8d7df4a444ebbfa915d90746281.app.workbuddy.host/?sharecode=R2KQXOIQVV  (404)
  #3  美债收益率监控 https://us-treasury-monitor.netlify.app                                           (404)
实际现地址（均已迁 GitHub Pages）：
  #10 https://xinyuan8278-code.github.io/us-tech-morning-report/
  #3  https://xinyuan8278-code.github.io/us-treasury-monitor/

本脚本在镜像同步时对抓回的 index.html 做定点校正（对源站已改对的部分自动跳过，幂等）：
1. #10 / #3 行改为新地址 + ext 正常状态（Last-Modified / 数据日期取自真实站点）。
2. 今日统计按真实节奏重排（以页面标题的生成时间为准）：
   - #10 美股科技日报：每日 07:30（LM 是当天=成功；未更新且过点=失败；未到点=未到时间）
   - #3  美债收益率监控：每周一/三/五 09:30
   - #1  美联储官员言论监测：每日 09:30 前（避免每天早间更新尚未推送时的误报失败）
3. 同步修正 todaybar / 各栏目头部 / 需要关注告警 / KPI / 页脚外部托管说明。

用法: python3 tools/patch_portal.py index.html
"""
import datetime
import email.utils
import re
import sys
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
TZ8 = datetime.timezone(datetime.timedelta(hours=8))

OLD_HOST_10 = "ebebb8d7df4a444ebbfa915d90746281.app.workbuddy.host"
OLD_APP_10 = "us-tech-morning-report.app.workbuddy.host"
OLD_NETLIFY_3 = "https://us-treasury-monitor.netlify.app"
NEW_URL_10 = "https://xinyuan8278-code.github.io/us-tech-morning-report/"
NEW_URL_3 = "https://xinyuan8278-code.github.io/us-treasury-monitor/"
FEED_URL = "https://xinyuan8278-code.github.io/fed-officials-watch/?v=1210"

# 需要重建行（旧链接→新链接）的站点
SITES = [
    {
        "no": 10,
        "name": "美股科技日报",
        "tier": "最重要",
        "tm": "07:30",
        "days": "daily",
        "chip_text": "日更",
        "chip_cls": "d",
        "plan": "每日早 07:30 更新（本机无流水线）",
        "plan2": "外部托管，无本机定时任务",
        "note": "已迁 GitHub Pages 托管（原 Workbuddy 应用链接停用，原 netlify 站已迁出）；每日早 07:30 更新，"
                "页面标题「美股科技板块前一交易日行情日报」；更新判断看 HTTP Last-Modified，「数据截至」取 data.js 的交易日",
        "url": NEW_URL_10,
        "data_url": NEW_URL_10 + "data.js",
        "old_marker": OLD_HOST_10.lower(),
    },
    {
        "no": 3,
        "name": "美债收益率监控（5Y/10Y/20Y）",
        "tier": "次重要",
        "tm": "09:30",
        "days": "MWF",
        "chip_text": "周更",
        "chip_cls": "w",
        "plan": "每周一、三、五 09:30（本机无流水线）",
        "plan2": "外部托管，无本机定时任务",
        "note": "已迁 GitHub Pages 托管（原 netlify 站停用）；页面日期由 JS 注入，更新判断看 HTTP Last-Modified，"
                "「数据截至」取 data.js 的 latest.date（美东）",
        "url": NEW_URL_3,
        "data_url": NEW_URL_3 + "data.js",
        "old_marker": "us-treasury-monitor.netlify.app",
    },
]
OLD_REPLACE = [
    ("https://" + OLD_HOST_10 + "/?sharecode=R2KQXOIQVV", NEW_URL_10),
    (OLD_HOST_10, "xinyuan8278-code.github.io/us-tech-morning-report"),
    (OLD_APP_10, "xinyuan8278-code.github.io/us-tech-morning-report"),
    (OLD_NETLIFY_3, NEW_URL_3),
]

# 仅校正今日统计判定（行本身已正确）的站点
STATS_ONLY = [
    {
        "no": 1,
        "name": "美联储官员言论监测",
        "tier": "最不重要",
        "tm": "09:30",
        "days": "daily",
        "url": FEED_URL,
    },
]


def shift_num(s, pattern, delta, what):
    m = re.search(pattern, s)
    if not m:
        raise SystemExit("patch: missing %s" % what)
    return s[: m.start(1)] + str(int(m.group(1)) + delta) + s[m.end(1):]


def fmt_age(dt):
    secs = max(0, (datetime.datetime.now(TZ8) - dt).total_seconds())
    if secs < 3600:
        return "%d 分钟前" % int(secs // 60)
    if secs < 86400:
        return "%d 小时前" % int(secs // 3600)
    return "%d 天前" % int(secs // 86400)


def fetch_url(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_lm(url):
    """返回 (原始 Last-Modified, 北京 datetime 或 None)。带重试，HEAD 失败时降级 GET。"""
    for i in range(3):
        try:
            req = urllib.request.Request(url, method="HEAD", headers=UA)
            r = urllib.request.urlopen(req, timeout=20)
            h = (r.headers.get("Last-Modified") or "").strip()
            if h:
                return h, email.utils.parsedate_to_datetime(h).astimezone(TZ8)
        except Exception as e:  # noqa: BLE001
            print("patch: warn HEAD failed %s (try %d): %s" % (url, i + 1, e))
            time.sleep(1 + i)
    try:
        r = fetch_url(url, 25)
        h = (r.headers.get("Last-Modified") or "").strip()
        r.close()
        if h:
            return h, email.utils.parsedate_to_datetime(h).astimezone(TZ8)
    except Exception as e:  # noqa: BLE001
        print("patch: warn GET fallback failed %s: %s" % (url, e))
    return "", None


def fetch_data(site):
    """返回 (asof, asof_label, extra)。带重试。"""
    txt = ""
    for i in range(3):
        try:
            txt = fetch_url(site["data_url"], 25).read().decode("utf-8", "ignore")
            if txt:
                break
        except Exception as e:  # noqa: BLE001
            print("patch: warn data fetch failed for #%s (try %d): %s" % (site["no"], i + 1, e))
            time.sleep(1 + i)
    if site["no"] == 10:
        m = re.search(r"（(\d{4}-\d{2}-\d{2})\s*更新：对应美股交易日\s*(\d{4}-\d{2}-\d{2})）", txt)
        return (m.group(2) if m else ""), "（美股交易日）", ""
    m = re.search(r'"generatedAt"\s*:\s*"([^"]+)"', txt)
    extra = m.group(1) if m else ""
    m = re.search(r'"latest"\s*:\s*\{[^{}]*?"date"\s*:\s*"(\d{4}-\d{2}-\d{2})"', txt, re.S)
    return (m.group(1) if m else ""), "（美东）", extra


def build_row(site, httpdate, lm_str, age, asof, asof_label, extra):
    note = site["note"]
    hay = ("%d %s %s %s %s %s 中文 %s 无门禁 正常 外部（last-modified） 数据截至 %s 网站 站点 链接 口令 密码 更新"
           % (site["no"], site["name"], note, site["plan"], site["url"], site["tier"], site["chip_text"], asof))
    hay = re.sub(r"\s+", " ", hay).replace("&", "&amp;").replace('"', "&quot;")
    subs = '<div class="sub">数据截至 %s%s</div>' % (asof or "—", asof_label)
    subs += '<div class="sub">来源：HTTP Last-Modified（%s）%s</div>' % (
        httpdate, ("；data.js generatedAt %s" % extra) if extra else "")
    subs += '<div class="sub">本机无流水线，页面自身不显示更新日志</div>'
    return (
        '<tr data-tier="{tier}" data-freq="{freq}" data-pw="无门禁" data-level="ext" data-hay="{hay}" class="">'
        '<td class="c no">{no}</td><td class="c nowrap"><span class="lang">中文</span></td>'
        '<td><div class="nm">{name} <span class="ok">● 在线</span></div><div class="note">{note}</div></td>'
        '<td class="c"><span class="chip {cls}">{chip}</span><div class="sub">{plan}</div>'
        '<div class="sub">{plan2}</div></td>'
        '<td class="lastcell"><div class="lu-wrap"><span class="lu">{lm}</span><span class="age">{age}</span>'
        '<span class="badge v-ext">外部（Last-Modified）</span></div>{subs}</td>'
        '<td class="c"><a href="{url}" target="_blank" rel="noopener">打开 ↗</a><div class="url">{url}</div></td>'
        '<td class="c"><span class="muted">无门禁</span></td></tr>'
    ).format(tier=site["tier"], freq=("日更" if site["days"] == "daily" else "周更"), hay=hay,
             no=site["no"], name=site["name"], note=note,
             cls=site["chip_cls"], chip=site["chip_text"], plan=site["plan"], plan2=site["plan2"],
             lm=lm_str, age=age, subs=subs, url=site["url"])


def get_row(s, no):
    m = re.search(r'<tr\b[^>]*>(?:(?!</tr>).)*?<td class="c no">%d</td>.*?</tr>' % no, s, re.S)
    if not m:
        raise SystemExit("patch: row #%d not found" % no)
    return m


def days_due(spec, d):
    if spec.get("days", "daily") == "daily":
        return True
    return d.weekday() in (0, 2, 4)  # 周一/三/五


def classify(spec, lm_dt, build_dt):
    """返回 'none' | 'ok' | 'fail' | 'late'。"""
    if not days_due(spec, build_dt):
        return "none"
    if lm_dt and lm_dt.date() == build_dt.date():
        return "ok"
    hh, mm = [int(x) for x in spec["tm"].split(":")]
    due = build_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return "fail" if build_dt >= due else "late"


def anchor_html(spec, url, q):
    why = '<span class="why">已过更新时间仍无成功记录</span>' if q == "fail" else ""
    return ('<a href="%s" target="_blank" rel="noopener" title="%s">%s<span class="tm">%s</span>%s</a>'
            % (url, url, spec["name"], spec["tm"], why))


def anchor_name(a):
    m = re.match(r"<a\b[^>]*>([^<]+)", a)
    return m.group(1).strip() if m else ""


def anchor_tm(a):
    m = re.search(r'<span class="tm">([^<]*)</span>', a)
    return m.group(1) if m else "00:00"


def get_cols(tb):
    cols = {}
    for key in ("ok", "fail", "late", "unk"):
        m = re.search(r'<div class="dcol d-%s"><h4>(.*?)</h4>(.*?)</div>' % key, tb, re.S)
        if not m:
            raise SystemExit("patch: todaybar column d-%s not found" % key)
        cols[key] = {"h4": m.group(1), "anchors": re.findall(r"<a\b[^>]*>.*?</a>", m.group(2), re.S),
                     "span": m.group(0)}
    return cols


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
    orig_text = open(path, encoding="utf-8").read()
    s = orig_text

    tm = re.search(r"<title>[^<]*?(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", s)
    if not tm:
        raise SystemExit("patch: build time not found in <title>")
    build_dt = datetime.datetime.strptime(tm.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=TZ8)

    fixed, metas = [], {}
    # ---- 1) 逐站重建行（旧链接失效的） ----
    for site in SITES:
        m = get_row(s, site["no"])
        row = m.group(0)
        needs_fix = (site["url"] not in row) or ("探活失败" in row) or ('data-level="bad"' in row)
        if needs_fix:
            httpdate, lm_dt = fetch_lm(site["url"])
            asof, asof_label, extra = fetch_data(site)
            if lm_dt:
                lm_str, age = lm_dt.strftime("%Y-%m-%d %H:%M"), fmt_age(lm_dt)
            else:
                lm_str, age = "—", "—"
            new_row = build_row(site, httpdate or "—", lm_str, age, asof, asof_label, extra)
            s = s[: m.start()] + new_row + s[m.end():]
            fixed.append(site)
            metas[site["no"]] = (lm_dt, asof)
            print("patch: #%d %s -> %s (Last-Modified %s, 数据截至 %s)" % (site["no"], site["name"], site["url"], lm_str, asof))
        else:
            _, lm_dt = fetch_lm(site["url"])
            metas[site["no"]] = (lm_dt, "")

    # ---- 2) 今日统计（含 #1 / #3 / #10 真实节奏） ----
    tb_m = re.search(r'<div class="todaybar">.*?(?=<div class="kpis">)', s, re.S)
    if not tb_m:
        raise SystemExit("patch: todaybar not found")
    tb = tb_m.group(0)
    cols = get_cols(tb)
    managed = []
    for site in SITES:
        lm_dt, _ = metas[site["no"]]
        managed.append((site, site["url"], classify(site, lm_dt, build_dt)))
    for site in STATS_ONLY:
        _, lm_dt = fetch_lm(site["url"])
        managed.append((site, site["url"], classify(site, lm_dt, build_dt)))

    names = {sp["name"] for sp, _, _ in managed}
    orig = {}
    for key, col in cols.items():
        for a in col["anchors"]:
            n = anchor_name(a)
            if n in names:
                orig[n] = key
        col["anchors"] = [a for a in col["anchors"] if anchor_name(a) not in names]

    for spec, url, target in managed:
        if target == "none":
            continue
        ins = anchor_html(spec, url, target)
        arr = cols[target]["anchors"]
        pos = len(arr)
        for i, a in enumerate(arr):
            if anchor_tm(a) > spec["tm"]:
                pos = i
                break
        arr.insert(pos, ins)

    counts = {}
    for key, col in cols.items():
        n = len(col["anchors"])
        counts[key] = n
        h4 = re.sub(r"<b>\d+</b>", "<b>%d</b>" % n, col["h4"], count=1)
        span = '<div class="dcol d-%s"><h4>%s</h4>%s</div>' % (key, h4, "".join(col["anchors"]))
        tb = tb.replace(col["span"], span, 1)

    due_n = counts["ok"] + counts["fail"] + counts["late"]
    today = re.search(r'<span class="today">.*?</span>', tb, re.S).group(0)
    today_new = re.sub(r"应更新 <b>\d+</b>", "应更新 <b>%d</b>" % due_n, today)
    today_new = re.sub(r'<i class="t-ok">\d+</i>', '<i class="t-ok">%d</i>' % counts["ok"], today_new)
    today_new = re.sub(r'<i class="t-bad">\d+</i>', '<i class="t-bad">%d</i>' % counts["fail"], today_new)
    today_new = re.sub(r'<i class="t-late">\d+</i>', '<i class="t-late">%d</i>' % counts["late"], today_new)
    tb = tb.replace(today, today_new, 1)
    s = s[: tb_m.start()] + tb + s[tb_m.end():]

    # ---- 3) 各栏目头部计数（按 原状态→新状态 的差值） ----
    tier_delta = {}
    for spec, _, target in managed:
        tier = spec["tier"]
        d = tier_delta.setdefault(tier, {"ok": 0, "fail": 0, "late": 0, "due": 0})
        o = orig.get(spec["name"], "none")
        if o in ("ok", "fail", "late"):
            d[o] -= 1
            d["due"] -= 1
        if target in ("ok", "fail", "late"):
            d[target] += 1
            d["due"] += 1
    for tier, d in tier_delta.items():
        if not any(d.values()):
            continue
        h2_m = re.search(r'<h2[^>]*>%s .*?</h2>' % re.escape(tier), s, re.S)
        if not h2_m:
            raise SystemExit("patch: tier h2 not found: %s" % tier)
        h2 = h2_m.group(0)
        mm = re.search(r"应更新 <b>(\d+)</b>", h2)
        if mm:
            h2 = h2[: mm.start(1)] + str(int(mm.group(1)) + d["due"]) + h2[mm.end(1):]
        for ik, nk in (("ok", "t-ok"), ("fail", "t-bad"), ("late", "t-late")):
            pat = r'(<i class="%s">)(\d+)(</i>)' % nk
            mm = re.search(pat, h2)
            if mm:
                h2 = h2[: mm.start(2)] + str(int(mm.group(2)) + d[ik]) + h2[mm.end(2):]
        s = s[: h2_m.start()] + h2 + s[h2_m.end():]

    # ---- 4) 需要关注 告警条（修复链接的站移出） ----
    fixed_names = [x["name"] for x in fixed]
    if fixed_names:
        al_m = re.search(r'(<div class="alert"><b>需要关注：)(\d+)( 个站点</b><ul>)(.*?)(</ul></div>)', s, re.S)
        if al_m:
            items = re.findall(r"<li>.*?</li>", al_m.group(4), re.S)
            kept = [li for li in items if not any(("<b>%s</b>" % n) in li for n in fixed_names)]
            s = s[: al_m.start()] + al_m.group(1) + str(len(kept)) + al_m.group(3) + "".join(kept) + al_m.group(5) + s[al_m.end():]
        else:
            print("patch: warn alert banner not found")

    # ---- 5) KPI ----
    n_fixed = len(fixed)
    if n_fixed:
        pm = re.search(r'(<div class="k">探活正常</div><div class="v">)(\d+)(/\d+</div>)', s)
        if not pm:
            raise SystemExit("patch: missing KPI 探活正常")
        s = s[: pm.start(2)] + str(int(pm.group(2)) + n_fixed) + s[pm.end(2):]
        s = shift_num(s, r'<div class="k">更新失败</div><div class="v"[^>]*>(\d+)</div>', -n_fixed, "KPI 更新失败")
        if any(x["no"] == 3 for x in fixed):
            # 美债站节奏校正为周更：日更 -1、周更 +1
            s = shift_num(s, r'<div class="k">日更</div><div class="v">(\d+)</div>', -1, "KPI 日更")
            s = shift_num(s, r'<div class="k">周更</div><div class="v">(\d+)</div>', +1, "KPI 周更")

    # ---- 6) 页脚「外部托管 N 个站」说明（#3/#10 并入 GitHub Pages 分组、去掉 netlify / workbuddy 条目） ----
    footer_names = []
    if any(x["no"] == 3 for x in fixed):
        footer_names.append("美债收益率监控")
    if any(x["no"] == 10 for x in fixed):
        footer_names.append("美股科技日报")
    if footer_names:
        fm = re.search(r'(<b>xinyuan8278-code\.github\.io</b>\s*×)(\d+)(\s*=\s*[^；<]*)', s)
        if fm:
            cur = fm.group(3)
            add = [n for n in footer_names if n not in cur]
            if add:
                s = (s[: fm.start()] + fm.group(1) + str(int(fm.group(2)) + len(add))
                     + cur.rstrip() + " / " + " / ".join(add) + s[fm.end():])
        s = re.sub(r'；\s*<b>us-treasury-monitor\.netlify\.app</b>\s*×1\s*=\s*美债收益率监控', '', s)
        s = re.sub(r'；\s*<b>[^<]*(?:us-tech-morning-report\.app\.workbuddy\.host|' + re.escape(OLD_HOST_10) +
                   r')</b>\s*×1\s*=\s*美股科技日报', '', s)

    # ---- 7) #1 计划文案补上 09:30 口径（只改一次，幂等） ----
    s = s.replace('<div class="sub">每日（GitHub 侧更新，本机无流水线）</div>',
                  '<div class="sub">每日 09:30 前更新（GitHub 侧，本机无流水线）</div>')

    # ---- 8) 兜底：残余旧地址统一替换 ----
    for old, new in OLD_REPLACE:
        s = re.sub(re.escape(old), new, s, flags=re.I)
    for old, _ in OLD_REPLACE:
        if old.lower() in s.lower():
            raise SystemExit("patch: old address still present: %s" % old)
    if OLD_APP_10 in s:
        raise SystemExit("patch: old app host still present: %s" % OLD_APP_10)

    if s != orig_text:
        open(path, "w", encoding="utf-8").write(s)
        print("patch: done; fixed_rows=%d today(应更新%d 成功%d 失败%d 未到%d)" % (
            n_fixed, due_n, counts["ok"], counts["fail"], counts["late"]))
    else:
        print("patch: nothing to change (already up to date)")


if __name__ == "__main__":
    main()
