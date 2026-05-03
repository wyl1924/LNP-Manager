import sqlite3
import os

db_path = os.path.expanduser("~/Library/Application Support/Antigravity/User/globalStorage/state.vscdb")
try:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("select value from ItemTable where key = 'antigravityUnifiedStateSync.userStatus'").fetchone()
        if row:
            print(row[0][:100])
        else:
            print("No row")
except Exception as e:
    print(e)
