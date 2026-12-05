"""Servidor SIMULADO, só para testar os scripts. Não representa o middleware real."""
import json, random, sys
from urllib.parse import parse_qs
import uvicorn

random.seed(1)
DATA = [{"id": i, "name": f"user{i}", "email": f"user{i}@example.org",
         "city": random.choice(["Lisboa", "Porto", "Braga", "Faro"]),
         "age": random.randint(18, 80), "salary": random.randint(800, 5000)} for i in range(1000)]
ALLOWED = {"admin": None, "analyst": ["id", "city", "age", "salary"], "public": ["id", "city"]}
MIDDLEWARE = sys.argv[2] == "middleware"

async def app(scope, receive, send):
    if scope["type"] != "http":
        return
    n = int(parse_qs(scope["query_string"].decode()).get("limit", ["100"])[0])
    rows = DATA[:n]
    if MIDDLEWARE:
        fields = ALLOWED[dict(scope["headers"]).get(b"x-profile", b"public").decode()]
        if fields:
            rows = [{k: r[k] for k in fields} for r in rows]
    body = json.dumps(rows).encode()
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})

uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="error", lifespan="off")
