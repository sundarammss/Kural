from app.api import create_app
from app.core import Settings

app = create_app(Settings())
