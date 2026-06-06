from handlers.menu import router as menu_router
from handlers.join_requests import router as join_requests_router
from handlers.welcome import router as welcome_router
from handlers.broadcast import router as broadcast_router
from handlers.scheduled_broadcast import router as scheduled_broadcast_router
from handlers.templates import router as templates_router
from handlers.autosend import router as autosend_router

routers = [
    menu_router,
    templates_router,
    autosend_router,
    broadcast_router,
    scheduled_broadcast_router,
    join_requests_router,
    welcome_router,
]
