import jwt
import psycopg
from datetime import datetime, timedelta, timezone
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from pwdlib import PasswordHash

app = FastAPI(title="FoodApp API")

DB_URL = "postgresql://foodapp:foodapp123@localhost:5432/foodapp"

password_hash = PasswordHash.recommended()
SECRET_KEY = "change-this-secret-later"
ALGORITHM = "HS256"
TOKEN_MINUTES = 60
bearer = HTTPBearer()


def get_connection():
    return psycopg.connect(DB_URL, row_factory=dict_row)


def get_current_user(creds: HTTPAuthorizationCredentials = Depends(bearer)):
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return {"id": int(payload["sub"]), "role": payload["role"]}


def require_owner(user: dict = Depends(get_current_user)):
    if user["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only restaurant owners can do this")
    return user


@app.get("/")
def home():
    return {"message": "FoodApp API is running"}


@app.get("/restaurants")
def list_restaurants(city: str | None = None):
    query = "SELECT id, name, city, rating, is_open FROM restaurants"
    params = []
    if city:
        query += " WHERE city = %s"
        params.append(city)
    query += " ORDER BY rating DESC"
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return rows


@app.get("/restaurants/{restaurant_id}")
def get_restaurant(restaurant_id: int):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, name, city, rating, is_open FROM restaurants WHERE id = %s",
            (restaurant_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return row


@app.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: int):
    with get_connection() as conn:
        exists = conn.execute(
            "SELECT 1 FROM restaurants WHERE id = %s", (restaurant_id,)
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Restaurant not found")
        items = conn.execute(
            "SELECT id, name, price, is_veg FROM menu_items WHERE restaurant_id = %s ORDER BY price",
            (restaurant_id,),
        ).fetchall()
    return items


class RestaurantIn(BaseModel):
    name: str
    city: str
    rating: float = 0


@app.post("/restaurants", status_code=201)
def create_restaurant(data: RestaurantIn, user: dict = Depends(require_owner)):
    with get_connection() as conn:
        row = conn.execute(
            "INSERT INTO restaurants (name, city, rating) VALUES (%s, %s, %s) "
            "RETURNING id, name, city, rating, is_open",
            (data.name, data.city, data.rating),
        ).fetchone()
    return row


class SignupIn(BaseModel):
    name: str
    email: str
    password: str


@app.post("/signup", status_code=201)
def signup(data: SignupIn):
    if len(data.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    hashed = password_hash.hash(data.password)
    try:
        with get_connection() as conn:
            row = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (%s, %s, %s) "
                "RETURNING id, name, email, role",
                (data.name, data.email, hashed),
            ).fetchone()
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="Email already registered")
    return row


class LoginIn(BaseModel):
    email: str
    password: str


@app.post("/login")
def login(data: LoginIn):
    with get_connection() as conn:
        user = conn.execute(
            "SELECT id, email, role, password_hash FROM users WHERE email = %s",
            (data.email,),
        ).fetchone()
    if user is None or user["password_hash"] is None or not password_hash.verify(
        data.password, user["password_hash"]
    ):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    payload = {
        "sub": str(user["id"]),
        "role": user["role"],
        "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES),
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    return {"access_token": token, "token_type": "bearer"}


@app.get("/me")
def me(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, name, email, role FROM users WHERE id = %s", (user["id"],)
        ).fetchone()
    return row