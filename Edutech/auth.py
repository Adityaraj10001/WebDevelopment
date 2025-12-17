from pymongo import MongoClient
from werkzeug.security import generate_password_hash

client = MongoClient("mongodb://localhost:27017/")
db = client["userDB"]
users = db["users"]

hashed_pw = generate_password_hash("admin123")  # set admin password
users.insert_one({
    "username": "admin",
    "email": "admin@test.com",
    "password": hashed_pw,
    "role": "admin"
})

print("✅ Admin user created!")
