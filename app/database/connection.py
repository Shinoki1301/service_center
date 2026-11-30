import os

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine


load_dotenv()


def get_database_url():
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        database=os.environ["DB_NAME"]
    )

    return url


def create_database_engine():
    engine = create_engine(
        get_database_url(),
        connect_args={"connect_timeout": 5}
    )

    return engine