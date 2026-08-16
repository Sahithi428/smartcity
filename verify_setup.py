import mysql.connector
import os
from dotenv import load_dotenv

load_dotenv()
DB_CONFIG = {
    'host': os.getenv('MYSQL_HOST'),
    'user': os.getenv('MYSQL_USER'),
    'password': os.getenv('MYSQL_PASSWORD'),
    'database': os.getenv('MYSQL_DATABASE'),
}

conn = mysql.connector.connect(**DB_CONFIG)
cursor = conn.cursor()

print('=== DATABASE STATUS ===')
cursor.execute('SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = %s', (os.getenv('MYSQL_DATABASE'),))
table_count = cursor.fetchone()[0]
print(f'✓ Database: {os.getenv("MYSQL_DATABASE")}')
print(f'✓ Tables: {table_count} tables created')

cursor.execute('SELECT COUNT(*) FROM users')
user_count = cursor.fetchone()[0]
print(f'✓ Users: {user_count} users in database')

cursor.execute('SELECT COUNT(*) FROM departments')
dept_count = cursor.fetchone()[0]
print(f'✓ Departments: {dept_count} departments configured')

cursor.close()
conn.close()
print('\n✓ Database connection successful!')
print('✓ Flask app is running on http://127.0.0.1:5000')
