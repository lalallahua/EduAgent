from contextlib import asynccontextmanager

from services.agent_service.app.main import app
from services.harness_runtime.app.runtime import interrupt_expired
from services.export_service.app.main import router as export_router
from services.mcp_gateway.app.main import app as mcp_app
from services.mcp_gateway.app.main import mcp
from services.media_service.app.main import router as media_router


@asynccontextmanager
async def lifespan(_app):
    await interrupt_expired()
    async with mcp.session_manager.run():
        yield


app.router.lifespan_context = lifespan
app.include_router(media_router)
app.include_router(export_router)
app.mount("/protocol", mcp_app)
