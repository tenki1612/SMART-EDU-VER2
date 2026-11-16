import shutil
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.main import app
from app.core.notification import mask_email, mask_phone, dispatch_otp

# Chạy test trên bản sao SQLite database độc lập
_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEV_DB = _REPO_ROOT / "database" / "language_center.db"
_TMP_DIR = tempfile.mkdtemp(prefix="smartech_otp_test_")
_TEST_DB = Path(_TMP_DIR) / "language_center_test.db"
if _DEV_DB.exists():
    shutil.copy(_DEV_DB, _TEST_DB)

_test_engine = create_engine(f"sqlite:///{_TEST_DB.as_posix()}", connect_args={"check_same_thread": False})
_TestSession = sessionmaker(autocommit=False, autoflush=False, bind=_test_engine)


def _override_get_db():
    db = _TestSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db
client = TestClient(app)


def test_masking_helpers():
    """Kiểm tra tính năng ẩn email và số điện thoại bảo vệ sự riêng tư"""
    assert mask_email("student@center.edu.vn") == "s***t@center.edu.vn"
    assert mask_email("a@b.com") == "a***@b.com"
    assert mask_email(None) == ""

    assert mask_phone("0934567890") == "093****890"
    assert mask_phone("0912") == "****"
    assert mask_phone(None) == ""


def test_dispatch_otp_dispatcher():
    """Kiểm tra bộ điều phối thông báo gửi mã OTP qua Email và SMS"""
    res_all = dispatch_otp(
        user_email="student@center.edu.vn",
        user_phone="0934567890",
        full_name="Học Viên Test",
        otp_code="123456",
        channel="ALL"
    )
    assert "EMAIL" in res_all["channels"]
    assert "SMS" in res_all["channels"]
    assert res_all["sent_to_email"] == "s***t@center.edu.vn"
    assert res_all["sent_to_phone"] == "093****890"

    res_email = dispatch_otp(
        user_email="student@center.edu.vn",
        user_phone="0934567890",
        full_name="Học Viên Test",
        otp_code="123456",
        channel="EMAIL"
    )
    assert res_email["channels"] == ["EMAIL"]
    assert res_email["sent_to_email"] == "s***t@center.edu.vn"
    assert res_email["sent_to_phone"] is None

    res_sms = dispatch_otp(
        user_email="student@center.edu.vn",
        user_phone="0934567890",
        full_name="Học Viên Test",
        otp_code="123456",
        channel="SMS"
    )
    assert res_sms["channels"] == ["SMS"]
    assert res_sms["sent_to_email"] is None
    assert res_sms["sent_to_phone"] == "093****890"


def test_forgot_password_by_username_sends_email_and_sms():
    """Kiểm tra yêu cầu OTP bằng Username -> gửi về cả Email và Số điện thoại"""
    res = client.post("/api/v1/auth/forgot-password", json={
        "identifier": "student",
        "channel": "ALL"
    })
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["sent_to_email"] == "s***t@center.edu.vn"
    assert data["sent_to_phone"] == "093****890"
    assert "EMAIL" in data["channels"]
    assert "SMS" in data["channels"]
    assert len(data["reset_code"]) == 6

    # Đặt lại mật khẩu mới với mã OTP vừa cấp
    reset_res = client.post("/api/v1/auth/reset-password", json={
        "identifier": "student",
        "reset_code": data["reset_code"],
        "new_password": "new_student_pass_2026"
    })
    assert reset_res.status_code == 200

    # Đăng nhập bằng mật khẩu mới
    login_res = client.post("/api/v1/auth/login", json={
        "username": "student",
        "password": "new_student_pass_2026"
    })
    assert login_res.status_code == 200

    # Khôi phục mật khẩu student về student123 để bảo đảm tính độc lập giữa các test suite
    r_fp = client.post("/api/v1/auth/forgot-password", json={"identifier": "student"})
    client.post("/api/v1/auth/reset-password", json={
        "identifier": "student",
        "reset_code": r_fp.json()["data"]["reset_code"],
        "new_password": "student123"
    })


def test_forgot_password_by_phone_number():
    """Kiểm tra tìm tài khoản và gửi OTP bằng Số điện thoại (Phone)"""
    res = client.post("/api/v1/auth/forgot-password", json={
        "identifier": "0912345678",  # SĐT của tài khoản staff
        "channel": "SMS"
    })
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["sent_to_phone"] == "091****678"
    assert data["channels"] == ["SMS"]

    # Đặt lại mật khẩu thành công bằng SĐT làm định danh
    reset_res = client.post("/api/v1/auth/reset-password", json={
        "identifier": "0912345678",
        "reset_code": data["reset_code"],
        "new_password": "new_staff_pass_2026"
    })
    assert reset_res.status_code == 200

    # Khôi phục mật khẩu staff về staff123 để bảo đảm tính độc lập giữa các test suite
    r_fp_staff = client.post("/api/v1/auth/forgot-password", json={"identifier": "staff"})
    client.post("/api/v1/auth/reset-password", json={
        "identifier": "staff",
        "reset_code": r_fp_staff.json()["data"]["reset_code"],
        "new_password": "staff123"
    })


def test_forgot_password_by_email_channel_email():
    """Kiểm tra tìm tài khoản bằng Email và chỉ nhận mã qua Email"""
    res = client.post("/api/v1/auth/forgot-password", json={
        "identifier": "teacher@center.edu.vn",
        "channel": "EMAIL"
    })
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["sent_to_email"] == "t***r@center.edu.vn"
    assert data["channels"] == ["EMAIL"]


def test_reset_password_invalid_otp():
    """Kiểm tra từ chối mã OTP không chính xác"""
    res = client.post("/api/v1/auth/reset-password", json={
        "identifier": "teacher",
        "reset_code": "999999",
        "new_password": "secure_password_123"
    })
    assert res.status_code == 400
    assert "OTP không chính xác" in (res.json().get("detail") or res.json().get("message", ""))
