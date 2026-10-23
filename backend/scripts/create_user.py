"""Add or update a user: python scripts/create_user.py alice --role operator [--password ...]"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings
from app.db import Database
from app.security import hash_password

parser = argparse.ArgumentParser()
parser.add_argument("username")
parser.add_argument("--role", default="operator", choices=["operator", "admin"])
parser.add_argument("--password", help="skip the prompt (handy for scripts)")
args = parser.parse_args()

password = args.password or getpass.getpass("Password: ")
if len(password) < 8:
    sys.exit("Use at least 8 characters.")
if not args.password and password != getpass.getpass("Repeat: "):
    sys.exit("Passwords don't match.")

db = Database(Settings.from_env().db_path)
db.upsert_user(args.username, hash_password(password), args.role)
print(f"saved {args.username} ({args.role})")
