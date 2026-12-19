"""Poll public SolidCraft metadata. Never run candidate code in this job."""
import json
import os
import re
import subprocess
import time

OWNER = "aserdargl"
BASE = "repos/aserdargl/GitterCraft"
SOURCE = "repos/tangency-labs/solidcraft"
BRANCH = "upstream-sync"
TARGET = "development"
RUN = "https://github.com/aserdargl/GitterCraft/actions/runs/" + os.environ["GITHUB_RUN_ID"]


def api(path, method="GET", **data):
    cmd = ["gh", "api", path, "-X", method]
    if data:
        cmd += ["--input", "-"]
    raw = subprocess.check_output(cmd, input=json.dumps(data) if data else None, text=True)
    return json.loads(raw) if raw else None


def head(repo, branch):
    return api(f"{repo}/git/ref/heads/{branch}")["object"]["sha"]


def notify(title, body):
    for page in range(1, 101):
        items = api(f"{BASE}/issues?state=all&creator=github-actions%5Bbot%5D&per_page=100&page={page}")
        if any(i["title"] == title for i in items):
            return
        if len(items) < 100:
            break
    api(f"{BASE}/issues", "POST", title=title, body=body, assignees=[OWNER])


def monitor():
    release = api(f"{SOURCE}/releases/latest")
    tag = re.sub(r"[^a-zA-Z0-9._+-]", "_", release["tag_name"])[:80]
    notify(f"SolidCraft stable release: {tag}",
           f"@{OWNER} [Release notes]({release['html_url']})\n\n"
           "Tracking only. No automatic merge or installation. Close this notice after reading.")
    sha = head(SOURCE, "main")
    if head(BASE, BRANCH) != sha:
        api(f"{BASE}/git/refs/heads/{BRANCH}", "PATCH", sha=sha, force=False)
    base = head(BASE, TARGET)
    diff = api(f"{BASE}/compare/{base}...{sha}?per_page=1")
    print(f"{tag} | {sha} | {diff['ahead_by']} upstream commits pending")
    if not diff["ahead_by"]:
        return
    prs = api(f"{BASE}/pulls?head={OWNER}:{BRANCH}&base={TARGET}&state=all&sort=created&direction=desc")
    pr = next((p for p in prs if p["state"] == "open"), None)
    if not pr and any(p["head"]["sha"] == sha for p in prs):
        return
    marker = f"<!-- solidcraft:{sha}:{base} -->"
    body = (f"{marker}\n@{OWNER} **{diff['ahead_by']} upstream commits** through {sha}. "
            f"[Changed files](https://github.com/aserdargl/GitterCraft/compare/{base}...{sha}) "
            f"| [Build and tests]({RUN})\n\nReview Files changed and checks before merging. "
            "Use a merge commit to retain upstream history. This targets development only. "
            "Promotion to main requires a separate manual merge.")
    if not pr:
        pr = api(f"{BASE}/pulls", "POST", head=BRANCH, base=TARGET, draft=True,
                 title="Review SolidCraft updates for GitterCraft", body=body)
    elif marker not in (pr["body"] or ""):
        api(f"{BASE}/pulls/{pr['number']}", "PATCH", body=body)
        api(f"{BASE}/issues/{pr['number']}/comments", "POST", body=body)
    elif os.environ["GITHUB_EVENT_NAME"] == "schedule":
        return
    number = pr["number"]
    api(f"{BASE}/issues/{number}/assignees", "POST", assignees=[OWNER])
    for _ in range(10):
        status = api(f"{BASE}/pulls/{number}")
        if status["mergeable"] is not None:
            break
        time.sleep(2)
    if not status["mergeable"] or status["head"]["sha"] != sha:
        raise RuntimeError(f"Review conflicts or changed head in PR #{number}")
    return number, sha


if __name__ == "__main__":
    try:
        candidate = monitor()
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            if candidate:
                print(f"pr={candidate[0]}\nsha={candidate[1]}", file=output)
    except Exception:
        notify("SolidCraft update check needs attention " + time.strftime("%Y-%m-%d"),
               f"@{OWNER} [Check the failed run]({RUN}). No automatic merge was attempted.")
        raise
