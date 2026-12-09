import mysql.connector
from mysql.connector import errorcode
from os import getenv
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    try:
        conn = mysql.connector.connect(
            host=getenv("DB_HOST", "localhost"),
            database=getenv("DB_NAME", "peerrate"),
            user=getenv("DB_USER", "root"),
            password=getenv("DB_PASSWORD"),
        )

        return conn
    except mysql.connector.Error as err:

        if err.errno == errorcode.ER_ACCESS_DENIED_ERROR:

            print("Something is wrong with your user name or password")

        elif err.errno == errorcode.ER_BAD_DB_ERROR:

            print("Database does not exist")

        else:

            print(err)
