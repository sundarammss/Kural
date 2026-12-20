from alembic import context

from app.core import DatabaseSettings, database
from app.models import Base

engine = database(DatabaseSettings().database_url)
with engine.connect() as connection:
    context.configure(
        connection=connection, target_metadata=Base.metadata, render_as_batch=True
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
