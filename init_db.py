import mysql.connector
from pathlib import Path

DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "SmartCityDB2026"
}

# Read schema file
schema_file = Path("database/schema.sql")
schema_sql = schema_file.read_text()

# Connect and execute schema
conn = mysql.connector.connect(**DB_CONFIG)
cursor = conn.cursor()

# Split and execute each statement
for statement in schema_sql.split(';'):
    statement = statement.strip()
    if statement:
        try:
            cursor.execute(statement)
        except mysql.connector.Error as err:
            print(f"Error: {err}")

conn.commit()
cursor.close()
conn.close()
print("Database schema initialized successfully!")
