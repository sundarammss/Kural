from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import uuid4

import structlog
from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException
from starlette.requests import HTTPConnection

from app import audit, billing, catalog, credit, identity, sales
from app.authorization import Actor, validate
from app.contracts import Change, Hire, Login, Register, StepUp
from app.core import Failure, Settings, database, transaction
from app.identity import Json
from app.voice import Voice
from app.voice_http import routes

PREFIX = "/api/v1"
logger = structlog.get_logger()


def create_app(settings: Settings) -> FastAPI:
    validate()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await application.state.voice.close()

    app = FastAPI(title="Kural", lifespan=lifespan)
    engine = database(settings.database_url)
    app.state.engine = engine
    attempts: dict[str, deque[float]] = {}
    lock = Lock()

    def throttle(request: HTTPConnection) -> None:
        key = request.client.host if request.client else "unknown"
        if "/voice" in request.url.path:
            key = "voice:" + key
        with lock:
            now = monotonic()
            bucket = attempts.setdefault(key, deque())
            while bucket and bucket[0] <= now - 60:
                bucket.popleft()
            if len(bucket) >= 20:
                raise Failure(429, "Try again later")
            bucket.append(now)

    def error(request: Request, status: int, message: str) -> JSONResponse:
        return JSONResponse(
            {
                "code": status,
                "message": message,
                "request_id": request.state.request_id,
            },
            status_code=status,
            headers={"WWW-Authenticate": "Bearer"} if status == 401 else {},
        )

    @app.middleware("http")
    async def correlate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = uuid4().hex
        try:
            result = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - redact unexpected failures at the HTTP boundary
            logger.error(
                "request_failed",
                kind=type(exc).__name__,
                request_id=request.state.request_id,
            )
            result = error(request, 500, "Internal error")
        result.headers["X-Request-ID"] = request.state.request_id
        result.headers["Cache-Control"] = "no-store"
        logger.info(
            "request",
            request_id=request.state.request_id,
            status=result.status_code,
            method=request.method,
        )
        return result

    @app.exception_handler(Failure)
    async def failure(request: Request, exc: Failure) -> JSONResponse:
        return error(request, exc.status, str(exc))

    @app.exception_handler(HTTPException)
    async def http_failure(request: Request, exc: HTTPException) -> JSONResponse:
        return error(request, exc.status_code, "Request rejected")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(request, 422, "Invalid request")

    @app.exception_handler(IntegrityError)
    async def conflict(request: Request, exc: IntegrityError) -> JSONResponse:
        return error(request, 409, "Record conflicts with existing data")

    @app.exception_handler(OperationalError)
    async def unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        return error(request, 503, "Database unavailable")

    def session(request: Request) -> Iterator[Session]:
        with transaction(engine) as db:
            db.info["request_id"] = request.state.request_id
            yield db

    db_dep = Depends(session, scope="function")
    bearer_dep = Depends(HTTPBearer(auto_error=False))

    def authenticate(
        db: Session = db_dep,
        credentials: HTTPAuthorizationCredentials | None = bearer_dep,
    ) -> Actor:
        if not credentials:
            raise Failure(401, "Sign in required")
        return identity.authenticate(db, settings, credentials.credentials)

    actor_dep = Depends(authenticate, scope="function")

    @app.post(PREFIX + "/shops", status_code=201, dependencies=[Depends(throttle)])
    def register(data: Register, db: Session = db_dep) -> Json:
        return identity.public(identity.bootstrap(db, data))

    @app.post(PREFIX + "/auth/login", dependencies=[Depends(throttle)])
    def login(data: Login, db: Session = db_dep) -> Json:
        result = identity.login(db, settings, data)
        if result["employee"]["role"] == "OWNER":
            app.state.voice.warm_owner(
                db, identity.authenticate(db, settings, result["access_token"])
            )
        return result

    @app.get(PREFIX + "/auth/me")
    def me(actor: Actor = actor_dep, db: Session = db_dep) -> Json:
        return identity.profile(db, actor)

    @app.post(PREFIX + "/auth/logout", status_code=204)
    def logout(actor: Actor = actor_dep, db: Session = db_dep) -> Response:
        identity.logout(db, actor)
        app.state.voice.clear_owner_reference(actor.employee.id)
        return Response(status_code=204)

    @app.get(PREFIX + "/employees")
    def staff(actor: Actor = actor_dep, db: Session = db_dep) -> list[Json]:
        return identity.employees(db, actor)

    @app.post(PREFIX + "/employees", status_code=201)
    def add(data: Hire, actor: Actor = actor_dep, db: Session = db_dep) -> Json:
        return identity.hire(db, actor, data)

    @app.patch(PREFIX + "/employees/{employee_id}")
    def update(
        employee_id: str, data: Change, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return identity.change(db, actor, employee_id, data)

    @app.post(PREFIX + "/shifts", status_code=201)
    def start(actor: Actor = actor_dep, db: Session = db_dep) -> Json:
        return identity.shift(db, actor, start=True)

    @app.post(PREFIX + "/shifts/current/end")
    def end(actor: Actor = actor_dep, db: Session = db_dep) -> Json:
        return identity.shift(db, actor, start=False)

    @app.post(PREFIX + "/auth/step-up", dependencies=[Depends(throttle)])
    def step_up(data: StepUp, actor: Actor = actor_dep, db: Session = db_dep) -> Json:
        return identity.step_up(db, actor, data)

    @app.get(PREFIX + "/audit")
    def audit_history(
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        cursor: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        actor: Actor = actor_dep,
        db: Session = db_dep,
    ) -> list[Json]:
        return audit.history(db, actor, limit, cursor, start, end)

    @app.get(PREFIX + "/products")
    def products(
        q: str = "",
        category: str | None = None,
        actor: Actor = actor_dep,
        db: Session = db_dep,
    ) -> list[Json]:
        return catalog.products(db, actor, q, category)

    @app.post(PREFIX + "/products", status_code=201)
    def product_create(
        data: catalog.ProductInput, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return catalog.save(db, actor, data)

    @app.put(PREFIX + "/products/{key}")
    def product_edit(
        key: str,
        data: catalog.ProductInput,
        actor: Actor = actor_dep,
        db: Session = db_dep,
    ) -> Json:
        return catalog.save(db, actor, data, key)

    @app.get(PREFIX + "/inventory")
    def inventory(
        q: str = "", low: bool = False, actor: Actor = actor_dep, db: Session = db_dep
    ) -> list[Json]:
        return catalog.inventory(db, actor, q, low)

    @app.post(PREFIX + "/inventory", status_code=201)
    def ingredient(
        data: catalog.StockInput, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return catalog.add_stock(db, actor, data)

    @app.post(PREFIX + "/inventory/changes/{key}/confirm")
    def confirm_stock(
        key: str,
        data: catalog.ConfirmStock,
        actor: Actor = actor_dep,
        db: Session = db_dep,
    ) -> Json:
        return catalog.confirm_stock(db, actor, key)

    @app.get(PREFIX + "/inventory/movements")
    def movements(
        ingredient_id: str | None = None, actor: Actor = actor_dep, db: Session = db_dep
    ) -> list[Json]:
        return catalog.movements(db, actor, ingredient_id)

    @app.post(PREFIX + "/bills", status_code=201)
    def draft(
        data: billing.Draft, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return billing.save(db, actor, data, settings)

    @app.patch(PREFIX + "/bills/{key}")
    def edit(
        key: str, data: billing.Edit, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return billing.save(db, actor, data, settings, key)

    @app.delete(PREFIX + "/bills/{key}", status_code=204)
    def abandon(
        key: str, version: int, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Response:
        billing.abandon(db, actor, key, version)
        return Response(status_code=204)

    @app.post(PREFIX + "/bills/{key}/preview")
    def preview(
        key: str, data: billing.Preview, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return billing.preview(db, actor, key, data, settings)

    @app.post(PREFIX + "/actions/{action_id}/confirm")
    def confirm(
        action_id: str,
        data: billing.Confirm,
        idempotency_key: Annotated[
            str, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")
        ],
        actor: Actor = actor_dep,
        db: Session = db_dep,
    ) -> Json:
        return billing.confirm(db, actor, action_id, idempotency_key, data, settings)

    @app.get(PREFIX + "/bills")
    def history(actor: Actor = actor_dep, db: Session = db_dep) -> list[Json]:
        return sales.history(db, actor)

    @app.get(PREFIX + "/bills/{key}")
    def bill(key: str, actor: Actor = actor_dep, db: Session = db_dep) -> Json:
        return sales.get(db, actor, key)

    @app.get(PREFIX + "/bills/{key}/invoice", response_class=HTMLResponse)
    def invoice(key: str, actor: Actor = actor_dep, db: Session = db_dep) -> str:
        return sales.receipt(db, actor, key)

    @app.get(PREFIX + "/credit")
    def ledger(
        customer: str | None = None, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return credit.ledger(db, actor, customer)

    @app.post(PREFIX + "/credit")
    def adjustment(
        data: credit.Adjustment,
        idempotency_key: Annotated[str, Header(min_length=1, max_length=128)],
        actor: Actor = actor_dep,
        db: Session = db_dep,
    ) -> Json:
        delta = data.amount_paise if data.kind == "charge" else -data.amount_paise
        return credit.record(db, actor, data.customer, delta, idempotency_key)

    @app.get(PREFIX + "/reports/sales")
    def report(
        day: date | None = None, actor: Actor = actor_dep, db: Session = db_dep
    ) -> Json:
        return sales.summary(db, actor, day)

    app.state.voice = Voice(engine, settings)
    app.include_router(routes(app.state.voice, throttle), prefix=PREFIX)
    return app
