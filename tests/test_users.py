from tests.test_base import client
from app import schemas

def test_create_user():
    response = client.post('/users', json={"email": "test@example.com", "password": "test-password"})
    new_user = schemas.UserResponse(**response.json())
    assert response.json().get("email") == "test@example.com"
    assert response.status_code == 201