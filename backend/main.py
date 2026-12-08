from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select, update

from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from fastapi import Request, HTTPException

import secrets
import string

from backend.db import SessionLocal
from backend.models import URL, Base
from backend.db import engine

from datetime import datetime,timezone

from urllib.parse import urlparse
import re
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

limiter = Limiter(key_func=get_remote_address)

app = FastAPI()

app.state.limiter = limiter
app.add_exception_handler(
    RateLimitExceeded,
    _rate_limit_exceeded_handler
)

Base.metadata.create_all(bind=engine)

app.mount("/frontend",StaticFiles(directory="frontend"),name="frontend")

BASE62 = string.ascii_letters + string.digits

invalidCodes = ('test-db','submit')

class URLInput(BaseModel):
    url: str
    preference: str | None = None

# @app.get("/test-db")
# def test_db():
#     db = SessionLocal()

#     try:
#         result = db.execute(text("SELECT 1"))
#         return {"database": result.scalar()}
#     finally:
#         db.close()

@app.get("/")
def home():
    return FileResponse("frontend/home.html")

@app.post("/submit")
@limiter.limit("40/minute")
def submit(request: Request, url_input: URLInput):
    url = url_input.url
    preference = url_input.preference
    if preference == "":
        preference = None

    if preference is not None:
        len_pref = len(preference)

        if len_pref > 8 or len_pref < 3:
            raise HTTPException(
                status_code=422,
                detail="Custom code must be between 3 and 8 characters"
            )

        if not preference.isalnum() or not preference.isascii():
            raise HTTPException(
                status_code=422,
                detail="Custom code must contain only A-Z, a-z and 0-9"
            )
    
    if not url.startswith(("http://","https://")):
        url = "https://"+url

    if not isURLValid(url):
        raise HTTPException(
            status_code=422,
            detail="Invalid URL"
        )

    db = SessionLocal()
    try:
        print("Valid url: ",url)

        if preference is not None:
            if preference in invalidCodes:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot use this code as it serves as an endpoint"
                )
            url_result = db.execute(select(URL).where(URL.original_url == url)).scalar_one_or_none()

            if url_result is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Shortcode already exists"
                )

            code_result = db.execute(select(URL).where(URL.short_code == preference)).scalar_one_or_none()

            if code_result is None:
                new_url = URL(short_code = preference, original_url = url)
                db.add(new_url)
                db.commit()
                return {"code": preference, 
                        "url":str(request.base_url)+preference}
            #elif collision[0] == url:
                #return {"code": preference, "url":url}
            else:
                raise HTTPException(
                    status_code=409,
                    detail="Shortcode already exists"
                )

        else:
            result = db.execute(select(URL).where(URL.original_url == url)).scalar_one_or_none()
            
            if result is not None:
                return {"code": result.short_code, "url":str(request.base_url)+result.short_code}
            
            while True:
                code = generate_code(8)

                collision = db.execute(select(URL).where(URL.short_code == code)).scalar_one_or_none()

                if collision: continue

                new_url = URL(original_url = url, short_code = code)
                db.add(new_url)
                db.commit()

                return {"code": code, "url":str(request.base_url)+code}

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Shortcode or URL already exists"
        )
    finally:
        db.close()

def generate_code(length=8):
    return "".join(secrets.choice(BASE62) for _ in range(length))

def isURLValid(url: str)->bool:
    parsed = urlparse(url)

    if parsed.scheme not in ("http","https"):
        return False

    if not parsed.netloc:
        return False

    host_name = parsed.hostname

    if not host_name:
        return False

    if "." not in host_name:
        return False

    if re.search(r"\s",url):
        return False

    return True

@app.get("/{code}/meta")
@limiter.limit("30/minute")
def metadata(request: Request, code: str):
    db = SessionLocal()
    try:
        data = db.execute(select(URL)
                .where(URL.short_code == code)
            ).scalar_one_or_none()

        if data is None:
            raise HTTPException(
                status_code=404,
                detail="No link exists for this shortcode"
            )
        return{"Original url": data.original_url,
            "Code": data.short_code, 
            "Created at": data.created_at, 
            "Last accessed": data.last_clicked_at, 
            "Click count": data.click_count}
    finally:
        db.close()

@app.get("/{code}")
def redirect(code:str):
    db = SessionLocal()
    try:
        result = db.execute(update(URL).where(URL.short_code == code).values(
            click_count=URL.click_count+1,
            last_clicked_at = datetime.now(timezone.utc)
        ).returning(URL.original_url)
        )

        url = result.scalar_one_or_none()

        if url is None:
            raise HTTPException(
                status_code=404,
                detail="No link exists for this shortcode"
            )

        db.commit()
        return RedirectResponse(url,status_code=302)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
