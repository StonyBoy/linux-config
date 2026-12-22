#!/usr/bin/env python3
"""Report CVEs published for the packages in the shipped VEX files that the VEX files do not list yet."""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

REPO_DIR = os.environ.get("SW_BSP_VEX_DIR", os.path.expanduser("~/work/sw-bsp-vex"))
sys.path.insert(0, REPO_DIR)
import vex_generate  # noqa: E402

STATE_HOME = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
DEFAULT_STATE = os.path.join(STATE_HOME, "sw-bsp-vex", "vex_watch_state.json")
DEFAULT_REPORT = os.path.join(STATE_HOME, "sw-bsp-vex", "vex_watch_report.txt")
SEVERITY_RANK = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "NONE": 0, "UNKNOWN": -1}
NOTIFY_BODY_LINES = 12
REF_RE = re.compile(r"\bref=(\S+)")
RELEASE_DIR_RE = re.compile(r"^\d{4}\.\d{2}$")


def newest_release_dir(root):
    # Newest YYYY.MM folder inside root; root itself when it has none.
    names = [n for n in os.listdir(root) if RELEASE_DIR_RE.match(n) and os.path.isdir(os.path.join(root, n))]
    return os.path.join(root, max(names)) if names else root


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.write("\n")


def read_vex_dirs(vex_dirs):
    # Returns packages {ref: {purl, cpe, files}} and known CVE ids per ref, from every shipped *.vex.json.
    packages, known = {}, {}
    for d in vex_dirs:
        for path in sorted(glob.glob(os.path.join(d, "*.vex.json"))):
            name = os.path.basename(path)[:-len(".vex.json")]
            for st in load_json(path, {}).get("statements", []):
                m = REF_RE.search(st.get("status_notes", ""))
                if not m:
                    continue
                ref = m.group(1)
                cve = st["vulnerability"]["name"]
                known.setdefault(ref, set()).add(cve)
                for prod in st.get("products", []):
                    ident = prod.get("identifiers", {})
                    pkg = packages.setdefault(ref, {"ref": ref, "purl": ident.get("purl"), "cpe": ident.get("cpe23"), "files": set()})
                    pkg["files"].add(name)
    return packages, known


def severity_of(cve_item):
    # Highest-priority CVSS version available: v4.0, v3.1, v3.0, v2.
    metrics = cve_item.get("metrics", {})
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        for m in metrics.get(key, []):
            data = m.get("cvssData", {})
            sev = (data.get("baseSeverity") or m.get("baseSeverity") or "").upper()
            if sev:
                return sev, data.get("baseScore")
    return "UNKNOWN", None


def nvd_cves_for_cpe(cpe, api_key):
    # Every non-rejected CVE NVD matches to this CPE, keyed by id.
    delay = vex_generate.NVD_DELAY_WITH_KEY if api_key else vex_generate.NVD_DELAY_NO_KEY
    found = {}
    for cve in vex_generate.nvd_cves_for_cpe(cpe, api_key, delay):
        sev, score = severity_of(cve)
        found[cve["id"]] = {"severity": sev, "score": score, "description": vex_generate.nvd_description_of(cve)}
    return found


def osv_severity_of(detail):
    sev = (detail.get("database_specific") or {}).get("severity", "")
    return sev.upper() if sev.upper() in SEVERITY_RANK else "UNKNOWN"


def find_new(packages, known, api_key):
    # Returns {ref: {cve: info}} for CVEs the sources list for a package and its VEX files do not.
    components = [{"ref": p["ref"], "name": p["ref"].split("@")[0], "version": p["ref"].split("@", 1)[-1],
                   "purl": p["purl"], "cpe": p["cpe"]} for p in packages.values()]
    osv_comps, nvd_comps, _ = vex_generate.classify(components)
    new = {}
    refs_by_cpe = {}
    for c in nvd_comps:
        refs_by_cpe.setdefault(c["cpe"], []).append(c["ref"])
    for i, (cpe, refs) in enumerate(sorted(refs_by_cpe.items()), 1):
        sys.stderr.write("nvd %d/%d: %s\n" % (i, len(refs_by_cpe), cpe))
        for cve, info in nvd_cves_for_cpe(cpe, api_key).items():
            for ref in refs:
                if cve not in known.get(ref, set()):
                    new.setdefault(ref, {})[cve] = info
    ids_by_ref = vex_generate.osv_querybatch(osv_comps) if osv_comps else {}
    details = vex_generate.osv_fetch_details({v for ids in ids_by_ref.values() for v in ids})
    for ref, ids in ids_by_ref.items():
        for vid in ids:
            cve = vex_generate.cve_id_of_osv(details[vid])
            if cve not in known.get(ref, set()):
                new.setdefault(ref, {}).setdefault(cve, {"severity": osv_severity_of(details[vid]), "score": None,
                                                         "description": vex_generate.osv_summary_of(details[vid])})
    return new


