import argparse
import asyncio
import getpass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import async_session_maker
from src.models import User, UserGroup, UserGroupEnum
from src.security.passwords import hash_password, validate_password_strength


async def create_admin(session: AsyncSession, email: str, password: str) -> User:
    """Create an active ADMIN, or promote and reset an existing user."""
    email = email.lower()
    validate_password_strength(password)

    group = await session.scalar(select(UserGroup).where(UserGroup.name == UserGroupEnum.ADMIN))
    if group is None:
        raise RuntimeError("User groups are missing. Run migrations first.")

    user = await session.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            hashed_password=hash_password(password),
            is_active=True,
            group_id=group.id,
        )
        session.add(user)
    else:
        user.hashed_password = hash_password(password)
        user.is_active = True
        user.group_id = group.id
    await session.commit()
    return user


async def main(email: str, password: str) -> None:
    async with async_session_maker() as session:
        user = await create_admin(session, email, password)
    print(f"Admin ready: {user.email} (id={user.id})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create or promote an admin user")
    parser.add_argument("email")
    args = parser.parse_args()
    asyncio.run(main(args.email, getpass.getpass("Password: ")))
