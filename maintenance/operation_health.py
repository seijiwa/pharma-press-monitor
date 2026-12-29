"""Production operation gates. Read only, never change collector evidence."""
import csv
import json
import os
import sys
import subprocess
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
PARENTS = {"RNA": "Avidity Biosciences", "JNANA": "Jnana Therapeutics",
           "REATA": "Reata Pharmaceuticals"}
ORDER = ("LLY ABBV AMGN BIIB BMY GILD JNJ MRK PFE REGN AZN GSK NOVN NOVOB "
         "ROP SAN GALD LONN VRTX JAZZ ALKS SRPT VKTX VERA CAPR KURA SMMT "
         "ZEAL SUPN ALMS HRMY HIMS RVMD SRRK ORKA ERAS CGEM IMNM GPCR ALVO DNLI").split()
ORDER += ["6990 HK", "9926 HK", "1801 HK", "2269 HK", "207940 KS"]


LABELS = {
    "ABBV": "AbbVie",
    "AMGN": "Amgen",
    "BIIB": "Biogen",
    "BMY": "Bristol Myers Squibb",
    "GILD": "Gilead Sciences",
    "JNJ": "Johnson & Johnson",
    "MRK": "Merck & Co.",
    "PFE": "Pfizer",
    "REGN": "Regeneron",
    "AZN": "AstraZeneca",
    "GSK": "GSK",
    "NOVN": "Novartis",
    "NOVOB": "Novo Nordisk",
    "SAN": "Sanofi",
    "GALD": "Galderma",
    "LONN": "Lonza",
    "VRTX": "Vertex Pharmaceuticals",
    "ALKS": "Alkermes",
    "SRPT": "Sarepta Therapeutics",
    "VKTX": "Viking Therapeutics",
    "VERA": "Vera Therapeutics",
    "KURA": "Kura Oncology",
    "SMMT": "Summit Therapeutics",
    "ZEAL": "Zealand Pharma",
    "SUPN": "Supernus Pharmaceuticals",
    "ALMS": "Alumis",
    "HRMY": "Harmony Biosciences",
    "HIMS": "Hims & Hers Health",
    "RVMD": "Revolution Medicines",
    "SRRK": "Scholar Rock",
    "ORKA": "Oruka Therapeutics",
    "ERAS": "Erasca",
    "CGEM": "Cullinan Therapeutics",
    "IMNM": "Immunome",
    "GPCR": "Structure Therapeutics",
    "ALVO": "Alvotech",
    "DNLI": "Denali Therapeutics"
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(value):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(t.tzinfo is not None, "timezone missing")
    return t.astimezone(JST)


def report(line, warning=False):
    print(("::warning::" if warning else "") + line.replace("\n", " "))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as f:
            print(("- ⚠ " if warning else "") + line + "\n", file=f)


def majority(failed, total):
    require(failed * 2 <= total, f"取得失敗が過半数 {failed}/{total}")


def legacy(rows, names, start, now):
    require(len(names) == len(set(names)) == 71 and set(rows) == set(names),
            "71社照会不足・対象不一致 " + ", ".join(sorted(set(names)-set(rows))))
    require(set(PARENTS.values()) <= set(rows), "parent scope missing")
    report("## 71社 照会結果 (期間網羅は別判定)")
    missing = []
    for name, row in rows.items():
        require(row["status"] in ("OK", "RSS_ONLY", "FAIL"), name + " invalid status")
        if not (start <= stamp(row["checked_at"]) <= now and
                any(t.get("host") and t.get("method") and t.get("outcome") is not None
                    for t in row.get("transport", []))):
            missing.append(name)
        if row["status"] == "FAIL":
            report(name + " 取得失敗・未確認" +
                   (f" (見出し保留 {row['headline_hold_count']}件)" if row.get("headline_hold_count") else ""), True)
        elif row["status"] == "RSS_ONLY":
            report(name + " RSSで確認 (期間未判定)")
    confirmed = 0
    for code, name in PARENTS.items():
        row = rows[name]
        # A legacy company page is not evidence of a parent check.
        verified = row["status"] != "FAIL" and (
            (code == "RNA" and "successor Novartis:" in row["detail"]) or
            (code == "JNANA" and "successor Otsuka:" in row["detail"]) or
            (code == "REATA" and "successor Biogen:" in row["detail"]))
        confirmed += int(verified)
        report(f"{code} {name} " + ("親会社で確認 (関連開示のみ)" if verified else
               "親会社で確認する対象・親会社経由は未確認"), not verified)
    report(f"親会社経由の確認 {confirmed}/3 (独立確認に算入しない)")
    for group, selected in [("独立", set(names)-set(PARENTS.values())),
                            ("親会社対象", set(PARENTS.values()))]:
        values = [rows[n]["status"] for n in selected]
        report(f"{group} 取得 {len(values)-values.count('FAIL')}/{len(values)}社の取得内訳 OK {values.count('OK')} / "
               f"RSSで確認 {values.count('RSS_ONLY')} / FAIL {values.count('FAIL')}")
    require(not missing, "実照会の証拠不足 " + ", ".join(missing))
    majority(sum(r["status"] == "FAIL" for r in rows.values()), 71)


def independent(a, run, attempt, now):
    rows, summary = a["entries"], a["summary"]
    start, end = stamp(a["start_jst"]), stamp(a["completed_jst"])
    require((a["run_id"], a["run_attempt"]) == (run, attempt) and
            a["audit_date_jst"] == start.date().isoformat() == now.date().isoformat()
            and start <= end <= now, "46 run/attempt/date mismatch")
    require(a["source_scope"] == "pharma46-independent" and a["is_live_direct_http"] is True
            and a["qa_errors"] == [] and summary["qa_errors"] == 0, "46 scope/QA")
    require(a["expected_tickers"] == [x["ticker"] for x in rows] == ORDER and
            summary["total"] == summary["direct_attempts"] == 46, "46社照会不足・順序不一致 " +
            ", ".join(sorted(set(ORDER)-{x["ticker"] for x in rows})))
    failed = verified = 0
    report("## 46社 取得と期間確認")
    for r in rows:
        name = r["ticker"] + " " + LABELS.get(r["ticker"], r["company_name"])
        attempts = r["index_attempts"]
        require(start <= stamp(r["attempt_start_jst"]) <= stamp(r["attempt_end_jst"]) <= end
                and any(t.get("official_listing_url") and (t.get("page_receipts") or t.get("errors"))
                        for t in attempts), name + " 実照会の証拠不足")
        require(r["status"] in ("あり", "なし", "未確認"), name + " invalid status")
        successful = [t for t in attempts if t["fetched_any"] is True and
                      any(p.get("http_status") == 200 for p in t["page_receipts"])]
        fetched = bool(successful)
        rss = any(t["official_listing_url"] in r["official_urls_configured"] and
                  t["official_listing_url"].lower().split("?")[0].endswith((".rss", "/rss", "/rss.xml"))
                  for t in successful)
        if rss:
            report(name + " RSSで確認")
        if not fetched:
            failed += 1
            report(name + " 一覧取得失敗 (HTTP 200の取得証拠なし)", True)
        if r["status"] == "未確認":
            report(name + " 期間未確認", True)
        else:
            verified += 1
    report(f"一覧取得 (HTTP 200) {46-failed}/46、期間確認 {verified}/46、未確認 {46-verified}/46")
    require((verified, 46-verified) == (summary["period_verified"], summary["unconfirmed"]),
            "46 summary mismatch")
    majority(failed, 46)


def finish(day, now):
    limit = datetime.combine(datetime.fromisoformat(day).date(), time(5, 30), JST)
    require(now.date() == limit.date() and now <= limit, "公開期限超過 " + str(limit))
    report("保存・公開の終了確認 " + now.isoformat() + " (05:30 JST以内、メール受信は別判定)")


def prior_publication(day):
    """A delayed periodic refresh must not claim morning success on its own."""
    lo = datetime.combine(day, time(4, 15), JST)
    hi = datetime.combine(day, time(5, 30), JST)

    def api(path):
        return json.loads(subprocess.check_output(
            ["gh", "api", "repos/" + os.environ["GITHUB_REPOSITORY"] + "/actions/" + path],
            timeout=20, text=True))

    fmt = "%Y-%m-%dT%H:%M:%SZ"
    interval = "..".join(t.astimezone(timezone.utc).strftime(fmt) for t in (lo, hi))
    runs = api("workflows/monitor.yml/runs?branch=main&status=success&per_page=100&created=" + interval)
    for run in runs["workflow_runs"]:
        if run["event"] not in ("schedule", "workflow_dispatch"):
            continue
        jobs = api(f"runs/{run['id']}/jobs?per_page=100")["jobs"]
        if any(j["name"] == "deploy" and j["conclusion"] == "success" and
               lo <= stamp(j["completed_at"]) <= hi for j in jobs):
            return run["id"]
    return None


def morning_day(start, requested, lookup=prior_publication):
    if requested:
        require(requested == start.date().isoformat(), "wrong morning date")
        return requested
    if time(4, 15) <= start.time() <= time(5, 30):
        return start.date().isoformat()
    if time(5, 30) < start.time() < time(6, 30):
        prior = lookup(start.date())
        require(prior, "05:30までの成功した朝の公開を確認できません")
        report(f"定期更新。朝の公開は別run {prior}")
    return ""


def main(mode):
    now = datetime.now(JST)
    env = os.environ
    if mode == "71":
        with open("companies.csv", encoding="utf-8-sig") as f:
            names = [r["Company"] for r in csv.DictReader(f)]
        legacy(json.loads(Path("docs/status.json").read_text()), names, stamp(env["START"]), now)
        day = morning_day(stamp(env["START"]), env.get("MORNING_DATE"))
        with open(env["GITHUB_OUTPUT"], "a") as f:
            print("day=" + day, file=f)
    elif mode == "46":
        day = now.date().isoformat()
        a = json.loads(Path(f"data/pharma_monitor_{day}_audit.json").read_text())
        independent(a, env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"], now)
    elif mode == "finish":
        finish(env["DAY"], now)
    else:
        raise ValueError(mode)


if __name__ == "__main__":
    main(sys.argv[1])
