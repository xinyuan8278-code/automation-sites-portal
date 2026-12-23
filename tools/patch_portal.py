#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修正总览页里两个失效外站的登记链接。

源站 build_site_portal.py 仍登记着旧地址：
  #10 美股科技日报  https://ebebb8d7df4a444ebbfa915d90746281.app.workbuddy.host/?sharecode=R2KQXOIQVV  (404)
  #3  美债收益率监控 https://us-treasury-monitor.netlify.app                                           (404)
实际现地址：
  #10 https://us-tech-morning-report.app.workbuddy.host/?sharecode=R2KQXOIQVV
  #3  https://xinyuan8278-code.github.io/us-treasury-monitor/

本脚本在镜像同步时对抓回的 index.html 做定点校正：旧链接换成新地址，
行状态 / 今日统计 / 栏目计数 / 需要关注告警 / KPI 同步改为正常。
源站自己改对后（对应行不再是探活失败）该站自动跳过；幂等。

用法: python3 tools/patch_portal.py index.html
"""
import datetime
import email.utils
import re
import sys
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
TZ8 = datetime.timezone(datetime.timedelta(hours=8))

OLD_HOST_10 = "ebebb8d7df4a444ebbfa915d90746281.app.workbuddy.host"
OLD_NETLIFY_3 = "https://us-treasury-monitor.netlify.app"
NEW_URL_3 = "https://xinyuan8278-code.github.io/us-treasury-monitor/"

SITES = [
    {
        "no": 10,
        "name": "美股科技日报",
        "tier": "最重要",
        "tm": "07:30",
        "chip_text": "日更",
        "chip_cls": "d",
        "plan": "每日早 07:30 更新（本机无流水线）",
        "plan2": "外部托管，无本机定时任务",
        "note": "外部托管（Workbuddy 应用，链接带 sharecode；原 netlify 站已迁出）；每日早 07:30 更新，"
                "页面标题「美股科技板块前一交易日行情日报」；更新判断看 HTTP Last-Modified，「数据截至」取 data.js 的交易日",
        "url": "https://us-tech-morning-report.app.workbuddy.host/?sharecode=R2KQXOIQVV",
        "data_url": "https://us-tech-morning-report.app.workbuddy.host/data.js?sharecode=R2KQXOIQVV",
        "old_marker": OLD_HOST_10.lower(),
    },
    {
        "no": 3,
        "name": "美债收益率监控（5Y/10Y/20Y）",
        "tier": "次重要",
        "tm": "09:30",
        "chip_text": "日更",
        "chip_cls": "d",
        "plan": "页面自述每周一、三、五 09:30（本机无流水线）",
        "plan2": "外部托管，无本机定时任务",
        "note": "已迁 GitHub Pages 托管（原 netlify 站停用）；页面日期由 JS 注入，更新判断看 HTTP Last-Modified，"
                "「数据截至」取 data.js 的 latest.date（美东）",
        "url": NEW_URL_3,
        "data_url": NEW_URL_3 + "data.js",
        "old_marker": "us-treasury-monitor.netlify.app",
    },
]
OLD_REPLACE = [
    (OLD_HOST_10, "us-tech-morning-report.app.workbuddy.host"),
    (OLD_NETLIFY_3, NEW_URL_3),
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


def fetch_meta(site):
    """返回 (httpdate, lm_str, age, asof, asof_label, extra)；网络失败用占位值，不阻塞同步。"""
    httpdate = ""
    try:
        req = urllib.request.Request(site["url"], method="HEAD", headers=UA)
        r = urllib.request.urlopen(req, timeout=20)
        httpdate = (r.headers.get("Last-Modified") or "").strip()
    except Exception as e:  # noqa: BLE001
        print("patch: warn HEAD failed for #%s: %s" % (site["no"], e))
    data_txt = ""
    try:
        req = urllib.request.Request(site["data_url"], headers=UA)
        data_txt = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
    except Exception as e:  # noqa: BLE001
        print("patch: warn data fetch failed for #%s: %s" % (site["no"], e))

    asof, extra = "", ""
    if site["no"] == 10:
        m = re.search(r"（(\d{4}-\d{2}-\d{2})\s*更新：对应美股交易日\s*(\d{4}-\d{2}-\d{2})）", data_txt)
        if m:
            asof = m.group(2)
        asof_label = "（美股交易日）"
    else:
        m = re.search(r'"generatedAt"\s*:\s*"([^"]+)"', data_txt)
        extra = m.group(1) if m else ""
        m = re.search(r'"latest"\s*:\s*\{[^{}]*?"date"\s*:\s*"(\d{4}-\d{2}-\d{2})"', data_txt, re.S)
        asof = m.group(1) if m else ""
        asof_label = "（美东）"

    if httpdate:
        dt = email.utils.parsedate_to_datetime(httpdate).astimezone(TZ8)
        lm_str, age = dt.strftime("%Y-%m-%d %H:%M"), fmt_age(dt)
    else:
        lm_str, age, httpdate = "—", "—", "—"
    return httpdate, lm_str, age, asof, asof_label, extra


def build_row(site, httpdate, lm_str, age, asof, asof_label, extra):
    note = site["note"]
    hay = ("%d %s %s %s %s %s 中文 日更 无门禁 正常 外部（last-modified） 数据截至 %s 网站 站点 链接 口令 密码 更新"
           % (site["no"], site["name"], note, site["plan"], site["url"], site["tier"], asof))
    hay = re.sub(r"\s+", " ", hay).replace("&", "&amp;").replace('"', "&quot;")
    subs = '<div class="sub">数据截至 %s%s</div>' % (asof or "—", asof_label)
    subs += '<div class="sub">来源：HTTP Last-Modified（%s）%s</div>' % (
        httpdate, ("；data.js generatedAt %s" % extra) if extra else "")
    subs += '<div class="sub">本机无流水线，页面自身不显示更新日志</div>'
    return (
        '<tr data-tier="{tier}" data-freq="日更" data-pw="无门禁" data-level="ext" data-hay="{hay}" class="">'
        '<td class="c no">{no}</td><td class="c nowrap"><span class="lang">中文</span></td>'
        '<td><div class="nm">{name} <span class="ok">● 在线</span></div><div class="note">{note}</div></td>'
        '<td class="c"><span class="chip {cls}">{chip}</span><div class="sub">{plan}</div>'
        '<div class="sub">{plan2}</div></td>'
        '<td class="lastcell"><div class="lu-wrap"><span class="lu">{lm}</span><span class="age">{age}</span>'
        '<span class="badge v-ext">外部（Last-Modified）</span></div>{subs}</td>'
        '<td class="c"><a href="{url}" target="_blank" rel="noopener">打开 ↗</a><div class="url">{url}</div></td>'
        '<td class="c"><span class="muted">无门禁</span></td></tr>'
    ).format(tier=site["tier"], hay=hay, no=site["no"], name=site["name"], note=note,
             cls=site["chip_cls"], chip=site["chip_text"], plan=site["plan"], plan2=site["plan2"],
             lm=lm_str, age=age, subs=subs, url=site["url"])


def get_row(s, no):
    m = re.search(r'<tr\b[^>]*>(?:(?!</tr>).)*?<td class="c no">%d</td>.*?</tr>' % no, s, re.S)
    if not m:
        raise SystemExit("patch: row #%d not found" % no)
    return m


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
    s = open(path, encoding="utf-8").read()
    fixed = []

    # ---- 1) 逐站替换行 ----
    for site in SITES:
        m = get_row(s, site["no"])
        row = m.group(0)
        needs_fix = ("探活失败" in row) or ('data-level="bad"' in row) or (site["old_marker"] in row.lower())
        if not needs_fix:
            continue
        meta = fetch_meta(site)
        new_row = build_row(site, *meta)
        s = s[: m.start()] + new_row + s[m.end():]
        fixed.append(site)
        print("patch: #%d %s -> %s (Last-Modified %s, 数据截至 %s)" % (site["no"], site["name"], site["url"], meta[1], meta[3]))

    if not fixed:
        s2 = s
        for old, new in OLD_REPLACE:
            s2 = re.sub(re.escape(old), new, s2, flags=re.I)
        if s2 != s:
            open(path, "w", encoding="utf-8").write(s2)
        print("patch: all sites already normal, no-op")
        return

    n_fixed = len(fixed)

    # ---- 2) todaybar：把修复站从失败列挪到成功列 ----
    tb_m = re.search(r'<div class="todaybar">.*?(?=<div class="kpis">)', s, re.S)
    if not tb_m:
        raise SystemExit("patch: todaybar not found")
    tb = tb_m.group(0)
    fail_m = re.search(r'<div class="dcol d-fail">(.*?)</div>', tb, re.S)
    ok_m = re.search(r'<div class="dcol d-ok">(.*?)</div>', tb, re.S)
    if not fail_m or not ok_m:
        raise SystemExit("patch: todaybar columns not found")
    fail_block, ok_block = fail_m.group(1), ok_m.group(1)

    for site in fixed:
        a_re = re.compile(r'<a\b[^>]*>%s<span class="tm">%s</span><span class="why">[^<]*</span></a>'
                          % (re.escape(site["name"]), re.escape(site["tm"])))
        if a_re.search(fail_block):
            fail_block = a_re.sub("", fail_block, count=1)
        else:
            print("patch: warn #%d entry not in todaybar fail column" % site["no"])
        new_a = ('<a href="%s" target="_blank" rel="noopener" title="%s">%s<span class="tm">%s</span></a>'
                 % (site["url"], site["url"], site["name"], site["tm"]))
        pos = None
        for am in re.finditer(r'<a\b[^>]*>.*?<span class="tm">(\d{1,2}:\d{2})</span></a>', ok_block):
            if am.group(1) > site["tm"]:
                pos = am.start()
                break
        if pos is None:
            pos = len(ok_block)
        ok_block = ok_block[:pos] + new_a + ok_block[pos:]

    tb = tb[: fail_m.start(1)] + fail_block + tb[fail_m.end(1):]
    ok_fix = re.search(r'<div class="dcol d-ok">(.*?)</div>', tb, re.S)
    tb = tb[: ok_fix.start(1)] + ok_block + tb[ok_fix.end(1):]
    m = re.search(r'(<div class="dcol d-ok"><h4>[^<]*?<b>)(\d+)(</b></h4>)', tb)
    tb = tb[: m.start(2)] + str(int(m.group(2)) + n_fixed) + tb[m.end(2):]
    m = re.search(r'(<div class="dcol d-fail"><h4>[^<]*?<b>)(\d+)(</b></h4>)', tb)
    tb = tb[: m.start(2)] + str(max(0, int(m.group(2)) - n_fixed)) + tb[m.end(2):]
    tb = shift_num(tb, r'<i class="t-ok">(\d+)</i>', +n_fixed, "todaybar t-ok")
    tb = shift_num(tb, r'<i class="t-bad">(\d+)</i>', -n_fixed, "todaybar t-bad")
    s = s[: tb_m.start()] + tb + s[tb_m.end():]

    # ---- 3) 各栏目头部计数 ----
    tiers = {t: sum(1 for x in fixed if x["tier"] == t) for t in {x["tier"] for x in fixed}}
    for tier, cnt in tiers.items():
        h2_m = re.search(r'<h2[^>]*>%s .*?</h2>' % re.escape(tier), s, re.S)
        if not h2_m:
            raise SystemExit("patch: tier h2 not found: %s" % tier)
        h2 = h2_m.group(0)
        h2 = shift_num(h2, r'<i class="t-ok">(\d+)</i>', +cnt, "tier %s t-ok" % tier)
        h2 = shift_num(h2, r'<i class="t-bad">(\d+)</i>', -cnt, "tier %s t-bad" % tier)
        s = s[: h2_m.start()] + h2 + s[h2_m.end():]

    # ---- 4) 需要关注 告警条 ----
    al_m = re.search(r'(<div class="alert"><b>需要关注：)(\d+)( 个站点</b><ul>)(.*?)(</ul></div>)', s, re.S)
    if al_m:
        items = re.findall(r"<li>.*?</li>", al_m.group(4), re.S)
        names = [x["name"] for x in fixed]
        kept = [li for li in items if not any(("<b>%s</b>" % n) in li for n in names)]
        s = s[: al_m.start()] + al_m.group(1) + str(len(kept)) + al_m.group(3) + "".join(kept) + al_m.group(5) + s[al_m.end():]
    else:
        print("patch: warn alert banner not found")

    # ---- 5) KPI ----
    pm = re.search(r'(<div class="k">探活正常</div><div class="v">)(\d+)(/\d+</div>)', s)
    if not pm:
        raise SystemExit("patch: missing KPI 探活正常")
    s = s[: pm.start(2)] + str(int(pm.group(2)) + n_fixed) + s[pm.end(2):]
    s = shift_num(s, r'<div class="k">更新失败</div><div class="v"[^>]*>(\d+)</div>', -n_fixed, "KPI 更新失败")

    # ---- 6) 页脚「外部托管 N 个站」说明同步（#3 并入 GitHub Pages 分组、去掉 netlify 条目） ----
    fm = re.search(r'(<b>xinyuan8278-code\.github\.io</b>\s*×)(\d+)(\s*=\s*[^；<]*)', s)
    if fm and "美债收益率监控" not in fm.group(3):
        new_list = fm.group(3).rstrip() + " / 美债收益率监控"
        s = s[: fm.start()] + fm.group(1) + str(int(fm.group(2)) + 1) + new_list + s[fm.end():]
    s = re.sub(r'；\s*<b>us-treasury-monitor\.netlify\.app</b>\s*×1\s*=\s*美债收益率监控', '', s)

    # ---- 7) 兜底：残余旧地址统一替换 ----
    for old, new in OLD_REPLACE:
        s = re.sub(re.escape(old), new, s, flags=re.I)
    for old, _ in OLD_REPLACE:
        if old.lower() in s.lower():
            raise SystemExit("patch: old address still present: %s" % old)
    open(path, "w", encoding="utf-8").write(s)
    print("patch: done, fixed %d site(s)" % n_fixed)


if __name__ == "__main__":
    main()