def worst_rank(cves):
    return max(SEVERITY_RANK[i["severity"]] for i in cves.values())


def format_report(new, packages, fresh):
    lines = []
    for ref in sorted(new, key=lambda r: (-worst_rank(new[r]), r)):
        cves = new[ref]
        lines.append("%s  (%d new)  files: %s" % (ref, len(cves), ", ".join(sorted(packages[ref]["files"]))))
        for cve in sorted(cves, key=lambda c: (-SEVERITY_RANK[cves[c]["severity"]], c)):
            info = cves[cve]
            score = "" if info["score"] is None else " %.1f" % info["score"]
            mark = "*" if (ref, cve) in fresh else " "
            lines.append("  %s %s  %s%s  %s" % (mark, cve, info["severity"], score, info["description"][:90].replace("\n", " ")))
    return "\n".join(lines) + "\n" if lines else ""


def notify(title, body):
    # Critical urgency and expire time 0: the notification stays until clicked.
    subprocess.run(["notify-send", "--app-name=sw-bsp-vex", "--urgency=critical", "--expire-time=0", title, body], check=False)


def notification_body(new, fresh, report_path):
    counts = {}
    for ref, cves in new.items():
        for cve, info in cves.items():
            if (ref, cve) in fresh:
                counts[info["severity"]] = counts.get(info["severity"], 0) + 1
    summary = ", ".join("%d %s" % (n, s) for s, n in sorted(counts.items(), key=lambda kv: -SEVERITY_RANK[kv[0]]))
    rows = []
    for ref in sorted(new, key=lambda r: (-worst_rank(new[r]), r)):
        f = [c for c in new[ref] if (ref, c) in fresh]
        if f:
            top = max(new[ref][c]["severity"] for c in f)
            rows.append((SEVERITY_RANK[top], "%s: %d new, worst %s" % (ref, len(f), top)))
    shown = [r for _, r in sorted(rows, key=lambda x: -x[0])]
    extra = ["... %d more packages" % (len(shown) - NOTIFY_BODY_LINES)] if len(shown) > NOTIFY_BODY_LINES else []
    return "\n".join([summary] + shown[:NOTIFY_BODY_LINES] + extra + ["Report: " + report_path])


def main():
    p = argparse.ArgumentParser(description="List CVEs for the packages in the VEX files that the VEX files do not list yet.")
    p.add_argument("vex_root", help="Folder holding the YYYY.MM release folders; the newest one is read.")
    p.add_argument("--state", default=DEFAULT_STATE, help="State file of already notified CVEs (default: user state folder).")
    p.add_argument("--report", default=DEFAULT_REPORT, help="Report file written on every run (default: user state folder).")
    p.add_argument("--nvd-api-key", default=os.environ.get("NVD_API_TOKEN"), help="NVD API key (default: NVD_API_TOKEN).")
    p.add_argument("--no-notify", action="store_true", help="Print the report but send no desktop notification.")
    args = p.parse_args()

    vex_dir = newest_release_dir(os.path.expanduser(args.vex_root))
    packages, known = read_vex_dirs([vex_dir])
    sys.stderr.write("vex_watch: %d packages in %s\n" % (len(packages), vex_dir))
    new = find_new(packages, known, args.nvd_api_key)

    state = load_json(args.state, {"notified": []})
    notified = set(state["notified"])
    fresh = {(ref, cve) for ref, cves in new.items() for cve in cves if "%s|%s" % (ref, cve) not in notified}

    report = format_report(new, packages, fresh)
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as f:
        f.write(report)
    sys.stdout.write(report or "no CVEs found beyond the VEX files\n")
    sys.stderr.write("vex_watch: %d CVE(s) not in the VEX files, %d not reported before (marked *)\n" % (
        sum(len(c) for c in new.values()), len(fresh)))

    if fresh and not args.no_notify:
        notify("%d new CVEs in %d packages" % (len(fresh), len({r for r, _ in fresh})), notification_body(new, fresh, args.report))
    state["notified"] = sorted(notified | {"%s|%s" % (r, c) for r, c in fresh})
    write_json(args.state, state)


if __name__ == "__main__":
    main()
