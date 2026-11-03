import uuid

import pytest
from sqlalchemy import text

from app.db import SessionLocal, set_tenant
from app.models import Tenant, User


async def _make_tenant_with_user(name: str, email: str) -> tuple[Tenant, User]:
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name=name)
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)
            user = User(
                tenant_id=tenant.id,
                email=email,
                password_hash="x",
                role="admin",
            )
            session.add(user)
            await session.flush()
            return tenant, user


async def test_rls_blocks_cross_tenant_reads(test_database):
    from app.db import create_test_database  # noqa: F401  (fixture ensures db)

    # Migrations must have been applied by the migration fixture (see Step 7).
    tenant_a, user_a = await _make_tenant_with_user("A", "a@example.com")
    tenant_b, user_b = await _make_tenant_with_user("B", "b@example.com")

    # As tenant A, we must see only A's users.
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_a.id)
            rows = (await session.execute(text("SELECT email FROM users"))).scalars().all()
            assert rows == ["a@example.com"]

    # Without tenant set, RLS must return nothing.
    async with SessionLocal() as session:
        async with session.begin():
            rows = (await session.execute(text("SELECT email FROM users"))).scalars().all()
            assert rows == []
