"""Pull the DN item-wise register from Metabase month by month, encrypt it, and write the static site to _site/.

Needs env vars: METABASE_URL, METABASE_USER, METABASE_PASSWORD, DASHBOARD_PASSWORD.
"""
import csv, datetime as dt, gzip, io, json, os, shutil, sys
import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

MB = os.environ.get("METABASE_URL", "https://metabase-lighthouse.solarsquare.in").rstrip("/")
DB_ID = 9
START = dt.date(2026, 4, 1)
ITER = 250000
OUT = "_site"

COLS = ["name", "creation_date", "ageing_days", "ageing_bucket", "docstatus", "customer", "Custom_Customer_Site_Address",
        "customer_name", "set_warehouse", "item_code", "item_name", "item_group", "qty", "uom", "rate", "total_weight",
        "base_amount", "customer_address", "inter_company_reference", "customer_group"]
NUM = {"ageing_days", "docstatus", "qty", "rate", "total_weight", "base_amount"}

AGE = "DATEDIFF(CURDATE(), DATE(dn.creation))"
BUCKET = ("CASE WHEN {a} <= 30 THEN '0-30' WHEN {a} <= 60 THEN '30-60' WHEN {a} <= 90 THEN '60-90' "
          "WHEN {a} <= 120 THEN '90-120' WHEN {a} <= 180 THEN '120-180' WHEN {a} <= 275 THEN '180-275' "
          "WHEN {a} <= 365 THEN '275-365' ELSE 'More than 365' END").format(a=AGE)
SQL = (
    "SELECT dn.name AS name, DATE(dn.creation) AS creation_date, " + AGE + " AS ageing_days, " + BUCKET + " AS ageing_bucket, "
    "dn.docstatus AS docstatus, dn.customer AS customer, "
    "TRIM(SUBSTRING_INDEX(SUBSTRING_INDEX(dn.Custom_Customer_Site_Address, '-Shipping', 1), '-Billing', 1)) AS Custom_Customer_Site_Address, "
    "dn.customer_name AS customer_name, LEFT(dn.set_warehouse, 3) AS set_warehouse, dni.item_code AS item_code, "
    "dni.item_name AS item_name, dni.item_group AS item_group, dni.qty AS qty, dni.uom AS uom, dni.rate AS rate, "
    "dni.total_weight AS total_weight, dni.base_amount AS base_amount, "
    "TRIM(SUBSTRING_INDEX(dn.customer_address, '-Billing', 1)) AS customer_address, "
    "dn.inter_company_reference AS inter_company_reference, dn.customer_group AS customer_group "
    "FROM `tabDelivery Note` dn JOIN `tabDelivery Note Item` dni ON dni.parent = dn.name "
    "WHERE dn.name LIKE 'DN-%' AND COALESCE(TRIM(dn.inter_company_reference), '') = '' AND dn.docstatus = 1 "
    "AND dn.creation >= '{start}' AND dn.creation < '{end}' "
    "ORDER BY dn.creation DESC, dn.name DESC, dni.idx"
)


def login(s):
    r = s.post(MB + "/api/session", json={"username": os.environ["METABASE_USER"], "password": os.environ["METABASE_PASSWORD"]}, timeout=60)
    r.raise_for_status()
    s.headers["X-Metabase-Session"] = r.json()["id"]


def fetch_month(s, start, end):
    query = {"database": DB_ID, "type": "native", "native": {"query": SQL.format(start=start, end=end)}}
    r = s.post(MB + "/api/dataset/csv", data={"query": json.dumps(query), "format_rows": "false"}, timeout=900)
    if r.status_code >= 300 or r.text.lstrip().startswith("{"):
        r = s.post(MB + "/api/dataset/csv", json={"query": query, "format_rows": False}, timeout=900)
    r.raise_for_status()
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    head, body = rows[0], rows[1:]
    if head != COLS:
        sys.exit(f"Unexpected columns from Metabase: {head}")
    data = {c: [] for c in COLS}
    for row in body:
        for c, v in zip(COLS, row):
            if c in NUM:
                data[c].append(None if v == "" else float(v))
            elif c == "creation_date":
                data[c].append(v[:10])
            else:
                data[c].append(None if v == "" else v)
    return data, len(body)


def key_for(password, salt):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(password.encode())


def encrypt(key, obj):
    raw = gzip.compress(json.dumps(obj, separators=(",", ":")).encode(), 6)
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, raw, None)


def main():
    password = os.environ["DASHBOARD_PASSWORD"]
    salt = os.urandom(16)
    key = key_for(password, salt)
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT + "/data")
    shutil.copy("index.html", OUT + "/index.html")
    open(OUT + "/.nojekyll", "w").close()

    s = requests.Session()
    login(s)
    today = dt.date.today()
    months, summary = [], []
    m = START
    while m <= today:
        nxt = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        data, n = fetch_month(s, m.isoformat(), nxt.isoformat())
        tag = m.strftime("%Y-%m")
        print(f"{tag}: {n} rows", flush=True)
        if n:
            with open(f"{OUT}/data/{tag}.bin", "wb") as f:
                f.write(encrypt(key, {"cols": COLS, "data": data}))
            months.append({"month": tag, "rows": n, "file": f"data/{tag}.bin"})
            summary.append({"month": tag, "rows": n, "amount": sum(x or 0 for x in data["base_amount"]),
                            "dns": len(set(data["name"]))})
        m = nxt

    secret = {"months": months, "summary": summary, "refreshed": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")}
    manifest = {"v": 1, "iter": ITER, "salt": salt.hex(), "check": encrypt(key, secret).hex()}
    with open(OUT + "/manifest.json", "w") as f:
        json.dump(manifest, f)
    print("Done:", sum(x["rows"] for x in months), "rows in", len(months), "months")


if __name__ == "__main__":
    main()
