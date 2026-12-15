"""Selected login context restricts actual roles before creating sessions."""
import pytest
from app.features.auth.models import User
from app.security.password import hash_password


@pytest.mark.parametrize("role", ["customer", "employee", "referral_partner", "owner"])
@pytest.mark.parametrize("context", ["customer", "employee", "partner"])
async def test_login_context_role_matrix(client, mock_db, role, context):
    user=User(mobile="9800112233", role=role, password_hash=hash_password("TestPassword1!"))
    await mock_db.users.insert_one(user.model_dump(by_alias=True, exclude={"id"}))
    response=await client.post("/api/v1/auth/login",json={"mobile":user.mobile,"password":"TestPassword1!","login_context":context})
    permitted=role in {"customer":{"customer"},"employee":{"employee","owner"},"partner":{"referral_partner"}}[context]
    assert response.status_code==(200 if permitted else 401),response.text
    assert await mock_db.sessions.count_documents({})==(1 if permitted else 0)
    if permitted:assert response.json()["data"]["role"]==role

@pytest.mark.parametrize("role",["customer","referral_partner"])
async def test_context_cannot_grant_employee_access(client,mock_db,role):
    user=User(mobile="9800112233",role=role,password_hash=hash_password("TestPassword1!"))
    await mock_db.users.insert_one(user.model_dump(by_alias=True,exclude={"id"}))
    response=await client.post("/api/v1/auth/login",json={"mobile":user.mobile,"password":"TestPassword1!","login_role":"employee","login_context":"employee"})
    assert response.status_code==401
    assert await mock_db.sessions.count_documents({})==0

@pytest.mark.parametrize("role", ["customer", "referral_partner"])
async def test_explicit_employee_membership_uses_only_employee_credentials(client,mock_db,role):
    from app.features.employee.models import Employee
    from app.utils.datetime import utc_now
    user=User(mobile="9800112233",role=role,password_hash=hash_password("PrimaryPassword1!"),employee_access={"enabled":True,"password_hash":hash_password("EmployeePassword1!"),"must_change_password":False})
    uid=(await mock_db.users.insert_one(user.model_dump(by_alias=True,exclude={"id"}))).inserted_id
    employee=Employee(user_id=str(uid),employee_code="TEST-EMP-1",first_name="Dummy",last_name="Employee",display_name="Dummy Employee",mobile=user.mobile,email="dummy@example.test",department_id="dummy",designation_id="dummy",branch_id="dummy",joining_date=utc_now(),employment_type="full_time")
    await mock_db.employees.insert_one(employee.model_dump(by_alias=True,exclude={"id"}))
    result=await client.post("/api/v1/auth/login",json={"mobile":user.mobile,"password":"EmployeePassword1!","login_role":"employee","login_context":"employee"})
    assert result.status_code==200,result.text
    assert result.json()["data"]["role"]=="employee"
    denied=await client.post("/api/v1/auth/login",json={"mobile":user.mobile,"password":"PrimaryPassword1!","login_context":"employee"})
    assert denied.status_code==401
    assert await mock_db.sessions.count_documents({})==1
    original=await mock_db.users.find_one({"_id":uid})
    assert original["role"]==role and original["employee_access"]["enabled"] is True
