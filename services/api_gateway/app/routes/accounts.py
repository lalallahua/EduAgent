from asyncio import Semaphore, to_thread
from datetime import UTC, datetime, timedelta
from hashlib import blake2b, scrypt
from os import getenv
from secrets import compare_digest, token_bytes, token_urlsafe
from uuid import UUID, uuid4

from arq import create_pool
from fastapi import APIRouter, Depends, HTTPException, Request, Response, File, Form, UploadFile
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError
from services.knowledge_service.app.services.storage import object_storage
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.account import AccountCredential, AccountSession
from services.course_service.app.models.course import User
from services.knowledge_service.app.jobs.queue import get_redis_settings

router = APIRouter(prefix="/account")
COOKIE = "eduagent_session"
DURATION = timedelta(days=14)
SECURE_COOKIE = getenv("EDUAGENT_SECURE_COOKIE", "1") == "1"
PASSWORD_WORKERS = Semaphore(2)


class SignIn(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=1, max_length=128)


class SignUp(SignIn):
    password: str = Field(min_length=10, max_length=128)
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")


async def limit_attempts(request, action, email, limit=8):
    client = await create_pool(get_redis_settings())
    try:
        async with client.pipeline(transaction=True) as pipe:
            for subject in (request.client.host, email.strip().lower()):
                key = "eduagent:account:" + action + ":" + session_key(subject)
                pipe.incr(key).expire(key, 600, nx=True)
            ip_count, _, account_count, _ = await pipe.execute()
    finally:
        await client.aclose()
    if ip_count > limit * 4 or account_count > limit:
        raise HTTPException(429, "Too many attempts. Try again later.")


def password_key(password: str, salt: bytes) -> bytes:
    return scrypt(password.encode("utf-8"), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024)


def session_key(value: str) -> str:
    return blake2b(value.encode("utf-8"), digest_size=32).hexdigest()


async def derive_password(password, salt):
    async with PASSWORD_WORKERS:
        return await to_thread(password_key, password, salt)


async def current_account(request: Request) -> User:
    value = request.cookies.get(COOKIE)
    if value:
        async with AsyncSessionLocal() as db:
            account = await db.scalar(select(User).join(AccountSession, AccountSession.user_id == User.id).where(
                AccountSession.token == session_key(value),
                AccountSession.expires_at > datetime.now(UTC), User.status == "active",
            ))
        if account is not None:
            return account
    raise HTTPException(401, "Sign in to continue")


async def authenticated_id(account: User = Depends(current_account)) -> UUID:
    return account.id


def profile(account: User):
    return {"id": account.id, "email": account.email, "name": account.display_name,
            "avatar": "/api/eduagent/account/avatar?v=" + account.avatar_key.split("/")[-1] if account.avatar_key else None}


async def start_session(db, request, response, user_id):
    value = token_urlsafe(32)
    previous = request.cookies.get(COOKIE)
    if previous:
        await db.execute(delete(AccountSession).where(AccountSession.token == session_key(previous)))
    db.add(AccountSession(token=session_key(value), user_id=user_id, expires_at=datetime.now(UTC) + DURATION))
    await db.commit()
    response.set_cookie(COOKIE, value, max_age=int(DURATION.total_seconds()), httponly=True,
                        secure=SECURE_COOKIE, samesite="lax", path="/")
    response.headers["Cache-Control"] = "no-store"


@router.post("/register", status_code=201)
async def register(payload: SignUp, request: Request, response: Response):
    await limit_attempts(request, "register", payload.email)
    salt = token_bytes(16)
    key = await derive_password(payload.password, salt)
    account = User(id=uuid4(), email=payload.email.lower(), display_name=payload.name.strip(), status="active")
    result = profile(account)
    async with AsyncSessionLocal() as db:
        try:
            db.add(account)
            await db.flush()
            db.add(AccountCredential(user_id=account.id, password=salt.hex() + ":" + key.hex()))
            await start_session(db, request, response, account.id)
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(409, "An account with this email already exists") from exc
    return result


@router.post("/login")
async def login(payload: SignIn, request: Request, response: Response):
    await limit_attempts(request, "login", payload.email)
    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User, AccountCredential).join(
            AccountCredential, AccountCredential.user_id == User.id,
        ).where(User.email == payload.email.lower(), User.status == "active"))).one_or_none()
        await db.commit()
    salt, key = row[1].password.split(":") if row else ("00" * 16, "00" * 64)
    candidate = await derive_password(payload.password, bytes.fromhex(salt))
    if not row or not compare_digest(candidate, bytes.fromhex(key)):
        raise HTTPException(401, "Email or password is incorrect")
    async with AsyncSessionLocal() as db:
        await start_session(db, request, response, row[0].id)
    return profile(row[0])


@router.get("/me")
async def me(response: Response, account: User = Depends(current_account)):
    response.headers["Cache-Control"] = "no-store"
    return profile(account)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response):
    if value := request.cookies.get(COOKIE):
        async with AsyncSessionLocal.begin() as db:
            await db.execute(delete(AccountSession).where(AccountSession.token == session_key(value)))
    response.delete_cookie(COOKIE, path="/", secure=SECURE_COOKIE, httponly=True, samesite="lax")

class PasswordChange(BaseModel):
    current: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=10, max_length=128)


@router.post("/password")
async def change_password(payload: PasswordChange, request: Request, response: Response,
                          account: User = Depends(current_account)):
    await limit_attempts(request, "password", account.email)
    async with AsyncSessionLocal() as db:
        credential = await db.get(AccountCredential, account.id, with_for_update=True)
        salt, key = credential.password.split(":")
        if not compare_digest(await derive_password(payload.current, bytes.fromhex(salt)), bytes.fromhex(key)):
            raise HTTPException(400, "Incorrect current password")
        new_salt = token_bytes(16)
        credential.password = new_salt.hex() + ":" + (await derive_password(payload.password, new_salt)).hex()
        await db.execute(delete(AccountSession).where(AccountSession.user_id == account.id))
        await start_session(db, request, response, account.id)
    return {"updated": True}


def avatar_bytes(raw):
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            image = ImageOps.fit(image.convert("RGBA"), (320,320), method=Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, format="WEBP", quality=91)
            return output.getvalue()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(422,"Choose a JPG, PNG or WebP image") from exc


@router.put("/profile")
async def update_profile(name: str = Form(min_length=1, max_length=120, pattern=r"\S"),
                         avatar: UploadFile | None = File(None), reset: bool = Form(False),
                         account: User = Depends(current_account)):
    async with AsyncSessionLocal.begin() as db:
        user = await db.get(User, account.id, with_for_update=True)
        old = user.avatar_key
        user.display_name = name.strip()
        if avatar:
            data = await to_thread(avatar_bytes, await avatar.read())
            user.avatar_key = f"avatars/{user.id}/{uuid4()}.webp"
            await object_storage.put_bytes(key=user.avatar_key, data=data, content_type="image/webp")
        elif reset:
            user.avatar_key = None
        result = profile(user)
    if old and old != user.avatar_key:
        await object_storage.delete(key=old)
    return result


@router.get("/avatar")
async def avatar(account: User = Depends(current_account)):
    if not account.avatar_key:
        raise HTTPException(404, "No avatar")
    return Response(await object_storage.get_bytes(key=account.avatar_key), media_type="image/webp",
                    headers={"Cache-Control":"private, no-store"})
