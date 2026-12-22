import json, getpass, shutil, sys

ACCOUNT = "26c4b2f68ce890213b130a45c22ef30f"
CFG = "config.json"

c = json.load(open(CFG, encoding="utf-8"))
main = c.get("cf_account", "")
pool = c.get("cf_pool", [])

if ACCOUNT == main or any(e.get("account") == ACCOUNT for e in pool):
    sys.exit("Account already exists")

tok = getpass.getpass("New token: ").strip()
if len(tok) < 30:
    sys.exit("Token too short, probably copied wrong")

shutil.copy(CFG, CFG + ".bak")
if not pool and c.get("cf_token") and main:
    pool.append({"token": c["cf_token"], "account": main})
pool.append({"token": tok, "account": ACCOUNT})
c["cf_pool"] = pool
json.dump(c, open(CFG, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("pool size:", len(pool))
