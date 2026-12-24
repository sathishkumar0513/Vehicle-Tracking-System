"""Create or promote a SAJO VTS platform super admin.

Usage (from the backend directory, using the migration/owner connection):
    .venv/Scripts/python scripts/create_super_admin.py --email admin@sajo.example --full-name "SAJO Admin"

The password is read with getpass when --password is not supplied. It is
hashed with Argon2id and never printed. Requires DATABASE_URL_MIGRATIONS.
"""

from __future__ import annotations

import argparse
import getpass
import sys
import uuid

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

# Allow running from the backend directory: python scripts/create_super_admin.py
sys.path.insert(0, ".")

from app.core.config import Settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.identity import User  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or promote a SAJO VTS platform admin.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", required=True)
    parser.add_argument("--password", default=None, help="Prefer the interactive prompt instead.")
    args = parser.parse_args()

    email = args.email.strip().lower()
    password = args.password or getpass.getpass("Password (min 10 chars): ")
    if len(password) < 10:
        print("ERROR: password must be at least 10 characters.", file=sys.stderr)
        return 1

    settings = Settings()
    engine = create_engine(settings.database_url_migrations)
    try:
        with Session(engine) as session:
            user = session.scalar(select(User).where(func.lower(User.email) == email))
            if user is None:
                user = User(
                    email=email,
                    password_hash=hash_password(password),
                    full_name=args.full_name.strip(),
                    is_active=True,
                    is_platform_admin=True,
                )
                session.add(user)
                action = "created"
            else:
                user.full_name = args.full_name.strip()
                user.is_platform_admin = True
                user.is_active = True
                user.deleted_at = None
                if args.password:
                    user.password_hash = hash_password(password)
                action = "promoted"
            session.flush()
            print(f"Platform admin {action}: {user.email} ({user.id})")
            print("Sign in at /api/v1/auth/login. No company membership is required for platform actions.")
            session.commit()
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
