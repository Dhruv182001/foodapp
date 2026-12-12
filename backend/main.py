import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="FoodApp API")

DB_URL = "postgresql://foodapp:foodapp123@localhost:5432/foodapp"


def get_connection():
    return psycopg.connect(DB_URL, row_factory=dict_row)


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
def create_restaurant(data: RestaurantIn):
    with get_connection() as conn:
        row = conn.execute(
            "INSERT INTO restaurants (name, city, rating) VALUES (%s, %s, %s) "
            "RETURNING id, name, city, rating, is_open",
            (data.name, data.city, data.rating),
        ).fetchone()
    return row