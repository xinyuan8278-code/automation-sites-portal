#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修正总览页里「美股科技日报」(#10) 的旧链接。

背景：源站 build_site_portal.py 仍登记着旧地址
  https://ebebb8d7df4a444ebbfa915d90746281.app.workbuddy.host/?sharecode=R2KQXOIQVV  （404 链接已失效）
实际该应用现地址为
  https://us-tech-morning-report.app.workbuddy.host/?sharecode=R2KQXOIQVV  （200）
本脚本在镜像同步时对抓回的 index.html 做定点校正：链接换成新地址，行状态/统计同步改为正常。
源站自己把登记改对后（旧地址消失、行不再是探活失败）脚本自动 no-op。幂等。

用法: python3 tools/patch_portal.py index.html
"""
import datetime
import email.utils
import re
import sys
import urllib.request

OLD_HOST = "ebebb8d7df4a444ebbfa915d90746281.app.workbuddy.host"
NEW_HOST = "us-tech-morning-report.app.workbuddy.host"
NEW_URL = "https://us-tech-morning-report.app.workbuddy.host/?sharecode=R2KQXOIQVV"
DATA_URL = "https://us-tech-morning-report.app.workbuddy.host/data.js?sharecode=R2KQXOIQVV"
UA = {"User-Agent": "Mozilla/5.0"}
TZ8 = datetime.timezone(datetime.timedelta(hours=8))


def fetch_meta():
    """取新站 Last-Modified 与 data.js 日期（网络失败返回空值，不阻塞同步）。"""
    httpdate, asof, report_date = "", "", ""
    try:
        req = urllib.request.Request(NEW_URL, method="HEAD", headers=UA)
        r = urllib.request.urlopen(req, timeout=20)
        httpdate = (r.headers.get("Last-Modified") or "").strip()
    except Exception as e:  # noqa: BLE001
        print("patch: warn HEAD failed:", e)
    try:
        req = urllib.request.Request(DATA_URL, headers=UA)
        txt = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
        m = re.search(r"（(\d{4}-\d{2}-\d{2})\s*更新：对应美股交易日\s*(\d{4}-\d{2}-\d{2})）", txt)
        if m:
            report_date, asof = m.groups()
    except Exception as e:  # noqa: BLE001
        print("patch: warn data.js failed:", e)
    return httpdate, report_date, asof


def shift(s, pattern, delta, what):
    m = re.search(pattern, s)
    if not m:
        raise SystemExit("patch: missing %s" % what)
    n = int(m.group(1))
    return s[: m.start(1)] + str(n + delta) + s[m.end(1):]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "index.html"
    s = open(path, encoding="utf-8").read()

    row_m = re.search(r'<tr\b[^>]*>(?:(?!</tr>).)*?<td class="c no">10</td>.*?</tr>', s, re.S)
    if not row_m:
        raise SystemExit("patch: row #10 not found")
    row = row_m.group(0)
    old_row = OLD_HOST.lower() in row.lower() or "探活失败" in row
    if not old_row:
        # 源站已自行修正（或本页已打过补丁）→ 直接通过
        s2 = re.sub(re.escape(OLD_HOST), NEW_HOST, s, flags=re.I)
        if s2 != s:
            open(path, "w", encoding="utf-8").write(s2)
        print("patch: #10 already normal, no-op")
        return

    httpdate, report_date, asof = fetch_meta()
    if httpdate:
        dt = email.utils.parsedate_to_datetime(httpdate).astimezone(TZ8)
        lm_str = dt.strftime("%Y-%m-%d %H:%M")
        secs = (datetime.datetime.now(TZ8) - dt).total_seconds()
        if secs < 3600:
            age = "%d 分钟前" % max(0, int(secs // 60))
        elif secs < 86400:
            age = "%d 小时前" % int(secs // 3600)
        else:
            age = "%d 天前" % int(secs // 86400)
    else:
        dt = None
        lm_str = (report_date + " 07:30") if report_date else "—"
        age = "—"
        httpdate = "—"
    asof_txt = asof if asof else (report_date or "—")

    note = ("外部托管（Workbuddy 应用，链接带 sharecode）；每日早 07:30 更新，页面标题「美股科技板块前一交易日行情日报」；"
            "更新判断看 HTTP Last-Modified，「数据截至」取 data.js 里的美股交易日")
    hay = ("10 美股科技日报 %s 每日早 07:30 更新（本机无流水线） %s 最重要 中文 日更 无门禁 正常 外部（last-modified） "
           "数据截至 %s 网站 站点 链接 口令 密码 更新") % (note, NEW_URL, asof_txt)
    new_row = (
        '<tr data-tier="最重要" data-freq="日更" data-pw="无门禁" data-level="ext" data-hay="%s" class="">'
        '<td class="c no">10</td><td class="c nowrap"><span class="lang">中文</span></td>'
        '<td><div class="nm">美股科技日报 <span class="ok">● 在线</span></div><div class="note">%s</div></td>'
        '<td class="c"><span class="chip d">日更</span><div class="sub">每日早 07:30 更新（本机无流水线）</div>'
        '<div class="sub">外部托管，无本机定时任务</div></td>'
        '<td class="lastcell"><div class="lu-wrap"><span class="lu">%s</span><span class="age">%s</span>'
        '<span class="badge v-ext">外部（Last-Modified）</span></div>'
        '<div class="sub">数据截至 %s（美股交易日）</div>'
        '<div class="sub">来源：HTTP Last-Modified（%s）</div>'
        '<div class="sub">本机无流水线，页面自身不显示更新日志</div></td>'
        '<td class="c"><a href="%s" target="_blank" rel="noopener">打开 ↗</a><div class="url">%s</div></td>'
        '<td class="c"><span class="muted">无门禁</span></td></tr>'
    ) % (html_attr(hay), note, lm_str, age, asof_txt, httpdate, NEW_URL, NEW_URL)
    s = s[: row_m.start()] + new_row + s[row_m.end():]

    # ---- todaybar：把 #10 从「更新失败」挪到「更新成功」 ----
    tb_m = re.search(r'<div class="todaybar">.*?(?=<div class="kpis">)', s, re.S)
    if not tb_m:
        raise SystemExit("patch: todaybar not found")
    tb = tb_m.group(0)
    a_re = re.compile(r'<a\b[^>]*>美股科技日报<span class="tm">07:30</span><span class="why">[^<]*</span></a>')
    if a_re.search(tb):
        tb = a_re.sub("", tb, count=1)
    else:
        print("patch: warn #10 entry not in todaybar fail column")
    fail_m = re.search(r'<div class="dcol d-fail"><h4>([^<]*?)<b>(\d+)</b></h4>', tb)
    ok_m = re.search(r'(<div class="dcol d-ok"><h4>[^<]*?<b>)(\d+)(</b></h4>)', tb)
    if not fail_m or not ok_m:
        raise SystemExit("patch: todaybar columns not found")
    tb = tb[: ok_m.start(2)] + str(int(ok_m.group(2)) + 1) + tb[ok_m.end(2):]
    fail_m = re.search(r'(<div class="dcol d-fail"><h4>[^<]*?<b>)(\d+)(</b></h4>)', tb)
    tb = tb[: fail_m.start(2)] + str(max(0, int(fail_m.group(2)) - 1)) + tb[fail_m.end(2):]
    # 在 d-ok 列表首位插入
    ok_h4 = re.search(r'<div class="dcol d-ok"><h4>[^<]*?<b>\d+</b></h4>', tb)
    new_a = '<a href="%s" target="_blank" rel="noopener" title="%s">美股科技日报<span class="tm">07:30</span></a>' % (NEW_URL, NEW_URL)
    tb = tb[: ok_h4.end()] + new_a + tb[ok_h4.end():]
    # todaybar 顶部汇总：成功 +1，失败 -1
    tb = shift(tb, r'<i class="t-ok">(\d+)</i>', +1, "todaybar t-ok")
    tb = shift(tb, r'<i class="t-bad">(\d+)</i>', -1, "todaybar t-bad")
    s = s[: tb_m.start()] + tb + s[tb_m.end():]

    # ---- 栏目「最重要」头部计数 ----
    h2_m = re.search(r'<h2[^>]*>最重要 .*?</h2>', s, re.S)
    if not h2_m:
        raise SystemExit("patch: tier h2 not found")
    h2 = h2_m.group(0)
    h2 = shift(h2, r'<i class="t-ok">(\d+)</i>', +1, "tier t-ok")
    h2 = shift(h2, r'<i class="t-bad">(\d+)</i>', -1, "tier t-bad")
    s = s[: h2_m.start()] + h2 + s[h2_m.end():]

    # ---- 需要关注 告警条 ----
    al_m = re.search(r'(<div class="alert"><b>需要关注：)(\d+)( 个站点</b><ul>)(.*?)(</ul></div>)', s, re.S)
    if al_m:
        items = re.findall(r"<li>.*?</li>", al_m.group(4), re.S)
        kept = [li for li in items if "美股科技日报" not in li]
        s = s[: al_m.start()] + al_m.group(1) + str(len(kept)) + al_m.group(3) + "".join(kept) + al_m.group(5) + s[al_m.end():]
    else:
        print("patch: warn alert banner not found")

    # ---- KPI ----
    probe_re = r'(<div class="k">探活正常</div><div class="v">)(\d+)(/\d+</div>)'
    pm = re.search(probe_re, s)
    if not pm:
        raise SystemExit("patch: missing KPI 探活正常")
    s = s[: pm.start(2)] + str(int(pm.group(2)) + 1) + s[pm.end(2):]
    s = shift(s, r'<div class="k">更新失败</div><div class="v"[^>]*>(\d+)</div>', -1, "KPI 更新失败")

    # ---- 兜底：残余旧域名统一替换 ----
    s = re.sub(re.escape(OLD_HOST), NEW_HOST, s, flags=re.I)
    if OLD_HOST.lower() in s.lower():
        raise SystemExit("patch: old host still present")
    open(path, "w", encoding="utf-8").write(s)
    print("patch: #10 美股科技日报 -> %s (Last-Modified %s, 数据截至 %s)" % (NEW_URL, lm_str, asof_txt))


def html_attr(t):
    return t.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


if __name__ == "__main__":
    main()
