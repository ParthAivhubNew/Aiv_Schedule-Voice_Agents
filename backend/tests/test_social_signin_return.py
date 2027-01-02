"""A sign-in the network refused brings the person back to the address they started from."""
import pytest
from sqlalchemy import select

from app.core.tenancy import org_scope
from app.models.models import SocialOAuthState
from tests.conftest import make_user

pytestmark = pytest.mark.db


async def test_a_refused_sign_in_returns_to_the_users_own_address(db, anon):
    await make_user(db, "social", "Admin", org_id="org_default")
    with org_scope("org_default"):
        db.add(SocialOAuthState(id="st_refused", platform="facebook", frontend_url="https://app.example.com"))
        await db.commit()
        assert (await db.execute(select(SocialOAuthState))).scalars().first()
    for extra in ({"error": "access_denied", "error_description": "You said no"}, {}):
        page = (await anon.get("/api/scheduler/oauth/facebook/callback", params={"state": "st_refused", **extra})).text
        assert "https://app.example.com/scheduler/accounts?oauth=err" in page and "localhost" not in page
