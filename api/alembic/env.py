from alembic import context
from sqlalchemy import create_engine

from app.config import settings

# Migrations connect as the table owner, never as the restricted app role.
engine = create_engine(settings.migration_database_url)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
