from fastapi.testclient import TestClient
from backend.main import app
import secrets
import string

BASE62 = string.ascii_letters + string.digits

client = TestClient(app)

def gen_url():
    name_length = secrets.choice(range(3,20))
    ext_length = secrets.choice(range(2,5))
    path_length = secrets.choice(range(6,12))

    letters_and_digits = string.ascii_letters + string.digits 

    url_safe_characters = string.ascii_letters + string.digits + "-._~"

    random_name = ''.join(secrets.choice(letters_and_digits) for _ in range(name_length))
    random_ext = ''.join(secrets.choice(string.ascii_lowercase) for _ in range(ext_length))
    random_path = ''.join(secrets.choice(url_safe_characters) for _ in range(path_length))

    full_domain = f"{random_name}.{random_ext}"

    return f"{full_domain}/{random_path}"

def gen_code():
    code_length = secrets.choice(range(3,10))

    code = ''.join(secrets.choice(BASE62) for _ in range(code_length))

    return code

def test_home():
    response = client.get("/")

    assert response.status_code == 200

def test_create_url():
    url = gen_url()
    response = client.post("/submit",
            json={"url":f"{url}"}                   
        )
    assert response.status_code == 200

    data = response.json()

    assert "code" in data
    assert "url" in data

def test_custom_code():
    url = gen_url()
    code = gen_code()
    response = client.post(
        "/submit",
        json = {"url":f"{url}", "preference":f"{code}"}
    )

    assert response.status_code == 200

    data = response.json()

    if "code" in data:
        assert data["code"] == code
    else:
        assert data["message"] == "Retry preference, or leave blank"

def test_custom_code_collision():
    while True:
        first_url = gen_url()
        second_url = gen_url()
        code = gen_code()
        first = client.post(
            "/submit",
            json = {"url":first_url, "preference":code}
        )

        assert first.status_code == 200

        data = first.json()

        if "code" in data:
            assert data["code"] == code
            break

        assert data["message"] == "Retry preference, or leave blank"

    second = client.post(
        "/submit",
        json = {"url":second_url, "preference":code}
    )

    assert second.status_code == 200

    data = second.json()

    assert "message" in data
    assert data["message"] == "Retry preference, or leave blank"