"""One shared Beijing calendar week (Mon–Sun), amounts in millionths of CNY."""
from contextlib import contextmanager, closing
from datetime import date, datetime, timezone, timedelta
import os
from pathlib import Path
import sqlite3
from .contracts import ROOT

WEEK_LIMIT = 10_000_000
# Flash peak, ignore cache discounts. 48 kB input, 512 output + overhead.
HOLD = 125_000
SHANGHAI = timezone(timedelta(hours=8))
LEDGER = Path(os.getenv("EVOSMASH_LEDGER", str(ROOT/".local"/"demo-usage.sqlite")))


def local_day():
    return datetime.now(SHANGHAI).date().isoformat()


def ceiling(prompt, completion):
    if type(prompt) is not int or type(completion) is not int or prompt <= 0 or completion < 0:
        return HOLD
    return 2*prompt + 8*completion


@contextmanager
def transaction(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path,timeout=4)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_usage'").fetchone():
            db.execute("""CREATE TABLE daily_usage(
                seq INTEGER PRIMARY KEY, day TEXT NOT NULL, status TEXT NOT NULL, micros INTEGER NOT NULL,
                input_tokens INTEGER, output_tokens INTEGER, hit_tokens INTEGER)""")
            db.execute("CREATE INDEX by_day ON daily_usage(day)")
            # The pre-release ledger had no date. Charge its full history to migration day once.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage'").fetchone():
                carry=sum(ceiling(a,b) for a,b in db.execute("SELECT input_tokens,output_tokens FROM usage"))
                db.execute("INSERT INTO daily_usage(day,status,micros) VALUES(?, 'CARRY', ?)",(local_day(),carry))
        yield db


def spent(db,day):
    # Keep request dates intact, including pending holds and the original migration carry.
    local=date.fromisoformat(day)
    monday=local-timedelta(days=local.weekday())
    bounds=(monday.isoformat(),(monday+timedelta(days=7)).isoformat())
    return db.execute("SELECT coalesce(sum(micros),0) FROM daily_usage WHERE day>=? AND day<?",bounds).fetchone()[0]


def remaining_calls(path=LEDGER):
    with transaction(path) as db:
        return max(0,(WEEK_LIMIT-spent(db,local_day()))//HOLD)


def reserve(path):
    with transaction(path) as db:
        day=local_day()
        if spent(db,day)+HOLD > WEEK_LIMIT:
            raise ValueError("BUDGET")
        return db.execute("INSERT INTO daily_usage(day,status,micros) VALUES(?, 'RESERVED', ?)", (day,HOLD)).lastrowid


def settle(path,seq,record):
    # Unknown outcome, interrupted process or missing usage keeps the full reservation.
    charge=ceiling(record["input"],record["output"]) if record["status"]=="200" else HOLD
    with transaction(path) as db:
        db.execute("""UPDATE daily_usage SET status=?, micros=?, input_tokens=?, output_tokens=?, hit_tokens=?
                      WHERE seq=? AND status='RESERVED'""",
                   (record["status"],charge,record["input"],record["output"],record["hit"],seq))
